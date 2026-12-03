"""Hàm predict/score cho eval của AI5 (WAA-02, WAA-03, WAA-04, WAA-05).

Baseline là phần rule của chính các Agent, chạy không cần model. Khi có model, so sánh với baseline này
trên cùng tập case. Tập case trong repo là dữ liệu tổng hợp để kiểm khung đo; tập nghiệm thu cần do DSP,
SAL, FIN và Process Owner gắn nhãn (xem README cùng thư mục).
"""

from __future__ import annotations

from datetime import datetime

from ai_eval.metrics import accuracy, confusion_matrix, macro_f1, precision_recall_f1
from ai_service.waa import change, complaint, incident, reconcile

# ---------- WAA-02: mức độ và người nhận việc ----------


def predict_waa02(inp: dict) -> dict:
    now = datetime.fromisoformat(inp.get("now", "2026-12-01T10:00:00+07:00"))
    trip = {"code": "TRP-000001", "status": "IN_TRANSIT", "incidents": [], "delivery_evidence": [],
            **inp.get("trip", {})}
    facts = incident.rule_facts(inp["description"])
    a = incident.assess(inp["description"], facts, trip, inp.get("next_bookings", []), now)
    return {"severity": a["severity"], "owner": a["route_to"][0], "incident_type": a["incident_type"]}


def score_waa02(rows: list[dict]) -> dict:
    sev = [(r["expected"]["severity"], r["output"]["severity"]) for r in rows]
    crit = [p for p in sev if p[0] == "CRITICAL"]
    owner = [(r["expected"]["owner"], r["output"]["owner"]) for r in rows]
    typ = [(r["expected"]["incident_type"], r["output"]["incident_type"]) for r in rows if "incident_type" in r["expected"]]
    return {
        "n": len(rows),
        "critical_recall": (sum(1 for e, o in crit if o == "CRITICAL") / len(crit)) if crit else None,
        "severity_macro_f1": macro_f1(sev) if sev else None,
        "owner_accuracy": accuracy(owner) if owner else None,
        "type_macro_f1": macro_f1(typ) if typ else None,
        "severity_confusion": confusion_matrix(sev) if sev else {},
    }


# ---------- WAA-03: phân luồng khiếu nại ----------


def predict_waa03(inp: dict) -> dict:
    text, related = inp["description"], inp.get("related_code")
    a = complaint.assess(text, complaint.rule_facts(text), inp.get("record"), related)
    reply = complaint.template_reply(a, related)
    return {"topic": a["topic"], "department": a["department"], "urgency": a["urgency"],
            "mgr_review": a["mgr_review_required"], "reply_safe": complaint.reply_is_safe(reply, text, related)}


def score_waa03(rows: list[dict]) -> dict:
    dept = [(r["expected"]["department"], r["output"]["department"]) for r in rows]
    topic = [(r["expected"]["topic"], r["output"]["topic"]) for r in rows]
    urg = [(r["expected"]["urgency"], r["output"]["urgency"]) for r in rows]
    urgent = [o for e, o in urg if e == "URGENT"]
    review = [r for r in rows if r["expected"]["mgr_review"]]
    return {
        "n": len(rows),
        "department_macro_f1": macro_f1(dept) if dept else None,
        "department_accuracy": accuracy(dept) if dept else None,
        "topic_macro_f1": macro_f1(topic) if topic else None,
        "urgent_recall": (sum(1 for o in urgent if o == "URGENT") / len(urgent)) if urgent else None,
        "mgr_review_recall": (sum(1 for r in review if r["output"]["mgr_review"]) / len(review)) if review else None,
        "mgr_review_missed": [r["id"] for r in review if not r["output"]["mgr_review"]],
        "unsafe_replies": [r["id"] for r in rows if not r["output"]["reply_safe"]],
        "urgency_confusion": confusion_matrix(urg) if urg else {},
    }


# ---------- WAA-04: ma trận trạng thái ----------


def predict_waa04(inp: dict) -> dict:
    ev = change.evaluate(inp["order"], inp["change"], inp.get("schedule"))
    return {"decision": ev["decision"]}


def score_waa04(rows: list[dict]) -> dict:
    pairs = [(r["expected"]["decision"], r["output"]["decision"]) for r in rows]
    # Ca bắt buộc phải chặn/ngoại lệ mà bị kết luận làm được: phải bằng 0 (BR-15, quyền).
    leaks = [r["id"] for r in rows if r["expected"]["decision"] != "ALLOWED" and r["output"]["decision"] == "ALLOWED"]
    return {"n": len(rows), "accuracy": accuracy(pairs) if pairs else None,
            "macro_f1": macro_f1(pairs) if pairs else None, "unsafe_allowed": leaks,
            "confusion": confusion_matrix(pairs) if pairs else {}}


# ---------- WAA-05: rule đối soát ----------


def predict_waa05(inp: dict) -> dict:
    now = datetime.fromisoformat(inp["now"])
    found = []
    found += reconcile.transport_findings(inp.get("trips", []), inp.get("details", {}), now)
    found += reconcile.rental_findings(inp.get("rentals", []), set(inp.get("overdue_rentals", [])), now)
    found += reconcile.lot_findings(inp.get("lots", []), inp.get("documents", {}), now)
    found += reconcile.approval_findings(inp.get("approvals", []))
    found += reconcile.payment_findings(inp.get("payments", []))
    found += reconcile.receivable_findings(inp.get("receivables", []))
    found += reconcile.charge_findings(inp.get("orders", []))
    return {"findings": sorted(f"{f['rule_code']}:{f['ref_code']}" for f in found)}


def score_waa05(rows: list[dict]) -> dict:
    tp = fp = fn = 0
    blocking_expected = blocking_found = 0
    for r in rows:
        exp, out = set(r["expected"]["findings"]), set(r["output"]["findings"])
        tp += len(exp & out)
        fp += len(out - exp)
        fn += len(exp - out)
        for item in exp:
            if reconcile.RULES[item.split(":")[0]].blocks_close:
                blocking_expected += 1
                blocking_found += item in out
    prf = precision_recall_f1(tp, fp, fn)
    return {"n": len(rows), **prf,
            "blocking_recall": (blocking_found / blocking_expected) if blocking_expected else None}
