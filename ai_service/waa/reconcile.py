"""WAA-05: Agent đối soát cuối ngày.

Luồng: lấy dữ liệu trong ngày → chạy rule đối soát → gom ngoại lệ → tóm tắt → checklist theo owner
→ người dùng đóng từng mục.

- Số liệu và ngoại lệ do rule (code) tạo. Model chỉ tóm tắt và nhóm nguyên nhân; model lỗi thì dùng
  bản tóm tắt dựng bằng code.
- Đọc core bằng token người chạy: mỗi người chỉ đối soát được phần dữ liệu mình có quyền xem. Nguồn bị
  core từ chối ghi là OUT_OF_SCOPE, nguồn lỗi ghi là ERROR; snapshot khi đó là PARTIAL.
- Không sửa tồn, khoản thu hay trạng thái nào trên core. Mỗi ngoại lệ có đường dẫn tới màn hình xử lý.
- Ngoại lệ khóa theo (ngày, rule, mã hồ sơ): chạy lại không tạo trùng. Snapshot mỗi lần chạy lưu thời
  điểm, phiên bản rule, trạng thái nguồn và số lượng.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from pydantic import BaseModel, ConfigDict, Field

from .. import features, store
from ..agent.runtime import AgentRunner, ScriptedPolicy, Step, Stop, Tool, ToolContext
from ..auth import AIUser
from ..core_client import core_path
from ..db import next_code, write_tx
from ..errors import AIError, AIUnavailable, Conflict, CoreUnavailable, Forbidden, NotFound, ValidationFailed
from ..llm import LLMGateway, ProviderCall
from ..timeutil import to_db
from .common import (OutOfScope, core_paged, core_read, has_commitment, iso_utc, numbers_grounded, parse_dt,
                     screen, srs, vn_date, vn_day_bounds)

FEATURE = features.WAA05_DAILY_RECONCILE.name
RULE_VERSION = "waa05-rules-v1"
PROMPT_VERSION = "waa05-summary-v1"
DETAIL_CAP = 100  # số hồ sơ đọc chi tiết tối đa mỗi nguồn trong một lần chạy
SOON = timedelta(hours=24)


@dataclass(frozen=True)
class Rule:
    code: str
    title: str
    owner: str
    severity: str
    blocks_close: bool
    screen: str
    source: str
    cites: tuple[str, ...] = ()


_RULES = [
    Rule("TRIP_OVERDUE", "Chuyến quá thời hạn cam kết chưa giao xong", "DSP", "HIGH", True, "trip", "transport",
         ("BR-09",)),
    Rule("TRIP_OPEN_INCIDENT", "Chuyến còn sự cố chưa đóng", "DSP", "HIGH", True, "trip", "transport",
         ("SRS-4.2",)),
    Rule("TRIP_DELIVERED_NO_EVIDENCE", "Chuyến đã giao nhưng chưa có bằng chứng giao nhận", "DSP", "HIGH", True,
         "trip", "transport", ("SRS-4.2",)),
    Rule("TRIP_DELIVERED_NOT_COMPLETED", "Chuyến đã giao nhưng chưa hoàn tất", "DSP", "MEDIUM", True, "trip",
         "transport", ("SRS-4.2",)),
    Rule("TRIP_UNASSIGNED_DUE_SOON", "Chuyến chưa phân công, hạn cam kết trong 24 giờ", "DSP", "MEDIUM", False,
         "trip", "transport"),
    Rule("RENTAL_OVERDUE", "Xe thuê quá giờ trả chưa nhận lại", "DSP", "HIGH", True, "rental", "rental",
         ("BR-09",)),
    Rule("RENTAL_RETURNED_NOT_COMPLETED", "Xe đã trả nhưng hồ sơ thuê chưa hoàn tất", "DSP", "MEDIUM", True,
         "rental", "rental", ("SRS-4.2",)),
    Rule("RENTAL_UNASSIGNED_START_SOON", "Hồ sơ thuê chưa giữ xe, bắt đầu trong 24 giờ", "DSP", "MEDIUM", False,
         "rental", "rental", ()),
    Rule("LOT_DRAFT_DOCUMENT", "Lô còn chứng từ kho ở trạng thái nháp", "WHS", "HIGH", True, "lot", "warehouse",
         ("BR-11",)),
    Rule("LOT_STOCK_MISMATCH", "Tồn của dòng hàng không khớp tổng chứng từ", "WHS", "HIGH", True, "lot",
         "warehouse", ("BR-11", "BR-12")),
    Rule("LOT_RECEIPT_OVERDUE", "Lô quá giờ nhập dự kiến chưa có phiếu nhập", "WHS", "MEDIUM", False, "lot",
         "warehouse", ()),
    Rule("LOT_PICKUP_OVERDUE", "Lô quá giờ xuất dự kiến vẫn còn tồn", "WHS", "MEDIUM", False, "lot", "warehouse",
         ()),
    Rule("WAREHOUSE_ADJUSTMENT_PENDING", "Chứng từ điều chỉnh kho chờ MGR duyệt", "MGR", "HIGH", True, "lot",
         "approvals", ("BR-12",)),
    Rule("PAYMENT_MISSING_REFERENCE", "Khoản thu trong ngày thiếu số tham chiếu chứng từ", "FIN", "MEDIUM",
         True, "payment", "finance", ("BR-14",)),
    Rule("PAYMENT_DUPLICATE_REFERENCE", "Cùng một số tham chiếu được ghi cho khoản thu của nhiều đơn", "FIN", "HIGH",
         True, "payment", "finance", ("BR-13", "BR-14")),
    Rule("RECEIVABLE_OVERDUE", "Đơn quá hạn thanh toán còn phải thu", "FIN", "MEDIUM", False, "payment",
         "finance", ("BR-13",)),
    Rule("CHARGE_PENDING_APPROVAL", "Đề nghị phụ phí chờ MGR duyệt", "MGR", "MEDIUM", False, "charge", "finance",
         ("BR-13",)),
    Rule("REQUEST_UNASSIGNED", "Yêu cầu dịch vụ chưa phân công người xử lý", "SAL", "LOW", False, "request",
         "requests", ()),
    Rule("AI_JOB_FAILED", "Job AI chạy lỗi trong ngày", "MGR", "LOW", False, "ai", "ai", ()),
    Rule("AI_ACTION_OUTCOME_UNKNOWN", "Đề xuất ghi của AI chưa rõ kết quả trên hệ thống", "MGR", "HIGH", True, "ai",
         "ai", ()),
]
RULES = {r.code: r for r in _RULES}
SOURCE_RULES: dict[str, list[str]] = {}
for _r in _RULES:
    SOURCE_RULES.setdefault(_r.source, []).append(_r.code)


def finding(rule_code: str, ref: str, **detail) -> dict:
    rule = RULES[rule_code]
    return {"rule_code": rule_code, "ref_code": ref, "owner_role": rule.owner, "severity": rule.severity,
            "blocks_close": rule.blocks_close, "title": rule.title, "detail": detail,
            "screen": screen(rule.screen, ref)}


# ---------- Rule thuần (dùng chung cho Agent, test và eval) ----------


def transport_findings(trips: list[dict], details: dict[str, dict], now: datetime) -> list[dict]:
    out = []
    for t in trips:
        code, status = t["code"], t["status"]
        d = details.get(code, {})
        end = parse_dt(t.get("committed_end"))
        if t.get("overdue"):
            out.append(finding("TRIP_OVERDUE", code, status=status, committed_end=t.get("committed_end")))
        if d.get("open_incidents"):
            out.append(finding("TRIP_OPEN_INCIDENT", code, open_incidents=d["open_incidents"]))
        if status == "DELIVERED":
            if code in details and not d.get("delivery_evidence"):
                out.append(finding("TRIP_DELIVERED_NO_EVIDENCE", code))
            out.append(finding("TRIP_DELIVERED_NOT_COMPLETED", code))
        if status == "UNASSIGNED" and end is not None and now <= end <= now + SOON:
            out.append(finding("TRIP_UNASSIGNED_DUE_SOON", code, committed_end=t.get("committed_end")))
    return out


def rental_findings(rentals: list[dict], overdue_codes: set[str], now: datetime) -> list[dict]:
    out = []
    for r in rentals:
        code, status = r["code"], r["status"]
        if code in overdue_codes:
            out.append(finding("RENTAL_OVERDUE", code, requested_end=r.get("requested_end")))
        if status == "RETURNED":
            out.append(finding("RENTAL_RETURNED_NOT_COMPLETED", code))
        start = parse_dt(r.get("requested_start"))
        if status == "UNASSIGNED" and start is not None and now <= start <= now + SOON:
            out.append(finding("RENTAL_UNASSIGNED_START_SOON", code, requested_start=r.get("requested_start")))
    return out


def line_mismatch(line: dict) -> bool:
    # Điều chỉnh giảm phiếu nhập làm giảm tồn, điều chỉnh giảm phiếu xuất làm tăng tồn (BR-11, BR-12).
    expected = (line.get("received", 0) - line.get("receipt_corrections", 0)
                - line.get("issued", 0) + line.get("issue_corrections", 0))
    return line.get("on_hand", 0) != expected or line.get("on_hand", 0) < 0


def lot_findings(lots: list[dict], documents: dict[str, list[dict]], now: datetime) -> list[dict]:
    out = []
    for lot in lots:
        code, status = lot["code"], lot["status"]
        drafts = [d["code"] for d in documents.get(code, []) if d.get("status") == "DRAFT"]
        if drafts:
            out.append(finding("LOT_DRAFT_DOCUMENT", code, draft_documents=drafts))
        bad = [ln.get("item_code") for ln in lot.get("lines", []) if line_mismatch(ln)]
        if bad:
            out.append(finding("LOT_STOCK_MISMATCH", code, item_codes=bad))
        expected_in = parse_dt(lot.get("expected_in_at"))
        if status == "WAITING_RECEIPT" and expected_in is not None and expected_in < now:
            out.append(finding("LOT_RECEIPT_OVERDUE", code, expected_in_at=lot.get("expected_in_at")))
        expected_out = parse_dt(lot.get("expected_out_at"))
        on_hand = sum((lot.get("on_hand_by_unit") or {}).values())
        if status == "IN_STORAGE" and expected_out is not None and expected_out < now and on_hand > 0:
            out.append(finding("LOT_PICKUP_OVERDUE", code, expected_out_at=lot.get("expected_out_at")))
    return out


def approval_findings(items: list[dict]) -> list[dict]:
    return [finding("WAREHOUSE_ADJUSTMENT_PENDING", it.get("lot_code") or it["code"], document_code=it["code"])
            for it in items]


def payment_findings(payments: list[dict]) -> list[dict]:
    """Khoản thu hiệu lực trong ngày: thiếu số tham chiếu, hoặc một số tham chiếu dùng cho nhiều đơn.

    Core đã bắt chuyển khoản phải có tham chiếu và chặn trùng trong cùng một đơn; đối soát bắt phần còn lại.
    """
    valid = [p for p in payments if not p.get("reversal_of") and p.get("status", "POSTED") == "POSTED"]
    out = [finding("PAYMENT_MISSING_REFERENCE", p["code"], order_code=p.get("order_code"), method=p.get("method"))
           for p in valid if not str(p.get("reference") or "").strip()]
    by_ref: dict[str, list[dict]] = {}
    for p in valid:
        ref = str(p.get("reference") or "").strip().upper()
        if ref:
            by_ref.setdefault(ref, []).append(p)
    for ref, group in sorted(by_ref.items()):
        if len({p.get("order_code") for p in group}) > 1:
            orders = sorted({p.get("order_code") for p in group})
            out += [finding("PAYMENT_DUPLICATE_REFERENCE", p["code"], reference=ref, order_codes=orders)
                    for p in group]
    return out


def receivable_findings(rows: list[dict]) -> list[dict]:
    return [finding("RECEIVABLE_OVERDUE", r["code"], payment_due_date=r.get("payment_due_date")) for r in rows]


def charge_findings(orders: list[dict]) -> list[dict]:
    out = []
    for o in orders:
        for c in o.get("charges", []):
            if c.get("status") == "PENDING":
                out.append(finding("CHARGE_PENDING_APPROVAL", c["code"], order_code=o["code"]))
    return out


def request_findings(rows: list[dict]) -> list[dict]:
    return [finding("REQUEST_UNASSIGNED", r["code"], status=r.get("status")) for r in rows]


# ---------- Tool đọc dữ liệu ----------


class NoArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")


class DayArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    business_date: date


def _scan(fn):
    """Bọc tool quét: nguồn bị từ chối hoặc lỗi không làm hỏng cả lần đối soát."""

    def run(ctx: ToolContext, args: BaseModel) -> dict:
        fetched_at = iso_utc(ctx.now)
        try:
            findings, checked, truncated, sources = fn(ctx, args)
        except OutOfScope:
            return {"status": "OUT_OF_SCOPE", "findings": [], "checked": 0, "truncated": False,
                    "fetched_at": fetched_at, "sources": []}
        except (CoreUnavailable, AIError) as exc:
            return {"status": "ERROR", "findings": [], "checked": 0, "truncated": False, "fetched_at": fetched_at,
                    "error": exc.code, "message": exc.message, "sources": []}
        return {"status": "OK", "findings": findings, "checked": checked, "truncated": truncated,
                "fetched_at": fetched_at, "sources": sources}

    return run


@_scan
def _scan_transport(ctx: ToolContext, _: NoArgs):
    trips, truncated = core_paged(ctx.core, "/api/trips", ctx.user.token)
    details = {}
    active = [t for t in trips if t["status"] in ("ASSIGNED", "PICKED_UP", "IN_TRANSIT", "DELIVERED")]
    for t in active[:DETAIL_CAP]:
        details[t["code"]] = core_read(ctx.core, core_path("/api/trips/{}", t["code"]), ctx.user.token)
    truncated = truncated or len(active) > DETAIL_CAP
    return transport_findings(trips, details, ctx.now), len(trips), truncated, ["GET /api/trips"]


@_scan
def _scan_rentals(ctx: ToolContext, _: NoArgs):
    rentals, truncated = core_paged(ctx.core, "/api/rentals", ctx.user.token)
    overdue, t2 = core_paged(ctx.core, "/api/rentals", ctx.user.token, {"overdue_only": "true"})
    return (rental_findings(rentals, {r["code"] for r in overdue}, ctx.now), len(rentals), truncated or t2,
            ["GET /api/rentals"])


@_scan
def _scan_warehouse(ctx: ToolContext, _: NoArgs):
    lots, truncated = [], False
    for status in ("WAITING_RECEIPT", "IN_STORAGE"):
        items, t = core_paged(ctx.core, "/api/warehouse/lots", ctx.user.token, {"status": status})
        lots.extend(items)
        truncated = truncated or t
    detailed, documents = [], {}
    for lot in lots[:DETAIL_CAP]:
        detailed.append(core_read(ctx.core, core_path("/api/warehouse/lots/{}", lot["code"]), ctx.user.token))
        docs = core_read(ctx.core, core_path("/api/warehouse/lots/{}/documents", lot["code"]), ctx.user.token)
        documents[lot["code"]] = docs.get("items", [])
    truncated = truncated or len(lots) > DETAIL_CAP
    return lot_findings(detailed, documents, ctx.now), len(lots), truncated, ["GET /api/warehouse/lots"]


@_scan
def _scan_approvals(ctx: ToolContext, _: NoArgs):
    items, truncated = core_paged(ctx.core, "/api/warehouse/approvals", ctx.user.token)
    return approval_findings(items), len(items), truncated, ["GET /api/warehouse/approvals"]


@_scan
def _scan_finance(ctx: ToolContext, args: DayArgs):
    day = args.business_date.isoformat()
    paid_today, t1 = core_paged(ctx.core, "/api/fe2/dashboard/payments_period", ctx.user.token,
                                {"start": day, "end": day})
    overdue, t2 = core_paged(ctx.core, "/api/fe2/dashboard/receivables_overdue", ctx.user.token)
    # Số tham chiếu và phụ phí chỉ có trong chi tiết đơn.
    order_codes = {p["order_code"] for p in paid_today}
    active, t3 = [], False
    for status in ("CONFIRMED", "IN_PROGRESS"):
        items, t = core_paged(ctx.core, "/api/sales/orders", ctx.user.token, {"status": status})
        active.extend(items)
        t3 = t3 or t
    order_codes |= {o["code"] for o in active}
    codes = sorted(order_codes)
    orders = [core_read(ctx.core, core_path("/api/sales/orders/{}", c), ctx.user.token) for c in codes[:DETAIL_CAP]]
    paid_codes = {p["code"] for p in paid_today}
    payments = [p for o in orders for p in o.get("payments", []) if p["code"] in paid_codes]
    findings = payment_findings(payments) + receivable_findings(overdue) + charge_findings(orders)
    truncated = t1 or t2 or t3 or len(codes) > DETAIL_CAP
    return findings, len(paid_today) + len(overdue) + len(orders), truncated, [
        "GET /api/fe2/dashboard/payments_period", "GET /api/fe2/dashboard/receivables_overdue",
        "GET /api/sales/orders/{code}"]


@_scan
def _scan_requests(ctx: ToolContext, _: NoArgs):
    rows, truncated = core_paged(ctx.core, "/api/fe2/dashboard/requests_unassigned", ctx.user.token)
    return request_findings(rows), len(rows), truncated, ["GET /api/fe2/dashboard/requests_unassigned"]


@_scan
def _scan_ai(ctx: ToolContext, args: DayArgs):
    start, end = vn_day_bounds(args.business_date)
    window = (to_db(start), to_db(end))
    findings = []
    if "MGR" in ctx.user.roles:
        jobs = ctx.conn.execute(
            "SELECT code, kind FROM ai_jobs WHERE status='FAILED' AND updated_at >= ? AND updated_at < ?",
            window).fetchall()
        findings += [finding("AI_JOB_FAILED", j["code"], kind=j["kind"]) for j in jobs]
        actions = ctx.conn.execute(
            "SELECT code, feature FROM pending_actions WHERE status='OUTCOME_UNKNOWN'").fetchall()
    else:
        actions = ctx.conn.execute(
            "SELECT code, feature FROM pending_actions WHERE status='OUTCOME_UNKNOWN' AND approver=?",
            (ctx.user.username,)).fetchall()
    findings += [finding("AI_ACTION_OUTCOME_UNKNOWN", a["code"], feature=a["feature"]) for a in actions]
    return findings, len(findings), False, ["ai.db: ai_jobs, pending_actions"]


# ---------- Tóm tắt (model) ----------


class CauseGroup(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str = Field(max_length=120)
    rule_codes: list[str] = Field(max_length=10)
    note: str = Field(max_length=300)


class ReconSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")
    summary: str = Field(max_length=800)
    groups: list[CauseGroup] = Field(max_length=6)


class SummaryArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    business_date: date
    counts: dict[str, int]


def fallback_summary(counts: dict[str, int]) -> dict:
    if not counts:
        return {"summary": "Không phát hiện ngoại lệ trong phạm vi dữ liệu bạn có quyền xem.", "groups": []}
    by_owner = Counter()
    for code, n in counts.items():
        by_owner[RULES[code].owner] += n
    blocking = sum(n for code, n in counts.items() if RULES[code].blocks_close)
    text = (f"Có {sum(counts.values())} ngoại lệ, trong đó {blocking} mục chặn đóng ngày. "
            + "; ".join(f"{owner}: {n}" for owner, n in sorted(by_owner.items())) + ".")
    groups = []
    for owner in sorted(by_owner):
        codes = sorted(c for c in counts if RULES[c].owner == owner)
        groups.append({"title": f"Việc của {owner}", "rule_codes": codes,
                       "note": "; ".join(RULES[c].title for c in codes)[:300]})
    return {"summary": text, "groups": groups}


def _validate_summary(out: ReconSummary, counts: dict[str, int], day: date) -> bool:
    allowed = {str(n) for n in counts.values()} | {str(sum(counts.values()))}
    allowed |= {str(sum(n for c, n in counts.items() if RULES[c].blocks_close))}
    allowed |= {str(day.day), str(day.month), str(day.year), day.isoformat()}
    texts = [out.summary] + [g.title + " " + g.note for g in out.groups]
    if any(has_commitment(t) or not numbers_grounded(t, allowed) for t in texts):
        return False
    return all(set(g.rule_codes) <= set(counts) for g in out.groups)


def _summarize(ctx: ToolContext, args: SummaryArgs) -> dict:
    counts = {k: v for k, v in args.counts.items() if k in RULES and v > 0}
    if not counts or ctx.gateway is None:
        return {"mode": "RULE", **fallback_summary(counts), "versions": {"prompt": "rule-template"}}
    listing = "\n".join(f"- {c} ({RULES[c].owner}, {RULES[c].severity}"
                        f"{', chặn đóng ngày' if RULES[c].blocks_close else ''}): {RULES[c].title} — {n} mục"
                        for c, n in sorted(counts.items()))
    try:
        llm = ctx.gateway.generate(
            ctx.conn, user=ctx.user, feature=FEATURE, prompt_version=PROMPT_VERSION,
            task=("Tóm tắt kết quả đối soát cuối ngày cho người quản lý vận hành, bằng tiếng Việt, tối đa 4 câu. "
                  "Số liệu dưới đây do hệ thống tính; chỉ dùng đúng các con số này, không tự tính thêm. "
                  "Nhóm các rule có cùng nguyên nhân hoặc cùng người xử lý thành tối đa 6 nhóm; rule_codes chỉ "
                  "dùng mã có trong danh sách. Không kết luận lỗi của ai, không hứa hẹn thời hạn xử lý."),
            untrusted={"ket_qua_doi_soat": f"Ngày {args.business_date.isoformat()}\n{listing}"},
            output_model=ReconSummary, now=ctx.now,
        )
    except AIUnavailable as exc:
        return {"mode": "RULE", "ai_error": exc.details.get("reason"), **fallback_summary(counts),
                "versions": {"prompt": "rule-template"}}
    if not _validate_summary(llm.output, counts, args.business_date):
        return {"mode": "RULE", "ai_error": "UNGROUNDED_OUTPUT", **fallback_summary(counts),
                "versions": llm.versions}
    return {"mode": "AI", **llm.output.model_dump(), "versions": llm.versions}


READ_ROLES = frozenset({"DSP", "SAL", "MGR"})
TOOLS = [
    Tool("scan_transport", "Quét chuyến vận tải: quá hạn, sự cố mở, đã giao chưa hoàn tất/thiếu bằng chứng",
         NoArgs, READ_ROLES, "READ", _scan_transport, timeout_s=30),
    Tool("scan_rentals", "Quét hồ sơ thuê xe: quá giờ trả, đã trả chưa hoàn tất, sắp bắt đầu chưa giữ xe",
         NoArgs, READ_ROLES, "READ", _scan_rentals, timeout_s=20),
    Tool("scan_warehouse", "Quét lô kho: chứng từ nháp, tồn lệch chứng từ, quá giờ nhập/xuất",
         NoArgs, frozenset({"WHS", "DSP", "SAL", "MGR"}), "READ", _scan_warehouse, timeout_s=30),
    Tool("scan_approvals", "Hàng chờ duyệt điều chỉnh kho", NoArgs, frozenset({"MGR"}), "READ", _scan_approvals),
    Tool("scan_finance", "Khoản thu trong ngày thiếu tham chiếu, đơn quá hạn thu, phụ phí chờ duyệt",
         DayArgs, frozenset({"FIN", "SAL", "MGR"}), "READ", _scan_finance, timeout_s=30),
    Tool("scan_requests", "Yêu cầu dịch vụ chưa phân công", NoArgs, frozenset({"SAL", "MGR"}), "READ",
         _scan_requests),
    Tool("scan_ai", "Job AI lỗi và đề xuất ghi chưa rõ kết quả", DayArgs,
         frozenset({"DSP", "WHS", "FIN", "SAL", "MGR"}), "READ", _scan_ai),
    Tool("summarize", "Tóm tắt và nhóm nguyên nhân (model); lỗi thì dùng mẫu dựng bằng code", SummaryArgs,
         frozenset({"DSP", "WHS", "FIN", "SAL", "MGR"}), "READ", _summarize, timeout_s=15, retryable=False),
]
TOOL_BY_NAME = {t.name: t for t in TOOLS}
SCAN_TOOLS = [t.name for t in TOOLS if t.name.startswith("scan_")]
TOOL_SOURCE = {"scan_transport": "transport", "scan_rentals": "rental", "scan_warehouse": "warehouse",
               "scan_approvals": "approvals", "scan_finance": "finance", "scan_requests": "requests",
               "scan_ai": "ai"}


def _policy(user: AIUser, day: date) -> ScriptedPolicy:
    day_args = {"business_date": day.isoformat()}

    def scan_step(name):
        def step(state):
            if not user.has_any(TOOL_BY_NAME[name].roles):
                return None
            return Step(name, day_args if TOOL_BY_NAME[name].input_model is DayArgs else {})
        return step

    def summarize_step(state):
        counts = Counter(f["rule_code"] for name in SCAN_TOOLS for f in (state.last(name) or {}).get("findings", []))
        return Step("summarize", {**day_args, "counts": dict(counts)})

    def stop(state):
        return Stop("DONE", "Đã chạy xong các rule đối soát. Người phụ trách đóng từng mục.")

    return ScriptedPolicy([scan_step(n) for n in SCAN_TOOLS] + [summarize_step, stop])


# ---------- Chạy đối soát và lưu snapshot ----------


def run(conn, *, core, gateway: LLMGateway, user: AIUser, settings, now: datetime, on_event=None) -> dict:
    day = vn_date(now)
    spec = features.get(FEATURE)
    runner = AgentRunner(FEATURE, TOOLS, max_steps=spec.max_agent_steps or settings.max_agent_steps,
                         max_retries=settings.max_tool_retries)
    trace = runner.run(conn, core=core, user=user, subject_ref=f"RECON:{day.isoformat()}",
                       policy=_policy(user, day), now=now, settings=settings, gateway=gateway,
                       on_event=on_event)
    if trace["status"] != "DONE":
        raise Conflict("Đối soát dừng giữa chừng. Bạn tiếp tục kiểm tra thủ công trên cổng nội bộ.",
                       code="RECON_INCOMPLETE",
                       details={"trace_code": trace["code"], "status": trace["status"],
                                "reason": trace["stop_reason"]})
    return _persist(conn, user=user, day=day, trace=trace, now=now)


def _results_from_trace(conn, trace_code: str) -> dict[str, dict]:
    row = conn.execute("SELECT state_json FROM ai_traces WHERE code=?", (trace_code,)).fetchone()
    history = store.loads(row["state_json"]).get("history", [])
    latest = {}
    for item in history:
        if item["outcome"] == "OK":
            latest[item["tool"]] = item["result"]
    return latest


def _persist(conn, *, user: AIUser, day: date, trace: dict, now: datetime) -> dict:
    results = _results_from_trace(conn, trace["code"])
    sources = {}
    for name in SCAN_TOOLS:
        res = results.get(name)
        src = TOOL_SOURCE[name]
        if res is None:
            sources[src] = {"status": "OUT_OF_SCOPE", "fetched_at": None, "checked": 0, "truncated": False}
        else:
            sources[src] = {k: res.get(k) for k in ("status", "fetched_at", "checked", "truncated", "error",
                                                    "message") if res.get(k) is not None}
    findings = [f for name in SCAN_TOOLS for f in (results.get(name) or {}).get("findings", [])]
    unique = {}
    for f in findings:
        unique[(f["rule_code"], f["ref_code"])] = f
    counts = dict(Counter(rule for rule, _ in unique))
    summary = results.get("summarize") or {"mode": "RULE", **fallback_summary(counts)}
    status = "COMPLETE" if all(s["status"] in ("OK", "OUT_OF_SCOPE") and not s.get("truncated")
                               for s in sources.values()) else "PARTIAL"
    day_s = day.isoformat()
    with write_tx(conn):
        run_code = next_code(conn, "RCN")
        conn.execute(
            "INSERT INTO waa_recon_runs(code, business_date, username, roles, rule_version, trace_code, status, "
            "sources_json, counts_json, summary_json, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (run_code, day_s, user.username, ",".join(sorted(user.roles)), RULE_VERSION, trace["code"], status,
             store.dumps(sources), store.dumps(counts), store.dumps(summary), to_db(now)))
        for (rule_code, ref), f in unique.items():
            _upsert_issue(conn, day_s, f, run_code, user, now)
        # Nguồn đã quét đầy đủ mà không còn thấy ngoại lệ: đánh dấu đã hết trên hệ thống.
        cleared_rules = [code for src, s in sources.items() if s["status"] == "OK" and not s.get("truncated")
                         for code in SOURCE_RULES.get(src, [])]
        for rule_code in cleared_rules:
            rows = conn.execute(
                "SELECT * FROM waa_recon_issues WHERE business_date=? AND rule_code=? AND status IN ('OPEN','DONE')",
                (day_s, rule_code)).fetchall()
            for row in rows:
                if (rule_code, row["ref_code"]) in unique:
                    continue
                _set_status(conn, row, "CLEARED", action="NOT_DETECTED", note="Lần chạy này không còn thấy ngoại lệ.",
                            username=user.username, run_code=run_code, now=now)
    return get_run(conn, run_code, user=user)


def _upsert_issue(conn, day_s: str, f: dict, run_code: str, user: AIUser, now: datetime) -> None:
    row = conn.execute("SELECT * FROM waa_recon_issues WHERE business_date=? AND rule_code=? AND ref_code=?",
                       (day_s, f["rule_code"], f["ref_code"])).fetchone()
    if row is None:
        code = next_code(conn, "RCI")
        conn.execute(
            "INSERT INTO waa_recon_issues(code, business_date, rule_code, ref_code, owner_role, severity, blocks_close, "
            "title, detail_json, screen, first_run_code, last_run_code, last_seen_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (code, day_s, f["rule_code"], f["ref_code"], f["owner_role"], f["severity"], int(f["blocks_close"]),
             f["title"], store.dumps(f["detail"]), store.dumps(f["screen"]), run_code, run_code, to_db(now)))
        conn.execute(
            "INSERT INTO waa_recon_issue_events(issue_code, action, from_status, to_status, note, username, run_code, "
            "created_at) VALUES (?, 'DETECTED', NULL, 'OPEN', NULL, ?, ?, ?)", (code, user.username, run_code, to_db(now)))
        return
    conn.execute("UPDATE waa_recon_issues SET detail_json=?, last_run_code=?, last_seen_at=? WHERE id=?",
                 (store.dumps(f["detail"]), run_code, to_db(now), row["id"]))
    if row["status"] in ("DONE", "CLEARED"):
        # Đã đánh dấu xử lý nhưng dữ liệu nguồn vẫn còn ngoại lệ: mở lại để người phụ trách xem.
        _set_status(conn, row, "OPEN", action="REOPENED", note="Lần chạy này vẫn thấy ngoại lệ.",
                    username=user.username, run_code=run_code, now=now)


def _set_status(conn, row, to_status: str, *, action: str, note: str | None, username: str, now: datetime,
                run_code: str | None = None) -> None:
    closed = to_status in ("DONE", "NOT_AN_ISSUE")
    conn.execute(
        "UPDATE waa_recon_issues SET status=?, closed_by=?, closed_at=?, close_note=?, version=version+1 WHERE id=?",
        (to_status, username if closed else None, to_db(now) if closed else None, note if closed else None,
         row["id"]))
    conn.execute(
        "INSERT INTO waa_recon_issue_events(issue_code, action, from_status, to_status, note, username, run_code, "
        "created_at) VALUES (?,?,?,?,?,?,?,?)",
        (row["code"], action, row["status"], to_status, note, username, run_code, to_db(now)))


# ---------- Đọc và đóng ngoại lệ ----------


def _visible_roles(user: AIUser) -> list[str] | None:
    return None if "MGR" in user.roles else sorted(user.roles & {"SAL", "DSP", "WHS", "FIN"})


def _issue_dict(row) -> dict:
    return {"code": row["code"], "business_date": row["business_date"], "rule_code": row["rule_code"],
            "ref_code": row["ref_code"], "owner_role": row["owner_role"], "severity": row["severity"],
            "blocks_close": bool(row["blocks_close"]), "title": row["title"],
            "detail": store.loads(row["detail_json"]), "screen": store.loads(row["screen"]),
            "status": row["status"], "first_run_code": row["first_run_code"],
            "last_run_code": row["last_run_code"], "last_seen_at": row["last_seen_at"],
            "closed_by": row["closed_by"], "closed_at": row["closed_at"], "close_note": row["close_note"],
            "version": row["version"],
            "cites": [srs(c) for c in RULES[row["rule_code"]].cites] if row["rule_code"] in RULES else []}


def list_issues(conn, *, user: AIUser, business_date: date, status: str | None = None) -> dict:
    sql, args = "SELECT * FROM waa_recon_issues WHERE business_date=?", [business_date.isoformat()]
    roles = _visible_roles(user)
    if roles is not None:
        if not roles:
            return {"items": [], "summary": _issue_counts([])}
        sql += f" AND owner_role IN ({','.join('?' * len(roles))})"
        args += roles
    if status:
        sql += " AND status=?"
        args.append(status)
    sql += " ORDER BY blocks_close DESC, CASE severity WHEN 'HIGH' THEN 0 WHEN 'MEDIUM' THEN 1 ELSE 2 END, owner_role, id"
    items = [_issue_dict(r) for r in conn.execute(sql, args).fetchall()]
    return {"items": items, "summary": _issue_counts(items)}


def _issue_counts(items: list[dict]) -> dict:
    open_items = [i for i in items if i["status"] == "OPEN"]
    return {"total": len(items), "open": len(open_items),
            "open_blocking": sum(1 for i in open_items if i["blocks_close"]),
            "by_owner": dict(Counter(i["owner_role"] for i in open_items)),
            "day_can_close": not any(i["blocks_close"] for i in open_items)}


def get_issue(conn, code: str, *, user: AIUser) -> dict:
    row = conn.execute("SELECT * FROM waa_recon_issues WHERE code=?", (code,)).fetchone()
    if row is None or not _can_see(user, row["owner_role"]):
        raise NotFound("Không có ngoại lệ này trong phạm vi của bạn.", details={"code": code})
    issue = _issue_dict(row)
    issue["events"] = [dict(e) for e in conn.execute(
        "SELECT action, from_status, to_status, note, username, run_code, created_at FROM waa_recon_issue_events "
        "WHERE issue_code=? ORDER BY id", (code,)).fetchall()]
    return issue


def _can_see(user: AIUser, owner_role: str) -> bool:
    return "MGR" in user.roles or owner_role in user.roles


def close_issue(conn, code: str, *, user: AIUser, status: str, note: str | None, version: int,
                now: datetime) -> dict:
    if status not in ("DONE", "NOT_AN_ISSUE"):
        raise ValidationFailed("Chỉ đóng ngoại lệ với trạng thái DONE hoặc NOT_AN_ISSUE.", details={"field": "status"})
    if status == "NOT_AN_ISSUE" and not (note or "").strip():
        raise ValidationFailed("Ghi lý do khi đánh dấu không phải ngoại lệ.", details={"field": "note"})
    with write_tx(conn):
        row = conn.execute("SELECT * FROM waa_recon_issues WHERE code=?", (code,)).fetchone()
        if row is None or not _can_see(user, row["owner_role"]):
            raise NotFound("Không có ngoại lệ này trong phạm vi của bạn.", details={"code": code})
        if row["owner_role"] not in user.roles and "MGR" not in user.roles:
            raise Forbidden("Chỉ người phụ trách hoặc MGR được đóng ngoại lệ này.")
        if row["version"] != version:
            raise Conflict("Ngoại lệ đã thay đổi. Tải lại trước khi đóng.", code="VERSION_CONFLICT",
                           details={"current_version": row["version"]})
        if row["status"] != "OPEN":
            raise Conflict("Ngoại lệ không còn mở.", code="INVALID_STATE", details={"status": row["status"]})
        _set_status(conn, row, status, action="CLOSED", note=(note or "").strip() or None,
                    username=user.username, now=now)
    return get_issue(conn, code, user=user)


def _run_dict(row) -> dict:
    return {"code": row["code"], "business_date": row["business_date"], "username": row["username"],
            "roles": row["roles"].split(","), "rule_version": row["rule_version"], "trace_code": row["trace_code"],
            "status": row["status"], "sources": store.loads(row["sources_json"]),
            "counts": store.loads(row["counts_json"]), "summary": store.loads(row["summary_json"]),
            "created_at": row["created_at"]}


def get_run(conn, code: str, *, user: AIUser) -> dict:
    row = conn.execute("SELECT * FROM waa_recon_runs WHERE code=?", (code,)).fetchone()
    if row is None or (row["username"] != user.username and "MGR" not in user.roles):
        raise NotFound("Không có lần đối soát này.", details={"code": code})
    return _run_dict(row)


def list_runs(conn, *, user: AIUser, business_date: date) -> list[dict]:
    sql, args = "SELECT * FROM waa_recon_runs WHERE business_date=?", [business_date.isoformat()]
    if "MGR" not in user.roles:
        sql += " AND username=?"
        args.append(user.username)
    return [_run_dict(r) for r in conn.execute(sql + " ORDER BY id DESC", args).fetchall()]


def fake_handler(call: ProviderCall) -> dict:
    """Provider offline: nhóm theo người phụ trách, chỉ dùng số có sẵn trong dữ liệu."""
    text = call.untrusted.get("ket_qua_doi_soat", "")
    groups: dict[str, list[str]] = {}
    for line in text.splitlines():
        if line.startswith("- "):
            code, _, rest = line[2:].partition(" (")
            owner = rest.split(",")[0]
            groups.setdefault(owner, []).append(code)
    return {"summary": "Các ngoại lệ được nhóm theo người phụ trách; ưu tiên xử lý mục chặn đóng ngày trước.",
            "groups": [{"title": f"Việc của {o}", "rule_codes": codes, "note": "Xem danh sách bên dưới."}
                       for o, codes in sorted(groups.items())][:6]}
