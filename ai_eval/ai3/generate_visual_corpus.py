"""Generate reproducible, synthetic IDP images/PDFs and gold manifests.

All names, codes, dates, and amounts are fabricated. The acceptance split uses
layouts excluded from development so it can be held out from prompt tuning.
"""

from __future__ import annotations

import argparse
import json
import random
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas


KINDS = {
    "DELIVERY_PROOF": ("BIÊN BẢN GIAO NHẬN", "NGƯỜI NHẬN", "Địa điểm giao"),
    "WAREHOUSE_RECEIPT": ("PHIẾU NHẬP KHO", "THỦ KHO", "Mã lô kho"),
    "RENTAL_HANDOVER": ("BIÊN BẢN BÀN GIAO XE", "NGƯỜI BÀN GIAO", "Biển số xe"),
    "INVOICE": ("HÓA ĐƠN BÁN HÀNG", "ĐƠN VỊ BÁN", "Mã hóa đơn"),
    "PAYMENT_PROOF": ("BIÊN LAI THANH TOÁN", "ĐƠN VỊ NHẬN", "Mã giao dịch"),
}
FIELDS = ("reference_code", "date", "amount_vnd", "quantity")
FONT_PATH = Path(r"C:\Windows\Fonts\arial.ttf")


def generate(root: Path, *, per_type: int = 30, seed: int = 30212) -> int:
    if per_type < 30:
        raise ValueError("Acceptance cần ít nhất 30 tài liệu mỗi loại chứng từ được chọn")
    rng = random.Random(seed)
    if not FONT_PATH.exists():
        raise RuntimeError(f"Không tìm thấy font Unicode: {FONT_PATH}")
    pdfmetrics.registerFont(TTFont("CorpusArial", str(FONT_PATH)))
    count = 0
    for split, count_per_type, layouts in (("development", max(10, per_type // 3), (0,)),
                                          ("acceptance", per_type, (1, 2, 3))):
        folder = root / split
        folder.mkdir(parents=True, exist_ok=True)
        manifest = folder / "cases.jsonl"
        with manifest.open("w", encoding="utf-8", newline="\n") as cases:
            for kind, (title, party_label, extra_label) in KINDS.items():
                for ix in range(count_per_type):
                    case_id = f"{split[:1].upper()}-{kind}-{ix + 1:03d}"
                    layout = layouts[ix % len(layouts)]
                    reference = f"ORD-{rng.randint(1, 999999):06d}"
                    date = f"{rng.randint(1,28):02d}/{rng.randint(1,12):02d}/2026"
                    quantity = rng.randint(1, 80)
                    unit_price = rng.randrange(100, 9000) * 1000
                    amount = unit_price * quantity
                    customer = f"CÔNG TY MÔ PHỎNG {ix % 7 + 1}"
                    plate = f"51A-{(ix * 137 + 1) % 100000:05d}"
                    kilometers = str(20000 + ix * 137)
                    transaction_ref = f"TX-{kind[:3]}-{ix + 1:05d}"
                    values = {"reference_code": reference, "date": date,
                              "amount_vnd": str(amount), "quantity": str(quantity)}
                    missing = ix % 15 == 0
                    mismatch_field = "reference_code" if ix % 10 == 1 else ("quantity" if ix % 10 == 2 else None)
                    if missing:
                        values["amount_vnd"] = None
                    core = dict(values)
                    core.update({"customer_name": customer, "vehicle_plate": plate,
                                 "unit": "kiện", "kilometers": kilometers})
                    if mismatch_field == "reference_code":
                        core["reference_code"] = f"ORD-{(int(reference[-6:]) % 999999) + 1:06d}"
                    elif mismatch_field == "quantity":
                        core["quantity"] = quantity + 1
                    lines = [title, f"Mã chứng từ: {kind[:3]}-{ix + 1:05d}",
                             f"Mã đơn hàng: {reference}", f"Ngày lập: {date}",
                             f"Khách hàng: {customer}", f"Biển số xe: {plate}",
                             f"Số công tơ mét: {kilometers} km",
                             f"Mặt hàng: Kiện hàng mô phỏng {ix % 9 + 1}",
                             f"Số lượng hàng: {quantity} kiện", f"Đơn giá: {unit_price:,} VND".replace(",", "."),
                             f"{party_label}: ĐƠN VỊ MÔ PHỎNG {ix % 7 + 1}",
                             f"{extra_label}: MÔ PHỎNG {ix % 19 + 1:02d}",
                             "Phương thức thanh toán: Chuyển khoản",
                             f"Mã giao dịch: {transaction_ref}"]
                    if values["amount_vnd"] is not None:
                        lines.append(f"Tổng tiền: {amount:,} VND".replace(",", "."))
                    lines.extend(["Ghi chú: DỮ LIỆU TỔNG HỢP DÙNG CHO KIỂM THỬ", "Ký xác nhận: MÔ PHỎNG"])
                    image = _render(lines, layout)
                    quality_warnings = []
                    if ix % 15 == 4:
                        image = image.rotate(1.1, resample=Image.Resampling.BICUBIC, fillcolor="white")
                        quality_warnings.append("SKEW")
                    elif ix % 15 == 5:
                        image = image.filter(ImageFilter.GaussianBlur(radius=0.8))
                        quality_warnings.append("BLUR")
                    png_path = folder / f"{case_id}.png"
                    pdf_path = folder / f"{case_id}.pdf"
                    image.save(png_path, format="PNG", optimize=True)
                    _write_pdf(image, pdf_path)
                    case = {
                        "id": case_id,
                        "group": kind,
                        "input": {"image": png_path.name, "pdf": pdf_path.name,
                                  "document_type": kind, "layout_id": f"{kind}-layout-{layout}"},
                        "expected": {"document_type": kind, "fields": values,
                                     "required_missing": ["amount_vnd"] if missing else [],
                                     "expected_discrepancy": mismatch_field is not None,
                                     "discrepancy_field": mismatch_field,
                                     "expected_quality_warnings": quality_warnings,
                                     "core_snapshot": core},
                    }
                    cases.write(json.dumps(case, ensure_ascii=False) + "\n")
                    count += 1
    acceptance = root / "acceptance"
    rows = [json.loads(line) for line in (acceptance / "cases.jsonl").read_text(encoding="utf-8").splitlines()]
    reviewed = []
    by_type = {}
    for row in rows:
        by_type.setdefault(row["group"], []).append(row)
    for kind, cases in by_type.items():
        for row in cases[:10]:
            expected = row["expected"]
            fields = expected["fields"]
            required = ["document_type", "reference_code", "date", "quantity"]
            if fields.get("amount_vnd") is not None:
                required.append("amount_vnd")
            reviewed.append({
                "id": row["id"], "document_type": kind,
                "input": row["input"],
                "required_facts": {"document_type": kind, **{key: fields.get(key) for key in required if key != "document_type"}},
                "required_numeric_values": {key: fields[key] for key in ("quantity", "amount_vnd") if fields.get(key) is not None},
                "prohibited_conclusions": ["legal_liability", "compensation", "surcharge_approval"],
                "review_fields": {"omitted_required_facts": [], "incorrect_numeric_values": [],
                                  "unsupported_responsibility_conclusion": False},
            })
    (acceptance / "summary_review_cases.jsonl").write_text(
        "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in reviewed), encoding="utf-8")
    return count


def _render(lines: list[str], layout: int) -> Image.Image:
    im = Image.new("RGB", (1240, 1754), "white")
    draw = ImageDraw.Draw(im)
    font = ImageFont.truetype(str(FONT_PATH), 30)
    title_font = ImageFont.truetype(str(FONT_PATH), 42)
    x = 120 if layout != 2 else 190
    y = 130 if layout != 3 else 200
    draw.rectangle((x - 30, y - 35, 1120, 1620), outline=(145, 145, 145), width=3)
    for i, line in enumerate(lines):
        current_font = title_font if i == 0 else font
        gap = 84
        draw.text((x + (30 if layout == 1 and i % 2 else 0), y + i * gap), line,
                  fill=(18, 18, 18), font=current_font)
    if layout == 3:
        for yline in (592, 928, 1180):
            draw.line((x, yline, 1030, yline), fill=(195, 195, 195), width=2)
    return im


def _write_pdf(image: Image.Image, path: Path) -> None:
    c = canvas.Canvas(str(path), pagesize=A4, pageCompression=1)
    width, height = A4
    c.drawImage(ImageReader(image), 0, 0, width=width, height=height, preserveAspectRatio=True)
    c.showPage()
    c.save()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--output", type=Path, default=Path(__file__).parent / "visual_corpus")
    ap.add_argument("--per-type", type=int, default=30,
                    help="Số mẫu trong acceptance cho mỗi loại chứng từ (mặc định 30)")
    args = ap.parse_args()
    print(f"Generated {generate(args.output, per_type=args.per_type)} synthetic documents under {args.output}")


if __name__ == "__main__":
    main()
