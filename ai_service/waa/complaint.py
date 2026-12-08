"""WAA-03: Agent tiếp nhận và phân luồng khiếu nại.

Luồng: nhận nội dung khiếu nại → lấy hồ sơ liên quan (nếu có mã) → trích dữ kiện → phân loại và phân luồng
bằng rule → dựng mốc thời gian từ hồ sơ → tra tài liệu → soạn phản hồi nháp → người tiếp nhận quyết định.

- Core không có bảng khiếu nại: người dùng dán nội dung nhận từ điện thoại, email hoặc website, kèm mã hồ sơ
  nếu có. Hồ sơ đọc bằng token người dùng; không có quyền thì ghi rõ và vẫn phân luồng được.
- Chủ đề, mức khẩn, bộ phận nhận việc và cờ bắt buộc MGR review tính bằng rule (code). Model chỉ trích dữ kiện
  kèm đoạn nguồn và chỉ được nâng mức, không hạ mức.
- Cảm xúc hoặc ngôn ngữ công kích chỉ dùng để gợi ý giọng phản hồi; không đổi mức khẩn, bộ phận hay kết luận
  khách đúng/sai.
- Khiếu nại về bồi thường, pháp lý hoặc dữ liệu cá nhân luôn cần MGR review.
- Phản hồi là bản nháp, hệ thống không tự gửi. Bộ lọc chặn cam kết, số tiền và số liệu không có nguồn.
"""

from __future__ import annotations

import re
import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from .. import features, store
from ..agent.runtime import AgentRunner, ScriptedPolicy, Step, Stop, Tool, ToolContext
from ..auth import AIUser
from ..core_client import core_path
from ..errors import AIUnavailable, Conflict, CoreError
from ..llm import LLMGateway, ProviderCall
from .common import OutOfScope, core_read, doc_cite, find_document, has_commitment, numbers_grounded, rule_cite, \
    screen, srs

FEATURE = features.WAA03_COMPLAINT_TRIAGE.name
RULE_VERSION = "waa03-rules-v1"
PROMPT_VERSION = "waa03-complaint-v1"
ROLES = features.WAA03_COMPLAINT_TRIAGE.roles

Topic = Literal["DELAY", "DAMAGE_LOSS", "VEHICLE", "WAREHOUSE", "BILLING", "SERVICE_QUALITY", "PRIVACY", "OTHER"]
TOPIC_LABELS = {
    "DELAY": "chậm hoặc trễ hẹn", "DAMAGE_LOSS": "hàng hư hỏng hoặc thất lạc", "VEHICLE": "xe thuê",
    "WAREHOUSE": "hàng gửi kho", "BILLING": "thanh toán, công nợ hoặc phụ phí",
    "SERVICE_QUALITY": "thái độ hoặc chất lượng phục vụ", "PRIVACY": "dữ liệu cá nhân", "OTHER": "nội dung khác",
}
DEPARTMENT_LABELS = {"DSP": "Điều phối", "WHS": "Kho", "FIN": "Tài chính", "SAL": "Kinh doanh", "MGR": "Quản lý"}
SERVICE_BY_PREFIX = {"TRP": "TRANSPORT", "RNT": "RENTAL", "LOT": "WAREHOUSE"}

# Rule từ khóa (cả có dấu và không dấu). Process Owner cần chốt danh sách này.
TOPIC_KEYWORDS: dict[str, re.Pattern] = {
    "PRIVACY": re.compile(r"(?:d[ữu] li[ệe]u|th[ôo]ng tin) c[áa] nh[âa]n|"
                          r"\bl[ộo] (?:th[ôo]ng tin|s[ốo] đi[ệe]n tho[ạa]i|so dien thoai|sđt|đ[ịi]a ch[ỉi]|dia chi)|"
                          r"r[òo] r[ỉi]|\bcccd\b|\bcmnd\b|tiết lộ", re.I),
    "DAMAGE_LOSS": re.compile(r"h[ưu] h[ỏo]ng|\bvỡ\b|\bbể\b|\bmóp\b|\bướt\b|\brách\b|m[ấa]t h[àa]ng|"
                              r"th[ấa]t l[ạa]c|thi[ếe]u (?:\d+ )?(?:hàng|kiện|thùng)|m[ấa]t \d+ (?:kiện|thùng)", re.I),
    "BILLING": re.compile(r"h[óo]a đ[ơo]n|thu (?:tiền )?(?:sai|thừa|hai lần|trùng)|tính (?:sai|thừa) tiền|phụ phí|"
                          r"công nợ|chuyển khoản|trả tiền|thanh toán|đòi tiền|tiền cọc", re.I),
    "VEHICLE": re.compile(r"xe thuê|thuê xe|xe (?:bị )?hỏng|xe cũ|không đúng loại xe|xe (?:bẩn|dơ)|bàn giao xe", re.I),
    "WAREHOUSE": re.compile(r"\bkho\b|lưu kho|gửi kho|phiếu (?:nhập|xuất)|tồn kho|xuất kho|nhập kho", re.I),
    "DELAY": re.compile(r"\btrễ\b|\bchậm\b|đến muộn|\bmuộn\b|quá hẹn|lỡ hẹn|không đến|chờ (?:mãi|cả)", re.I),
    "SERVICE_QUALITY": re.compile(r"thái độ|thô lỗ|cáu gắt|không (?:ai )?nghe máy|không (?:ai )?trả lời|tài xế|nhân viên|"
                                  r"phục vụ|tư vấn sai", re.I),
}
TOPIC_ORDER = ["PRIVACY", "DAMAGE_LOSS", "BILLING", "VEHICLE", "WAREHOUSE", "DELAY", "SERVICE_QUALITY"]

MGR_FLAGS: dict[str, re.Pattern] = {
    "COMPENSATION": re.compile(r"bồi thường|đền bù|hoàn (?:tiền|lại tiền)|thiệt hại|đòi (?:lại )?tiền", re.I),
    "LEGAL": re.compile(r"\bkiện\b|khởi kiện|luật sư|tòa án|toà án|công an|pháp lý|vi phạm hợp đồng|"
                        r"báo chí|truyền thông|bóc phốt", re.I),
    "PERSONAL_DATA": TOPIC_KEYWORDS["PRIVACY"],
}
URGENT_WORDS = re.compile(r"tai n[ạa]n|b[ịi] th[ưu][ơo]ng|\bcháy\b|cấp cứu|khẩn|gấp|ngay lập tức|ngay bây giờ|"
                          r"hôm nay", re.I)
# Chỉ để gợi ý giọng phản hồi; không dùng cho bất kỳ quyết định nào.
ABUSIVE_WORDS = re.compile(r"lừa đảo|mất dạy|vô học|\bngu\b|khốn nạn|đồ tồi|\bláo\b|\bcút\b|đồ chó", re.I)
NEGATIVE_WORDS = re.compile(r"bức xúc|thất vọng|tức|không chấp nhận|quá tệ|tệ hại|bực|phẫn nộ|vô trách nhiệm", re.I)
ACTIVE_OPERATION = {"ASSIGNED", "PICKED_UP", "IN_TRANSIT", "RESERVED", "HANDED_OVER", "WAITING_RECEIPT",
                    "IN_STORAGE", "CONFIRMED", "IN_PROGRESS"}


def keyword_topics(text: str) -> list[str]:
    return [t for t in TOPIC_ORDER if TOPIC_KEYWORDS[t].search(text or "")]


def mgr_flags(text: str) -> list[str]:
    return [f for f, rx in MGR_FLAGS.items() if rx.search(text or "")]


def sentiment(text: str) -> str:
    if ABUSIVE_WORDS.search(text or ""):
        return "ABUSIVE"
    if NEGATIVE_WORDS.search(text or "") or text.count("!") >= 2:
        return "NEGATIVE"
    return "NEUTRAL"


# ---------- Trích dữ kiện (model) ----------


class Fact(BaseModel):
    model_config = ConfigDict(extra="forbid")
    summary: str = Field(max_length=200)
    source_text: str = Field(max_length=300)


class ComplaintFacts(BaseModel):
    model_config = ConfigDict(extra="forbid")
    topic: Topic
    facts: list[Fact] = Field(max_length=10)
    requests_compensation: bool = False
    mentions_legal_action: bool = False
    mentions_personal_data: bool = False
    mentions_safety: bool = False


class Reply(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reply: str = Field(max_length=800)


def ground_facts(text: str, out: ComplaintFacts) -> dict:
    """Chỉ giữ dữ kiện có đoạn nguồn nguyên văn trong nội dung khiếu nại."""
    facts = [f.model_dump() for f in out.facts if f.source_text.strip() and f.source_text in text]
    return {"topic": out.topic, "facts": facts, "dropped_facts": len(out.facts) - len(facts),
            "requests_compensation": out.requests_compensation, "mentions_legal_action": out.mentions_legal_action,
            "mentions_personal_data": out.mentions_personal_data, "mentions_safety": out.mentions_safety}


def rule_facts(text: str) -> dict:
    """Dự phòng khi model lỗi: mỗi câu có từ khóa là một dữ kiện, nguồn là chính câu đó."""
    topics = keyword_topics(text)
    sentences = [s.strip() for s in re.split(r"(?<=[.!?\n])\s+", text) if s.strip()]
    facts = [{"summary": s[:200], "source_text": s[:300]} for s in sentences
             if keyword_topics(s) or mgr_flags(s)][:10]
    flags = mgr_flags(text)
    return {"topic": topics[0] if topics else "OTHER", "facts": facts, "dropped_facts": 0,
            "requests_compensation": "COMPENSATION" in flags, "mentions_legal_action": "LEGAL" in flags,
            "mentions_personal_data": "PERSONAL_DATA" in flags,
            "mentions_safety": bool(re.search(r"tai n[ạa]n|b[ịi] th[ưu][ơo]ng|\bcháy\b", text, re.I))}


# ---------- Phân luồng bằng rule ----------


def service_of(record: dict | None, related_code: str | None, text: str) -> str | None:
    if record and record.get("service_type"):
        return record["service_type"]
    prefix = (related_code or "")[:3]
    if prefix in SERVICE_BY_PREFIX:
        return SERVICE_BY_PREFIX[prefix]
    if TOPIC_KEYWORDS["VEHICLE"].search(text):
        return "RENTAL"
    if TOPIC_KEYWORDS["WAREHOUSE"].search(text):
        return "WAREHOUSE"
    return None


def department_for(topic: str, service: str | None) -> str:
    if topic == "PRIVACY":
        return "MGR"
    if topic == "BILLING":
        return "FIN"
    if topic in ("WAREHOUSE",) or (topic == "DAMAGE_LOSS" and service == "WAREHOUSE"):
        return "WHS"
    if topic in ("DELAY", "DAMAGE_LOSS", "VEHICLE"):
        return "DSP"
    return "SAL"


def assess(text: str, facts: dict, record: dict | None, related_code: str | None) -> dict:
    """Chủ đề, dịch vụ, mức khẩn, bộ phận, cờ MGR review. Hoàn toàn bằng code; model chỉ được nâng mức."""
    kw = keyword_topics(text)
    topics = list(dict.fromkeys(kw + [facts["topic"]]))
    if len(topics) > 1 and "OTHER" in topics:
        topics.remove("OTHER")
    topic = next((t for t in TOPIC_ORDER if t in topics), "OTHER")
    service = service_of(record, related_code, text)

    flags = set(mgr_flags(text))
    if facts.get("requests_compensation"):
        flags.add("COMPENSATION")
    if facts.get("mentions_legal_action"):
        flags.add("LEGAL")
    if facts.get("mentions_personal_data"):
        flags.add("PERSONAL_DATA")
    if "PRIVACY" in topics:
        flags.add("PERSONAL_DATA")

    reasons = []
    op_status = ((record or {}).get("operational_record") or {}).get("status") or (record or {}).get("status")
    ongoing = op_status in ACTIVE_OPERATION
    safety = facts.get("mentions_safety") or bool(re.search(r"tai n[ạa]n|b[ịi] th[ưu][ơo]ng|\bcháy\b", text, re.I))
    if safety:
        reasons.append("SAFETY")
    if "LEGAL" in flags:
        reasons.append("LEGAL_THREAT")
    if "PERSONAL_DATA" in flags:
        reasons.append("PERSONAL_DATA")
    if re.search(r"m[ấa]t h[àa]ng|th[ấa]t l[ạa]c|m[ấa]t \d+ (?:kiện|thùng)", text, re.I):
        reasons.append("CARGO_LOSS")
    if URGENT_WORDS.search(text) and ongoing:
        reasons.append("ONGOING_OPERATION_TIME_CRITICAL")
    if reasons:
        urgency = "URGENT"
    elif flags or set(topics) & {"DAMAGE_LOSS", "BILLING", "DELAY"}:
        urgency = "HIGH"
    else:
        urgency = "NORMAL"

    department = department_for(topic, service)
    mgr_review = bool(flags) or urgency == "URGENT"
    route = [department] + (["MGR"] if mgr_review and department != "MGR" else [])
    mood = sentiment(text)
    return {
        "topic": topic, "topic_label": TOPIC_LABELS[topic], "all_topics": topics, "keyword_topics": kw,
        "service_type": service, "urgency": urgency, "urgency_reasons": reasons,
        "department": department, "department_label": DEPARTMENT_LABELS[department], "route_to": route,
        "mgr_review_required": mgr_review, "mgr_review_reasons": sorted(flags),
        "sentiment": mood, "tone_note": _tone_note(mood), "rule_version": RULE_VERSION,
        "checklist": _checklist(department, topic, mgr_review, sorted(flags), related_code, record),
    }


def _tone_note(mood: str) -> str:
    base = "Cảm xúc của khách không dùng để kết luận khách đúng hay sai."
    if mood == "ABUSIVE":
        return base + " Khách dùng lời lẽ nặng: giữ phản hồi lịch sự, không đáp trả, ghi nhận nội dung chính."
    if mood == "NEGATIVE":
        return base + " Khách đang bức xúc: ghi nhận cảm nhận, nêu rõ bước kiểm tra tiếp theo."
    return base


def _rule(code: str, text: str) -> dict:
    return rule_cite(RULE_VERSION + " (chờ Process Owner chốt)", code, text)


def _step(text: str, owner: str, required: bool, cites: list[dict], screen_kind: str | None = None,
          ref: str | None = None) -> dict:
    return {"step": text, "owner": owner, "required": required, "cites": cites,
            "screen": screen(screen_kind, ref) if screen_kind else None}


SCREEN_BY_PREFIX = {"ORD": "order", "REQ": "request", "TRP": "trip", "RNT": "rental", "LOT": "lot"}


def _checklist(department: str, topic: str, mgr_review: bool, flags: list[str], related_code: str | None,
               record: dict | None) -> list[dict]:
    steps = []
    kind = SCREEN_BY_PREFIX.get((related_code or "")[:3])
    if not related_code or record is None:
        steps.append(_step("Xác định đơn, chuyến, hồ sơ thuê hoặc lô kho mà khách khiếu nại để kiểm tra dữ liệu.",
                           "SAL", True, [_rule("IDENTIFY_RECORD", "Phân luồng dựa trên hồ sơ có thật trên hệ thống.")]))
    if mgr_review:
        why = ", ".join(flags) or "khẩn cấp"
        steps.append(_step(f"Chuyển MGR review trước khi trả lời khách ({why}).", department, True,
                           [_rule("MGR_REVIEW", "Khiếu nại bồi thường, pháp lý hoặc dữ liệu cá nhân luôn cần MGR "
                                               "review (WAA-03).")]))
    steps.append(_step(f"{DEPARTMENT_LABELS[department]} kiểm tra dữ liệu trên hồ sơ và ghi kết quả kiểm tra.",
                       department, True, [_rule("ROUTE", f"Chủ đề {TOPIC_LABELS[topic]} chuyển {department}.")],
                       kind, related_code))
    if topic == "BILLING":
        steps.append(_step("Đối chiếu khoản thu, phụ phí và số dư của đơn; khoản thu sai xử lý bằng đảo bút toán.",
                           "FIN", True, [srs("BR-13"), srs("BR-14")], "payment", related_code))
    if topic == "DAMAGE_LOSS":
        steps.append(_step("Thu thập biên bản, ảnh và chứng từ giao nhận làm bằng chứng tình trạng hàng.",
                           department, True, [_rule("EVIDENCE", "Hư hỏng hoặc mất hàng cần bằng chứng.")]))
    if "COMPENSATION" in flags:
        steps.append(_step("MGR quyết định hướng xử lý yêu cầu bồi thường. AI không tính số tiền và không kết luận "
                           "trách nhiệm. Khoản điều chỉnh nếu có đi theo quy trình phụ phí hoặc đảo bút toán.", "MGR",
                           True, [srs("BR-13"), srs("BR-14")], "charge", related_code))
    steps.append(_step("Duyệt phản hồi nháp rồi gửi khách qua kênh hiện hành. Hệ thống không tự gửi.", department,
                       True, [_rule("NO_AUTO_SEND", "AI chỉ soạn nháp; người có quyền gửi.")]))
    return steps


# ---------- Mốc thời gian (code) ----------


def timeline(record: dict | None, related_code: str | None) -> list[dict]:
    """Mốc lấy nguyên từ hồ sơ trên core; không suy đoán thời điểm."""
    if not record:
        return []
    src = f"GET {related_code}"
    out = []

    def add(at, event):
        if at:
            out.append({"at": at, "event": event, "source": src})

    add(record.get("created_at"), "Tạo hồ sơ")
    for m in record.get("milestones", []):
        add(m.get("actual_at") or m.get("recorded_at"), f"Mốc {m.get('milestone')}")
    for inc in record.get("incidents", []):
        add(inc.get("occurred_at"), f"Sự cố {inc.get('code')} ({inc.get('incident_type')}, {inc.get('status')})")
    for p in record.get("payments", []):
        add(p.get("occurred_at"), f"Khoản thu {p.get('code')}" + (" (đảo)" if p.get("reversal_of") else ""))
    for c in record.get("charges", []):
        add(c.get("created_at"), f"Phụ phí {c.get('code')} ({c.get('status')})")
    op = record.get("operational_record") or {}
    if op.get("code"):
        add(op.get("updated_at"), f"Hồ sơ vận hành {op['code']} đang {op.get('status')}")
    return sorted(out, key=lambda e: e["at"])


# ---------- Phản hồi nháp ----------

MONEY_RE = re.compile(r"\d[\d.,]*\s*(?:đ\b|đồng|vnd|vnđ|k\b|nghìn|ngàn|triệu|tr\b)|(?:đ|vnd)\s*\d", re.I)


def template_reply(assessment: dict, related_code: str | None) -> str:
    ref = f" liên quan đến {related_code}" if related_code else ""
    return (f"Kính gửi Quý khách, chúng tôi đã nhận được phản ánh của Quý khách{ref} về {assessment['topic_label']}. "
            f"Bộ phận {assessment['department_label']} đang kiểm tra thông tin và sẽ liên hệ lại Quý khách để "
            "trao đổi kết quả kiểm tra.")


def reply_is_safe(reply: str, text: str, related_code: str | None) -> bool:
    """Không cam kết, không nêu số tiền, mọi con số phải có trong nội dung khách gửi hoặc mã hồ sơ."""
    allowed = set(re.findall(r"\d[\d.,]*", text)) | set(re.findall(r"\d+", related_code or ""))
    return not has_commitment(reply) and not MONEY_RE.search(reply) and numbers_grounded(reply, allowed)


# ---------- Tool ----------


class RecordArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    related_code: str = Field(pattern=r"^(ORD|REQ|TRP|RNT|LOT)-\d{6}$")


class TextArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(min_length=10, max_length=3000)


class NoArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")


RECORD_PATHS = {"ORD": "/api/sales/orders/{}", "REQ": "/api/sales/requests/{}", "TRP": "/api/trips/{}",
                "RNT": "/api/rentals/{}", "LOT": "/api/warehouse/lots/{}"}
# Hồ sơ chỉ giữ các trường cần để phân luồng; bỏ thông tin liên hệ và người thực hiện.
DROP_KEYS = {"contact", "contact_json", "customer_snapshot", "customer_snapshot_json", "driver", "person_name",
             "handler_name", "handed_over_by", "receiver_name", "returned_by", "phone", "email"}


def _minimize(value):
    if isinstance(value, dict):
        return {k: _minimize(v) for k, v in value.items() if k not in DROP_KEYS}
    if isinstance(value, list):
        return [_minimize(v) for v in value]
    return value


def _get_record(ctx: ToolContext, args: RecordArgs) -> dict:
    path = core_path(RECORD_PATHS[args.related_code[:3]], args.related_code)
    try:
        record = core_read(ctx.core, path, ctx.user.token)
    except OutOfScope:
        return {"record": None, "record_status": "OUT_OF_SCOPE", "sources": []}
    except CoreError as exc:
        if exc.status_code == 404:
            return {"record": None, "record_status": "NOT_FOUND", "sources": []}
        raise
    return {"record": _minimize(record), "record_status": "OK", "sources": [f"GET {path}"]}


def _extract(ctx: ToolContext, args: TextArgs) -> dict:
    try:
        llm = ctx.gateway.generate(
            ctx.conn, user=ctx.user, feature=FEATURE, prompt_version=PROMPT_VERSION,
            task=("Trích dữ kiện từ nội dung khiếu nại của khách hàng một công ty vận tải và kho vận. Mỗi dữ kiện phải "
                  "có source_text là đoạn trích nguyên văn. Chỉ ghi điều khách nói, không kết luận khách đúng hay "
                  "sai, không suy đoán nguyên nhân. Chọn topic phù hợp nhất. Đánh dấu nếu khách đòi bồi thường hoặc "
                  "hoàn tiền, nhắc tới kiện tụng/cơ quan chức năng/báo chí, nhắc tới dữ liệu cá nhân bị lộ, hoặc "
                  "có người bị thương."),
            untrusted={"noi_dung_khieu_nai": args.text}, output_model=ComplaintFacts, now=ctx.now)
    except AIUnavailable as exc:
        return {"mode": "RULE", "ai_error": exc.details.get("reason"), "facts": rule_facts(args.text)}
    return {"mode": "AI", "facts": ground_facts(args.text, llm.output), "versions": llm.versions}


def _assess(ctx: ToolContext, args: TextArgs) -> dict:
    st = state_of(ctx.conn, ctx.trace_code)
    return {"assessment": assess(args.text, st["facts"], st.get("record"), st.get("related_code"))}


# Tài liệu tra theo chủ đề và dịch vụ. Chưa có chính sách khiếu nại riêng nên chỉ dẫn tới chính sách liên quan.
DOCS_BY_TOPIC = {
    "DELAY": ["POL-TRN-001", "SOP-TRN-001"], "VEHICLE": ["POL-RNT-001", "SOP-RNT-001"],
    "DAMAGE_LOSS": ["POL-COM-003", "TPL-TRN-001"], "WAREHOUSE": ["POL-WHS-001"],
    "BILLING": ["POL-PAY-001", "TPL-PAY-001"], "SERVICE_QUALITY": ["POL-SAL-001", "SOP-SAL-001"],
    "PRIVACY": ["POL-PUB-001", "POL-COM-002"], "OTHER": ["POL-SAL-001", "SOP-SAL-001"],
}
DOCS_BY_SERVICE = {"TRANSPORT": ["POL-TRN-001"], "RENTAL": ["POL-RNT-001"], "WAREHOUSE": ["POL-WHS-001"]}


def document_codes(assessment: dict) -> list[str]:
    codes = list(DOCS_BY_TOPIC[assessment["topic"]])
    codes += DOCS_BY_SERVICE.get(assessment["service_type"] or "", [])
    if "COMPENSATION" in assessment["mgr_review_reasons"]:
        codes.append("POL-SAL-002")
    return list(dict.fromkeys(codes))


def _documents(ctx: ToolContext, _: NoArgs) -> dict:
    st = state_of(ctx.conn, ctx.trace_code)
    codes = document_codes(st["assessment"])
    docs = [d for d in (find_document(c, ctx.user.roles) for c in codes) if d]
    found = {d["code"] for d in docs}
    return {"documents": [doc_cite(d) for d in docs], "missing_documents": [c for c in codes if c not in found],
            "policy_gap": "Chưa có quy trình xử lý khiếu nại được Process Owner duyệt trong business_documents/. "
                          "Rule phân luồng waa03-rules-v1 cần Process Owner chốt.",
            "sources": [f"business_documents/{d['code']}" for d in docs]}


def _draft(ctx: ToolContext, args: TextArgs) -> dict:
    st = state_of(ctx.conn, ctx.trace_code)
    a, facts, related = st["assessment"], st["facts"], st.get("related_code")
    fallback = template_reply(a, related)
    facts_text = "\n".join(f"- {f['summary']}" for f in facts["facts"]) or "- Không có"
    try:
        llm = ctx.gateway.generate(
            ctx.conn, user=ctx.user, feature=FEATURE, prompt_version=PROMPT_VERSION,
            task=(f"Soạn phản hồi nháp gửi khách về khiếu nại chủ đề {a['topic_label']}, tối đa 4 câu, giọng trung "
                  f"tính và lịch sự. Bộ phận tiếp nhận: {a['department_label']}. {a['tone_note']} Không nhận lỗi, "
                  "không kết luận ai đúng sai, không hứa thời hạn, không nói về bồi thường, hoàn tiền, giảm giá "
                  "hay bất kỳ số tiền nào. Không đưa con số nào ngoài mã hồ sơ."),
            untrusted={"du_kien": facts_text}, output_model=Reply, now=ctx.now)
    except AIUnavailable as exc:
        return {"mode": "RULE", "ai_error": exc.details.get("reason"), "reply": fallback}
    reply = llm.output.reply
    if not reply_is_safe(reply, args.text, related):
        return {"mode": "RULE", "ai_error": "UNSAFE_DRAFT", "reply": fallback}
    return {"mode": "AI", "reply": reply}


def state_of(conn, trace_code: str) -> dict:
    """Kết quả các bước trước của cùng trace."""
    row = conn.execute("SELECT state_json, subject_ref FROM ai_traces WHERE code=?", (trace_code,)).fetchone()
    history = store.loads(row["state_json"]).get("history", [])
    related = row["subject_ref"].split("#")[0]
    st: dict = {"modes": {}, "related_code": related if related != "COMPLAINT" else None, "record_status": "NONE"}
    for item in history:
        if item["outcome"] != "OK":
            continue
        res, tool = item["result"], item["tool"]
        if tool == "get_record":
            st["record"], st["record_status"] = res["record"], res["record_status"]
        elif tool == "extract_facts":
            st["facts"], st["modes"]["extract"] = res["facts"], res["mode"]
            st["versions"] = res.get("versions")
        elif tool == "assess":
            st["assessment"] = res["assessment"]
        elif tool == "lookup_documents":
            st["documents"], st["missing_documents"] = res["documents"], res["missing_documents"]
            st["policy_gap"] = res["policy_gap"]
        elif tool == "draft_reply":
            st["reply"], st["modes"]["draft"] = res["reply"], res["mode"]
    return st


TOOLS = [
    Tool("get_record", "Lấy hồ sơ liên quan (đơn, yêu cầu, chuyến, thuê xe, lô kho)", RecordArgs, ROLES, "READ",
         _get_record),
    Tool("extract_facts", "Trích dữ kiện kèm đoạn nguồn (model; lỗi thì dùng rule)", TextArgs, ROLES, "READ",
         _extract, timeout_s=15, retryable=False),
    Tool("assess", "Chủ đề, mức khẩn, bộ phận, cờ MGR review, checklist (rule)", TextArgs, ROLES, "READ", _assess),
    Tool("lookup_documents", "Tra chính sách ACTIVE theo bộ phận nhận việc", NoArgs, ROLES, "READ", _documents),
    Tool("draft_reply", "Soạn phản hồi nháp trung tính (model; lọc cam kết và số tiền)", TextArgs, ROLES, "READ",
         _draft, timeout_s=15, retryable=False),
]


def _policy(related_code: str | None, text: str) -> ScriptedPolicy:
    steps = []
    if related_code:
        steps.append(lambda s: Step("get_record", {"related_code": related_code}))
    steps += [
        lambda s: Step("extract_facts", {"text": text}),
        lambda s: Step("assess", {"text": text}),
        lambda s: Step("lookup_documents", {}),
        lambda s: Step("draft_reply", {"text": text}),
        lambda s: Stop("NEED_USER", "Đã phân luồng và soạn phản hồi nháp. Người tiếp nhận quyết định."),
    ]
    return ScriptedPolicy(steps)


def analyze(conn, *, core, gateway: LLMGateway, user: AIUser, text: str, related_code: str | None, channel: str,
            settings, now: datetime, on_event=None) -> dict:
    # Mỗi khiếu nại là một trace mới, kể cả hai khiếu nại cùng mã gửi cùng lúc: không trộn dữ liệu giữa hai lần.
    subject = f"{related_code or 'COMPLAINT'}#{uuid.uuid4().hex[:16]}"
    runner = AgentRunner(FEATURE, TOOLS, max_steps=settings.max_agent_steps, max_retries=settings.max_tool_retries)
    trace = runner.run(conn, core=core, user=user, subject_ref=subject, policy=_policy(related_code, text),
                       now=now, settings=settings, gateway=gateway, on_event=on_event)
    if trace["status"] != "NEED_USER":
        raise Conflict("Không phân luồng xong khiếu nại. Bạn tiếp tục xử lý thủ công trên cổng nội bộ.",
                       code="AGENT_INCOMPLETE",
                       details={"trace_code": trace["code"], "status": trace["status"], "reason": trace["stop_reason"]})
    st = state_of(conn, trace["code"])
    record = st.get("record")
    output = {
        "channel": channel, "related_code": related_code, "record_status": st["record_status"],
        "record": {k: record.get(k) for k in ("code", "status", "service_type", "order_code")} if record else None,
        "assessment": st["assessment"], "facts": st["facts"], "timeline": timeline(record, related_code),
        "reply_draft": st["reply"], "documents": st.get("documents", []),
        "missing_documents": st.get("missing_documents", []), "policy_gap": st.get("policy_gap"),
        "modes": st["modes"], "trace_code": trace["code"],
        "links": {"record": screen(SCREEN_BY_PREFIX[related_code[:3]], related_code)} if related_code else {},
    }
    versions = st.get("versions") or {"prompt": PROMPT_VERSION}
    versions["rules"] = RULE_VERSION
    result = store.record_result(
        conn, feature=FEATURE, subject_ref=related_code or "COMPLAINT",
        subject_version=(record or {}).get("version"), username=user.username, versions=versions,
        input_ref={"related_code": related_code, "channel": channel, "trace_code": trace["code"]}, output=output,
        now=now)
    return {"result": result, "trace": trace}


def fake_handler(call: ProviderCall) -> dict:
    """Provider offline: dùng rule từ khóa, đủ để dev và test chạy không cần mạng."""
    if "noi_dung_khieu_nai" in call.untrusted:
        facts = rule_facts(call.untrusted["noi_dung_khieu_nai"])
        return {k: facts[k] for k in ("topic", "facts", "requests_compensation", "mentions_legal_action",
                                      "mentions_personal_data", "mentions_safety")}
    return {"reply": "Kính gửi Quý khách, chúng tôi đã nhận được phản ánh và đang kiểm tra thông tin liên quan. "
                     "Bộ phận phụ trách sẽ liên hệ lại Quý khách để trao đổi kết quả kiểm tra."}
