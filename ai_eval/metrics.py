"""Các metric dùng trong điều kiện nghiệm thu của tài liệu yêu cầu AI.

Tính bằng code thuần để ai cũng kiểm lại được, không phụ thuộc thư viện ML.
"""

from __future__ import annotations

from collections import Counter
from typing import Hashable, Iterable, Sequence


def accuracy(pairs: Sequence[tuple[Hashable, Hashable]]) -> float:
    return sum(1 for e, p in pairs if e == p) / len(pairs) if pairs else 0.0


def precision_recall_f1(tp: int, fp: int, fn: int) -> dict:
    p = tp / (tp + fp) if tp + fp else 0.0
    r = tp / (tp + fn) if tp + fn else 0.0
    f = 2 * p * r / (p + r) if p + r else 0.0
    return {"precision": p, "recall": r, "f1": f, "tp": tp, "fp": fp, "fn": fn}


def per_label(pairs: Sequence[tuple[Hashable, Hashable]]) -> dict:
    labels = sorted({e for e, _ in pairs} | {p for _, p in pairs}, key=str)
    out = {}
    for label in labels:
        tp = sum(1 for e, p in pairs if e == label and p == label)
        fp = sum(1 for e, p in pairs if e != label and p == label)
        fn = sum(1 for e, p in pairs if e == label and p != label)
        out[str(label)] = precision_recall_f1(tp, fp, fn)
    return out


def macro_f1(pairs: Sequence[tuple[Hashable, Hashable]]) -> float:
    """Macro F1 trên các nhãn có trong dữ liệu chuẩn (SRI-03, WAA-03, IDP-01)."""
    gold = sorted({e for e, _ in pairs}, key=str)
    table = per_label(pairs)
    return sum(table[str(g)]["f1"] for g in gold) / len(gold) if gold else 0.0


def confusion_matrix(pairs: Sequence[tuple[Hashable, Hashable]]) -> dict:
    counts = Counter((str(e), str(p)) for e, p in pairs)
    labels = sorted({k for pair in counts for k in pair})
    return {"labels": labels, "rows": [[counts.get((e, p), 0) for p in labels] for e in labels]}


def field_scores(cases: Iterable[tuple[dict, dict]], fields: Sequence[str]) -> dict:
    """Precision/recall theo từng trường trích xuất (SRI-04, IDP-01).

    Trường có trong bản chuẩn mà dự đoán thiếu là fn; dự đoán có mà chuẩn không có là fp;
    dự đoán khác giá trị chuẩn là cả fp lẫn fn.
    """
    tally = {f: [0, 0, 0] for f in fields}
    for gold, pred in cases:
        for f in fields:
            g, p = gold.get(f), pred.get(f)
            if g is not None and p is not None and _norm(g) == _norm(p):
                tally[f][0] += 1
            else:
                if p is not None:
                    tally[f][1] += 1
                if g is not None:
                    tally[f][2] += 1
    return {f: precision_recall_f1(*v) for f, v in tally.items()}


def recall_at_k(cases: Iterable[tuple[set, Sequence]], k: int) -> float:
    """Tỷ lệ câu có ít nhất một nguồn chuẩn trong top-k (OKA-01, OKA-02)."""
    items = list(cases)
    hits = sum(1 for gold, ranked in items if gold & set(ranked[:k]))
    return hits / len(items) if items else 0.0


def precision_at_k(cases: Iterable[tuple[set, Sequence]], k: int) -> float:
    """Tỷ lệ ứng viên đúng trong top-k (SRI-02)."""
    items = list(cases)
    if not items:
        return 0.0
    return sum(len(gold & set(ranked[:k])) / k for gold, ranked in items) / len(items)


def _norm(value):
    return " ".join(value.split()).casefold() if isinstance(value, str) else value
