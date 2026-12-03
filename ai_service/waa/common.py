"""Phần dùng chung của các Agent WAA (AI5).

- Giờ: giờ không kèm múi giờ hiểu theo Asia/Ho_Chi_Minh, cùng quy ước với core.
- Đọc core: luôn bằng token của người dùng, nên core tự giới hạn dữ liệu theo vai trò.
  Core trả 403 thì coi là "ngoài phạm vi quyền", không phải lỗi.
- Trích dẫn: quy tắc lấy từ SRS (BR-xx) hoặc tài liệu nghiệp vụ trong business_documents/.
- Bộ lọc chống cam kết và chống bịa số cho phần văn bản do model viết.
"""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from ..errors import CoreError

VN = ZoneInfo("Asia/Ho_Chi_Minh")
DOCS_DIR = Path(__file__).resolve().parents[2] / "business_documents"

# Màn hình xử lý trên cổng nội bộ Stage 1. AI chỉ đưa đường dẫn, không thao tác thay người dùng.
SCREENS = {
    "trip": ("/app/van-tai", "Vận tải"),
    "rental": ("/app/thue-xe", "Thuê xe"),
    "lot": ("/app/kho", "Kho"),
    "payment": ("/app/thanh-toan", "Thanh toán"),
    "order": ("/app/don-hang", "Đơn hàng"),
    "charge": ("/app/phu-phi", "Phụ phí"),
    "request": ("/app/yeu-cau", "Yêu cầu dịch vụ"),
    "ai": ("/ai", "Cổng AI"),
}

# Quy tắc của phần mềm (00_Overall_SRS). Diễn giải ngắn để hiển thị cạnh trích dẫn.
SRS_RULES = {
    "BR-07": "Lịch dạng [bắt đầu, kết thúc); hai lịch chồng nhau nếu bắt đầu A < kết thúc B và bắt đầu B < kết thúc A.",
    "BR-08": "Chỉ xe ACTIVE, đủ tải trọng, không bị chặn bảo dưỡng mới được giữ hoặc phân công.",
    "BR-09": "Xe chưa trả hoặc chuyến chưa kết thúc thì không bắt đầu việc kế tiếp; kéo dài làm chồng lịch phải báo điều phối.",
    "BR-10": "Mỗi dòng hàng dùng một đơn vị đếm cố định, số lượng nguyên dương, không quy đổi đơn vị.",
    "BR-11": "Tồn = nhập đã xác nhận − xuất đã xác nhận; bản nháp không đổi tồn.",
    "BR-12": "Sai trên chứng từ đã xác nhận xử lý bằng chứng từ điều chỉnh có MGR duyệt.",
    "BR-13": "Phải thu = giá đã chốt + phụ phí MGR đã duyệt; không thu vượt, không để số dư âm.",
    "BR-14": "Khoản thu đã xác nhận không sửa/xóa; FIN đảo toàn bộ một lần, có lý do.",
    "BR-15": "Chỉ hủy đơn chưa bắt đầu và chưa có khoản thu hiệu lực; đã bắt đầu thì phải theo quy trình ngoại lệ.",
    "SRS-4.2": "Không mở lại đơn COMPLETED/CANCELLED; sự cố/trễ là cờ và nhật ký, không cho bỏ bước.",
    "SRS-4.1": "Sau khi có đơn không sửa báo giá chốt; phụ phí theo quy trình riêng.",
}


def srs(ref: str) -> dict:
    return {"source": "00_Overall_SRS", "ref": ref, "text": SRS_RULES[ref]}


def rule_cite(rule_version: str, rule_code: str, text: str) -> dict:
    return {"source": rule_version, "ref": rule_code, "text": text}


def screen(kind: str, ref: str | None = None) -> dict:
    path, label = SCREENS[kind]
    return {"path": path, "label": label, "ref": ref}


# ---------- Giờ ----------


def parse_dt(value: Any) -> datetime | None:
    """ISO 8601. Không có múi giờ thì hiểu là giờ Việt Nam."""
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        dt = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=VN)
    return dt.astimezone(timezone.utc)


def vn_date(now: datetime) -> date:
    return now.astimezone(VN).date()


def vn_day_bounds(day: date) -> tuple[datetime, datetime]:
    start = datetime.combine(day, datetime.min.time(), VN)
    return start.astimezone(timezone.utc), (start + timedelta(days=1)).astimezone(timezone.utc)


def iso_utc(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# ---------- Đọc core ----------


class OutOfScope(Exception):
    """Core từ chối (403): người dùng không có quyền với nguồn này."""


def core_read(core, path: str, token: str, params: dict | None = None) -> Any:
    try:
        return core.get(path, token, params=params)
    except CoreError as exc:
        if exc.status_code == 403:
            raise OutOfScope(path) from exc
        raise


def core_paged(core, path: str, token: str, params: dict | None = None, *, page: int = 50,
               max_items: int = 400) -> tuple[list[dict], bool]:
    """Đọc hết các trang của một danh sách. Trả (items, bị_cắt)."""
    items: list[dict] = []
    offset = 0
    while True:
        data = core_read(core, path, token, {**(params or {}), "limit": page, "offset": offset})
        batch = data.get("items", []) if isinstance(data, dict) else list(data)
        items.extend(batch)
        total = data.get("total") if isinstance(data, dict) else None
        offset += len(batch)
        if len(batch) < page or (total is not None and offset >= total):
            return items, False
        if len(items) >= max_items:
            return items[:max_items], True


# ---------- Tài liệu nghiệp vụ ----------


def _front_matter(text: str) -> dict:
    if not text.startswith("---"):
        return {}
    end = text.find("\n---", 3)
    if end < 0:
        return {}
    meta = {}
    for line in text[3:end].splitlines():
        key, sep, value = line.partition(":")
        if sep and key.strip():
            meta[key.strip()] = value.strip().strip('"').strip("'")
    meta["_body"] = text[end + 4:].strip()
    return meta


def _role_list(value: str) -> set[str]:
    return {r.strip() for r in value.strip("[]").split(",") if r.strip()}


def find_document(code: str, roles: frozenset[str], *, docs_dir: Path | None = None) -> dict | None:
    """Bản ACTIVE mới nhất của một tài liệu theo mã (POL/SOP/TPL...), nếu vai trò được đọc.

    Đây là tra cứu theo mã cố định. Hỏi đáp tự do trên tài liệu là phần của AI2.
    """
    folder = docs_dir or DOCS_DIR
    if not folder.is_dir():
        return None
    best = None
    for path in sorted(folder.glob(f"{code}_v*.md")):
        meta = _front_matter(path.read_text(encoding="utf-8"))
        if meta.get("code") != code or meta.get("status", "").upper() != "ACTIVE":
            continue
        allowed = _role_list(meta.get("roles", ""))
        if meta.get("classification", "INTERNAL").upper() != "PUBLIC" and allowed and not (allowed & roles):
            continue
        if best is None or _version_key(meta.get("version", "")) > _version_key(best.get("version", "")):
            best = meta
    if best is None:
        return None
    return {"code": code, "title": best.get("title", ""), "version": best.get("version", ""),
            "effective_date": best.get("effective_date", ""), "body": best["_body"]}


def _version_key(v: str) -> tuple:
    return tuple(int(p) if p.isdigit() else 0 for p in re.split(r"[.\-]", v))


def doc_cite(doc: dict, section: str | None = None) -> dict:
    return {"source": f"{doc['code']} v{doc['version']}", "ref": section or doc["code"], "text": doc["title"]}


# ---------- Kiểm soát văn bản do model viết ----------

COMMITMENT_RE = re.compile(
    r"(cam kết|đảm bảo|bảo đảm|chắc chắn|bồi thường|đền bù|hoàn tiền|miễn phí|giảm giá|lỗi (?:là )?do|"
    r"chịu trách nhiệm|sẽ (?:giao|có xe|hoàn thành|đến|xử lý xong))",
    re.IGNORECASE,
)
NUMBER_RE = re.compile(r"\d[\d.,]*")


def has_commitment(text: str) -> bool:
    return bool(COMMITMENT_RE.search(text or ""))


def numbers_grounded(text: str, allowed: set[str]) -> bool:
    """Mọi con số trong văn bản phải có trong tập số do code tính."""
    normalized = {a.replace(".", "").replace(",", "") for a in allowed}
    for raw in NUMBER_RE.findall(text or ""):
        token = raw.rstrip(".,").replace(".", "").replace(",", "")
        if token and token not in normalized:
            return False
    return True
