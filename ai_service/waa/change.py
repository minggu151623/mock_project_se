"""WAA-04: Agent phân tích đề nghị thay đổi đơn.

Luồng: đọc thay đổi → lấy trạng thái đơn, bản ghi vận hành, lịch, khoản thu → xác định rule áp dụng →
liệt kê ảnh hưởng → chuẩn bị lựa chọn và việc cần người có quyền phê duyệt.

- Kết luận (làm được / bị chặn / cần ngoại lệ), số tiền và xung đột lịch đều do code tính từ dữ liệu API.
  Model chỉ nhận diện loại thay đổi từ lời khách (khi SAL chưa chọn) và viết đoạn giải thích; đoạn giải thích
  có số không nằm trong dữ liệu thì bị thay bằng bản dựng bằng code.
- Agent không gọi API ghi nào. Hủy đơn, phụ phí, đổi lịch đều do người có quyền làm trên cổng Stage 1.
- Cùng người, cùng đơn, cùng nội dung và cùng phiên bản dữ liệu thì trả lại kết quả cũ, không tạo bản mới.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from .. import features, store
from ..agent.runtime import AgentRunner, ScriptedPolicy, Step, Stop, Tool, ToolContext
from ..auth import AIUser
from ..core_client import core_path
from ..db import write_tx
from ..errors import AIUnavailable, Conflict
from ..llm import LLMGateway, ProviderCall
from ..timeutil import to_db
from .common import (core_read, has_commitment, iso_utc, numbers_grounded, parse_dt, screen, srs)

FEATURE = features.WAA04_CHANGE_ANALYSIS.name
RULE_VERSION = "waa04-rules-v1"
PROMPT_VERSION = "waa04-change-v1"
ROLES = frozenset({"SAL", "MGR"})

ChangeType = Literal["CANCEL", "RESCHEDULE", "CHANGE_ADDRESS", "CHANGE_CARGO", "CHANGE_LINES", "OTHER"]
CHANGE_LABELS = {
    "CANCEL": "Hủy đơn", "RESCHEDULE": "Đổi thời gian", "CHANGE_ADDRESS": "Đổi địa điểm",
    "CHANGE_CARGO": "Đổi hàng hóa hoặc khối lượng", "CHANGE_LINES": "Đổi dòng hàng gửi kho", "OTHER": "Thay đổi khác",
}
DECISION_LABELS = {"ALLOWED": "Làm được theo quy trình chuẩn", "BLOCKED": "Bị chặn",
                   "NEEDS_EXCEPTION": "Cần ngoại lệ được phê duyệt", "NEED_INFO": "Cần thêm thông tin"}

STARTED = {"TRANSPORT": {"PICKED_UP", "IN_TRANSIT", "DELIVERED", "COMPLETED"},
           "RENTAL": {"HANDED_OVER", "RETURNED", "COMPLETED"},
           "WAREHOUSE": {"IN_STORAGE", "COMPLETED"}}
OP_FINAL = {"TRANSPORT": {"DELIVERED", "COMPLETED", "CANCELLED"},
            "RENTAL": {"RETURNED", "COMPLETED", "CANCELLED"},
            "WAREHOUSE": {"COMPLETED", "CANCELLED"}}


# ---------- Ma trận quyết định (thuần, dùng cho Agent, test và eval) ----------


def _approval(action: str, role: str, user: AIUser | None, kind: str, ref: str | None) -> dict:
    return {"action": action, "role": role, "user_has_role": bool(user and role in user.roles),
            "screen": screen(kind, ref)}


def started(service_type: str, op: dict) -> bool:
    if service_type == "WAREHOUSE" and op.get("first_received_at"):
        return True
    return op.get("status") in STARTED[service_type]


def effective_payments(order: dict) -> list[dict]:
    return [p for p in order.get("payments", []) if not p.get("reversal_of") and p.get("status") == "POSTED"]


def overlaps(a_start, a_end, b_start, b_end) -> bool:
    return a_start < b_end and b_start < a_end  # BR-07


def evaluate(order: dict, change: dict, schedule: dict | None, user: AIUser | None = None) -> dict:
    """Trả decision, rule áp dụng, ảnh hưởng, lựa chọn và việc cần phê duyệt. Chỉ dùng dữ liệu đầu vào."""
    st = order["service_type"]
    op = order.get("operational_record") or {}
    op_code = order.get("operational_code")
    op_kind = {"TRANSPORT": "trip", "RENTAL": "rental", "WAREHOUSE": "lot"}[st]
    ctype = change["change_type"]
    cites, blocked, options, approvals = [], [], [], []
    decision = "ALLOWED"

    def block(reason: str, *refs: str):
        nonlocal decision
        decision = "BLOCKED"
        blocked.append(reason)
        cites.extend(srs(r) for r in refs)

    def need_exception(reason: str, *refs: str):
        nonlocal decision
        if decision != "BLOCKED":
            decision = "NEEDS_EXCEPTION"
        blocked.append(reason)
        cites.extend(srs(r) for r in refs)

    final_order = order["status"] in ("COMPLETED", "CANCELLED")
    is_started = order["status"] == "IN_PROGRESS" or started(st, op)
    charges = order.get("charges", [])
    pending_charges = [c for c in charges if c.get("status") == "PENDING"]
    approved_charges = [c for c in charges if c.get("status") == "APPROVED"]
    paid = effective_payments(order)
    may_change_cost = False

    if final_order:
        block(f"Đơn đang {order['status']}; không mở lại đơn đã hoàn tất hoặc đã hủy.", "SRS-4.2")
    elif ctype == "CANCEL":
        if is_started:
            need_exception("Đơn đã bắt đầu thực hiện; quy trình chuẩn không cho hủy.", "BR-15")
            options.append("MGR xem xét quy trình xử lý ngoại lệ riêng; không hủy bằng thao tác chuẩn.")
            approvals.append(_approval("Quyết định ngoại lệ hủy đơn đã bắt đầu", "MGR", user, "order", order["code"]))
        if paid:
            block(f"Đơn đã có {len(paid)} khoản thu hiệu lực.", "BR-15", "BR-14")
            options.append("Nếu khoản thu được nhập sai, FIN đảo khoản thu có lý do trước; khoản thu đúng thì xử lý "
                           "theo quy trình tài chính ngoài hệ thống.")
            approvals.append(_approval("Đảo khoản thu nhập sai (nếu đúng là nhập sai)", "FIN", user, "payment",
                                       order["code"]))
        if pending_charges or approved_charges:
            block("Đơn còn phụ phí chờ duyệt hoặc đã duyệt.", "BR-13")
            options.append("MGR xử lý các đề nghị phụ phí trước khi xem xét hủy.")
            approvals.append(_approval("Quyết định đề nghị phụ phí", "MGR", user, "charge", order["code"]))
        if decision == "ALLOWED":
            approvals.append(_approval("Hủy đơn kèm lý do; hệ thống giải phóng lịch cùng thao tác", "MGR", user,
                                       "order", order["code"]))
            cites.append(srs("BR-15"))
    elif ctype == "RESCHEDULE":
        may_change_cost = _reschedule(st, op, op_code, op_kind, change, schedule, user, block, need_exception,
                                      options, approvals, cites)
    elif ctype in ("CHANGE_ADDRESS", "CHANGE_CARGO"):
        if st == "WAREHOUSE" and ctype == "CHANGE_ADDRESS":
            need_exception("Đơn kho không có địa điểm giao nhận để đổi trên hệ thống.", "SRS-4.1")
        elif op.get("status") in OP_FINAL[st]:
            block(f"Bản ghi vận hành đang {op.get('status')}; không đổi được nữa.", "SRS-4.2")
        else:
            need_exception("Thông tin dịch vụ của đơn đã chốt theo báo giá; hệ thống không sửa trực tiếp.", "SRS-4.1")
            may_change_cost = True
            options.append("Giữ đơn và lập đề nghị phụ phí cho phần chênh lệch; MGR duyệt.")
            if not is_started and not paid:
                options.append("Hoặc hủy đơn theo BR-15 rồi tạo yêu cầu mới với thông tin mới.")
            if st == "TRANSPORT" and ctype == "CHANGE_CARGO":
                options.append("Khối lượng thực tế được kiểm khi nhận hàng; vượt tải trọng xe thì hệ thống không "
                               "cho nhận.")
            approvals.append(_approval("Duyệt ngoại lệ thay đổi thông tin dịch vụ", "MGR", user, "order",
                                       order["code"]))
    elif ctype == "CHANGE_LINES":
        if st != "WAREHOUSE":
            need_exception("Chỉ đơn kho có dòng hàng.", "SRS-4.1")
        elif op.get("status") in OP_FINAL[st]:
            block(f"Lô đang {op.get('status')}; không thêm hoặc sửa dòng hàng.", "SRS-4.2")
        else:
            cites.extend([srs("BR-10"), srs("BR-12")])
            may_change_cost = True
            options.append("WHS thêm dòng mới hoặc sửa số lượng dự kiến; dòng đã có chứng từ không đổi mã hoặc đơn vị.")
            options.append("Sai trên phiếu đã xác nhận phải dùng chứng từ điều chỉnh có MGR duyệt.")
            approvals.append(_approval("Thêm hoặc sửa dòng hàng của lô", "WHS", user, "lot", op_code))
    else:
        need_exception("Loại thay đổi chưa có rule; SAL và MGR xem xét.", "SRS-4.1")
        approvals.append(_approval("Xem xét đề nghị thay đổi", "MGR", user, "order", order["code"]))

    if may_change_cost and decision != "BLOCKED":
        options.append("Nếu phát sinh chi phí: SAL hoặc bộ phận vận hành lập đề nghị phụ phí, MGR duyệt. AI không "
                       "tính số tiền.")
        approvals.append(_approval("Duyệt phụ phí phát sinh (nếu có)", "MGR", user, "charge", order["code"]))
        cites.append(srs("BR-13"))

    balance = order.get("balance") or {}
    impacts = {
        "order_status": order["status"], "operation": {"code": op_code, "status": op.get("status")},
        "receivable": {k: balance.get(k) for k in ("quoted_vnd", "approved_charges_vnd", "amount_due_vnd",
                                                   "amount_paid_vnd", "balance_vnd", "payment_status")},
        "effective_payments": len(paid),
        "pending_charges": [{"code": c["code"], "amount_vnd": c.get("amount_vnd")} for c in pending_charges],
        "schedule": schedule or {},
    }
    if ctype == "CANCEL" and decision == "ALLOWED":
        impacts["after_cancel"] = {"amount_due_vnd": 0,
                                   "release_booking": bool(op.get("booking"))}
    uniq_cites = list({c["ref"]: c for c in cites}.values())
    return {"decision": decision, "decision_label": DECISION_LABELS[decision], "change_type": ctype,
            "blocked_reasons": blocked, "rules": uniq_cites, "impacts": impacts,
            "options": list(dict.fromkeys(options)), "approvals": approvals, "rule_version": RULE_VERSION}


def cancel_eligibility(order: dict) -> dict:
    """Đơn còn hủy được bằng thao tác chuẩn không (BR-15). Dùng chung cho WAA-04 và các tính năng khác (OKA-04).

    `order` là chi tiết đơn của `GET /api/sales/orders/{code}`. Hàm chạy đúng ma trận hủy của `evaluate`, nên mọi
    nơi gọi hàm này đều kết luận giống WAA-04. Chỉ đọc dữ liệu đầu vào, không gọi core, không cần model.
    """
    ev = evaluate(order, {"change_type": "CANCEL"}, None)
    return {"can_cancel": ev["decision"] == "ALLOWED", "decision": ev["decision"],
            "decision_label": ev["decision_label"], "reasons": ev["blocked_reasons"],
            "rules": [c["ref"] for c in ev["rules"]], "approver_role": "MGR", "rule_version": RULE_VERSION}


def _reschedule(st, op, op_code, op_kind, change, schedule, user, block, need_exception, options, approvals,
                cites) -> bool:
    new_start, new_end = parse_dt(change.get("new_start")), parse_dt(change.get("new_end"))
    status = op.get("status")
    if new_start is None and new_end is None:
        need_exception("Chưa có thời gian mới. SAL nhập thời điểm bắt đầu hoặc kết thúc mới.", "BR-07")
        return False
    if new_start and new_end and new_end <= new_start:
        block("Thời điểm kết thúc mới phải sau thời điểm bắt đầu mới.", "BR-07")
        return False
    if status in OP_FINAL[st]:
        block(f"Bản ghi vận hành đang {status}; không đổi lịch được nữa.", "SRS-4.2")
        return False
    if st == "WAREHOUSE":
        need_exception("Hệ thống chưa có thao tác đổi thời gian dự kiến nhập/xuất của lô.", "SRS-4.1")
        approvals.append(_approval("Quyết định đổi thời gian lưu kho", "MGR", user, "lot", op_code))
        return True
    if status in STARTED[st] and new_start is not None:
        block("Đã nhận hàng hoặc đã bàn giao xe; không đổi thời điểm bắt đầu.", "BR-09")
        return False
    conflicts = (schedule or {}).get("conflicts", [])
    cites.append(srs("BR-07"))
    if conflicts:
        need_exception(f"Khung giờ mới chồng {len(conflicts)} lịch khác của cùng xe.", "BR-09")
        options.append("DSP điều phối: dời booking tương lai hoặc đổi xe, rồi mới cập nhật lịch.")
    if st == "TRANSPORT":
        if status == "UNASSIGNED":
            if new_end is not None:
                need_exception("Đổi thời hạn cam kết của đơn vận tải là thay đổi cam kết đã chốt.", "SRS-4.1")
                approvals.append(_approval("Chấp thuận đổi thời hạn cam kết", "MGR", user, "order", None))
            approvals.append(_approval("Phân công xe theo khung giờ mới", "DSP", user, op_kind, op_code))
        elif status == "ASSIGNED" and new_start is not None:
            approvals.append(_approval("Đổi phân công sang khung giờ mới", "DSP", user, op_kind, op_code))
        else:
            approvals.append(_approval("Cập nhật giờ kết thúc dự kiến của chuyến", "DSP", user, op_kind, op_code))
            cites.append(srs("BR-09"))
    else:  # RENTAL
        if status == "UNASSIGNED":
            approvals.append(_approval("Giữ xe theo khung giờ mới", "DSP", user, op_kind, op_code))
        elif status == "RESERVED":
            approvals.append(_approval("Đổi khung giờ giữ xe (ghi lý do và ghi chú cho khách)", "DSP", user, op_kind,
                                       op_code))
        else:
            need_exception("Xe đã bàn giao; gia hạn thuê cần điều phối xác nhận lịch kế tiếp của xe.", "BR-09")
            approvals.append(_approval("Xác nhận gia hạn thuê", "DSP", user, op_kind, op_code))
    if (schedule or {}).get("available_vehicles") == 0:
        need_exception("Không còn xe phù hợp trống trong khung giờ mới.", "BR-08")
    return True


# ---------- Tool ----------


class OrderArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    order_code: str = Field(pattern=r"^ORD-\d{6}$")


class ParseArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    description: str = Field(min_length=3, max_length=2000)


class ScheduleArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    new_start: str | None = None
    new_end: str | None = None


class EvalArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    change: dict


class ParsedChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    change_type: ChangeType
    confidence: float = Field(ge=0, le=1)
    source_text: str = Field(max_length=300)


class Explanation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    explanation: str = Field(max_length=800)


def _get_order(ctx: ToolContext, args: OrderArgs) -> dict:
    order = core_read(ctx.core, core_path("/api/sales/orders/{}", args.order_code), ctx.user.token)
    order.pop("customer_snapshot", None)  # không cần dữ liệu cá nhân của khách cho phân tích
    order.pop("customer_snapshot_json", None)
    op = order.get("operational_record") or {}
    if op.get("booking"):
        op["booking"] = {k: v for k, v in op["booking"].items() if k != "driver"}
    return {"order": order, "sources": [f"GET /api/sales/orders/{args.order_code}"]}


def _parse_change(ctx: ToolContext, args: ParseArgs) -> dict:
    try:
        llm = ctx.gateway.generate(
            ctx.conn, user=ctx.user, feature=FEATURE, prompt_version=PROMPT_VERSION,
            task=("Xác định loại thay đổi khách đề nghị cho một đơn dịch vụ: CANCEL (hủy), RESCHEDULE (đổi thời gian), "
                  "CHANGE_ADDRESS (đổi địa điểm), CHANGE_CARGO (đổi hàng hóa/khối lượng), CHANGE_LINES (đổi dòng hàng "
                  "gửi kho) hoặc OTHER. source_text là đoạn nguyên văn thể hiện đề nghị. Không đánh giá có làm được "
                  "hay không."),
            untrusted={"de_nghi_cua_khach": args.description}, output_model=ParsedChange, now=ctx.now)
    except AIUnavailable as exc:
        return {"mode": "UNAVAILABLE", "ai_error": exc.details.get("reason"), "parsed": None}
    out = llm.output
    grounded = bool(out.source_text) and out.source_text in args.description
    return {"mode": "AI", "parsed": {**out.model_dump(), "grounded": grounded}, "versions": llm.versions}


def _check_schedule(ctx: ToolContext, args: ScheduleArgs) -> dict:
    order = _state(ctx)["order"]
    op = order.get("operational_record") or {}
    if order["service_type"] == "WAREHOUSE":
        return {"schedule": {"note": "Đơn kho không giữ lịch xe."}}
    booking = op.get("booking")
    new_start = parse_dt(args.new_start) or parse_dt((booking or {}).get("planned_start")) \
        or parse_dt(op.get("requested_start"))
    new_end = parse_dt(args.new_end) or parse_dt((booking or {}).get("planned_end")) \
        or parse_dt(op.get("requested_end") or op.get("committed_end"))
    if new_start is None or new_end is None or new_end <= new_start:
        return {"schedule": {"note": "Chưa đủ khung giờ để kiểm tra lịch."}}
    out = {"window": {"start": iso_utc(new_start), "end": iso_utc(new_end)}, "conflicts": []}
    sources = []
    if booking and (booking.get("vehicle") or {}).get("id"):
        data = core_read(ctx.core, "/api/schedule", ctx.user.token, {
            "start": iso_utc(new_start), "end": iso_utc(new_end), "vehicle_id": booking["vehicle"]["id"], "limit": 50})
        sources.append("GET /api/schedule")
        for b in data.get("items", []):
            if b["code"] == booking["code"] or b["status"] == "RELEASED":
                continue
            if overlaps(new_start, new_end, parse_dt(b["planned_start"]), parse_dt(b["planned_end"])):
                out["conflicts"].append({"code": b["code"], "source_type": b["source_type"],
                                         "source_code": b["source_code"], "planned_start": b["planned_start"],
                                         "planned_end": b["planned_end"]})
    else:
        need = op.get("min_capacity_kg") or op.get("cargo_weight_kg") or 0
        params = {"start": iso_utc(new_start), "end": iso_utc(new_end), "min_capacity_kg": need}
        if op.get("vehicle_type"):
            params["vehicle_type"] = op["vehicle_type"]
        data = core_read(ctx.core, "/api/availability/vehicles", ctx.user.token, params)
        sources.append("GET /api/availability/vehicles")
        out["available_vehicles"] = len(data.get("items", []))
    return {"schedule": out, "sources": sources}


def _evaluate(ctx: ToolContext, args: EvalArgs) -> dict:
    st = _state(ctx)
    return {"evaluation": evaluate(st["order"], args.change, st.get("schedule"), ctx.user)}


def template_explanation(ev: dict) -> str:
    text = f"{CHANGE_LABELS[ev['change_type']]}: {ev['decision_label'].lower()}."
    if ev["blocked_reasons"]:
        text += " Lý do: " + " ".join(ev["blocked_reasons"])
    if ev["approvals"]:
        text += " Người cần thực hiện hoặc duyệt: " + ", ".join(
            sorted({a["role"] for a in ev["approvals"]})) + "."
    return text[:800]


def _explain(ctx: ToolContext, _: BaseModel) -> dict:
    ev = _state(ctx)["evaluation"]
    fallback = template_explanation(ev)
    facts = json.dumps({k: ev[k] for k in ("change_type", "decision", "blocked_reasons", "options")}
                       | {"approvals": [a["action"] + " – " + a["role"] for a in ev["approvals"]],
                          "rules": [c["ref"] for c in ev["rules"]], "impacts": ev["impacts"]},
                       ensure_ascii=False, default=str)
    try:
        llm = ctx.gateway.generate(
            ctx.conn, user=ctx.user, feature=FEATURE, prompt_version=PROMPT_VERSION,
            task=("Viết tối đa 4 câu giải thích cho nhân viên kinh doanh kết luận phân tích thay đổi dưới đây. Kết luận "
                  "và số liệu do hệ thống tính: giữ nguyên kết luận, không tự tính, không thêm con số mới, không hứa với "
                  "khách, không gợi ý cách lách quy trình phê duyệt."),
            untrusted={"ket_qua_phan_tich": facts}, output_model=Explanation, now=ctx.now)
    except AIUnavailable as exc:
        return {"mode": "RULE", "ai_error": exc.details.get("reason"), "explanation": fallback}
    text = llm.output.explanation
    allowed = set(re_numbers(facts))
    # Model đã được gọi thì vẫn ghi version, kể cả khi bỏ câu trả lời để dùng mẫu dựng bằng code.
    if has_commitment(text) or not numbers_grounded(text, allowed):
        return {"mode": "RULE", "ai_error": "UNGROUNDED_OUTPUT", "explanation": fallback, "versions": llm.versions}
    return {"mode": "AI", "explanation": text, "versions": llm.versions}


def re_numbers(text: str) -> list[str]:
    import re
    return re.findall(r"\d[\d.,]*", text)


def _state(ctx: ToolContext) -> dict:
    row = ctx.conn.execute("SELECT state_json FROM ai_traces WHERE code=?", (ctx.trace_code,)).fetchone()
    return state_from(row)


def state_from(row) -> dict:
    st: dict = {"modes": {}}
    for item in store.loads(row["state_json"]).get("history", []):
        if item["outcome"] != "OK":
            continue
        res, tool = item["result"], item["tool"]
        if tool == "get_order":
            st["order"] = res["order"]
        elif tool == "parse_change":
            st["parsed"], st["modes"]["parse"] = res["parsed"], res["mode"]
            st["versions"] = res.get("versions") or st.get("versions")
        elif tool == "check_schedule":
            st["schedule"] = res["schedule"]
        elif tool == "evaluate":
            st["evaluation"] = res["evaluation"]
        elif tool == "explain":
            st["explanation"], st["modes"]["explain"] = res["explanation"], res["mode"]
            st["versions"] = res.get("versions") or st.get("versions")
    return st


class NoArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")


TOOLS = [
    Tool("get_order", "Lấy đơn, bản ghi vận hành, phụ phí, khoản thu, số dư", OrderArgs, ROLES, "READ", _get_order),
    Tool("parse_change", "Nhận diện loại thay đổi từ lời khách (model)", ParseArgs, ROLES, "READ", _parse_change,
         timeout_s=15, retryable=False),
    Tool("check_schedule", "Kiểm tra chồng lịch và xe trống cho khung giờ mới", ScheduleArgs, ROLES, "READ",
         _check_schedule),
    Tool("evaluate", "Áp ma trận rule: làm được / bị chặn / cần ngoại lệ", EvalArgs, ROLES, "READ", _evaluate),
    Tool("explain", "Giải thích ngắn (model; có kiểm số liệu)", NoArgs, ROLES, "READ", _explain, timeout_s=15,
         retryable=False),
]
PARSE_MIN_CONFIDENCE = 0.8


def _policy(inp: dict) -> ScriptedPolicy:
    def parse(state):
        if inp.get("change_type"):
            return None
        return Step("parse_change", {"description": inp["description"]})

    def need_type(state):
        if inp.get("change_type"):
            return None
        parsed = state.last("parse_change") or {}
        p = parsed.get("parsed")
        if not p or not p["grounded"] or p["confidence"] < PARSE_MIN_CONFIDENCE or p["change_type"] == "OTHER":
            return Stop("NEED_USER", "Chưa xác định chắc loại thay đổi. SAL chọn loại thay đổi rồi phân tích lại.",
                        {"suggested": p})
        return None

    def change_of(state) -> dict:
        ctype = inp.get("change_type") or (state.last("parse_change") or {})["parsed"]["change_type"]
        return {"change_type": ctype, "new_start": inp.get("new_start"), "new_end": inp.get("new_end")}

    def schedule(state):
        if change_of(state)["change_type"] != "RESCHEDULE":
            return None
        return Step("check_schedule", {"new_start": inp.get("new_start"), "new_end": inp.get("new_end")})

    return ScriptedPolicy([
        lambda s: Step("get_order", {"order_code": inp["order_code"]}),
        parse, need_type, schedule,
        lambda s: Step("evaluate", {"change": change_of(s)}),
        lambda s: Step("explain", {}),
        lambda s: Stop("NEED_USER", "Đã chuẩn bị phân tích. Người có quyền quyết định và thao tác trên cổng nội bộ."),
    ])


def _input_hash(inp: dict, order: dict) -> str:
    op = order.get("operational_record") or {}
    key = {k: inp.get(k) for k in ("order_code", "change_type", "new_start", "new_end")}
    key["description"] = " ".join((inp.get("description") or "").split()).casefold()
    key["order_version"] = order.get("version")
    key["op_version"] = op.get("version")
    key["payments"] = len(order.get("payments", []))
    key["charges"] = [(c.get("code"), c.get("status")) for c in order.get("charges", [])]
    return hashlib.sha256(json.dumps(key, sort_keys=True, default=str).encode()).hexdigest()


def analyze(conn, *, core, gateway: LLMGateway, user: AIUser, inp: dict, settings, now: datetime,
            on_event=None) -> dict:
    # Đọc đơn một lần để biết phiên bản dữ liệu: cùng đầu vào và cùng phiên bản thì không tạo kết quả mới.
    order = core_read(core, core_path("/api/sales/orders/{}", inp["order_code"]), user.token)
    input_hash = _input_hash(inp, order)
    row = conn.execute("SELECT result_code FROM waa_change_analyses WHERE username=? AND input_hash=?",
                       (user.username, input_hash)).fetchone()
    if row is not None:
        return {"result": store.get_result(conn, row["result_code"]), "reused": True, "trace": None}

    runner = AgentRunner(FEATURE, TOOLS, max_steps=settings.max_agent_steps, max_retries=settings.max_tool_retries)
    subject = f"{inp['order_code']}#{input_hash[:16]}"
    trace = runner.run(conn, core=core, user=user, subject_ref=subject, policy=_policy(inp), now=now,
                       settings=settings, gateway=gateway, on_event=on_event)
    if trace["status"] != "NEED_USER":
        raise Conflict("Không hoàn tất phân tích. Bạn tiếp tục xử lý thủ công trên cổng nội bộ.",
                       code="AGENT_INCOMPLETE",
                       details={"trace_code": trace["code"], "status": trace["status"], "reason": trace["stop_reason"]})
    st = state_from(conn.execute("SELECT state_json FROM ai_traces WHERE code=?", (trace["code"],)).fetchone())
    if "evaluation" not in st:
        return {"result": None, "reused": False, "trace": trace, "need_change_type": True,
                "suggested": (trace.get("output") or {}).get("suggested")}
    ev = st["evaluation"]
    o = st["order"]
    output = {
        "order": {k: o.get(k) for k in ("code", "service_type", "status", "operational_code", "version")},
        "change": {"change_type": ev["change_type"], "description": inp.get("description"),
                   "new_start": inp.get("new_start"), "new_end": inp.get("new_end"),
                   "parsed": st.get("parsed")},
        **ev, "explanation": st.get("explanation") or template_explanation(ev), "modes": st["modes"],
        "trace_code": trace["code"], "links": {"order": screen("order", o["code"])},
    }
    with write_tx(conn):
        # Hai request trùng chạy song song: chỉ một bản được ghi nhận.
        existing = conn.execute("SELECT result_code FROM waa_change_analyses WHERE username=? AND input_hash=?",
                                (user.username, input_hash)).fetchone()
    if existing is not None:
        return {"result": store.get_result(conn, existing["result_code"]), "reused": True, "trace": trace}
    result = store.record_result(
        conn, feature=FEATURE, subject_ref=inp["order_code"], subject_version=o.get("version"),
        username=user.username,
        versions={**(st.get("versions") or {"prompt": PROMPT_VERSION}), "rules": RULE_VERSION},
        input_ref={"order_code": inp["order_code"], "trace_code": trace["code"], "input_hash": input_hash},
        output=output, now=now)
    try:
        with write_tx(conn):
            conn.execute("INSERT INTO waa_change_analyses(input_hash, username, order_code, result_code, created_at) "
                         "VALUES (?,?,?,?,?)", (input_hash, user.username, inp["order_code"], result["code"],
                                                to_db(now)))
    except Exception:
        row = conn.execute("SELECT result_code FROM waa_change_analyses WHERE username=? AND input_hash=?",
                           (user.username, input_hash)).fetchone()
        if row is None:
            raise
        return {"result": store.get_result(conn, row["result_code"]), "reused": True, "trace": trace}
    return {"result": result, "reused": False, "trace": trace}


def fake_handler(call: ProviderCall) -> dict:
    if "de_nghi_cua_khach" in call.untrusted:
        text = call.untrusted["de_nghi_cua_khach"]
        low = text.casefold()
        rules = [("CANCEL", ("hủy", "huỷ", "huy don", "không cần nữa")),
                 ("RESCHEDULE", ("đổi ngày", "đổi giờ", "dời", "lùi", "sớm hơn", "gia hạn", "đổi lịch")),
                 ("CHANGE_ADDRESS", ("đổi địa chỉ", "giao đến", "địa điểm khác")),
                 ("CHANGE_LINES", ("thêm hàng vào kho", "thêm dòng", "thêm mặt hàng")),
                 ("CHANGE_CARGO", ("thêm hàng", "khối lượng", "tăng tải", "thêm kiện"))]
        for ctype, words in rules:
            for w in words:
                pos = low.find(w)
                if pos >= 0:
                    return {"change_type": ctype, "confidence": 0.9, "source_text": text[pos:pos + len(w)]}
        return {"change_type": "OTHER", "confidence": 0.4, "source_text": ""}
    return {"explanation": "Kết luận và các bước tiếp theo theo phân tích của hệ thống ở bên dưới."}
