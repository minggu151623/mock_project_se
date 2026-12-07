"""Sinh bộ đánh giá nghiệm thu DỰ THẢO cho Section 1 (SRI-01, SRI-03, SRI-04, SRI-05).

Bộ này do nhóm soạn bằng mẫu câu có nhãn biết trước, để đo pipeline theo đúng chỉ số SRS. Nó CHƯA được
SAL/Process Owner duyệt (AI-NFR-09) và không thay cho tập yêu cầu thật đã ẩn danh. Không dùng khi phát triển
prompt: coi là tập test riêng.

Chạy lại (cố định seed nên ra đúng file cũ):
    .venv/bin/python -m ai_eval.ai1.generate_acceptance
"""

from __future__ import annotations

import json
import random
from pathlib import Path

OUT = Path(__file__).with_name("sri_acceptance.jsonl")
SEED = 2026
REQUIRED = {
    "TRANSPORT": ["pickup_address", "delivery_address", "cargo_description", "cargo_weight_kg", "planned_pickup_at"],
    "RENTAL": ["vehicle_type", "min_capacity_kg", "requested_start", "requested_end", "purpose"],
    "WAREHOUSE": ["cargo_description", "expected_in_at", "expected_out_at", "lines"],
}
PLACES = ["Cảng Cát Lái", "KCN Tân Bình", "KCN Sóng Thần", "Kho Linh Trung", "Quận 7", "Thủ Đức", "Biên Hòa",
          "KCN VSIP Bình Dương", "Long An", "Cảng Hiệp Phước", "Quận 12", "KCN Hiệp Phước", "Dĩ An", "Nhà Bè"]
CARGO = ["linh kiện điện tử", "thùng nước giải khát", "máy may công nghiệp", "vải cuộn", "gạo bao 50 kg",
         "thiết bị y tế", "đồ nội thất", "phân bón", "sơn nước", "giấy cuộn"]
WEIGHTS = [("1.200 kg", 1200), ("800kg", 800), ("2 tấn", 2000), ("1,5 tấn", 1500), ("3.500 kg", 3500),
           ("450 kg", 450), ("5 tấn", 5000), ("2.750 kg", 2750)]
VEHICLES = [("xe tải 2 tấn", 2000), ("xe tải 5 tấn", 5000), ("xe tải 8 tấn", 8000), ("xe van 1 tấn", 1000),
            ("xe tải 3,5 tấn", 3500)]
PURPOSES = ["chở hàng nội thành", "chuyển văn phòng", "chở hàng đi hội chợ", "giao hàng cho đại lý",
            "chở vật tư công trình"]
ITEMS = [("LK-01", "Linh kiện điện tử", "CASE"), ("NGK-24", "Nước giải khát", "CARTON"),
         ("VAI-10", "Vải cuộn", "ROLL"), ("SON-05", "Sơn nước", "BUCKET"), ("GAO-50", "Gạo bao", "BAG")]
UNKNOWN = ["Cho hỏi bên mình có những dịch vụ gì?", "Tôi cần hỗ trợ về hàng hóa, gọi lại giúp tôi.",
           "Công ty mình làm việc đến mấy giờ?", "Bên em muốn hợp tác lâu dài, cần trao đổi thêm.",
           "Cho xin bảng giá chung các dịch vụ.", "Hàng của tôi đang ở đâu rồi?",
           "Cần tư vấn phương án tối ưu chi phí logistics.", "Muốn gặp nhân viên kinh doanh để trao đổi.",
           "Bên mình có làm việc cuối tuần không?", "Gửi giúp hồ sơ năng lực công ty.",
           "Tôi cần xe hoặc kho gì đó, chưa rõ lắm.", "Có chương trình ưu đãi nào cho khách mới không?"]
INTENTS = [("QUOTE", "Xin báo giá. "), ("QUOTE", "Nhờ báo giá giúp. "), ("INFORMATION", "Cho hỏi thông tin. "),
           ("CHANGE", "Tôi muốn thay đổi yêu cầu đã gửi. "), ("COMPLAINT", "Tôi khiếu nại lần trước làm sai, cần xử lý lại. ")]


def _dt(rng: random.Random) -> tuple[str, str]:
    """Ngày 13-28/12/2026 để không có cách đọc ngày/tháng thứ hai (tránh đoạn mơ hồ)."""
    day, hour, minute = rng.randint(13, 28), rng.choice([7, 8, 9, 10, 13, 14, 15, 16]), rng.choice([0, 30])
    iso = f"2026-12-{day:02d}T{hour:02d}:{minute:02d}:00+07:00"
    forms = [f"{hour}:{minute:02d} ngày {day}/12/2026", f"{hour} giờ {minute:02d} ngày {day}/12/2026",
             f"lúc {hour}h{minute:02d} ngày {day} tháng 12 năm 2026"]
    return rng.choice(forms), iso


def _later(rng: random.Random, iso: str) -> tuple[str, str]:
    day = int(iso[8:10])
    end_day = min(day + rng.randint(1, 3), 31)
    hour = rng.choice([16, 17, 18])
    return f"{hour}:00 ngày {end_day}/12/2026", f"2026-12-{end_day:02d}T{hour:02d}:00:00+07:00"


def _contact(rng: random.Random) -> tuple[str, dict]:
    kind = rng.random()
    if kind < 0.35:
        phone = rng.choice(["0909 123 456", "0912.345.678", "0987654321", "+84 903 222 111"])
        return f" Liên hệ {phone}.", {"phone": phone}
    if kind < 0.5:
        email = rng.choice(["mua.hang@abc-trading.vn", "kho.hcm@xyz.com.vn"])
        return f" Email: {email}.", {"email": email}
    return "", {}


def transport(rng: random.Random, i: int, tricky: bool = False) -> dict:
    a, b = rng.sample(PLACES, 2)
    if tricky:  # nhắc chữ "kho" nhưng là vận tải
        a = rng.choice(["kho Bình Dương", "kho Linh Trung", "kho của khách ở Dĩ An"])
    cargo = rng.choice(CARGO)
    w_text, w_kg = rng.choice(WEIGHTS)
    t_text, t_iso = _dt(rng)
    parts = {"pickup_address": (f"lấy hàng tại {a}", a), "delivery_address": (f"giao đến {b}", b),
             "cargo_description": (f"hàng là {cargo}", cargo), "cargo_weight_kg": (f"khoảng {w_text}", w_kg),
             "planned_pickup_at": (f"lấy hàng {t_text}", t_iso)}
    return _compose(rng, i, "TRANSPORT", "Cần xe vận chuyển: ", parts, tricky)


def rental(rng: random.Random, i: int) -> dict:
    v_text, cap = rng.choice(VEHICLES)
    s_text, s_iso = _dt(rng)
    e_text, e_iso = _later(rng, s_iso)
    purpose = rng.choice(PURPOSES)
    parts = {"vehicle_type": (f"thuê {v_text}", v_text), "min_capacity_kg": (f"tải trọng tối thiểu {cap} kg", cap),
             "requested_start": (f"nhận xe {s_text}", s_iso), "requested_end": (f"trả xe {e_text}", e_iso),
             "purpose": (f"mục đích {purpose}", purpose)}
    return _compose(rng, i, "RENTAL", "Cần thuê xe tự lái hoặc có tài xế: ", parts)


def warehouse(rng: random.Random, i: int) -> dict:
    code, name, unit = rng.choice(ITEMS)
    cargo = name.lower()
    in_text, in_iso = _dt(rng)
    out_day = min(int(in_iso[8:10]) + 3, 31)
    out_text, out_iso = f"17:00 ngày {out_day}/12/2026", f"2026-12-{out_day:02d}T17:00:00+07:00"
    qty = rng.choice([20, 50, 120, 300])
    parts = {"cargo_description": (f"gửi lưu kho {cargo}", cargo), "expected_in_at": (f"nhập kho {in_text}", in_iso),
             "expected_out_at": (f"xuất kho {out_text}", out_iso),
             "lines": (f"gồm {qty} {unit.lower()} {name} mã {code}",
                       [{"item_code": code, "item_name": name, "expected_qty": qty, "unit_code": unit}])}
    return _compose(rng, i, "WAREHOUSE", "Cần lưu kho trung chuyển: ", parts)


def _compose(rng: random.Random, i: int, service: str, lead: str, parts: dict, tricky: bool = False) -> dict:
    intent, prefix = rng.choice(INTENTS)
    # Khoảng một nửa số case thiếu 1-2 trường bắt buộc (dùng cho SRI-05).
    drop = rng.sample(REQUIRED[service], rng.choice([1, 2])) if rng.random() < 0.55 else []
    kept = {k: v for k, v in parts.items() if k not in drop}
    keys = list(kept)
    rng.shuffle(keys)
    contact_text, contact = _contact(rng)
    text = prefix + lead + ", ".join(kept[k][0] for k in keys) + "." + contact_text
    group = "transport_tricky" if tricky else service.lower()
    return {"id": f"SRI-{i:03d}", "group": group, "input": {"text": text},
            "expected": {"service_type": service, "intent": intent,
                         "fields": {k: kept[k][1] for k in keys}, "contact": contact,
                         "missing_fields": [k for k in REQUIRED[service] if k in drop]}}


def unknown(rng: random.Random, i: int, text: str) -> dict:
    contact_text, contact = _contact(rng)
    intent = "QUOTE" if "giá" in text else ("COMPLAINT" if "đâu rồi" in text else "INFORMATION")
    return {"id": f"SRI-{i:03d}", "group": "unknown", "input": {"text": text + contact_text},
            "expected": {"service_type": "UNKNOWN", "intent": intent, "fields": {}, "contact": contact,
                         "missing_fields": ["service_type"]}}


def build() -> list[dict]:
    rng = random.Random(SEED)
    cases: list[dict] = []
    i = 1
    for _ in range(28):
        cases.append(transport(rng, i)); i += 1
    for _ in range(8):
        cases.append(transport(rng, i, tricky=True)); i += 1
    for _ in range(26):
        cases.append(rental(rng, i)); i += 1
    for _ in range(26):
        cases.append(warehouse(rng, i)); i += 1
    for text in UNKNOWN:
        cases.append(unknown(rng, i, text)); i += 1
    return cases


def main() -> None:
    cases = build()
    OUT.write_text("\n".join(json.dumps(c, ensure_ascii=False) for c in cases) + "\n", encoding="utf-8")
    missing = sum(1 for c in cases if c["expected"]["missing_fields"])
    print(f"Đã ghi {len(cases)} case vào {OUT.name}; {missing} case thiếu trường (SRI-05).")


if __name__ == "__main__":
    main()
