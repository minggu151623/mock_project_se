"""WAA-02: Agent hỗ trợ xử lý sự cố vận tải.

Luồng: nhận mô tả → lấy chuyến và lịch xe → trích xuất sự kiện → kiểm tra rule/tài liệu → liệt kê dữ liệu,
chứng từ còn thiếu → checklist và thông báo nháp → DSP/MGR quyết định.

- Không kết luận lỗi hay bồi thường; không đổi trạng thái, xe hay lịch trên core. Agent không có tool ghi.
- Mức độ và người nhận việc tính bằng rule (code). Model chỉ được nâng mức, không hạ mức.
- Mỗi sự kiện trích xuất phải có đoạn nguồn nằm nguyên văn trong mô tả; không có thì bỏ.
- Biên bản và thông báo là bản nháp; bộ lọc chặn câu hứa hẹn và số liệu không có nguồn.
"""

from __future__ import annotations

import re
import uuid
from datetime import datetime, timedelta
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from .. import features, store
from ..agent.recovery import RecoveryChoice, build_advisor, fake_decide
from ..agent.runtime import AgentRunner, ScriptedPolicy, Step, Stop, Tool, ToolContext
from ..auth import AIUser
from ..core_client import core_path
from ..documents import processing as documents
from ..errors import AIError, AIUnavailable, Conflict
from ..knowledge.tools import TraCuuQuyDinhIn, tra_cuu_quy_dinh
from ..llm import LLMGateway, ProviderCall
from .common import (core_read, doc_cite, find_document, has_commitment, iso_utc, numbers_grounded, parse_dt,
                     rule_cite, screen, srs)

FEATURE = features.WAA02_INCIDENT_ASSIST.name
RULE_VERSION = "waa02-rules-v1"
PROMPT_VERSION = "waa02-incident-v1"
ROLES = frozenset({"DSP", "MGR"})
DOC_CODES = ("POL-TRN-001", "SOP-TRN-001", "TPL-TRN-001")
NEXT_BOOKING_RISK = timedelta(hours=4)

IncidentType = Literal["SAFETY", "LOSS", "DAMAGE", "DELIVERY_FAILED", "BREAKDOWN", "DELAY", "OTHER"]
TYPE_LABELS = {
    "SAFETY": "an toàn (tai nạn, người hoặc phương tiện)", "LOSS": "mất hoặc thiếu hàng",
    "DAMAGE": "hàng hư hỏng", "DELIVERY_FAILED": "giao hàng không thành công", "BREAKDOWN": "xe gặp sự cố kỹ thuật",
    "DELAY": "chậm tiến độ", "OTHER": "tình huống khác",
}
# Loại sự cố tương ứng trên core (TRN-05) khi DSP ghi nhận.
CORE_TYPE = {"SAFETY": "OTHER", "LOSS": "OTHER", "DAMAGE": "DAMAGE", "DELIVERY_FAILED": "DELIVERY_FAILED",
             "BREAKDOWN": "BREAKDOWN", "DELAY": "DELAY", "OTHER": "OTHER"}

# Rule nhận diện bằng từ khóa (cả có dấu và không dấu). Process Owner cần chốt danh sách này.
KEYWORDS: dict[str, re.Pattern] = {
    # Dạng không dấu chỉ dùng cho cụm không thể nhầm (ví dụ "chay xe" có thể là "chạy xe" nên không dùng).
    "SAFETY": re.compile(r"tai n[ạa]n|va ch[ạa]m|\bđâm\b|lật xe|\bcháy\b|\bnổ\b(?! lốp)|b[ịi] th[ưu][ơo]ng|"
                         r"th[ưu][ơo]ng vong|c[ấa]p c[ứu]u|tử vong", re.I),
    "LOSS": re.compile(r"m[ấa]t h[àa]ng|th[ấa]t l[ạa]c|\btr[ộo]m\b|\bc[ưu][ớo]p\b|m[ấa]t c[ắa]p|thi[ếe]u h[àa]ng|"
                       r"mất \d+ (?:kiện|thùng|pallet)", re.I),
    "DAMAGE": re.compile(r"h[ưu] h[ỏo]ng|h[ỏo]ng h[àa]ng|\bvỡ\b|\bbể\b|\bmóp\b|ướt hàng|\brách\b|đổ hàng|\bbẹp\b",
                         re.I),
    "DELIVERY_FAILED": re.compile(r"kh[ôo]ng giao đ[ưu][ợo]c|giao th[ấa]t b[ạa]i|t[ừu] ch[ốo]i nh[ậa]n|"
                                  r"kh[ôo]ng (?:li[êe]n l[ạa]c|g[ọo]i) đ[ưu][ợo]c ng[ưu][ờo]i nh[ậa]n|"
                                  r"kh[ôo]ng c[óo] ng[ưu][ờo]i nh[ậa]n", re.I),
    "BREAKDOWN": re.compile(r"h[ỏo]ng xe|xe h[ỏo]ng|ch[ếe]t m[áa]y|n[ổo] l[ốo]p|th[ủu]ng l[ốo]p|x[ịi]t l[ốo]p|"
                            r"h[ỏo]ng m[áa]y|kẹt phanh|mất phanh", re.I),
    "DELAY": re.compile(r"\btrễ\b|\bchậm\b|k[ẹe]t xe|t[ắa]c đ[ưu][ờo]ng|ùn tắc|đến muộn|\bmuộn\b", re.I),
}
PRIORITY = ["SAFETY", "LOSS", "DAMAGE", "DELIVERY_FAILED", "BREAKDOWN", "DELAY"]


def keyword_types(text: str) -> list[str]:
    return [t for t in PRIORITY if KEYWORDS[t].search(text or "")]


# ---------- Trích xuất sự kiện (model) ----------


class Fact(BaseModel):
    model_config = ConfigDict(extra="forbid")
    summary: str = Field(max_length=200)
    source_text: str = Field(max_length=300)


class IncidentFacts(BaseModel):
    model_config = ConfigDict(extra="forbid")
    incident_type: IncidentType
    facts: list[Fact] = Field(max_length=10)
    occurred_at_text: str = Field(default="", max_length=100)
    location_text: str = Field(default="", max_length=200)
    injury_mentioned: bool = False
    cargo_loss_mentioned: bool = False
    cargo_damage_mentioned: bool = False


class Draft(BaseModel):
    model_config = ConfigDict(extra="forbid")
    event_narrative: str = Field(max_length=1000)
    customer_message: str = Field(max_length=800)


def ground_facts(description: str, out: IncidentFacts) -> dict:
    """Chỉ giữ dữ kiện có đoạn nguồn nguyên văn trong mô tả."""
    facts = [f.model_dump() for f in out.facts if f.source_text.strip() and f.source_text in description]
    return {
        "incident_type": out.incident_type,
        "facts": facts,
        "dropped_facts": len(out.facts) - len(facts),
        "occurred_at_text": out.occurred_at_text if out.occurred_at_text and out.occurred_at_text in description else "",
        "location_text": out.location_text if out.location_text and out.location_text in description else "",
        "injury_mentioned": out.injury_mentioned,
        "cargo_loss_mentioned": out.cargo_loss_mentioned,
        "cargo_damage_mentioned": out.cargo_damage_mentioned,
    }


def rule_facts(description: str) -> dict:
    """Dự phòng khi model lỗi: mỗi câu có từ khóa là một dữ kiện, nguồn là chính câu đó."""
    types = keyword_types(description)
    sentences = [s.strip() for s in re.split(r"(?<=[.!?\n])\s+", description) if s.strip()]
    facts = [{"summary": s[:200], "source_text": s[:300]} for s in sentences if keyword_types(s)][:10]
    return {"incident_type": types[0] if types else "OTHER", "facts": facts, "dropped_facts": 0,
            "occurred_at_text": "", "location_text": "", "injury_mentioned": False,
            "cargo_loss_mentioned": False, "cargo_damage_mentioned": False}


# ---------- Đánh giá bằng rule ----------


def assess(description: str, facts: dict, trip: dict, next_bookings: list[dict], now: datetime) -> dict:
    """Mức độ, người nhận việc, checklist, dữ liệu thiếu. Hoàn toàn bằng code."""
    kw = keyword_types(description)
    types = set(kw)
    types.add(facts["incident_type"])
    if facts.get("injury_mentioned"):
        types.add("SAFETY")
    if facts.get("cargo_loss_mentioned"):
        types.add("LOSS")
    if facts.get("cargo_damage_mentioned"):
        types.add("DAMAGE")
    if len(types) > 1:
        types.discard("OTHER")
    primary = next((t for t in PRIORITY if t in types), "OTHER")

    reasons = []
    committed_end = parse_dt(trip.get("committed_end"))
    deadline_risk = bool(trip.get("overdue")) or (committed_end is not None and committed_end <= now + timedelta(hours=2))
    booking = trip.get("booking") or {}
    planned_end = parse_dt(booking.get("planned_end"))
    at_risk = [b for b in next_bookings
               if planned_end is not None and (parse_dt(b["planned_start"]) or planned_end) <= max(planned_end, now) + NEXT_BOOKING_RISK]
    if "SAFETY" in types:
        reasons.append("SAFETY")
    if "LOSS" in types:
        reasons.append("CARGO_LOSS")
    if "DAMAGE" in types:
        reasons.append("CARGO_DAMAGE")
    if deadline_risk and types & {"DELAY", "BREAKDOWN", "DELIVERY_FAILED"}:
        reasons.append("COMMITTED_END_AT_RISK")
    if at_risk and types & {"DELAY", "BREAKDOWN"}:
        reasons.append("NEXT_BOOKING_AT_RISK")
    if "SAFETY" in types or "LOSS" in types:
        severity, route = "CRITICAL", ["MGR", "DSP"]
    elif reasons:
        severity, route = "HIGH", ["DSP", "MGR"]
    else:
        severity, route = "NORMAL", ["DSP"]

    open_incidents = [i for i in trip.get("incidents", []) if i.get("status") == "OPEN"]
    checklist = _checklist(types, severity, open_incidents, at_risk)
    missing = _missing(types, facts, trip, open_incidents)
    return {
        "incident_type": primary, "all_types": sorted(types), "core_incident_type": CORE_TYPE[primary],
        "severity": severity, "route_to": route, "escalate": severity == "CRITICAL", "reasons": reasons,
        "keyword_types": kw, "rule_version": RULE_VERSION,
        "next_bookings_at_risk": [{"code": b["code"], "source_type": b["source_type"],
                                    "source_code": b["source_code"], "planned_start": b["planned_start"]}
                                   for b in at_risk],
        "checklist": checklist, "missing": missing,
    }


def _step(text: str, owner: str, required: bool, cites: list[dict], screen_kind: str = "trip",
          ref: str | None = None) -> dict:
    return {"step": text, "owner": owner, "required": required, "cites": cites, "screen": screen(screen_kind, ref)}


TRN04 = {"source": "03_Freight_Transportation", "ref": "TRN-04",
         "text": "Giao không thành công thì giữ IN_TRANSIT và tạo sự cố; giao xong cần bằng chứng."}
TRN05 = {"source": "03_Freight_Transportation", "ref": "TRN-05",
         "text": "Sự cố gồm loại, thời điểm, mô tả, người xử lý, dự kiến khắc phục, OPEN/RESOLVED; không tự đổi giá."}


def _rule(code: str, text: str) -> dict:
    return rule_cite(RULE_VERSION + " (chờ Process Owner chốt)", code, text)


def _checklist(types: set[str], severity: str, open_incidents: list[dict], at_risk: list[dict]) -> list[dict]:
    steps = []
    if severity == "CRITICAL":
        steps.append(_step("Báo ngay MGR và chuyển hồ sơ cho MGR quyết định hướng xử lý.", "DSP", True,
                           [_rule("ESCALATE_CRITICAL", "Sự cố an toàn hoặc mất hàng phải chuyển MGR.")]))
    if not open_incidents:
        steps.append(_step("Ghi nhận sự cố trên chuyến: loại, thời điểm, mô tả, người xử lý, dự kiến khắc phục.",
                           "DSP", True, [TRN05]))
    else:
        steps.append(_step("Cập nhật nhật ký sự cố đang mở với dữ kiện mới, nếu có.", "DSP", False, [TRN05]))
    if "SAFETY" in types:
        steps.append(_step("Xác nhận tình trạng an toàn của tài xế và phương tiện trước khi tiếp tục chuyến.", "DSP",
                           True, [_rule("SAFETY_FIRST", "Ưu tiên an toàn trước khi xử lý hàng và lịch.")]))
    if types & {"LOSS", "DAMAGE"}:
        steps.append(_step("Lập biên bản tình trạng hàng với bên giao/nhận; kiểm đếm số kiện, mô tả sai lệch.", "DSP",
                           True, [TRN05, _rule("CARGO_RECORD", "Mất hoặc hư hỏng hàng cần biên bản và bằng chứng.")]))
        steps.append(_step("Tải ảnh hoặc chứng từ làm bằng chứng lên chuyến.", "DSP", True, [TRN04]))
        steps.append(_step("Nếu phát sinh chi phí, SAL hoặc DSP lập đề nghị phụ phí để MGR duyệt. AI không tính số "
                           "tiền và không kết luận bồi thường.", "DSP", False, [srs("BR-13"), TRN05], "charge"))
    if "DELIVERY_FAILED" in types:
        steps.append(_step("Giữ chuyến ở IN_TRANSIT, ghi sự cố giao không thành công kèm lý do.", "DSP", True, [TRN04]))
        steps.append(_step("Liên hệ khách để thống nhất lần giao lại; DSP quyết định lịch.", "DSP", True, [TRN04]))
    if types & {"DELAY", "BREAKDOWN"}:
        steps.append(_step("Cập nhật giờ kết thúc dự kiến của chuyến nếu thay đổi; hệ thống kiểm lại lịch.", "DSP",
                           True, [TRN05, srs("BR-09")]))
    if at_risk:
        codes = ", ".join(b["code"] for b in at_risk)
        steps.append(_step(f"Điều phối các lịch kế tiếp của xe có thể bị ảnh hưởng: {codes}.", "DSP", True,
                           [srs("BR-09"), srs("BR-07")]))
    steps.append(_step("Duyệt nội dung thông báo nháp rồi gửi khách qua kênh hiện hành. Hệ thống không tự gửi.",
                       "DSP", True, [_rule("NO_AUTO_SEND", "AI chỉ soạn nháp; người có quyền gửi.")]))
    steps.append(_step("Đóng sự cố trên hệ thống khi đã khắc phục, ghi kết quả xử lý.", "DSP", True, [TRN05]))
    return steps


def _missing(types: set[str], facts: dict, trip: dict, open_incidents: list[dict]) -> list[dict]:
    miss = []
    if not open_incidents:
        miss.append({"item": "Sự cố chưa được ghi nhận trên chuyến", "cite": TRN05})
    if not facts.get("occurred_at_text") and not open_incidents:
        miss.append({"item": "Thời điểm xảy ra sự cố", "cite": TRN05})
    if not facts.get("location_text"):
        miss.append({"item": "Địa điểm xảy ra sự cố", "cite": TPL_FIELDS_CITE})
    for inc in open_incidents:
        if not inc.get("expected_resolution_at"):
            miss.append({"item": f"Dự kiến khắc phục của sự cố {inc['code']}", "cite": TRN05})
    if types & {"LOSS", "DAMAGE", "DELIVERY_FAILED"} and not trip.get("delivery_evidence"):
        miss.append({"item": "Ảnh hoặc chứng từ làm bằng chứng tình trạng hàng", "cite": TRN04})
    if types & {"LOSS", "DAMAGE"}:
        miss.append({"item": "Số kiện hoặc khối lượng bị ảnh hưởng, xác nhận của bên giao/nhận", "cite": TPL_FIELDS_CITE})
    return miss


TPL_FIELDS_CITE = {"source": "03_Freight_Transportation", "ref": "TPL-TRN-001",
                   "text": "Biên bản giao nhận và sự cố: trường giao nhận, tình trạng, sai lệch, bằng chứng, người ghi nhận."}


# ---------- Biên bản và thông báo nháp ----------


def template_draft(trip: dict, assessment: dict) -> dict:
    label = TYPE_LABELS[assessment["incident_type"]]
    return {
        "event_narrative": f"Chuyến {trip['code']} ghi nhận tình huống: {label}. Chi tiết xem các dữ kiện kèm nguồn.",
        "customer_message": (f"Kính gửi Quý khách, chuyến hàng {trip['code']} đang gặp tình huống {label}. "
                             "Bộ phận điều phối đang kiểm tra và sẽ liên hệ lại để cập nhật thông tin."),
    }


def draft_is_safe(draft: dict, description: str, trip: dict) -> bool:
    allowed = set(re.findall(r"\d[\d.,]*", description)) | set(re.findall(r"\d+", trip.get("code", "")))
    allowed |= set(re.findall(r"\d+", trip.get("order_code") or ""))
    return all(not has_commitment(t) and numbers_grounded(t, allowed) for t in draft.values())


def build_report(trip: dict, facts: dict, assessment: dict, draft: dict, docs: list[dict], user: AIUser,
                 now: datetime) -> dict:
    booking = trip.get("booking") or {}
    return {
        "template": "TPL-TRN-001",
        "status": "BẢN NHÁP – chưa phải biên bản chính thức",
        "trip_code": trip["code"], "order_code": trip.get("order_code"), "customer_code": trip.get("customer_code"),
        "vehicle_plate": (booking.get("vehicle") or {}).get("plate_number"),
        "trip_status": trip.get("status"),
        "incident_type": assessment["incident_type"],
        "occurred_at": facts.get("occurred_at_text") or "[cần bổ sung]",
        "location": facts.get("location_text") or "[cần bổ sung]",
        "event_narrative": draft["event_narrative"],
        "facts": facts["facts"],
        "cargo": {"description": trip.get("cargo_description"), "weight_kg": trip.get("cargo_weight_kg"),
                  "affected": "[cần bổ sung]" if set(assessment["all_types"]) & {"LOSS", "DAMAGE"} else "Không nêu"},
        "evidence_count": len(trip.get("delivery_evidence") or []),
        "actions_taken": "[DSP bổ sung]",
        "decision": "[DSP/MGR quyết định]",
        "prepared_by": user.username, "prepared_at": iso_utc(now),
        "document_sources": [doc_cite(d) for d in docs] or [TPL_FIELDS_CITE],
    }


# ---------- Tool ----------


class TripArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    trip_code: str = Field(pattern=r"^TRP-\d{6}$")


class TextArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    description: str = Field(min_length=10, max_length=3000)


class AssessArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    description: str


def _without_people(booking: dict | None) -> dict | None:
    """Trace và kết quả AI không cần tên hay số điện thoại tài xế (giảm dữ liệu cá nhân)."""
    if not booking:
        return booking
    return {k: v for k, v in booking.items() if k != "driver"}


def _get_trip(ctx: ToolContext, args: TripArgs) -> dict:
    trip = core_read(ctx.core, core_path("/api/trips/{}", args.trip_code), ctx.user.token)
    trip["booking"] = _without_people(trip.get("booking"))
    for m in trip.get("milestones", []):
        m.pop("person_name", None)
    for inc in trip.get("incidents", []):
        inc.pop("handler_name", None)
    return {"trip": trip, "sources": [f"GET /api/trips/{args.trip_code}"]}


def _vehicle_schedule(ctx: ToolContext, args: TripArgs) -> dict:
    trip = ctx_state(ctx)["trip"]
    booking = trip.get("booking")
    if not booking or not (booking.get("vehicle") or {}).get("id"):
        return {"next_bookings": [], "note": "Chuyến chưa có xe được giữ.", "sources": []}
    start = max(parse_dt(booking["planned_end"]), ctx.now) - timedelta(minutes=1)
    data = core_read(ctx.core, "/api/schedule", ctx.user.token, {
        "start": iso_utc(start), "end": iso_utc(start + timedelta(hours=48)),
        "vehicle_id": booking["vehicle"]["id"], "limit": 50})
    nxt = [_without_people(b) for b in data.get("items", [])
           if b["code"] != booking["code"] and b["status"] != "RELEASED"]
    return {"next_bookings": nxt, "sources": ["GET /api/schedule"]}


def _extract(ctx: ToolContext, args: TextArgs) -> dict:
    try:
        llm = ctx.gateway.generate(
            ctx.conn, user=ctx.user, feature=FEATURE, prompt_version=PROMPT_VERSION,
            task=("Trích xuất dữ kiện từ mô tả sự cố vận tải của điều phối viên. Mỗi dữ kiện phải có source_text là "
                  "đoạn trích nguyên văn trong mô tả. Chỉ ghi điều mô tả nói, không suy đoán nguyên nhân, không kết "
                  "luận lỗi hay bồi thường. occurred_at_text và location_text là đoạn nguyên văn, không có thì để "
                  "trống. Chọn incident_type phù hợp nhất."),
            untrusted={"mo_ta_su_co": args.description}, output_model=IncidentFacts, now=ctx.now)
    except AIUnavailable as exc:
        return {"mode": "RULE", "ai_error": exc.details.get("reason"), "facts": rule_facts(args.description)}
    return {"mode": "AI", "facts": ground_facts(args.description, llm.output), "versions": llm.versions}


def _assess(ctx: ToolContext, args: AssessArgs) -> dict:
    st = ctx_state(ctx)
    return {"assessment": assess(args.description, st["facts"], st["trip"], st.get("next_bookings", []), ctx.now)}


def _documents(ctx: ToolContext, _: BaseModel) -> dict:
    """Tài liệu theo mã cố định (khuôn biên bản) và đoạn SOP liên quan qua tool `tra_cuu_quy_dinh` của Section 2."""
    docs = [d for d in (find_document(c, ctx.user.roles) for c in DOC_CODES) if d]
    missing = [c for c in DOC_CODES if c not in {d["code"] for d in docs}]
    sources = [f"business_documents/{d['code']}" for d in docs]
    kind = (ctx_state(ctx).get("assessment") or {}).get("incident_type", "OTHER")
    sop = {"mode": "UNAVAILABLE", "items": [], "citations": []}
    try:
        found = tra_cuu_quy_dinh(ctx, TraCuuQuyDinhIn(
            query=f"Xử lý sự cố vận tải: {TYPE_LABELS[kind]}. Các bước, người nhận việc và biên bản",
            doc_types=["SOP", "POL", "TPL"], top_k=3))
        sop = {"mode": "OKA_TOOL", "citations": found["citations"],
               "items": [{k: i[k] for k in ("doc_code", "version", "section_title", "excerpt")}
                         for i in found["items"]]}
        sources += found["sources"]
    except Exception:  # chỉ mục tri thức chưa sẵn sàng: vẫn còn tài liệu theo mã
        pass
    return {"documents": [{k: d[k] for k in ("code", "title", "version", "effective_date")} for d in docs],
            "missing_documents": missing, "sop": sop, "sources": sources}


class EvidenceArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    trip_code: str = Field(pattern=r"^TRP-\d{6}$")
    description: str = Field(min_length=10, max_length=3000)
    attachment_code: str | None = Field(default=None, pattern=r"^ATT-\d{6}$")
    document_code: str | None = Field(default=None, pattern=r"^IDP-\d{6}$")
    external_data_approved: bool = False


def _evidence(ctx: ToolContext, args: EvidenceArgs) -> dict:
    """Tóm tắt chứng từ đính kèm bằng tool `tom_tat_chung_tu` của Section 3. Lỗi thì ghi lý do, không dừng Agent."""
    try:
        res = documents.tom_tat_chung_tu(
            ctx.conn, core=ctx.core, gateway=ctx.gateway, user=ctx.user, settings=ctx.settings, now=ctx.now,
            document_code=args.document_code, attachment_code=args.attachment_code,
            incident_description=args.description, record_type="TRIP", record_code=args.trip_code,
            external_data_approved=args.external_data_approved)
    except AIError as exc:
        return {"evidence": {"status": "UNAVAILABLE", "reason": exc.message, "code": exc.code}}
    ext = res["extraction"]
    return {"evidence": {"status": "OK", "result_code": res["result"]["code"],
                         "document_type": ext.get("document_type"),
                         "summary_points": ext.get("summary_points", []),
                         "unreadable_fields": ext.get("unreadable_fields", []),
                         "checks": ext.get("checks")},
            "sources": [f"AI3 {res['result']['code']}"]}


def _draft(ctx: ToolContext, args: TextArgs) -> dict:
    st = ctx_state(ctx)
    trip, assessment, facts = st["trip"], st["assessment"], st["facts"]
    fallback = template_draft(trip, assessment)
    facts_text = "\n".join(f"- {f['summary']} (nguồn: \"{f['source_text']}\")" for f in facts["facts"]) or "- Không có"
    try:
        llm = ctx.gateway.generate(
            ctx.conn, user=ctx.user, feature=FEATURE, prompt_version=PROMPT_VERSION,
            task=(f"Soạn hai đoạn nháp cho chuyến {trip['code']}, loại tình huống: {TYPE_LABELS[assessment['incident_type']]}.\n"
                  "1) event_narrative: diễn biến cho biên bản nội bộ, chỉ dùng các dữ kiện đã trích, không suy đoán.\n"
                  "2) customer_message: thông báo trung tính gửi khách, tối đa 4 câu. Không xin lỗi thay công ty về "
                  "lỗi, không nhận lỗi, không hứa thời gian giao, không nói về bồi thường, giảm giá hay chi phí. "
                  "Không đưa con số nào ngoài mã chuyến và số có trong dữ kiện."),
            untrusted={"du_kien": facts_text}, output_model=Draft, now=ctx.now)
    except AIUnavailable as exc:
        return {"mode": "RULE", "ai_error": exc.details.get("reason"), "draft": fallback}
    draft = llm.output.model_dump()
    if not draft_is_safe(draft, args.description, trip):
        return {"mode": "RULE", "ai_error": "UNSAFE_DRAFT", "draft": fallback}
    return {"mode": "AI", "draft": draft}


def ctx_state(ctx: ToolContext) -> dict:
    """Kết quả các bước trước của cùng trace (đọc từ state đã lưu)."""
    row = ctx.conn.execute("SELECT state_json FROM ai_traces WHERE code=?", (ctx.trace_code,)).fetchone()
    history = store.loads(row["state_json"]).get("history", [])
    st = {}
    for item in history:
        if item["outcome"] != "OK":
            continue
        res = item["result"]
        for key in ("trip", "facts", "assessment", "documents", "evidence"):
            if key in res:
                st[key] = res[key]
        if "next_bookings" in res:
            st["next_bookings"] = res["next_bookings"]
    return st


class NoArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")


TOOLS = [
    Tool("get_trip", "Lấy chuyến, mốc, sự cố, bằng chứng giao nhận", TripArgs, ROLES, "READ", _get_trip),
    Tool("get_vehicle_schedule", "Lịch kế tiếp của xe trong 48 giờ", TripArgs, ROLES, "READ", _vehicle_schedule,
         required=False),
    Tool("extract_facts", "Trích xuất dữ kiện kèm đoạn nguồn (model; lỗi thì dùng rule)", TextArgs, ROLES, "READ",
         _extract, timeout_s=15, retryable=False),
    Tool("assess", "Mức độ, người nhận việc, checklist, dữ liệu thiếu (rule)", AssessArgs, ROLES, "READ", _assess),
    Tool("summarize_evidence", "Tóm tắt chứng từ đính kèm (tool tom_tat_chung_tu của Section 3)", EvidenceArgs, ROLES,
         "READ", _evidence, timeout_s=30, retryable=False),
    Tool("lookup_documents", "Tra POL/SOP/TPL vận tải bản ACTIVE và đoạn SOP (tool của Section 2)", NoArgs, ROLES,
         "READ", _documents, timeout_s=10, required=False),
    Tool("draft_messages", "Soạn diễn biến và thông báo nháp (model; lọc cam kết)", TextArgs, ROLES, "READ", _draft,
         timeout_s=15, retryable=False),
]


# Bước không bắt buộc bị bỏ qua khi phục hồi: kết quả nói rõ phần còn thiếu để DSP tự kiểm (AI-NFR-10).
SKIP_WARNINGS = {
    "get_vehicle_schedule": "Chưa kiểm tra được lịch kế tiếp của xe. Mở màn Lịch xe để xem chuyến nào có thể bị ảnh hưởng.",
    "lookup_documents": "Chưa tra được quy định và biểu mẫu vận tải. Mở kho tài liệu để tra POL-TRN-001, SOP-TRN-001, TPL-TRN-001.",
}


def _policy(trip_code: str, description: str, evidence: dict | None = None) -> ScriptedPolicy:
    return ScriptedPolicy([
        lambda s: Step("get_trip", {"trip_code": trip_code}),
        lambda s: Step("get_vehicle_schedule", {"trip_code": trip_code}),
        lambda s: Step("summarize_evidence", {"trip_code": trip_code, "description": description, **evidence})
        if evidence else None,
        lambda s: Step("extract_facts", {"description": description}),
        lambda s: Step("assess", {"description": description}),
        lambda s: Step("lookup_documents", {}),
        lambda s: Step("draft_messages", {"description": description}),
        lambda s: Stop("NEED_USER", "Đã chuẩn bị checklist và bản nháp. DSP/MGR quyết định hướng xử lý."),
    ])


def analyze(conn, *, core, gateway: LLMGateway, user: AIUser, trip_code: str, description: str, settings,
            now: datetime, evidence: dict | None = None, on_event=None) -> dict:
    """`evidence`: chứng từ cần tóm tắt, dạng {"attachment_code"|"document_code", "external_data_approved"}.
    `on_event`: nhận sự kiện tiến trình của Agent (xem AgentRunner.run) để màn hình hiện từng bước."""
    # Mỗi lần phân tích là một trace mới (kể cả hai lần cùng chuyến, cùng thời điểm): không trộn dữ kiện.
    subject = f"{trip_code}#{uuid.uuid4().hex[:16]}"
    runner = AgentRunner(FEATURE, TOOLS, max_steps=settings.max_agent_steps, max_retries=settings.max_tool_retries,
                         recovery=build_advisor(settings, gateway, FEATURE))
    trace = runner.run(conn, core=core, user=user, subject_ref=subject,
                       policy=_policy(trip_code, description, evidence),
                       now=now, settings=settings, gateway=gateway, on_event=on_event)
    if trace["status"] != "NEED_USER":
        raise Conflict("Không chuẩn bị xong hồ sơ sự cố. Bạn tiếp tục xử lý thủ công trên cổng nội bộ.",
                       code="AGENT_INCOMPLETE",
                       details={"trace_code": trace["code"], "status": trace["status"], "reason": trace["stop_reason"],
                                "recovery": trace["recoveries"][-1] if trace["recoveries"] else None})
    st = ctx_state_from(conn, trace["code"])
    modes = st["modes"]
    trip, facts, assessment = st["trip"], st["facts"], st["assessment"]
    docs = st.get("documents_full", [])
    report = build_report(trip, facts, assessment, st["draft"], docs, user, now)
    output = {
        "trip": {k: trip.get(k) for k in ("code", "order_code", "customer_code", "status", "committed_end",
                                          "overdue", "open_incidents")},
        "assessment": assessment, "facts": facts, "report": report,
        "customer_message_draft": st["draft"]["customer_message"],
        "documents": st.get("documents", []), "missing_documents": st.get("missing_documents", []),
        "sop": st.get("sop"), "evidence_summary": st.get("evidence"),
        "modes": modes, "trace_code": trace["code"],
        "skipped_steps": [{"tool": x["tool"], "reason": x["reason"]} for x in trace["skipped"]],
        "warnings": [SKIP_WARNINGS[x["tool"]] for x in trace["skipped"] if x["tool"] in SKIP_WARNINGS],
        "links": {"trip": screen("trip", trip["code"])},
    }
    versions = st.get("versions") or {"prompt": PROMPT_VERSION}
    versions["rules"] = RULE_VERSION
    result = store.record_result(
        conn, feature=FEATURE, subject_ref=trip_code, subject_version=trip.get("version"), username=user.username,
        versions=versions, input_ref={"trip_code": trip_code, "trace_code": trace["code"]}, output=output, now=now)
    return {"result": result, "trace": trace}


def ctx_state_from(conn, trace_code: str) -> dict:
    row = conn.execute("SELECT state_json FROM ai_traces WHERE code=?", (trace_code,)).fetchone()
    history = store.loads(row["state_json"]).get("history", [])
    st: dict = {"modes": {}}
    for item in history:
        if item["outcome"] != "OK":
            continue
        res, tool = item["result"], item["tool"]
        if tool == "get_trip":
            st["trip"] = res["trip"]
        elif tool == "extract_facts":
            st["facts"], st["modes"]["extract"] = res["facts"], res["mode"]
            st["versions"] = res.get("versions")
        elif tool == "assess":
            st["assessment"] = res["assessment"]
        elif tool == "lookup_documents":
            st["documents"], st["missing_documents"] = res["documents"], res["missing_documents"]
            st["sop"] = res.get("sop")
        elif tool == "summarize_evidence":
            st["evidence"] = res["evidence"]
        elif tool == "draft_messages":
            st["draft"], st["modes"]["draft"] = res["draft"], res["mode"]
    st["documents_full"] = st.get("documents", [])
    return st


def fake_handler(call: ProviderCall) -> dict:
    """Provider offline: dùng rule từ khóa, đủ để dev và test chạy không cần mạng."""
    if call.output_model is RecoveryChoice:
        return fake_decide(call)
    if "mo_ta_su_co" in call.untrusted:
        text = call.untrusted["mo_ta_su_co"]
        facts = rule_facts(text)
        return {k: facts[k] for k in ("incident_type", "facts", "occurred_at_text", "location_text",
                                      "injury_mentioned", "cargo_loss_mentioned", "cargo_damage_mentioned")}
    return {"event_narrative": "Diễn biến theo các dữ kiện đã trích xuất ở trên.",
            "customer_message": "Kính gửi Quý khách, chuyến hàng đang gặp tình huống phát sinh. Bộ phận điều phối "
                                "đang kiểm tra và sẽ liên hệ lại để cập nhật thông tin."}
