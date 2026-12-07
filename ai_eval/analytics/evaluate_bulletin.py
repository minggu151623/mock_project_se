"""Compare MAA-02 against deterministic Core API baselines and report 10-day coverage."""

import getpass
import json
import os
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx

VN = ZoneInfo("Asia/Ho_Chi_Minh")
CASES = [json.loads(line) for line in Path(__file__).with_name("bulletin_cases.jsonl")
         .read_text(encoding="utf-8").splitlines()]


def _login(client, core_url):
    token = os.getenv("AI_TOKEN")
    if token:
        return {"Authorization": f"Bearer {token}"}
    username = input("Tên tài khoản MGR [mgr1]: ").strip() or "mgr1"
    password = getpass.getpass("Mật khẩu core: ")
    response = client.post(core_url + "/api/auth/login", json={"username": username, "password": password})
    response.raise_for_status()
    return {"Authorization": f"Bearer {response.json()['token']}"}


def _list_all(client, core_url, headers, case):
    items = []
    offset = 0
    expected_total = None
    while expected_total is None or offset < expected_total:
        params = {**case["filters"], "limit": 200, "offset": offset}
        response = client.get(core_url + case["path"], headers=headers, params=params)
        response.raise_for_status()
        page = response.json()
        if expected_total is None:
            expected_total = page["total"]
        elif expected_total != page["total"]:
            raise RuntimeError(f"Core list thay đổi trong lúc phân trang: {case['path']}")
        items.extend(page["items"])
        if not page["items"] and offset < expected_total:
            raise RuntimeError(f"Core trả trang rỗng trước khi đủ dữ liệu: {case['path']}")
        offset += len(page["items"])
    return items


def _parse_utc(value):
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc)


def _expected(case, items, cutoff):
    if case["rule"] == "trip_dashboard_overdue":
        return {
            item["code"] for item in items
            if item.get("status") in {"ASSIGNED", "PICKED_UP", "IN_TRANSIT"}
            and item.get("committed_end")
            and _parse_utc(item["committed_end"]) < cutoff
        }
    if case["rule"] == "rental_dashboard_overdue":
        return {
            item["code"] for item in items
            if item.get("status") == "HANDED_OVER"
            and (item.get("booking") or {}).get("status") == "IN_USE"
            and (item.get("booking") or {}).get("planned_end")
            and _parse_utc(item["booking"]["planned_end"]) < cutoff
        }
    return {item["code"] for item in items}


def evaluate():
    ai_url = os.getenv("AI_BASE_URL", "http://127.0.0.1:8800")
    core_url = os.getenv("AI_CORE_BASE_URL", "http://127.0.0.1:8765")
    now = datetime.now(timezone.utc)
    today = now.astimezone(VN).date()
    with httpx.Client(timeout=30) as client:
        headers = _login(client, core_url)
        dashboard_response = client.get(core_url + "/api/fe2/dashboard", headers=headers)
        dashboard_response.raise_for_status()
        dashboard_data = dashboard_response.json()
        metrics = {entry["metric"]: entry["value"] for entry in dashboard_data["metrics"]}
        cutoff = _parse_utc(dashboard_data["updated_at"])

        source_results = {}
        expected_critical = set()
        expected_by_source = {}
        cases_ok = True
        for case in CASES:
            source_items = _list_all(client, core_url, headers, case)
            expected_codes = _expected(case, source_items, cutoff)
            expected_by_source[case["source_type"]] = expected_codes
            metric = case["dashboard_metric"]
            metric_ok = metric is None or metrics.get(metric) == len(expected_codes)
            source_results[case["source_type"]] = {
                "expected_count": len(expected_codes),
                "dashboard_count": metrics.get(metric) if metric else None,
                "dashboard_match": metric_ok,
            }
            if case["priority"] == "CRITICAL":
                expected_critical.update(expected_codes)
            cases_ok = cases_ok and metric_ok

        bulletin_response = client.get(
            ai_url + "/ai/analytics/bulletin", headers=headers, params={"date": today.isoformat()},
        )
        bulletin_response.raise_for_status()
        bulletin_data = bulletin_response.json()["bulletin"]
        if bulletin_data is None:
            actual_items = []
        else:
            actual_items = bulletin_data["items"]
        source_coverage = {}
        all_sources_match = True
        for case in CASES:
            source_type = case["source_type"]
            actual_codes = {
                item["item_code"] for item in actual_items if item["source_type"] == source_type
            }
            missing_codes = sorted(expected_by_source[source_type] - actual_codes)
            extra_codes = sorted(actual_codes - expected_by_source[source_type])
            matches = not missing_codes and not extra_codes
            source_coverage[source_type] = {
                "expected": len(expected_by_source[source_type]),
                "included": len(actual_codes),
                "missing": missing_codes,
                "unexpected": extra_codes,
                "complete": matches,
            }
            all_sources_match = all_sources_match and matches
        actual_critical = {
            item["item_code"] for item in actual_items if item["priority"] == "CRITICAL"
        }
        missing = sorted(expected_critical - actual_critical)
        extra = sorted(actual_critical - expected_critical)
        today_result = {
            "date": today.isoformat(),
            "bulletin_exists": bulletin_data is not None,
            "critical_expected": len(expected_critical),
            "critical_included": len(actual_critical),
            "missing_critical": missing,
            "unexpected_critical": extra,
            "dashboard_matches": cases_ok,
            "all_sources_match": all_sources_match,
            "pass": (bulletin_data is not None and cases_ok and all_sources_match
                     and not missing and not extra),
            "sources": source_results,
            "source_coverage": source_coverage,
        }

        pilot_days = []
        for day_offset in range(9, -1, -1):
            target = today - timedelta(days=day_offset)
            response = client.get(
                ai_url + "/ai/analytics/bulletin", headers=headers, params={"date": target.isoformat()},
            )
            response.raise_for_status()
            stored = response.json()["bulletin"]
            if stored is None:
                pilot_days.append({"date": target.isoformat(), "exists": False, "critical_complete": False})
                continue
            quality = stored["quality"]
            item_count = sum(item["priority"] == "CRITICAL" for item in stored["items"])
            complete = (
                quality["critical_complete"]
                and quality["critical_expected"] == quality["critical_included"] == item_count
            )
            pilot_days.append({
                "date": target.isoformat(), "exists": True, "critical_complete": complete,
                "expected": quality["critical_expected"], "included": item_count,
            })

    report = {
        "evaluation": "MAA-02",
        "baseline": "Deterministic Core API lists and dashboard metrics; no LLM.",
        "today": today_result,
        "pilot": {
            "days_required": 10,
            "days_with_bulletin": sum(day["exists"] for day in pilot_days),
            "all_critical_complete": all(day["critical_complete"] for day in pilot_days),
            "passed": all(day["exists"] and day["critical_complete"] for day in pilot_days),
            "days": pilot_days,
        },
    }
    reports = Path(__file__).with_name("reports")
    reports.mkdir(exist_ok=True)
    output = reports / f"maa02_{datetime.now():%Y%m%d_%H%M%S}.json"
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    print(f"Report: {output}")


if __name__ == "__main__":
    evaluate()
