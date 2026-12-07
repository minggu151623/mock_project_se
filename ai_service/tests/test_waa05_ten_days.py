"""WAA-05: đối chiếu 10 ngày dữ liệu mẫu trên core thật (điều kiện nghiệm thu của SRS).

Kịch bản và nhãn từng ngày nằm ở `ai_eval/ai5/waa05_days.jsonl`. Nhãn ghi tay theo sự kiện của ngày, dùng mã
ký hiệu (T1, L1, P1…); test dựng đúng các sự kiện đó trên core, ánh xạ ký hiệu sang mã thật rồi đối chiếu.

Mỗi ngày MGR chạy đối soát hai lần lúc 18h và kiểm ba điều SRS yêu cầu:
- 100% ngoại lệ chặn đóng ngày được tìm thấy (và không thừa, không thiếu mục nào so với nhãn);
- số liệu khớp query chuẩn: số đếm trong snapshot bằng số ngoại lệ, và bằng chỉ số dashboard của core;
- chạy lại không tạo trùng ngoại lệ.
"""

import json
from collections import Counter
from pathlib import Path

import pytest

from ai_service.waa import reconcile

from .waa_data import PASSWORD, CoreData, advance_to, vn

DAYS = [json.loads(line) for line in
        (Path(__file__).resolve().parents[2] / "ai_eval" / "ai5" / "waa05_days.jsonl").read_text().splitlines()
        if line.strip()]

# Chỉ số dashboard của core dùng làm "query chuẩn" cho rule có định nghĩa tương ứng.
DASHBOARD_METRIC = {"TRIP_OVERDUE": "trips_overdue", "RENTAL_OVERDUE": "rentals_overdue",
                    "REQUEST_UNASSIGNED": "requests_unassigned"}
# Dashboard `trips_overdue` chỉ tính chuyến đã phân công, còn cờ `overdue` của /api/trips (WAA-05 dùng) tính cả
# chuyến UNASSIGNED đã quá hạn (TRN-05). Phần chênh này được tách riêng khi so (GAPS.md #13).
NOT_IN_DASHBOARD = {"TRIP_OVERDUE": lambda issue: issue["detail"].get("status") == "UNASSIGNED"}


def _events(data: CoreData, clock, day: int, refs: dict) -> None:
    """Sự kiện nghiệp vụ trong ngày, đúng như cột `events` của tập nhãn."""
    def at(hour, minute=0):
        advance_to(clock, vn(hour, minute, day=day))
        return vn(hour, minute, day=day)

    if day == 1:
        t1 = data.transport(vn(9), vn(12))
        t2 = data.transport(vn(8, day=3), vn(17, day=3))
        l1 = data.warehouse(vn(10, day=2), vn(10, day=9))
        r1 = data.rental(vn(8, day=8), vn(17, day=9))
        v1, d1 = data.vehicle_driver()
        data.assign(t1["operational_code"], v1, d1, vn(9), vn(12))
        v2, _ = data.vehicle_driver()
        refs.update(T1=t1["operational_code"], T2=t2["operational_code"], L1=l1["operational_code"],
                    R1=r1["operational_code"], order_T1=t1["code"], order_T2=t2["code"], order_L1=l1["code"],
                    vehicle_R1=v2, vehicle_T1=v1, driver_T1=d1)
    elif day == 2:
        refs["incident_T1"] = data.incident(refs["T1"], at(10))
    elif day == 3:
        data.resolve(refs["incident_T1"], at(9))
        refs["receipt_L1"] = data.draft_receipt(refs["L1"], at(9, 5))["code"]
    elif day == 4:
        at(9)
        data.post(refs["receipt_L1"])
        data.reschedule(refs["T1"], refs["vehicle_T1"], refs["driver_T1"], vn(10, day=4), vn(13, day=4))
        at(11, 30)
        data.deliver(refs["T1"], vn(10, day=4), vn(10, 30, day=4), vn(11, day=4))
    elif day == 5:
        data.complete_trip(refs["T1"], at(9))
        refs["P1"] = data.pay(refs["order_T1"], 200_000, at(12))["code"]
    elif day == 6:
        at(9)
        data.cancel(refs["order_T2"])
        at(10)
        refs["C1"] = data.charge(refs["order_L1"])["code"]
    elif day == 7:
        refs["P2"] = data.pay(refs["order_T1"], 100_000, at(12), reference="FT-777", method="BANK_TRANSFER")["code"]
        refs["P3"] = data.pay(refs["order_L1"], 100_000, at(12, 1), reference="ft-777",
                              method="BANK_TRANSFER")["code"]
    elif day == 8:
        at(8)
        data.hand_over_rental(refs["R1"], refs["vehicle_R1"], vn(8, day=8))
        at(9)
        refs["Q1"] = data.new_request()["code"]
    elif day == 10:
        data.return_rental(refs["R1"], at(10))


def _expected(day: dict, refs: dict) -> set[tuple[str, str]]:
    out = set()
    for item in day["expected"]["findings"]:
        rule, ref = item.split(":")
        out.add((rule, refs[ref]))
    return out


@pytest.fixture
def ten_days(tmp_path, clock, core_http):
    data = CoreData(tmp_path, clock)
    yield data
    data.close()


def _login(core_http) -> dict:
    # Phiên core hết hạn sau 30 phút không hoạt động, nên mỗi ngày đăng nhập lại.
    r = core_http.post("/api/auth/login", json={"username": "mgr1", "password": PASSWORD})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def test_ten_days_match_hand_labels_counts_and_rerun(ai, core_http, ten_days, clock, ai_conn):
    assert len(DAYS) == 10
    refs: dict = {}
    report = []
    for n, day in enumerate(DAYS, start=1):
        _events(ten_days, clock, n, refs)
        advance_to(clock, vn(18, day=n))
        headers = _login(core_http)
        first = ai.post("/ai/waa/reconcile/run", headers=headers)
        assert first.status_code == 200, first.text
        second = ai.post("/ai/waa/reconcile/run", headers=headers)
        assert second.status_code == 200, second.text
        run, issues = second.json()["run"], second.json()["issues"]
        expected = _expected(day, refs)
        found = {(i["rule_code"], i["ref_code"]) for i in issues["items"] if i["status"] == "OPEN"}

        # Đúng và đủ so với nhãn ghi tay; riêng mục chặn đóng ngày phải tìm thấy 100%.
        blocking = {k for k in expected if reconcile.RULES[k[0]].blocks_close}
        assert blocking <= found, (day["id"], sorted(blocking - found))
        assert found == expected, (day["id"], "thừa", sorted(found - expected), "thiếu", sorted(expected - found))
        assert issues["summary"]["day_can_close"] is (not blocking), day["id"]
        assert run["status"] == "COMPLETE" and run["business_date"] == day["date"], (day["id"], run["sources"])

        # Số liệu: snapshot khớp danh sách ngoại lệ, và khớp chỉ số dashboard của core.
        assert run["counts"] == dict(Counter(rule for rule, _ in expected)), day["id"]
        dashboard = {m["metric"]: m["value"] for m in
                     core_http.get("/api/fe2/dashboard", headers=headers).json()["metrics"]}
        for rule, metric in DASHBOARD_METRIC.items():
            outside = NOT_IN_DASHBOARD.get(rule, lambda issue: False)
            comparable = [i for i in issues["items"] if i["rule_code"] == rule and not outside(i)]
            assert len(comparable) == dashboard[metric], (day["id"], rule, dashboard[metric])

        # Chạy lại không tạo trùng: hai lần chạy cùng mã ngoại lệ, mỗi ngoại lệ chỉ có một sự kiện DETECTED.
        assert {(i["rule_code"], i["ref_code"]): i["code"] for i in first.json()["issues"]["items"]} == \
            {(i["rule_code"], i["ref_code"]): i["code"] for i in issues["items"]}, day["id"]
        rows = ai_conn.execute("SELECT COUNT(*) FROM waa_recon_issues WHERE business_date=?",
                               (day["date"],)).fetchone()[0]
        detected = ai_conn.execute(
            "SELECT COUNT(*) FROM waa_recon_issue_events e JOIN waa_recon_issues i ON i.code=e.issue_code "
            "WHERE i.business_date=? AND e.action='DETECTED'", (day["date"],)).fetchone()[0]
        assert rows == detected == len(expected), day["id"]
        report.append((day["id"], len(expected), len(blocking)))
    # Tập 10 ngày phủ đủ các nhóm rule có thể dựng trên core.
    covered = {item.split(":")[0] for d in DAYS for item in d["expected"]["findings"]}
    assert len(covered) >= 12 and sum(b for _, _, b in report) >= 10
