"""WAA-01: Agent hoàn thiện yêu cầu dịch vụ.

Luồng (SRS): đọc yêu cầu → kiểm tra trùng → chuẩn hóa, phân loại, trích xuất → kiểm tra trường bắt buộc →
tra policy/SOP → tạo câu hỏi và tóm tắt → lưu bản nháp → SAL review.

- Bước tiếp theo do LLMPlanner chọn (agent/planner.py): code tính các bước hợp lệ (đủ điều kiện trước, đúng tham
  số) và các điểm dừng bắt buộc; khi có hơn một bước hợp lệ, model đề xuất bước nào chạy trước. Đề xuất sai thì
  code chạy bước mặc định. Kiểm tra trùng luôn chạy trước khi phân tích; lưu nháp luôn là bước cuối.

- Các bước nghiệp vụ dùng lại chuỗi của AI1 (`ai_service/intake.py`); Agent chỉ ghép chúng thành tool có schema,
  ghi trace từng bước và dừng đúng chỗ cần người dùng.
- State gắn với (yêu cầu, nội dung, người dùng). Gửi lại đúng nội dung thì mở lại trace cũ: không tạo bản nháp
  hay đề xuất ghi thứ hai. Tool lỗi thì trace dừng ở FAILED, gửi lại sẽ chạy tiếp từ bước lỗi.
- Có yêu cầu tương tự đang mở thì dừng để SAL xem trước; SAL chọn bỏ qua thì chạy tiếp trên cùng trace.
- Agent không tự tạo yêu cầu, không ghi nhận khách chấp thuận, không phát hành báo giá hay tạo đơn. Bước cuối chỉ
  tạo đề xuất ghi (pending_action) chờ SAL xác nhận, giống AI1.
- Nội dung khách và thông tin liên hệ không nằm trong tham số tool. Kết quả tool lưu trong trace đã che số điện
  thoại, email và số giấy tờ.
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime
from types import SimpleNamespace

from pydantic import BaseModel, ConfigDict, Field

from .. import features, intake, pending, store
from ..agent.planner import FINISH, LLMPlanner, NextStepChoice, ToolHint
from ..agent.runtime import AgentRunner, AgentState, Step, Stop, Tool, ToolContext
from ..auth import AIUser
from ..core_client import core_path
from ..errors import Conflict
from ..knowledge.tools import TraCuuQuyDinhIn, tra_cuu_quy_dinh
from ..llm import LLMGateway
from .common import core_paged, core_read, doc_cite, find_document, screen

FEATURE = features.WAA01_REQUEST_COMPLETION.name
ROLES = features.WAA01_REQUEST_COMPLETION.roles
OPEN_STATUSES = ("NEW", "CLARIFYING", "QUOTING")
POLICY_DOCS = ("SOP-SAL-001", "POL-SAL-001")
# Trường của yêu cầu trên core giữ lại trong trace; bỏ thông tin liên hệ.
REQUEST_KEYS = ("code", "service_type", "status", "version", "customer_code", "service_data", "created_at")
TOOL_ORDER = ("get_request", "find_similar_requests", "extract_request", "check_required", "lookup_policy",
              "prepare_questions", "save_draft")


def _digits(value) -> str:
    d = re.sub(r"\D", "", str(value or ""))
    if d.startswith("84"):
        d = "0" + d[2:]
    return d


def _mask(value):
    return intake._redact_pii_for_storage(value)


def subject_of(message: str, contact: dict, request_code: str | None) -> str:
    """Khóa state: cùng yêu cầu, cùng nội dung và liên hệ thì là cùng một lần chuẩn bị."""
    raw = json.dumps({"m": message, "c": contact, "r": request_code}, ensure_ascii=False, sort_keys=True)
    return f"{request_code or 'NEW'}#{hashlib.sha256(raw.encode()).hexdigest()[:16]}"


def state_of(conn, trace_code: str) -> dict:
    row = conn.execute("SELECT state_json FROM ai_traces WHERE code=?", (trace_code,)).fetchone()
    history = store.loads(row["state_json"]).get("history", [])
    st: dict = {}
    for item in history:
        if item["outcome"] == "OK":
            st[item["tool"]] = item["result"]
    return st


# ---------- Schema đầu vào của tool ----------


class RequestArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    request_code: str = Field(pattern=r"^REQ-\d{6}$")


class SimilarArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    exclude_code: str | None = Field(default=None, pattern=r"^REQ-\d{6}$")


class ContentArgs(BaseModel):
    """Tham chiếu tới nội dung khách gửi (băm), không chứa nội dung."""
    model_config = ConfigDict(extra="forbid")
    content_ref: str = Field(pattern=r"^[0-9a-f]{16}$")


class NoArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")


class PolicyArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    service_type: str = Field(pattern=r"^(TRANSPORT|RENTAL|WAREHOUSE|UNKNOWN)$")


# ---------- Tool ----------


def _tools(message: str, contact: dict, request_code: str | None) -> list[Tool]:
    """Tool dựng theo từng lần chạy: nội dung khách và liên hệ nằm trong closure, không vào tham số trace."""

    def current_of(ctx) -> dict | None:
        return state_of(ctx.conn, ctx.trace_code).get("get_request", {}).get("request")

    def get_request(ctx: ToolContext, args: RequestArgs) -> dict:
        path = core_path("/api/sales/requests/{}", args.request_code)
        record = core_read(ctx.core, path, ctx.user.token)
        return {"request": {k: record.get(k) for k in REQUEST_KEYS}, "sources": [f"GET {path}"]}

    def find_similar(ctx: ToolContext, args: SimilarArgs) -> dict:
        """Yêu cầu đang mở có cùng số điện thoại, email hoặc khách hàng (bản đơn giản của SRI-02)."""
        current = current_of(ctx)
        evidence = intake._extract_contact_evidence(message)
        phones = {_digits(contact.get("phone")), _digits(evidence.get("phone", {}).get("value"))}
        phones = {p for p in phones if len(p) >= 9}
        emails = {str(v or "").strip().casefold()
                  for v in (contact.get("email"), evidence.get("email", {}).get("value"))} - {""}
        customer = (current or {}).get("customer_code")
        items, truncated = core_paged(ctx.core, "/api/sales/requests", ctx.user.token)
        matches = []
        for it in items:
            if it["code"] == args.exclude_code or it["status"] not in OPEN_STATUSES:
                continue
            c = it.get("initial_contact") or {}
            reasons = []
            if phones and _digits(c.get("phone")) in phones:
                reasons.append("SAME_PHONE")
            if emails and str(c.get("email") or "").strip().casefold() in emails:
                reasons.append("SAME_EMAIL")
            if customer and it.get("customer_code") == customer:
                reasons.append("SAME_CUSTOMER")
            if reasons:
                matches.append({"code": it["code"], "status": it["status"], "service_type": it["service_type"],
                                "created_at": it["created_at"], "reasons": reasons})
        return {"matches": matches[:10], "checked": len(items), "truncated": truncated,
                "rule": "Yêu cầu NEW/CLARIFYING/QUOTING cùng số điện thoại, email hoặc mã khách hàng",
                "sources": ["GET /api/sales/requests"]}

    def extract(ctx: ToolContext, args: ContentArgs) -> dict:
        current = current_of(ctx)
        output, versions = intake.call_model(ctx.conn, gateway=ctx.gateway, user=ctx.user, message=message,
                                             current=current, now=ctx.now, feature=FEATURE)
        checked = intake.validate_output(message, output, current, ctx.now)
        checked = {**checked, "extracted": {k: v.model_dump() for k, v in checked["extracted"].items()}}
        return _mask({"checked": checked, "versions": versions,
                      "model": {"clarification_questions": output.clarification_questions,
                                "handoff_summary": output.handoff_summary}})

    def check_required(ctx: ToolContext, _: NoArgs) -> dict:
        """Kiểm lại bằng rule: trường bắt buộc theo dịch vụ và giá trị hợp lệ theo schema của core."""
        checked = state_of(ctx.conn, ctx.trace_code)["extract_request"]["checked"]
        service = checked["service_type"]
        fields = checked["extracted"]
        invalid = sorted(k for k, v in fields.items() if not intake._valid_service_value(k, v["value"]))
        missing = intake.required_missing(service, fields)
        return {"service_type": service, "required": list(intake.REQUIRED_FIELDS.get(service, ())),
                "missing_fields": missing, "invalid_fields": invalid,
                "conflicting_fields": checked["conflicting_fields"],
                "complete": service != "UNKNOWN" and not missing and not invalid and not checked["conflicting_fields"]}

    def lookup_policy(ctx: ToolContext, args: PolicyArgs) -> dict:
        """Tra quy trình tiếp nhận bằng tool của Section 2; không có chỉ mục thì lấy tài liệu theo mã."""
        label = intake.SERVICE_TYPE_LABELS.get(args.service_type, "")
        query = f"Quy trình tiếp nhận yêu cầu {label.lower()}, thông tin bắt buộc và làm rõ với khách"
        try:
            found = tra_cuu_quy_dinh(ctx, TraCuuQuyDinhIn(query=query, doc_types=["POL", "SOP"], top_k=3))
            if found["items"]:
                return {"mode": "OKA_TOOL", "citations": found["citations"],
                        "items": [{k: i[k] for k in ("doc_code", "title", "version", "section_title")}
                                  for i in found["items"]], "sources": found["sources"]}
        except Exception:  # chỉ mục chưa sẵn sàng: dùng tra cứu theo mã
            pass
        docs = [d for d in (find_document(c, ctx.user.roles) for c in POLICY_DOCS) if d]
        return {"mode": "BY_CODE", "citations": [doc_cite(d) for d in docs],
                "items": [{"doc_code": d["code"], "title": d["title"], "version": d["version"],
                           "section_title": None} for d in docs],
                "sources": [f"business_documents/{d['code']}" for d in docs]}

    def prepare(ctx: ToolContext, _: NoArgs) -> dict:
        st = state_of(ctx.conn, ctx.trace_code)
        checked = dict(st["extract_request"]["checked"])
        checked["extracted"] = {k: intake.ExtractedValue(**v) for k, v in checked["extracted"].items()}
        model = SimpleNamespace(**st["extract_request"]["model"])
        return {"review": _mask(intake.prepare_review(model, checked, request_code))}

    def save(ctx: ToolContext, _: NoArgs) -> dict:
        st = state_of(ctx.conn, ctx.trace_code)
        saved = intake.save_review(
            ctx.conn, user=ctx.user, message=message, contact=contact, current=st.get("get_request", {}).get("request"),
            request_code=request_code, review=st["prepare_questions"]["review"],
            versions=st["extract_request"]["versions"], settings=ctx.settings, now=ctx.now, feature=FEATURE,
            subject_ref=request_code or ctx.subject_ref.split("#")[0])
        action = saved["pending_action"]
        return {"result_code": saved["result"]["code"],
                "pending_action_code": action["code"] if action else None,
                "pending_action": {"method": action["method"], "path": action["path"]} if action else None}

    return [
        Tool("get_request", "Lấy yêu cầu hiện có trên core", RequestArgs, ROLES, "READ", get_request),
        Tool("find_similar_requests", "Tìm yêu cầu đang mở cùng số điện thoại, email hoặc khách hàng", SimilarArgs,
             ROLES, "READ", find_similar, timeout_s=10),
        Tool("extract_request", "Chuẩn hóa, phân loại, trích xuất (model AI1) và kiểm nguồn trích dẫn", ContentArgs,
             ROLES, "READ", extract, timeout_s=20, retryable=False),
        Tool("check_required", "Kiểm trường bắt buộc và giá trị theo schema của core (rule)", NoArgs, ROLES, "READ",
             check_required),
        Tool("lookup_policy", "Tra SOP/POL tiếp nhận yêu cầu (tool tra_cuu_quy_dinh của Section 2)", PolicyArgs,
             ROLES, "READ", lookup_policy, timeout_s=10),
        Tool("prepare_questions", "Câu hỏi làm rõ và tóm tắt bàn giao (SRI-05)", NoArgs, ROLES, "READ", prepare),
        Tool("save_draft", "Lưu bản nháp và đề xuất ghi chờ SAL xác nhận", NoArgs, ROLES, "PROPOSE_WRITE", save,
             retryable=False),
    ]


GOAL = ("Chuẩn bị hồ sơ yêu cầu dịch vụ cho SAL review: kiểm tra trùng, phân tích nội dung, kiểm trường bắt buộc, "
        "tra quy trình, soạn câu hỏi làm rõ rồi lưu bản nháp chờ SAL xác nhận.")
# Model thấy danh mục này khi chọn bước. Điều kiện trước ở đây chỉ để model hiểu; code vẫn kiểm lại (_candidates).
HINTS = {
    "get_request": ToolHint("Lấy yêu cầu hiện có trên core", ("request_code",),
                            "Chỉ khi có mã yêu cầu sẵn; chạy đầu tiên."),
    "find_similar_requests": ToolHint("Tìm yêu cầu đang mở cùng số điện thoại, email hoặc khách hàng", ("exclude_code",),
                                      "Sau get_request nếu có mã yêu cầu. Phải chạy trước khi phân tích nội dung. "
                                      "exclude_code là mã yêu cầu có sẵn, null nếu không có."),
    "extract_request": ToolHint("Chuẩn hóa, phân loại, trích xuất nội dung khách gửi (model)", ("content_ref",),
                                "Sau find_similar_requests, khi không có yêu cầu trùng đang mở hoặc SAL đã chọn bỏ qua."),
    "check_required": ToolHint("Kiểm trường bắt buộc và giá trị theo schema (rule)", (), "Sau extract_request."),
    "lookup_policy": ToolHint("Tra SOP/POL tiếp nhận yêu cầu theo loại dịch vụ", ("service_type",),
                              "Sau extract_request (cần loai_dich_vu)."),
    "prepare_questions": ToolHint("Soạn câu hỏi làm rõ và tóm tắt bàn giao", (), "Sau check_required."),
    "save_draft": ToolHint("Lưu bản nháp và đề xuất ghi chờ SAL xác nhận", (),
                           "Sau check_required, lookup_policy và prepare_questions. Là bước cuối trước FINISH."),
}


def _done(s: AgentState) -> set[str]:
    return {h["tool"] for h in s.history if h["outcome"] in ("OK", "SKIPPED")}


def _service_of(s: AgentState) -> str:
    check = s.last("check_required")
    if check:
        return check["service_type"]
    extract = s.last("extract_request")
    return ((extract or {}).get("checked") or {}).get("service_type") or "UNKNOWN"


def _planner(request_code: str | None, content_ref: str, ignore_duplicates: bool, **llm) -> LLMPlanner:
    """Code tính các bước hợp lệ và điểm dừng bắt buộc; model (nếu có `gateway`) chọn khi có hơn một bước hợp lệ."""

    def forced(s: AgentState) -> Stop | None:
        found = s.last("find_similar_requests")
        # Luật: có yêu cầu tương tự đang mở thì dừng trước khi phân tích; SAL chọn tiếp tục thì không hỏi lại.
        if found and found["matches"] and not ignore_duplicates and not s.last("extract_request"):
            return Stop("NEED_USER", "Có yêu cầu tương tự đang mở. SAL xem trước rồi chọn gộp hoặc tiếp tục.",
                        {"stage": "DUPLICATE_REVIEW"})
        return None

    def candidates(s: AgentState) -> list[Step | Stop]:
        """Thứ tự trong danh sách là thứ tự mặc định (dùng khi model không chọn được)."""
        done = _done(s)
        if request_code and "get_request" not in done:
            return [Step("get_request", {"request_code": request_code})]
        if "find_similar_requests" not in done:  # kiểm tra trùng luôn trước khi phân tích
            return [Step("find_similar_requests", {"exclude_code": request_code})]
        if "extract_request" not in done:
            return [Step("extract_request", {"content_ref": content_ref})]
        options: list[Step | Stop] = []
        if "check_required" not in done:
            options.append(Step("check_required", {}))
        if "lookup_policy" not in done:
            options.append(Step("lookup_policy", {"service_type": _service_of(s)}))
        if "check_required" in done and "prepare_questions" not in done:
            options.append(Step("prepare_questions", {}))
        if options:
            return options
        if "save_draft" not in done:  # ghi nháp chỉ sau khi đã kiểm, tra quy trình và soạn câu hỏi
            return [Step("save_draft", {})]
        return [Stop("NEED_USER", "Đã chuẩn bị bản nháp. SAL kiểm tra, sửa và xác nhận.", {"stage": "SAL_REVIEW"})]

    def facts(s: AgentState) -> dict:
        found, check = s.last("find_similar_requests"), s.last("check_required")
        return {"ma_yeu_cau_co_san": request_code, "content_ref": content_ref,
                "cac_buoc_da_xong": [t for t in TOOL_ORDER if t in _done(s)],
                "so_yeu_cau_trung_dang_mo": len(found["matches"]) if found else None,
                "sal_da_chon_bo_qua_trung": ignore_duplicates,
                "loai_dich_vu": _service_of(s) if s.last("extract_request") else None,
                "so_truong_con_thieu": len(check["missing_fields"]) if check else None,
                "du_truong_bat_buoc": check["complete"] if check else None}

    return LLMPlanner(feature=FEATURE, goal=GOAL, hints=HINTS, candidates=candidates, facts=facts, forced=forced, **llm)


def fake_plan(call) -> dict:
    """Provider offline: đề xuất bước theo thứ tự mặc định, đủ cho dev và test."""
    f = json.loads(call.untrusted["du_kien"])
    done = set(f["cac_buoc_da_xong"])

    def pick(tool, **args):
        return {"tool": tool, "args": [{"name": k, "value": v} for k, v in args.items()],
                "reason": "Theo thứ tự mặc định (provider giả lập)."}

    if f["ma_yeu_cau_co_san"] and "get_request" not in done:
        return pick("get_request", request_code=f["ma_yeu_cau_co_san"])
    if "find_similar_requests" not in done:
        return pick("find_similar_requests", exclude_code=f["ma_yeu_cau_co_san"])
    if "extract_request" not in done:
        return pick("extract_request", content_ref=f["content_ref"])
    if "check_required" not in done:
        return pick("check_required")
    if "lookup_policy" not in done:
        return pick("lookup_policy", service_type=f["loai_dich_vu"])
    for tool in ("prepare_questions", "save_draft"):
        if tool not in done:
            return pick(tool)
    return pick(FINISH)


def analyze(conn, *, core, gateway: LLMGateway, user: AIUser, message: str, contact: dict,
            request_code: str | None, ignore_duplicates: bool, settings, now: datetime, on_event=None) -> dict:
    intake.validate_input(message, contact)
    subject = subject_of(message, contact, request_code)
    content_ref = subject.split("#")[1]
    runner = AgentRunner(FEATURE, _tools(message, contact, request_code),
                         max_steps=features.WAA01_REQUEST_COMPLETION.max_agent_steps or settings.max_agent_steps,
                         max_retries=settings.max_tool_retries)
    # Model chọn bước khi có hơn một bước hợp lệ (AI_AGENT_PLANNER=LLM); CODE thì chạy thứ tự mặc định.
    llm = {"gateway": gateway, "conn": conn, "user": user, "now": now} \
        if settings.agent_planner == "LLM" and gateway is not None else {}
    trace = runner.run(conn, core=core, user=user, subject_ref=subject,
                       policy=_planner(request_code, content_ref, ignore_duplicates, **llm), now=now,
                       settings=settings, gateway=gateway, on_event=on_event)
    st = state_of(conn, trace["code"])
    done = [t for t in TOOL_ORDER if t in st]
    if trace["status"] != "NEED_USER":
        raise Conflict("Agent dừng giữa chừng. Tiến độ đã lưu; gửi lại để chạy tiếp, hoặc tiếp tục thủ công.",
                       code="AGENT_INCOMPLETE",
                       details={"trace_code": trace["code"], "status": trace["status"],
                                "reason": trace["stop_reason"], "completed_steps": done})
    similar = st.get("find_similar_requests", {}).get("matches", [])
    out = {"trace_code": trace["code"], "completed_steps": done, "similar_requests": similar,
           "request": intake.request_info(st.get("get_request", {}).get("request")), "original_text": message,
           "links": {"request": screen("request", request_code)} if request_code else {}}
    if "save_draft" not in st:
        return {**out, "stage": "DUPLICATE_REVIEW", "result": None, "pending_action": None,
                "policy": None, "check": None, "trace": trace}
    saved = st["save_draft"]
    result = store.get_result(conn, saved["result_code"])
    action = pending.get(conn, saved["pending_action_code"]) if saved["pending_action_code"] else None
    return {**out, "stage": "SAL_REVIEW", "result": result, "pending_action": action,
            "policy": st["lookup_policy"], "check": st["check_required"], "trace": trace}


def fake_handler(call) -> dict:
    if call.output_model is NextStepChoice:
        return fake_plan(call)
    return intake.fake_handler(call)
