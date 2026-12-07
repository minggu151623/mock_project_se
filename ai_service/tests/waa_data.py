"""Dựng dữ liệu nghiệp vụ trên core cho test AI5.

Chỉ dùng trong test: gọi hàm nghiệp vụ của core trên DB tạm của core, giống cách conftest tạo tài khoản.
Code của dịch vụ AI không bao giờ mở DB của core.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from backend import admin, assignments, attachments, fleet, rental_ops, sales, trip_ops, warehouse
from backend.db import connect, write_tx
from backend.timeutil import SYSTEM_TZ

PASSWORD = "Password@123"


def vn(hour: int, minute: int = 0, day: int = 1) -> datetime:
    return datetime(2026, 12, day, hour, minute, tzinfo=SYSTEM_TZ)


class CoreData:
    def __init__(self, tmp_path, clock):
        self.conn = connect(str(tmp_path / "core.sqlite3"))
        self.files_dir = str(tmp_path / "core_files")
        self.clock = clock
        self._customer = None
        self._plates = 0

    def close(self):
        self.conn.close()

    @property
    def now(self) -> datetime:
        return self.clock()

    def user(self, username: str, roles: list[str]) -> None:
        with write_tx(self.conn):
            admin.create_user(self.conn, username=username, full_name=username, password=PASSWORD, roles=roles,
                              must_change_password=False, actor="seed", now=self.now)

    def customer(self) -> dict:
        if self._customer is None:
            with write_tx(self.conn):
                self._customer = sales.create_customer(
                    self.conn, customer_type="BUSINESS", name="Công ty Thử AI5", contact_name="Nguyễn Văn Thử",
                    phone="0908111222", email="ai5@example.test", address="TP. Hồ Chí Minh", actor="sal1",
                    now=self.now)
        return self._customer

    def order(self, service_type: str, service_data: dict, amount_vnd: int = 1_000_000) -> dict:
        c = self.customer()
        now = self.now
        with write_tx(self.conn):
            req = sales.create_request(
                self.conn, service_type=service_type, source="INTERNAL",
                contact={"name": c["name"], "contact_name": c["contact_name"], "phone": c["phone"],
                         "email": c["email"]},
                service_data=service_data, actor="sal1", now=now)
            req = sales.update_request(self.conn, req["code"], version=req["version"], customer_code=c["code"],
                                       actor="sal1", now=now)
            quote = sales.create_quote(self.conn, request_code=req["code"], valid_until="2026-12-05",
                                       service_data=service_data,
                                       lines=[{"description": "Phí dịch vụ", "quantity": 1,
                                               "unit_price_vnd": amount_vnd}], actor="sal1", now=now)
            sales.issue_quote(self.conn, quote["code"], actor="sal1", now=now)
            res = sales.respond_quote_and_create_order(
                self.conn, quote["code"], accepted=True, channel="PHONE", content="Khách đồng ý.", evidence=[],
                payment_due_date="2026-12-10", actor="sal1", now=now)
        return res["order"]

    def transport(self, pickup: datetime, end: datetime, kg: int = 1000) -> dict:
        return self.order("TRANSPORT", {
            "pickup_address": "Cảng Cát Lái", "delivery_address": "KCN Tân Bình", "cargo_description": "Linh kiện",
            "cargo_weight_kg": kg, "planned_pickup_at": pickup.isoformat(), "committed_end": end.isoformat()})

    def rental(self, start: datetime, end: datetime) -> dict:
        return self.order("RENTAL", {"vehicle_type": "TRUCK_2T", "min_capacity_kg": 1000,
                                     "requested_start": start.isoformat(), "requested_end": end.isoformat(),
                                     "purpose": "Chở hàng nội thành"})

    def warehouse(self, expected_in: datetime, expected_out: datetime) -> dict:
        return self.order("WAREHOUSE", {
            "cargo_description": "Hàng tiêu dùng", "expected_in_at": expected_in.isoformat(),
            "expected_out_at": expected_out.isoformat(),
            "lines": [{"item_code": "SP-01", "item_name": "Thùng hàng", "unit_code": "THUNG", "expected_qty": 10}]})

    def vehicle_driver(self, capacity: int = 2000) -> tuple[int, int]:
        self._plates += 1
        with write_tx(self.conn):
            v = fleet.create_vehicle(self.conn, plate_number=f"51C-500.{self._plates:02d}", vehicle_type="TRUCK_2T",
                                     capacity_kg=capacity, status="ACTIVE", actor="dsp1", now=self.now)
            d = fleet.create_driver(self.conn, full_name=f"Tài xế {self._plates}", phone=f"09011100{self._plates:02d}",
                                    status="ACTIVE", actor="dsp1", now=self.now)
        return v["id"], d["id"]

    def assign(self, trip_code: str, vehicle_id: int, driver_id: int, start: datetime, end: datetime) -> dict:
        with write_tx(self.conn):
            return assignments.assign_trip(self.conn, trip_code, vehicle_id=vehicle_id, driver_id=driver_id,
                                           planned_start=start, planned_end=end, actor="dsp1", now=self.now)

    def pickup(self, trip_code: str, at: datetime) -> dict:
        with write_tx(self.conn):
            return trip_ops.pickup(self.conn, trip_code, actual_at=at, handed_over_by="Kho cảng",
                                   cargo_condition="Nguyên đai", actor="dsp1", now=self.now)

    def incident(self, trip_code: str, at: datetime, kind: str = "DELAY") -> dict:
        with write_tx(self.conn):
            trip = trip_ops.create_incident(self.conn, trip_code, incident_type=kind, occurred_at=at,
                                            description="Kẹt xe trên cao tốc", handler_name="Điều phối 1",
                                            actor="dsp1", now=self.now)
        return trip["incidents"][-1]

    def resolve(self, incident: dict, at: datetime) -> None:
        with write_tx(self.conn):
            trip_ops.resolve_incident(self.conn, incident["code"], expected_version=incident["version"],
                                      resolution="Đã thông xe", resolved_at=at, actor="dsp1", now=self.now)

    def reschedule(self, trip_code: str, vehicle_id: int, driver_id: int, start: datetime, end: datetime) -> dict:
        """Điều phối giữ lại lịch xe cho chuyến chưa nhận hàng (TRN-02)."""
        with write_tx(self.conn):
            row = assignments.trip_row(self.conn, trip_code)
            return assignments.change_trip_assignment(
                self.conn, trip_code, expected_version=row["version"], vehicle_id=vehicle_id, driver_id=driver_id,
                planned_start=start, planned_end=end, reason="Xe đến trễ, giữ lại lịch", actor="dsp1",
                now=self.now)

    def deliver(self, trip_code: str, picked: datetime, transit: datetime, delivered: datetime) -> dict:
        """Nhận hàng, vận chuyển rồi giao thành công kèm bằng chứng (TRN-03, TRN-04)."""
        self.pickup(trip_code, picked)
        evidence = self.evidence()
        with write_tx(self.conn):
            trip_ops.start_transit(self.conn, trip_code, actual_at=transit, actor="dsp1", now=self.now)
            return trip_ops.deliver(self.conn, trip_code, actual_at=delivered, result="SUCCESS",
                                    receiver_name="Thủ kho KCN", attachment_codes=[evidence], actor="dsp1",
                                    now=self.now)

    def complete_trip(self, trip_code: str, at: datetime) -> dict:
        with write_tx(self.conn):
            return trip_ops.complete(self.conn, trip_code, released_at=at, actor="dsp1", now=self.now)

    def post(self, doc_code: str) -> dict:
        with write_tx(self.conn):
            return warehouse.post_document(self.conn, doc_code, actor="whs1", now=self.now)

    def hand_over_rental(self, rental_code: str, vehicle_id: int, at: datetime) -> dict:
        """Giữ xe rồi bàn giao cho khách (RNT-01, RNT-03)."""
        evidence = self.evidence()
        with write_tx(self.conn):
            assignments.reserve_rental(self.conn, rental_code, vehicle_id=vehicle_id, actor="dsp1", now=self.now)
            return rental_ops.handover(self.conn, rental_code, actual_at=at, receiver_name="Anh Khách",
                                       odometer_km=1000, body_condition="Bình thường", fuel_level="FULL",
                                       accessories="Đủ", attachment_codes=[evidence], actor="dsp1", now=self.now)

    def return_rental(self, rental_code: str, at: datetime) -> dict:
        evidence = self.evidence()
        with write_tx(self.conn):
            return rental_ops.return_vehicle(self.conn, rental_code, actual_at=at, returned_by="Anh Khách",
                                             odometer_km=1200, body_condition="Bình thường", fuel_level="FULL",
                                             accessories="Đủ", attachment_codes=[evidence], actor="dsp1",
                                             now=self.now)

    def draft_receipt(self, lot_code: str, at: datetime) -> dict:
        lot = warehouse.get_lot(self.conn, lot_code, self.now)
        with write_tx(self.conn):
            return warehouse.create_receipt(self.conn, lot_code, occurred_at=at, counterpart_name="Nhà xe",
                                            lines=[{"lot_line_id": lot["lines"][0]["id"], "quantity": 5}],
                                            actor="whs1", now=self.now)

    def pay(self, order_code: str, amount: int, at: datetime, reference: str | None = None,
            method: str = "CASH") -> dict:
        with write_tx(self.conn):
            res = sales.record_payment(self.conn, order_code, amount_vnd=amount, occurred_at=at,
                                       method=method, reference=reference, note="", actor="fin1",
                                       now=self.now)
        return dict(res["payment"])

    def evidence(self) -> str:
        with write_tx(self.conn):
            att = attachments.store(self.conn, self.files_dir, filename="bang-chung.png",
                                    data=b"\x89PNG\r\n\x1a\n" + b"\x00" * 64, actor="sal1", now=self.now)
        return att["code"]

    def charge(self, order_code: str, amount: int = 200_000) -> dict:
        code = self.evidence()
        with write_tx(self.conn):
            return sales.propose_charge(self.conn, order_code, amount_vnd=amount, reason="Chờ thêm giờ",
                                        evidence=[code], roles={"SAL"}, actor="sal1", now=self.now)

    def new_request(self, phone: str = "0908333444", email: str | None = None) -> dict:
        with write_tx(self.conn):
            return sales.create_request(
                self.conn, service_type="RENTAL", source="INTERNAL",
                contact={"name": "Khách lẻ", "contact_name": "Anh B", "phone": phone, "email": email},
                service_data={"vehicle_type": "TRUCK_2T", "min_capacity_kg": 500,
                              "requested_start": vn(8, day=3).isoformat(), "requested_end": vn(17, day=3).isoformat(),
                              "purpose": "Chuyển nhà"}, actor="sal1", now=self.now)

    def cancel(self, order_code: str) -> None:
        with write_tx(self.conn):
            sales.cancel_order(self.conn, order_code, reason="Khách hủy", actor="mgr1", now=self.now)


def advance_to(clock, at: datetime) -> None:
    clock.advance(seconds=(at - clock()).total_seconds())


__all__ = ["CoreData", "advance_to", "vn", "timedelta"]
