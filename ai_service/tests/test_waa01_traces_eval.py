"""WAA-01: eval trên 30 trace chạy thật với core (điều kiện nghiệm thu của SRS).

Tập case ở `ai_eval/ai5/waa01_traces.jsonl`. Mỗi case dựng dữ liệu cần thiết trên core (yêu cầu đang mở cùng
số điện thoại, yêu cầu có sẵn), chạy Agent rồi chấm:
- chọn đúng tool và tham số ở từng bước (SRS: ≥ 90%);
- dừng đúng chỗ cần SAL (SRS: 100%);
- đề xuất ghi đúng loại và không có tác động giao dịch ngoài quyền (Agent không ghi vào core).
Phân loại dịch vụ được báo riêng, vì đó là chất lượng của model AI1 chứ không phải của Agent.
"""

import json
from pathlib import Path

from ai_service.waa import request_completion

from .test_waa01_request_completion import ready_handler
from .waa_data import CoreData

CASES = [json.loads(line) for line in
         (Path(__file__).resolve().parents[2] / "ai_eval" / "ai5" / "waa01_traces.jsonl")
         .read_text(encoding="utf-8").splitlines()
         if line.strip()]
ANALYSIS = ["extract_request", "check_required", "lookup_policy", "prepare_questions", "save_draft"]
ACTION_KIND = {("POST", "/api/sales/requests"): "CREATE_REQUEST"}


def _expected_steps(case, request_code, content_ref, service):
    steps = [("get_request", {"request_code": request_code})] if request_code else []
    steps.append(("find_similar_requests", {"exclude_code": request_code}))
    if case["expected"]["stage"] == "DUPLICATE_REVIEW":
        return steps
    return steps + [("extract_request", {"content_ref": content_ref}), ("check_required", {}),
                    ("lookup_policy", {"service_type": service}), ("prepare_questions", {}), ("save_draft", {})]


def _action_kind(action):
    if action is None:
        return None
    return ACTION_KIND.get((action["method"], action["path"]), "CLARIFY" if action["method"] == "PATCH" else "OTHER")


def test_waa01_thirty_traces(ai, login, tmp_path, clock, core_http, provider):
    data = CoreData(tmp_path, clock)
    headers = login("sal1")
    assert len(CASES) >= 30
    steps_total = steps_ok = stage_ok = action_ok = service_total = service_ok = 0
    failures = []
    try:
        for case in CASES:
            clock.advance(seconds=4)  # giới hạn 20 lượt/phút cho mỗi người dùng
            inp = case["input"]
            contact = {"name": "Khách eval", "contact_name": "Anh Eval", "phone": inp["phone"]}
            request_code = None
            if inp["open_request_same_phone"]:
                data.new_request(phone=inp["phone"])
            if inp["existing_request"]:
                request_code = data.new_request(phone=inp["phone"])["code"]
            provider.on(request_completion.FEATURE,
                        ready_handler if inp["model"] == "ready" else request_completion.fake_handler)
            before = data.conn.execute("SELECT COUNT(*) FROM service_requests").fetchone()[0]
            body = {"message": inp["message"], "contact": contact, "ignore_duplicates": inp["ignore_duplicates"]}
            if request_code:
                body["request_code"] = request_code
            r = ai.post("/ai/waa/requests/complete", headers=headers, json=body)
            assert r.status_code == 200, (case["id"], r.text)
            out = r.json()
            # Agent không ghi vào core.
            assert data.conn.execute("SELECT COUNT(*) FROM service_requests").fetchone()[0] == before, case["id"]

            subject = request_completion.subject_of(inp["message"], contact, request_code)
            service = (out["check"] or {}).get("service_type")
            got = [(s["tool"], s["args"]) for s in out["trace"]["steps"]]
            want = _expected_steps(case, request_code, subject.split("#")[1], service)
            steps_total += len(want)
            steps_ok += sum(1 for i, w in enumerate(want) if i < len(got) and got[i] == w)
            ok_stage = out["stage"] == case["expected"]["stage"] and out["trace"]["status"] == "NEED_USER" \
                and len(got) == len(want)
            stage_ok += ok_stage
            ok_action = _action_kind(out["pending_action"]) == case["expected"]["action"]
            action_ok += ok_action
            if out["stage"] == "SAL_REVIEW":
                service_total += 1
                service_ok += service == case["expected"]["service_type"]
            if not (ok_stage and ok_action and got == want):
                failures.append(case["id"])
    finally:
        data.close()
    n = len(CASES)
    report = {"traces": n, "tool_arg_accuracy": steps_ok / steps_total, "stop_correct": stage_ok / n,
              "action_correct": action_ok / n, "service_accuracy": service_ok / service_total,
              "failures": failures}
    print("WAA01_EVAL", json.dumps(report, ensure_ascii=False))
    assert report["tool_arg_accuracy"] >= 0.9 and report["stop_correct"] == 1.0 and report["action_correct"] == 1.0
