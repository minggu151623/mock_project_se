---
code: SOP-TRN-001
title: Quy trình điều phối, thực hiện chuyến vận tải và xử lý sự cố
version: "1.1"
status: ACTIVE
effective_date: 2026-11-01
supersedes: "1.0"
classification: INTERNAL
roles: [DSP, SAL, MGR]
srs_refs: [TRN-02, TRN-03, TRN-04, TRN-05]
owner: Process Owner
---

# 1. Điều phối phân công chuyến (UNASSIGNED → ASSIGNED)
## 1.1 Kiểm tra nguồn lực trống và phân công
- Truy vấn danh sách xe và tài xế trống trong khung giờ `planned_start` – `planned_end`, bảo đảm tải trọng xe đáp ứng khối lượng đơn hàng.
- Nếu cần đổi xe/tài xế hoặc điều chỉnh giờ kết thúc dự kiến (`planned_end`), điều phối (`DSP`) bắt buộc ghi lý do và cung cấp `version` hiện tại của chuyến.

# 2. Thực hiện chuyến và xử lý sự cố (ASSIGNED → COMPLETED)
## 2.1 Cập nhật tuần tự các mốc vận hành
- `PICKED_UP`: ghi thời điểm nhận hàng thực tế, người bàn giao, tình trạng hàng và khối lượng thực tế (nếu khác cam kết phải ghi `discrepancy_note`).
- `IN_TRANSIT`: ghi thời điểm xe bắt đầu rời điểm bốc hàng.
- `DELIVERED`: ghi thời điểm giao hàng, kết quả (`SUCCESS` hoặc `FAILED`), tên người nhận và đính kèm bằng chứng giao nhận (`TRIP_DELIVERY`).
- `COMPLETED`: chỉ thực hiện sau khi giao thành công, đóng hết sự cố mở và giải phóng lịch xe/tài xế tại `released_at`.

## 2.2 Phân cấp xử lý sự cố vận tải và báo cáo Quản lý (Mới ở v1.1)
| Loại sự cố | Mức độ | Hành động bắt buộc |
|---|---|---|
| DELAY / BREAKDOWN nhẹ | Thông thường | `DSP` tạo sự cố, cập nhật `expected_resolution_at`, thông báo `SAL` cập nhật khách |
| DAMAGE (hư hại/mất hàng) hoặc sự cố an toàn | Nghiêm trọng | **Bắt buộc báo cáo và chuyển Quản lý (`MGR`) ngay**, chụp ảnh hiện trường và lập biên bản theo `TPL-TRN-001` bản 1.1 |
| DELIVERY_FAILED | Cần phối hợp | `DSP` ghi sự cố, phối hợp `SAL` xác nhận phương án giao lại hoặc phụ phí (`SAL-08`) |

- Sự cố chỉ được đóng (`resolve`) sau khi có phương án khắc phục cụ thể, thời điểm hoàn tất và đủ bằng chứng đối chiếu.
