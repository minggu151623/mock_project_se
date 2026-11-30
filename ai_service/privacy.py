"""Che dữ liệu cá nhân trước khi gửi model, rồi trả lại giá trị thật trong kết quả.

Chỉ che thứ model không cần để làm việc: số điện thoại, email, số giấy tờ. Không che mã nghiệp vụ,
biển số, số tiền, địa chỉ (AI-NFR-08: giữ nguyên mã, số tiền, đơn vị, ngày, biển số).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

PATTERNS: tuple[tuple[str, re.Pattern], ...] = (
    ("EMAIL", re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")),
    # Số điện thoại Việt Nam: 0xxxxxxxxx hoặc +84xxxxxxxxx, cho phép dấu cách/chấm/gạch giữa các nhóm.
    ("SDT", re.compile(r"(?<![\w-])(?:\+84|0)(?:[\s.-]?\d){8,10}(?![\w-])")),
    # CCCD 12 số hoặc CMND 9 số đứng riêng.
    ("GIAYTO", re.compile(r"(?<![\w-])(?:\d{12}|\d{9})(?![\w-])")),
)


@dataclass
class Masker:
    mapping: dict[str, str] = field(default_factory=dict)
    _reverse: dict[str, str] = field(default_factory=dict)
    _counts: dict[str, int] = field(default_factory=dict)

    def mask(self, text: str) -> str:
        for kind, pattern in PATTERNS:
            text = pattern.sub(lambda m, k=kind: self._placeholder(k, m.group(0)), text)
        return text

    def _placeholder(self, kind: str, value: str) -> str:
        if value in self._reverse:
            return self._reverse[value]
        self._counts[kind] = self._counts.get(kind, 0) + 1
        ph = f"[{kind}_{self._counts[kind]}]"
        self.mapping[ph] = value
        self._reverse[value] = ph
        return ph

    def unmask(self, value):
        if isinstance(value, str):
            for ph, original in self.mapping.items():
                value = value.replace(ph, original)
            return value
        if isinstance(value, list):
            return [self.unmask(v) for v in value]
        if isinstance(value, dict):
            return {k: self.unmask(v) for k, v in value.items()}
        return value
