# IntelliLight – Nhật ký quyết định

Mỗi quyết định có mã cố định. Quyết định đã chốt được phản ánh vào `docs/architecture.md` và `CLAUDE.md`; muốn đổi thì thêm một mã mới thay thế, không sửa dòng cũ.

| Mã | Ngày | Trạng thái | Quyết định | Lý do | Ảnh hưởng |
| --- | --- | --- | --- | --- | --- |
| D-001 | 13/10/2026 | Đã chốt | Dùng Python 3.12 cho toàn bộ workspace. | Repo và `libsumo` 1.27.1 đang chạy trên 3.12; `CLAUDE.md` cũ ghi 3.11 là sai. | `CLAUDE.md` (Quy ước code), `.python-version`, `pyproject.toml` |
| D-002 | 13/10/2026 | Đã chốt | Đặc trưng thứ nhất của mỗi pha trong state đổi từ `is_green` thành `phase_exists`. Ví dụ state lúc 605 sửa thành `[1; 0,25; ...]`. | Pha đang xanh luôn được xoay lên đầu, nên `is_green` gần như là hằng số và không phân biệt pha khác với pha thiếu. | architecture: Thiết kế RL (State), Hợp đồng model (`feature_order`), Ví dụ số |
| D-003 | 13/10/2026 | Đã chốt | Quyết định và `lane_obs` cùng lưới 5 giây (`sim_time` chia hết cho 5). Sau NEXT, quyết định kế là mốc lưới đầu tiên mà đèn đã ở pha xanh mới; `dt` là bội số của 5. | Chuyển tiếp vàng và đỏ trên bản đồ dài 4–11 giây; không chốt lưới thì reward không ghép được theo `t_next` và dễ lệch một bước. | architecture: Ngữ nghĩa pha và hành động, Mỗi cột lấy từ đâu, Quy ước thời gian, Ví dụ số; `CLAUDE.md` (Chỗ dễ sai) |
| D-004 | 13/10/2026 | Đã chốt | Promoter là lệnh `promote` của `services/trainer`; bỏ `services/promoter`. | Promoter nhỏ, cùng đọc `gold/` và ghi `models/` như Trainer; bớt một image. | architecture: Thành phần, Cấu trúc repo |
| D-005 | 13/10/2026 | Đã chốt | Đèn chỉ có một pha xanh: gán `native` trong `bindings.json`, ghi log với `mode = native`, không vào `transitions`, không tính vào P\_max. `etl` lọc theo `dim_tls.n_green_phases ≥ 2`, không lọc theo `mode`. | Đèn này không có lựa chọn KEEP/NEXT thật; dữ liệu native của đèn nhiều pha vẫn phải giữ làm bài học. | architecture: Ngữ nghĩa pha và hành động, Thiết kế RL (P\_max), Nguồn dữ liệu cho mỗi thế hệ |
| D-006 | 13/10/2026 | Đã chốt | Duyệt các thư viện `pyarrow`, `pydantic`, `fsspec`, `numpy`, `pytest`, `ruff`. | Cần cho schema bronze, cấu hình và payload, lưu trữ, suy luận và kiểm thử. Thư viện khác vẫn phải hỏi trước. | `pyproject.toml` của workspace và `packages/core` |
| D-007 | 13/10/2026 | **Mở** | Có thêm `downstream_occupancy` (độ chiếm chỗ làn ra) vào state không. | Code cũ dùng mật độ làn ra; thêm vào sẽ đổi chiều state (4 × P\_max + 3) và chữ ký model. | Phải chốt trước khi viết hợp đồng `features` ở mốc 1 |
| D-008 | 13/10/2026 | Đã chốt | max green = 120 giây cho mọi đèn. | Code cũ dùng mặc định 60 giây trong `WorldConfig`, lệch với cấu hình 120 giây và với tài liệu. | Hằng số trong cấu hình `intellilight_core`; bộ điều khiển đèn; chuẩn hóa `green_elapsed / 120` |
