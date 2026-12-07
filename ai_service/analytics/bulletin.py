"""MAA-02: deterministic morning bulletin built only from authorized core APIs."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from .. import features
from ..db import write_tx
from ..errors import AIError, AIUnavailable, CoreUnavailable, NotFound, ValidationFailed
from ..store import dumps, loads
from ..timeutil import to_db

FEATURE = features.MAA02_BULLETIN.name
JOB_KIND = "maa02_morning_bulletin"
PAGE_SIZE = 200
SOURCES = ("TRIP", "RENTAL", "ORDER", "WAREHOUSE", "SCHEDULE", "RECEIVABLE",
           "INCIDENT", "EVIDENCE", "WAREHOUSE_DOC", "RISK_TRIP", "RISK_RENTAL")
PRIORITIES = {"HIGH": 1, "CRITICAL": 2}
_ACTIVE_TRIP_STATUSES = frozenset({"ASSIGNED", "PICKED_UP", "IN_TRANSIT"})


def _read_pages(core, path: str, token: str, filters: dict | None = None) -> list[dict]:
    items: list[dict] = []
    offset = 0
    expected_total = None
    while expected_total is None or offset < expected_total:
        params = {**(filters or {}), "limit": PAGE_SIZE, "offset": offset}
        page = core.get(path, token, params=params)
        if not isinstance(page, dict) or not isinstance(page.get("items"), list):
            raise AIUnavailable("INVALID_CORE_LIST", details={"path": path})
        total = page.get("total")
        if type(total) is not int or total < 0:
            raise AIUnavailable("INVALID_CORE_LIST", details={"path": path, "field": "total"})
        if expected_total is None:
            expected_total = total
        elif total != expected_total:
            raise AIUnavailable("CORE_LIST_CHANGED", details={"path": path})
        batch = page["items"]
        if not batch and offset < expected_total:
            raise AIUnavailable("INCOMPLETE_CORE_LIST", details={"path": path, "total": expected_total})
        items.extend(batch)
        offset += len(batch)
    if len(items) != expected_total:
        raise AIUnavailable("INCOMPLETE_CORE_LIST", details={"path": path, "total": expected_total})
    if any(not isinstance(item, dict) or not isinstance(item.get("code"), str) or not item["code"]
           for item in items):
        raise AIUnavailable("INVALID_CORE_LIST", details={"path": path, "field": "code"})
    codes = [item["code"] for item in items]
    if len(set(codes)) != len(codes):
        raise AIUnavailable("DUPLICATE_CORE_ITEMS", details={"path": path})
    return items


def _parse_time(value: str | None, *, source: str) -> datetime | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise AIUnavailable("INVALID_CORE_TIMESTAMP", details={"source": source})
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (TypeError, ValueError) as exc:
        raise AIUnavailable("INVALID_CORE_TIMESTAMP", details={"source": source}) from exc
    if parsed.tzinfo is None:
        raise AIUnavailable("INVALID_CORE_TIMESTAMP", details={"source": source})
    return parsed.astimezone(timezone.utc)


def _item(source_type: str, code: str, priority: str, owner_key: str, owner_label: str, title: str,
          status: str, summary: str, due_at: str | None = None, details: dict | None = None,
          rule_code: str = "", rule_basis: str = "") -> dict:
    return {
        "item_code": code,
        "source_type": source_type,
        "priority": priority,
        "owner_key": owner_key,
        "owner_label": owner_label,
        "title": title,
        "status": status,
        "summary": summary,
        "due_at": due_at,
        "details": {**(details or {}), "rule_code": rule_code, "rule_basis": rule_basis},
    }


def collect(core, user, *, now: datetime, source_types=None, min_priority="HIGH") -> dict:
    """Independent source scans; a failed scan never hides healthy source results."""
    selected = set(SOURCES if source_types is None else source_types)
    if not selected or selected - set(SOURCES) or min_priority not in PRIORITIES:
        raise ValidationFailed("Bộ lọc bản tin không hợp lệ.")
    token = user.token
    items, counts, dashboard, states = [], {}, {}, {}
    data_as_of = to_db(now)

    def scan(name, fn):
        try:
            found, count = fn()
            states[name] = {"status": "OK", "updated_at": to_db(now)}
            counts[name.lower()] = count
            items.extend(found)
        except (AIError, KeyError, TypeError, ValueError) as exc:
            states[name] = {"status": "ERROR", "error": getattr(exc, "code", type(exc).__name__),
                            "updated_at": None}

    def dashboard_scan():
        nonlocal data_as_of
        result = core.get("/api/fe2/dashboard", token)
        values = {row["metric"]: row["value"] for row in result["metrics"]}
        data_as_of = result["updated_at"]
        _parse_time(data_as_of, source="dashboard.updated_at")
        for metric in ("trips_overdue", "rentals_overdue", "orders_confirmed"):
            if type(values.get(metric)) is not int:
                raise AIUnavailable("INVALID_DASHBOARD_METRIC", details={"metric": metric})
            dashboard[metric] = values[metric]
        return [], 0

    scan("DASHBOARD", dashboard_scan)
    day_start = datetime.combine(local_date(now), datetime.min.time(), ZoneInfo("Asia/Ho_Chi_Minh")).astimezone(timezone.utc)
    day_end = day_start + timedelta(days=1)

    def in_day(value):
        parsed = _parse_time(value, source="source.time")
        return parsed is not None and day_start <= parsed < day_end

    def trip_scan():
        rows = _read_pages(core, "/api/trips", token)
        found = []
        for row in rows:
            status, code = row.get("status"), row["code"]
            due = row.get("committed_end") or (row.get("booking") or {}).get("planned_end")
            past_due = bool(due and _parse_time(due, source="trip.committed_end") < now)
            committed = row.get("committed_end")
            overdue = status in _ACTIVE_TRIP_STATUSES and bool(
                committed and _parse_time(committed, source="trip.committed_end") < now)
            unassigned = past_due and status == "UNASSIGNED"
            soon = status in {"UNASSIGNED", "ASSIGNED"} and in_day(row.get("requested_start"))
            if not (overdue or unassigned or soon):
                continue
            rule = "TRIP_OVERDUE" if overdue else "TRIP_UNASSIGNED_OVERDUE" if unassigned else "TRIP_START_TODAY"
            priority = "CRITICAL" if overdue or unassigned else "HIGH"
            driver = (row.get("booking") or {}).get("driver") or {}
            owner = driver.get("full_name") or "DSP"
            found.append(_item("TRIP", code, priority, f"driver:{driver['id']}" if driver.get("id") else "role:DSP",
                               owner, f"Chuyến {code}: {rule}", status, f"Đơn {row.get('order_code') or '—'}.",
                               due_at=due, details={"order_code": row.get("order_code")}, rule_code=rule,
                               rule_basis="Cờ overdue của /api/trips; trạng thái chuyến" if overdue or unassigned
                               else "requested_start thuộc ngày bản tin"))
        if "trips_overdue" in dashboard and sum(i["details"]["rule_code"] == "TRIP_OVERDUE" for i in found) != dashboard["trips_overdue"]:
            raise AIUnavailable("DASHBOARD_LIST_MISMATCH", details={"metric": "trips_overdue"})
        return found, len(rows)

    def rental_scan():
        rows = _read_pages(core, "/api/rentals", token)
        found = []
        for row in rows:
            booking = row.get("booking") or {}
            due = booking.get("planned_end")
            overdue = (row.get("status") == "HANDED_OVER" and booking.get("status") == "IN_USE"
                       and bool(due and _parse_time(due, source="rental.booking.planned_end") < now))
            soon = row.get("status") in {"UNASSIGNED", "RESERVED"} and in_day(row.get("requested_start"))
            if overdue or soon:
                rule = "RENTAL_OVERDUE" if overdue else "RENTAL_START_TODAY"
                found.append(_item("RENTAL", row["code"], "CRITICAL" if overdue else "HIGH", "role:DSP", "DSP",
                                   f"Thuê xe {row['code']}: {rule}", row["status"], f"Đơn {row.get('order_code') or '—'}.",
                                   due_at=booking.get("planned_end") if overdue else row.get("requested_start"),
                                   rule_code=rule, rule_basis="Booking IN_USE quá planned_end" if overdue else "requested_start thuộc ngày bản tin"))
        if "rentals_overdue" in dashboard and sum(i["details"]["rule_code"] == "RENTAL_OVERDUE" for i in found) != dashboard["rentals_overdue"]:
            raise AIUnavailable("DASHBOARD_LIST_MISMATCH", details={"metric": "rentals_overdue"})
        return found, len(rows)

    def order_scan():
        rows = _read_pages(core, "/api/sales/orders", token, {"status": "CONFIRMED"})
        if "orders_confirmed" in dashboard and len(rows) != dashboard["orders_confirmed"]:
            raise AIUnavailable("DASHBOARD_LIST_MISMATCH", details={"metric": "orders_confirmed"})
        return [_item("ORDER", row["code"], "HIGH", "role:SAL", "SAL", f"Đơn {row['code']} cần xử lý",
                      row["status"], f"Dịch vụ {row.get('service_type') or '—'}.", rule_code="ORDER_CONFIRMED",
                      rule_basis="status=CONFIRMED") for row in rows], len(rows)

    def lot_scan():
        rows = _read_pages(core, "/api/warehouse/lots", token, {"status": "WAITING_RECEIPT"})
        found = [_item("WAREHOUSE", row["code"], "HIGH", "role:WHS", "WHS", f"Lô {row['code']} chờ nhập",
                      row["status"], f"Đơn {row.get('order_code') or '—'}.", rule_code="LOT_WAITING_RECEIPT",
                      rule_basis="status=WAITING_RECEIPT") for row in rows]
        stored = _read_pages(core, "/api/warehouse/lots", token, {"status": "IN_STORAGE"})
        for row in stored:
            detail = core.get(f"/api/warehouse/lots/{row['code']}", token)
            due = detail.get("expected_out_at")
            if due and in_day(due) and sum((row.get("on_hand_by_unit") or {}).values()) > 0:
                found.append(_item("WAREHOUSE", row["code"], "HIGH", "role:WHS", "WHS",
                                   f"Lô {row['code']} chờ xuất hôm nay", row["status"],
                                   "Lô còn tồn và đến giờ xuất dự kiến.", due_at=due,
                                   rule_code="LOT_OUTBOUND_TODAY",
                                   rule_basis="IN_STORAGE, còn tồn, expected_out_at thuộc ngày bản tin"))
        return found, len(rows) + len(stored)

    def schedule_scan():
        rows = _read_pages(core, "/api/fe2/schedule", token,
                           {"start": to_db(day_start), "end": to_db(day_end)})
        return [_item("TRIP" if row.get("source_type") == "TRANSPORT" else "RENTAL",
                      row["source_code"], "HIGH", "role:DSP", "DSP", f"Lịch xe {row['code']}",
                      row.get("status") or "", f"Bắt đầu {row.get('planned_start') or '—'}.",
                      due_at=row.get("planned_start"), rule_code="VEHICLE_SCHEDULE_TODAY",
                      rule_basis="booking giao ngày bản tin") for row in rows], len(rows)

    def receivable_scan():
        rows = _read_pages(core, "/api/fe2/dashboard/receivables_balance", token)
        today = local_date(now).isoformat()
        found = []
        for row in rows:
            due = row.get("payment_due_date")
            if not due or due > today:
                continue
            overdue = due < today
            found.append(_item("ORDER", row["code"], "HIGH", "role:FIN", "FIN",
                               f"Đơn {row['code']} {'quá hạn' if overdue else 'đến hạn hôm nay'}",
                               row.get("status") or "", f"Còn phải thu {row.get('amount_vnd', 0)} VND.",
                               due_at=due, rule_code="RECEIVABLE_OVERDUE" if overdue else "RECEIVABLE_DUE_TODAY",
                               rule_basis="Core receivables_balance > 0; payment_due_date trước hoặc bằng hôm nay"))
        return found, len(rows)

    def incident_scan():
        rows = _read_pages(core, "/api/trips", token)
        found = []
        for row in rows:
            detail = core.get(f"/api/trips/{row['code']}", token)
            opened = [incident["code"] for incident in detail["incidents"] if incident["status"] == "OPEN"]
            if opened:
                item = _item("TRIP", row["code"], "CRITICAL", "role:DSP", "DSP",
                             f"Chuyến {row['code']} còn {len(opened)} sự cố chưa đóng", row["status"],
                             f"Sự cố: {', '.join(opened)}.", details={"incident_codes": opened,
                             "record_code": row["code"]}, rule_code="TRIP_OPEN_INCIDENT",
                             rule_basis="Chi tiết chuyến có ít nhất một incident status=OPEN")
                item["item_code"] = f"INC:{row['code']}"
                found.append(item)
        return found, len(rows)

    def evidence_scan():
        rows = _read_pages(core, "/api/trips", token, {"status": "DELIVERED"})
        found = []
        for row in rows:
            detail = core.get(f"/api/trips/{row['code']}", token)
            if not detail["delivery_evidence"]:
                item = _item("TRIP", row["code"], "CRITICAL", "role:DSP", "DSP",
                             f"Chuyến {row['code']} thiếu bằng chứng giao hàng", row["status"],
                             "Đã giao nhưng chưa có tệp bằng chứng giao nhận.",
                             details={"record_code": row["code"]}, rule_code="TRIP_DELIVERED_NO_EVIDENCE",
                             rule_basis="status=DELIVERED và delivery_evidence rỗng")
                item["item_code"] = f"EVD:{row['code']}"
                found.append(item)
        return found, len(rows)

    def warehouse_doc_scan():
        rows = _read_pages(core, "/api/warehouse/lots", token)
        found = []
        for row in rows:
            if row.get("status") == "CANCELLED":
                continue
            response = core.get(f"/api/warehouse/lots/{row['code']}/documents", token)
            drafts = [doc["code"] for doc in response["items"] if doc["status"] == "DRAFT"]
            if drafts:
                item = _item("WAREHOUSE", row["code"], "HIGH", "role:WHS", "WHS",
                             f"Lô {row['code']} còn {len(drafts)} chứng từ nháp", row["status"],
                             f"Chứng từ: {', '.join(drafts)}.", details={"document_codes": drafts,
                             "record_code": row["code"]}, rule_code="LOT_DRAFT_DOCUMENT",
                             rule_basis="Lô chưa hủy có ít nhất một chứng từ status=DRAFT")
                item["item_code"] = f"DOC:{row['code']}"
                found.append(item)
        return found, len(rows)

    def trip_risk_scan():
        rows = _read_pages(core, "/api/trips", token, {"status": "UNASSIGNED"})
        found = []
        for row in rows:
            due = row.get("committed_end") or (row.get("booking") or {}).get("planned_end")
            parsed = _parse_time(due, source="trip.committed_end")
            if parsed is not None and now <= parsed <= now + timedelta(hours=24):
                item = _item("TRIP", row["code"], "HIGH", "role:DSP", "DSP",
                             f"Chuyến {row['code']} chưa phân công, hạn trong 24 giờ", row["status"],
                             "Cần bố trí xe và tài xế trước giờ cam kết.", due_at=due,
                             details={"record_code": row["code"]}, rule_code="TRIP_UNASSIGNED_DUE_SOON",
                             rule_basis="UNASSIGNED và hạn cam kết từ nay đến 24 giờ tới")
                item["item_code"] = f"RISK:{row['code']}"
                found.append(item)
        return found, len(rows)

    def rental_risk_scan():
        rows = _read_pages(core, "/api/rentals", token, {"status": "UNASSIGNED"})
        found = []
        for row in rows:
            start = row.get("requested_start")
            parsed = _parse_time(start, source="rental.requested_start")
            if parsed is not None and now <= parsed <= now + timedelta(hours=24):
                item = _item("RENTAL", row["code"], "HIGH", "role:DSP", "DSP",
                             f"Thuê xe {row['code']} chưa giữ xe, bắt đầu trong 24 giờ", row["status"],
                             "Cần giữ xe trước giờ bắt đầu.", due_at=start,
                             details={"record_code": row["code"]}, rule_code="RENTAL_UNASSIGNED_START_SOON",
                             rule_basis="UNASSIGNED và requested_start từ nay đến 24 giờ tới")
                item["item_code"] = f"RISK:{row['code']}"
                found.append(item)
        return found, len(rows)

    for name, fn in (("TRIP", trip_scan), ("RENTAL", rental_scan), ("ORDER", order_scan),
                     ("WAREHOUSE", lot_scan), ("SCHEDULE", schedule_scan), ("RECEIVABLE", receivable_scan),
                     ("INCIDENT", incident_scan), ("EVIDENCE", evidence_scan),
                     ("WAREHOUSE_DOC", warehouse_doc_scan), ("RISK_TRIP", trip_risk_scan),
                     ("RISK_RENTAL", rental_risk_scan)):
        if name in selected:
            scan(name, fn)
    # The current table keys by record code. Keep the strongest finding and list all rules as evidence.
    by_code = {}
    for item in items:
        previous = by_code.get(item["item_code"])
        if previous is None or PRIORITIES[item["priority"]] > PRIORITIES[previous["priority"]]:
            by_code[item["item_code"]] = item
            if previous:
                item["details"]["other_rules"] = [previous["details"]["rule_code"]]
        elif previous:
            previous["details"].setdefault("other_rules", []).append(item["details"]["rule_code"])
    visible = [item for item in by_code.values() if PRIORITIES[item["priority"]] >= PRIORITIES[min_priority]]
    missing = [name for name, state in states.items() if state["status"] == "ERROR"]
    critical = sum(item["priority"] == "CRITICAL" for item in visible)
    expected = (dashboard.get("trips_overdue", 0) if "TRIP" in selected else 0) + (
        dashboard.get("rentals_overdue", 0) if "RENTAL" in selected else 0)
    return {"data_as_of": data_as_of, "dashboard_counts": dashboard, "source_counts": counts,
            "quality": {"critical_expected": expected, "critical_included": critical,
                        "critical_complete": not missing and critical >= expected,
                        "missing_sources": missing, "sources": states, "filters": {
                            "source_types": sorted(selected), "min_priority": min_priority}}, "items": visible}


def save(conn, *, bulletin_date: date, collected: dict, now: datetime) -> dict:
    date_text = bulletin_date.isoformat()
    with write_tx(conn):
        conn.execute(
            "INSERT INTO ai_morning_bulletins(bulletin_date, generated_at, data_as_of, dashboard_counts_json, "
            "source_counts_json, quality_json) VALUES (?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(bulletin_date) DO UPDATE SET generated_at=excluded.generated_at, "
            "data_as_of=excluded.data_as_of, dashboard_counts_json=excluded.dashboard_counts_json, "
            "source_counts_json=excluded.source_counts_json, quality_json=excluded.quality_json",
            (date_text, to_db(now), collected["data_as_of"], dumps(collected["dashboard_counts"]),
             dumps(collected["source_counts"]), dumps(collected["quality"])),
        )
        keep = {item["item_code"] for item in collected["items"]}
        existing_codes = conn.execute(
            "SELECT item_code FROM ai_morning_bulletin_items WHERE bulletin_date=?", (date_text,)
        ).fetchall()
        for row in existing_codes:
            if row["item_code"] not in keep:
                conn.execute(
                    "DELETE FROM ai_morning_bulletin_items WHERE bulletin_date=? AND item_code=?",
                    (date_text, row["item_code"]),
                )
        for item in collected["items"]:
            conn.execute(
                "INSERT INTO ai_morning_bulletin_items(bulletin_date, item_code, source_type, priority, owner_key, "
                "owner_label, title, status, summary, due_at, details_json) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(bulletin_date, item_code) DO UPDATE SET source_type=excluded.source_type, "
                "priority=excluded.priority, owner_key=excluded.owner_key, owner_label=excluded.owner_label, "
                "title=excluded.title, status=excluded.status, summary=excluded.summary, due_at=excluded.due_at, "
                "details_json=excluded.details_json",
                (date_text, item["item_code"], item["source_type"], item["priority"], item["owner_key"],
                 item["owner_label"], item["title"], item["status"], item["summary"], item["due_at"],
                 dumps(item["details"])),
            )
    return get(conn, bulletin_date, username=None)


def local_date(now: datetime) -> date:
    from zoneinfo import ZoneInfo

    return now.astimezone(ZoneInfo("Asia/Ho_Chi_Minh")).date()


def generate_for_date(conn, *, core, user, now: datetime, bulletin_date: date | None = None,
                      source_types=None, min_priority="HIGH") -> dict:
    collected = collect(core, user, now=now, source_types=source_types, min_priority=min_priority)
    previous = get(conn, bulletin_date or local_date(now), user.username)
    if previous:
        old_sources = previous["quality"].get("sources", {})
        for name in collected["quality"]["missing_sources"]:
            collected["quality"]["sources"][name]["updated_at"] = old_sources.get(name, {}).get("updated_at")
    return save(conn, bulletin_date=bulletin_date or local_date(now), collected=collected, now=now)


def get(conn, bulletin_date: date, username: str | None) -> dict | None:
    date_text = bulletin_date.isoformat()
    row = conn.execute("SELECT * FROM ai_morning_bulletins WHERE bulletin_date=?", (date_text,)).fetchone()
    if row is None:
        return None
    rows = conn.execute(
        "SELECT i.*, a.assigned_to, a.assigned_by, a.assigned_at, v.viewed_at "
        "FROM ai_morning_bulletin_items i "
        "LEFT JOIN ai_morning_bulletin_assignments a "
        "ON a.bulletin_date=i.bulletin_date AND a.item_code=i.item_code "
        "LEFT JOIN ai_morning_bulletin_views v "
        "ON v.bulletin_date=i.bulletin_date AND v.item_code=i.item_code AND v.username=? "
        "WHERE i.bulletin_date=? "
        "ORDER BY CASE i.priority WHEN 'CRITICAL' THEN 0 ELSE 1 END, i.owner_label, i.item_code",
        (username or "", date_text),
    ).fetchall()
    items = []
    groups: dict[str, dict] = {}
    for source in rows:
        item = dict(source)
        item["details"] = loads(item.pop("details_json"))
        item["viewed"] = item["viewed_at"] is not None
        item["display_owner"] = item["assigned_to"] or item["owner_label"]
        item["display_owner_key"] = (
            f"assigned:{item['assigned_to']}" if item["assigned_to"] else item["owner_key"]
        )
        items.append(item)
        group_key = item["display_owner_key"]
        if group_key not in groups:
            groups[group_key] = {
                "owner_key": group_key,
                "owner": item["display_owner"],
                "priorities": {"CRITICAL": [], "HIGH": []},
            }
        groups[group_key]["priorities"][item["priority"]].append(item)
    return {
        "date": date_text,
        "generated_at": row["generated_at"],
        "data_as_of": row["data_as_of"],
        "dashboard_counts": loads(row["dashboard_counts_json"]),
        "source_counts": loads(row["source_counts_json"]),
        "quality": loads(row["quality_json"]),
        "items": items,
        "groups": list(groups.values()),
    }


def set_item_state(conn, *, bulletin_date: date, item_code: str, username: str, now: datetime,
                   viewed: bool | None, assigned_to: str | None, update_viewed: bool,
                   update_assignment: bool) -> dict:
    date_text = bulletin_date.isoformat()
    with write_tx(conn):
        exists = conn.execute(
            "SELECT 1 FROM ai_morning_bulletin_items WHERE bulletin_date=? AND item_code=?",
            (date_text, item_code),
        ).fetchone()
        if exists is None:
            raise NotFound("Không tìm thấy mục trong bản tin.", details={"item_code": item_code})
        if update_viewed:
            if viewed:
                conn.execute(
                    "INSERT INTO ai_morning_bulletin_views(bulletin_date, item_code, username, viewed_at) "
                    "VALUES (?, ?, ?, ?) ON CONFLICT(bulletin_date, item_code, username) "
                    "DO UPDATE SET viewed_at=excluded.viewed_at",
                    (date_text, item_code, username, to_db(now)),
                )
            else:
                conn.execute(
                    "DELETE FROM ai_morning_bulletin_views WHERE bulletin_date=? AND item_code=? AND username=?",
                    (date_text, item_code, username),
                )
        if update_assignment:
            if assigned_to:
                conn.execute(
                    "INSERT INTO ai_morning_bulletin_assignments(bulletin_date, item_code, assigned_to, assigned_by, "
                    "assigned_at) VALUES (?, ?, ?, ?, ?) ON CONFLICT(bulletin_date, item_code) DO UPDATE SET "
                    "assigned_to=excluded.assigned_to, assigned_by=excluded.assigned_by, assigned_at=excluded.assigned_at",
                    (date_text, item_code, assigned_to, username, to_db(now)),
                )
            else:
                conn.execute(
                    "DELETE FROM ai_morning_bulletin_assignments WHERE bulletin_date=? AND item_code=?",
                    (date_text, item_code),
                )
    return get(conn, bulletin_date, username)
