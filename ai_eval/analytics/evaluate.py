"""Chấm MAA-01 qua hai API thật; tự đăng nhập nếu chưa có AI_TOKEN."""

import getpass
import json
import os
import time
from datetime import datetime
from pathlib import Path

import httpx


def run():
    ai_url = os.getenv("AI_BASE_URL", "http://127.0.0.1:8800")
    core_url = os.getenv("AI_CORE_BASE_URL", "http://127.0.0.1:8765")
    cases = [json.loads(line) for line in Path(__file__).with_name("cases.jsonl").read_text(encoding="utf-8").splitlines()]
    correct, filters, matching, failures = 0, 0, 0, []
    delay = max(6.2, float(os.getenv("MAA01_DELAY_S", "6.2")))
    with httpx.Client(timeout=20) as client:
        token = os.getenv("AI_TOKEN")
        if not token:
            username = input("Tên tài khoản MGR [mgr1]: ").strip() or "mgr1"
            password = getpass.getpass("Mật khẩu core: ")
            login = client.post(core_url + "/api/auth/login", json={"username": username, "password": password})
            login.raise_for_status()
            token = login.json()["token"]
        client.headers["Authorization"] = f"Bearer {token}"
        for i, case in enumerate(cases, 1):
            if i > 1:
                time.sleep(delay)
            body = {key: case[key] for key in ("question", "start", "end")}
            response = client.post(ai_url + "/ai/analytics/query", json=body)
            if response.status_code == 429:
                time.sleep(65)
                response = client.post(ai_url + "/ai/analytics/query", json=body)
            if response.status_code != 200:
                failures.append({"case": i, "question": case["question"], "status": response.status_code,
                                 "error": response.text[:2000]})
                print(f"{i}/{len(cases)}: lỗi {response.status_code}", flush=True)
                continue
            out = response.json()["result"]["output"]
            metric_ok = out["metric"] == case["metric"]
            filter_ok = out["start"] == case["start"] and out["end"] == case["end"]
            correct += metric_ok
            filters += metric_ok and filter_ok
            params = {k: case[k] for k in ("start", "end") if case[k]}
            reference = client.get(core_url + "/api/fe2/dashboard/" + case["metric"], params=params)
            reference.raise_for_status()
            number_ok = metric_ok and filter_ok and out["value"] == reference.json()["value"]
            matching += number_ok
            if not (metric_ok and filter_ok and number_ok):
                failures.append({"case": i, "question": case["question"], "expected_metric": case["metric"],
                                 "actual_metric": out["metric"], "filter_ok": filter_ok,
                                 "number_ok": number_ok})
            print(f"{i}/{len(cases)}: {'đúng' if metric_ok and filter_ok and number_ok else 'sai'}", flush=True)
    report = {"cases": len(cases), "metric_accuracy": correct / len(cases),
              "metric_and_filter_accuracy": filters / len(cases), "number_match": matching / len(cases),
              "model": os.getenv("AI_LLM_MODEL", "gemini-3.5-flash-lite"), "failures": failures}
    reports = Path(__file__).with_name("reports")
    reports.mkdir(exist_ok=True)
    output = reports / f"maa01_{datetime.now():%Y%m%d_%H%M%S}.json"
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    print(f"Report: {output}")


if __name__ == "__main__":
    run()
