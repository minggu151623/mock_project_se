"""MAA-01: model chỉ chọn chỉ số; giá trị và quyền luôn do core quyết định."""

from __future__ import annotations

import json
import re
import unicodedata
from datetime import date, datetime, timedelta
from urllib.parse import quote
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, Field

from .. import features, store
from ..errors import ValidationFailed
from ..llm import ProviderCall

FEATURE = features.MAA01_QUERY.name
PROMPT_VERSION = "maa01-metric-v1"
VN = ZoneInfo("Asia/Ho_Chi_Minh")


class Selection(BaseModel):
    model_config = ConfigDict(extra="forbid")

    metric: str = Field(max_length=80)
    interpretation: str = Field(max_length=250)
    supported: bool


def _normal(text: str) -> str:
    text = unicodedata.normalize("NFD", text.lower().replace("đ", "d"))
    return "".join(c for c in text if unicodedata.category(c) != "Mn")


def _period(question: str, start: date | None, end: date | None, now: datetime):
    q = _normal(question)
    today = now.astimezone(VN).date()
    relative = None
    if re.search(r"\bhom nay\b|\btrong ngay\b", q):
        relative = (today, today)
    elif "hom qua" in q:
        relative = (today - timedelta(days=1), today - timedelta(days=1))
    elif "thang nay" in q:
        relative = (today.replace(day=1), today)
    elif "tuan nay" in q:
        relative = (today - timedelta(days=today.weekday()), today)
    if relative and (start or end):
        raise ValidationFailed("Chọn khoảng ngày hoặc hỏi theo thời gian tương đối, không dùng cả hai.",
                               details={"field": "start"})
    if relative:
        return relative
    # Không lặng lẽ bỏ qua các biểu thức thời gian chưa hỗ trợ.
    if re.search(r"\b(ngay|tuan|thang|nam|quy|gan day|truoc day|tu ngay|den ngay)\b", q) or re.search(r"\d{1,2}/\d{1,2}", q):
        if not (start and end):
            raise ValidationFailed("Hãy chọn ngày bắt đầu và kết thúc cho câu hỏi này.",
                                   details={"fields": ["start", "end"]})
    if bool(start) != bool(end):
        raise ValidationFailed("Hãy chọn cả ngày bắt đầu và kết thúc.", details={"fields": ["start", "end"]})
    if start and start > end:
        raise ValidationFailed("Ngày bắt đầu phải trước hoặc bằng ngày kết thúc.", details={"field": "start"})
    return start, end


def ask(conn, *, core, gateway, user, question: str, start: date | None, end: date | None, now: datetime):
    if re.search(r"\b(?:ORD|REQ|TRP|RNT|LOT)-\d{6}\b", question, re.I) or re.search(
        r"\b(của khách|của công ty|theo khách|của tài khoản)\b", question, re.I
    ):
        raise ValidationFailed("Chưa hỗ trợ lọc chỉ số theo khách hàng hoặc mã hồ sơ.",
                               code="MAA01_UNSUPPORTED")
    start, end = _period(question, start, end, now)
    dashboard = core.get("/api/fe2/dashboard", user.token)
    allowed = {m["metric"]: m for m in dashboard["metrics"]}
    if not allowed:
        raise ValidationFailed("Tài khoản của bạn không có chỉ số phù hợp để hỏi.")
    llm = gateway.generate(
        conn, user=user, feature=FEATURE, prompt_version=PROMPT_VERSION,
        task=("Chọn đúng MỘT chỉ số để trả lời câu hỏi. Chỉ được chọn từ danh sách JSON sau: "
              f"{json.dumps([{'metric': k, 'title': v['title'], 'period': v['period']} for k, v in allowed.items()], ensure_ascii=False)}. "
              "Nếu hỏi nhiều chỉ số, lọc theo mã/tên khách/trạng thái không được hỗ trợ, hoặc không rõ ý, "
              "đặt supported=false và metric rỗng. Không tự tính hay nêu bất cứ con số nào. "
              "interpretation là cách hiểu ngắn của câu hỏi, không chứa số liệu."),
        untrusted={"question": question}, output_model=Selection, now=now,
    )
    selected = llm.output
    if not selected.supported or selected.metric not in allowed:
        raise ValidationFailed("Chưa thể xác định một chỉ số được hỗ trợ. Hãy hỏi rõ hơn về một chỉ số dashboard.",
                               code="MAA01_UNSUPPORTED", details={"available_metrics": list(allowed)})
    if selected.metric and allowed[selected.metric]["period"] and not (start and end):
        raise ValidationFailed("Chỉ số này tính theo kỳ. Hãy chọn ngày bắt đầu và kết thúc.",
                               code="MAA01_PERIOD_REQUIRED", details={"fields": ["start", "end"]})
    if (start or end) and not allowed[selected.metric]["period"]:
        raise ValidationFailed("Chỉ số này là số liệu hiện tại, không hỗ trợ lọc theo ngày.",
                               code="MAA01_PERIOD_UNSUPPORTED", details={"metric": selected.metric})
    params = {"start": start.isoformat(), "end": end.isoformat()} if start else None
    path = f"/api/fe2/dashboard/{quote(selected.metric, safe='')}"
    detail = core.get(path, user.token, params=params)
    if detail["metric"] != selected.metric:
        raise ValidationFailed("Kết quả chỉ số không khớp yêu cầu.")
    output = {
        "metric": selected.metric, "title": detail["title"], "value": detail["value"],
        "interpretation": detail["title"], "start": start.isoformat() if start else None,
        "end": end.isoformat() if end else None,
        "updated_at": dashboard["updated_at"], "source": path, "total": detail["total"],
        "items": detail["items"],
    }
    result = store.record_result(conn, feature=FEATURE, subject_ref=selected.metric, subject_version=None,
                                 username=user.username, versions=llm.versions,
                                 input_ref={"metric": selected.metric, "start": output["start"], "end": output["end"]},
                                 output=output, now=now)
    return {"result": result}


def fake_handler(call: ProviderCall) -> dict:
    """Baseline ngoại tuyến: chỉ nhận các cụm từ rõ nghĩa, còn lại yêu cầu làm rõ."""
    q = _normal(call.untrusted["question"])
    titles = {x["metric"]: _normal(x["title"]) for x in json.loads(
        call.user_message.split("danh sách JSON sau: ", 1)[1].split(". Nếu hỏi", 1)[0])}
    aliases = {
        "trips_overdue": ("chuyen qua han", "chuyen tre han"),
        "trips_active": ("chuyen dang thuc hien", "chuyen dang van chuyen"),
        "rentals_overdue": ("xe thue qua han", "thue xe qua han"),
        "rentals_active": ("xe thue da ban giao", "xe dang cho thue"),
        "receivables_balance": ("con phai thu", "tong cong no"),
        "receivables_overdue": ("qua han thanh toan", "cong no qua han"),
        "payments_period": ("thu rong", "tien da thu"),
        "orders_new": ("don xac nhan trong ky", "don moi trong ky"),
        "requests_new": ("yeu cau moi",),
        "orders_completed_period": ("don hoan tat trong ky",),
        "orders_completed": ("don da hoan tat", "don hoan tat"),
        "orders_in_progress": ("don dang thuc hien",),
        "orders_confirmed": ("don dang cho thuc hien",),
        "orders_transport": ("don van tai",),
        "orders_rental": ("don thue xe",),
        "orders_warehouse": ("don kho",),
        "lots_stock": ("lo con hang",),
        "vehicles_maintenance": ("xe bao duong",),
        "vehicles_in_use": ("xe dang su dung",),
        "requests_unassigned": ("yeu cau chua phan cong",),
    }
    scores = {key: max([len(s) for s in (title, *aliases.get(key, ())) if s in q] or [0])
              for key, title in titles.items()}
    best = max(scores.values(), default=0)
    matches = [key for key, score in scores.items() if score == best and best > 0]
    if len(matches) != 1 or re.search(r"\b(ma|khach hang|cua ai)\b", q):
        return {"metric": "", "interpretation": "Cần làm rõ chỉ số cần hỏi.", "supported": False}
    # Hai cụm độc lập là hai câu hỏi; cụm ngắn nằm trong cùng một cụm dài không tính là chỉ số thứ hai.
    other_matches = [key for key, score in scores.items() if key != matches[0] and score > 0
                     and not any(s in titles[matches[0]] for s in (titles[key], *aliases.get(key, ())) if s in q)]
    if other_matches:
        return {"metric": "", "interpretation": "Hãy hỏi từng chỉ số riêng.", "supported": False}
    return {"metric": matches[0], "interpretation": titles[matches[0]], "supported": True}
