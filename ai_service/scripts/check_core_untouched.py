"""Fail nếu nhánh AI có sửa file của phần mềm Stage 1.

Chạy:   python ai_service/scripts/check_core_untouched.py [nhánh gốc, mặc định origin/main]
Kiểm cả commit trên nhánh lẫn thay đổi chưa commit, để chạy được ở máy cá nhân và trên CI.
"""

from __future__ import annotations

import re
import subprocess
import sys

PROTECTED = re.compile(r"^(backend/|frontend/|tests/|scripts/|docs/|requirements(-dev)?\.txt$|pytest\.ini$)")


def _git(*args: str) -> list[str]:
    out = subprocess.run(["git", *args], check=True, capture_output=True, text=True).stdout
    return [line for line in out.splitlines() if line.strip()]


def changed_files(base: str) -> set[str]:
    files = set(_git("diff", "--name-only", f"{base}...HEAD"))
    files |= set(_git("diff", "--name-only", "HEAD"))
    files |= set(_git("ls-files", "--others", "--exclude-standard"))
    return files


def main(argv: list[str]) -> int:
    base = argv[1] if len(argv) > 1 else "origin/main"
    blocked = sorted(f for f in changed_files(base) if PROTECTED.match(f))
    if blocked:
        print("Nhánh AI không được sửa phần mềm Stage 1. Các file sau cần trả lại như cũ:")
        for f in blocked:
            print("  -", f)
        print("Lỗi của Stage 1 thì báo người sở hữu và sửa trên nhánh của phần đó.")
        return 1
    print(f"OK: không có file nào của phần mềm Stage 1 bị đổi so với {base}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
