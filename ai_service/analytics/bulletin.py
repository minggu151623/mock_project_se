"""MAA-02: deterministic morning bulletin built only from authorized core APIs."""

from __future__ import annotations

from datetime import date, datetime, timezone

from .. import features
from ..db import write_tx
from ..errors import AIUnavailable, NotFound
from ..store import dumps, loads
from ..timeutil import to_db

FEATURE = features.MAA02_BULLETIN.name
JOB_KIND = "maa02_morning_bulletin"
PAGE_SIZE = 200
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
          status: str, summary: str, due_at: str | None = None, details: dict | None = None) -> dict:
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
        "details": details or {},
    }


def collect(core, user, *, now: datetime) -> dict:
    """Fetch complete source lists and verify dashboard-backed counts before publishing."""
    token = user.token
    dashboard_data = core.get("/api/fe2/dashboard", token)
    if not isinstance(dashboard_data, dict) or not isinstance(dashboard_data.get("metrics"), list):
        raise AIUnavailable("INVALID_DASHBOARD")
    dashboard_metrics = {
        row.get("metric"): row.get("value")
        for row in dashboard_data["metrics"] if isinstance(row, dict)
    }
    dashboard = {}
    for metric in ("trips_overdue", "rentals_overdue", "orders_confirmed"):
        value = dashboard_metrics.get(metric)
        if type(value) is not int or value < 0:
            raise AIUnavailable("INVALID_DASHBOARD_METRIC", details={"metric": metric})
        dashboard[metric] = value
    data_as_of = dashboard_data.get("updated_at")
    cutoff = _parse_time(data_as_of, source="dashboard.updated_at")
    if cutoff is None:
        raise AIUnavailable("INVALID_DASHBOARD_TIMESTAMP")

    overdue_trips = _read_pages(core, "/api/trips", token, {"overdue_only": True})
    critical_trips = []
    for trip in overdue_trips:
        due_at = trip.get("committed_end")
        if (trip.get("status") in _ACTIVE_TRIP_STATUSES
                and due_at is not None
                and _parse_time(due_at, source="trip.committed_end") < cutoff):
            critical_trips.append(trip)
    if len(critical_trips) != dashboard["trips_overdue"]:
        raise AIUnavailable("DASHBOARD_LIST_MISMATCH", details={
            "metric": "trips_overdue", "dashboard": dashboard["trips_overdue"],
            "api_items": len(critical_trips),
        })

    overdue_rentals = _read_pages(core, "/api/rentals", token, {"overdue_only": True})
    critical_rentals = []
    for rental in overdue_rentals:
        booking = rental.get("booking") or {}
        due_at = booking.get("planned_end")
        if (rental.get("status") == "HANDED_OVER"
                and booking.get("status") == "IN_USE"
                and due_at is not None
                and _parse_time(due_at, source="rental.booking.planned_end") < cutoff):
            critical_rentals.append(rental)
    if len(critical_rentals) != dashboard["rentals_overdue"]:
        raise AIUnavailable("DASHBOARD_LIST_MISMATCH", details={
            "metric": "rentals_overdue", "dashboard": dashboard["rentals_overdue"],
            "api_items": len(critical_rentals),
        })

    confirmed_orders = _read_pages(
        core, "/api/sales/orders", token, {"status": "CONFIRMED"},
    )
    if len(confirmed_orders) != dashboard["orders_confirmed"]:
        raise AIUnavailable("DASHBOARD_LIST_MISMATCH", details={
            "metric": "orders_confirmed", "dashboard": dashboard["orders_confirmed"],
            "api_items": len(confirmed_orders),
        })

    waiting_lots = _read_pages(
        core, "/api/warehouse/lots", token, {"status": "WAITING_RECEIPT"},
    )

    items = []
    for trip in critical_trips:
        booking = trip.get("booking") or {}
        driver = booking.get("driver") or {}
        driver_id = driver.get("id")
        owner_key = f"driver:{driver_id}" if driver_id is not None else "unassigned"
        owner_label = driver.get("full_name") or (
            f"Tài xế {driver.get('code')}" if driver.get("code") else "Chưa phân công"
        )
        items.append(_item(
            "TRIP", trip["code"], "CRITICAL", owner_key, owner_label,
            f"Chuyến {trip['code']} quá hạn", trip["status"],
            f"Đơn {trip.get('order_code') or '—'} chưa hoàn tất đúng hạn.",
            due_at=trip.get("committed_end"),
            details={"order_code": trip.get("order_code")},
        ))

    for rental in critical_rentals:
        booking = rental.get("booking") or {}
        vehicle = booking.get("vehicle") or {}
        items.append(_item(
            "RENTAL", rental["code"], "CRITICAL", "unassigned", "Chưa phân công",
            f"Hồ sơ thuê {rental['code']} quá hạn", rental["status"],
            f"Xe {vehicle.get('plate_number') or 'chưa rõ'} chưa được trả đúng hạn.",
            due_at=booking.get("planned_end"),
            details={"order_code": rental.get("order_code"), "vehicle": vehicle.get("plate_number")},
        ))

    for order in confirmed_orders:
        items.append(_item(
            "ORDER", order["code"], "HIGH", "unassigned", "Chưa phân công",
            f"Đơn {order['code']} cần xử lý", order["status"],
            f"Đơn {order['code']} đã xác nhận, dịch vụ {order.get('service_type') or 'chưa rõ'}.",
            details={"service_type": order.get("service_type")},
        ))

    for lot in waiting_lots:
        items.append(_item(
            "WAREHOUSE", lot["code"], "HIGH", "unassigned", "Chưa phân công",
            f"Lô {lot['code']} đang chờ nhập kho", lot["status"],
            f"Lô thuộc đơn {lot.get('order_code') or 'chưa rõ'} đang chờ nhận hàng.",
            due_at=lot.get("first_received_at"),
            details={"order_code": lot.get("order_code")},
        ))

    source_counts = {
        "trips_overdue": len(critical_trips),
        "rentals_overdue": len(critical_rentals),
        "orders_confirmed": len(confirmed_orders),
        "lots_waiting_receipt": len(waiting_lots),
    }
    quality = {
        "critical_expected": dashboard["trips_overdue"] + dashboard["rentals_overdue"],
        "critical_included": len(critical_trips) + len(critical_rentals),
        "critical_complete": (
            len(critical_trips) == dashboard["trips_overdue"]
            and len(critical_rentals) == dashboard["rentals_overdue"]
        ),
        "by_metric": {
            metric: {"expected": dashboard[metric], "included": source_counts[metric],
                     "complete": dashboard[metric] == source_counts[metric]}
            for metric in ("trips_overdue", "rentals_overdue")
        },
    }
    return {
        "data_as_of": to_db(cutoff),
        "dashboard_counts": dashboard,
        "source_counts": source_counts,
        "quality": quality,
        "items": items,
    }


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


def generate_for_date(conn, *, core, user, now: datetime, bulletin_date: date | None = None) -> dict:
    collected = collect(core, user, now=now)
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
