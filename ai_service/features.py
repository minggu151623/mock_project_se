"""Danh sách tính năng AI. Mỗi phần (AI2→AI5) đăng ký tính năng của mình ở đây.

Quyền dữ liệu do core kiểm. `roles` ở đây chỉ quyết định ai thấy và gọi được tính năng.
"""

from __future__ import annotations

from dataclasses import dataclass

from .auth import ALL_ROLES


@dataclass(frozen=True)
class FeatureSpec:
    name: str
    title: str
    owner: str
    roles: frozenset[str]
    default_enabled: bool = True
    automation_level: str = "A1"  # A0: tham khảo; A1: AI đề xuất, người có quyền xác nhận
    requests_per_minute: int | None = None
    daily_tokens_per_user: int | None = None
    max_agent_steps: int | None = None


FEATURES: dict[str, FeatureSpec] = {}


def register(spec: FeatureSpec) -> FeatureSpec:
    if spec.name in FEATURES and FEATURES[spec.name] != spec:
        raise ValueError(f"Tính năng {spec.name} đã được đăng ký với cấu hình khác")
    unknown = spec.roles - ALL_ROLES
    if unknown:
        raise ValueError(f"Vai trò không tồn tại: {sorted(unknown)}")
    FEATURES[spec.name] = spec
    return spec


def get(name: str) -> FeatureSpec:
    from .errors import NotFound

    spec = FEATURES.get(name)
    if spec is None:
        raise NotFound("Không có tính năng AI này.", details={"feature": name})
    return spec


# Tính năng mẫu của nền tảng: tóm tắt một yêu cầu dịch vụ và đề xuất ghi phần làm rõ.
# Đi đủ đường: đọc core bằng token người dùng → model → kết quả → feedback → pending_action.
DEMO_REQUEST_SUMMARY = register(FeatureSpec(
    name="demo_request_summary",
    title="Mẫu nền tảng: tóm tắt yêu cầu dịch vụ",
    owner="AI1",
    roles=frozenset({"SAL", "MGR"}),
))

# ---------- AI5: Trợ lý và Agent theo quy trình (Section 5) ----------
# Cả ba Agent chỉ đọc core bằng token người dùng và chuẩn bị việc; không ghi vào core.

WAA05_DAILY_RECONCILE = register(FeatureSpec(
    name="waa05_daily_reconcile",
    title="Đối soát cuối ngày",
    owner="AI5",
    roles=frozenset({"DSP", "WHS", "FIN", "SAL", "MGR"}),
    max_agent_steps=12,
))

WAA02_INCIDENT_ASSIST = register(FeatureSpec(
    name="waa02_incident_assist",
    title="Hỗ trợ xử lý sự cố vận tải",
    owner="AI5",
    roles=frozenset({"DSP", "MGR"}),
))

WAA04_CHANGE_ANALYSIS = register(FeatureSpec(
    name="waa04_change_analysis",
    title="Phân tích đề nghị thay đổi",
    owner="AI5",
    roles=frozenset({"SAL", "MGR"}),
))

WAA01_REQUEST_COMPLETION = register(FeatureSpec(
    name="waa01_request_completion",
    title="Agent hoàn thiện yêu cầu dịch vụ",
    owner="AI5",
    roles=frozenset({"SAL"}),
    max_agent_steps=10,
))

WAA03_COMPLAINT_TRIAGE = register(FeatureSpec(
    name="waa03_complaint_triage",
    title="Tiếp nhận và phân luồng khiếu nại",
    owner="AI5",
    roles=frozenset({"SAL", "MGR"}),
))

# ---------- AI1: Tiếp nhận và hiểu yêu cầu khách hàng (Section 1) ----------

AI1_INTAKE = register(FeatureSpec(
    name="ai1_customer_intake",
    title="Tiếp nhận và hiểu yêu cầu khách hàng",
    owner="AI1",
    roles=frozenset({"SAL"}),
))

# Section 2 (AI2 – Vũ): Trợ lý tri thức nghiệp vụ (OKA-01..04). Chỉ đọc, không ghi vào core.
AI2_KNOWLEDGE_QA = register(FeatureSpec(
    name="ai2_knowledge_qa",
    title="Hỏi đáp quy định & SOP (OKA-01)",
    owner="AI2",
    roles=ALL_ROLES,
    automation_level="A0",
))

AI2_TEMPLATE_FINDER = register(FeatureSpec(
    name="ai2_template_finder",
    title="Tìm biểu mẫu theo tình huống (OKA-02)",
    owner="AI2",
    roles=ALL_ROLES,
    automation_level="A0",
))

AI2_RECORD_ASSISTANT = register(FeatureSpec(
    name="ai2_record_assistant",
    title="Trợ lý theo ngữ cảnh hồ sơ (OKA-04)",
    owner="AI2",
    roles=frozenset({"SAL", "DSP", "WHS", "FIN", "MGR"}),
    automation_level="A0",
))

AI2_DOC_COMPARE = register(FeatureSpec(
    name="ai2_doc_compare",
    title="So sánh phiên bản tài liệu (OKA-03)",
    owner="AI2",
    roles=ALL_ROLES,
    automation_level="A0",
))

# ---------- AI6: Phân tích và báo cáo điều hành (Section 6) ----------
MAA01_QUERY = register(FeatureSpec(
    name="maa01_query", title="Hỏi số liệu vận hành", owner="AI6",
    roles=frozenset({"MGR", "SAL", "DSP", "WHS", "FIN"}),
))

MAA02_BULLETIN = register(FeatureSpec(
    name="maa02_morning_bulletin", title="Bản tin vận hành đầu ngày", owner="AI6",
    roles=frozenset({"MGR"}),
))

# AI3 – Section 3: xử lý chứng từ thông minh. Chỉ đọc dữ liệu core.
AI3_DOCUMENT_PROCESSING = register(FeatureSpec(
    name="ai3_document_processing",
    title="Xử lý chứng từ thông minh",
    owner="AI3",
    roles=frozenset({"SAL", "DSP", "WHS", "FIN", "MGR"}),
    automation_level="A0",
))
