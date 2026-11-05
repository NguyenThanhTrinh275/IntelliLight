# IntelliLight – Kiểm kê code cũ (DQN online)

Code cũ được giữ ở tag git **`legacy-online-dqn`** (commit `9857eb8`). Thư mục `outputs/` của code cũ không nằm trong git; bản nén `outputs-2026-10-13.tar.gz` (8,6 MB, sha256 `29b7bf3e1de446688037a7678dda3a0d05608708b546a6438d90ccd22a5f9c85`) được đính kèm vào GitHub Release cùng tên tag.

## Code cũ làm gì

- Một model SB3 DQN dùng chung cho mọi đèn, học **online** trực tiếp trong SUMO (libsumo), replay buffer trong bộ nhớ, PyTorch.
- Hành động KEEP/NEXT, giữ chuyển tiếp vàng và đỏ của native; state xoay pha để pha đang xanh đứng đầu, chiều 4 × P\_max + 3.
- State: mật độ làn vào, số xe dừng làn vào, mật độ làn ra, chuẩn hóa theo sức chứa `chiều dài làn / 7,5 m`.
- Reward: −10 × trung bình (số xe dừng / sức chứa) trên các làn vào.
- Log JSON và CSV theo episode; model `.zip` của SB3 kèm chữ ký.

Khác với kiến trúc mới ở gần như mọi hợp đồng: không detector E2, không `queue_ratio`, không bảng bronze, không `action_applied`, không lưới 5 giây cố định, không `metadata.json` hay `model.npz`, kịch bản không có mức lưu lượng và không tách `route_seed`/`sumo_seed`.

## Kết quả cũ

### Shared DQN trên bản đồ Điện Biên Phủ (`outputs/shared_dqn_20261005T073708_173400Z`)

- Bản đồ: 56 đèn, tất cả `actuated` (do `tls.default-type = actuated` trong `osm.netccfg`); 48 đèn có ít nhất 2 pha xanh được điều khiển, P\_max = 3.
- Huấn luyện: 30 episode × 600 giây, lr 3e-4, γ = 0,99, MLP 128 × 128, max green 120 (mặc định trong code là 60, xem D-008).
- Tốc độ: khoảng 96 lần thời gian thực ở 600 giây đầu (lưu lượng còn thấp).
- Tập kiểm tra: 3 seed SUMO (101–103), **cùng tuyến xe với lúc huấn luyện**, không warm-up.

| Chỉ số (trung bình 3 seed) | Native (actuated) | DQN |
| --- | --- | --- |
| Số xe dừng trung bình | 476,5 | 479,5 |
| Xe đến đích | 1096,3 | 1062,7 |
| Tỷ lệ đến đích (đến / xuất phát) | 43,86% | 42,98% |
| Teleport (tổng 3 run) | 21 | 40 |
| Va chạm (tổng 3 run) | 0 | 1 |

Đối chiếu với bốn điều kiện thăng cấp trong `docs/architecture.md` (Đánh giá và thăng cấp), coi native là model hiện tại như ở thế hệ 1:

- **(a) Chờ ít hơn rõ rệt:** không đo được thời gian chờ (cột `completed_trip_wait_s` rỗng). Dùng số xe dừng làm đại lượng thay thế: d\_i = +14,1%, −1,4%, −8,5%, trung bình +1,4%. Với 3 mẫu, cận trên khoảng tin cậy chắc chắn lớn hơn 0, nên **không qua**.
- **(b) Không bỏ sót xe:** **không qua** theo kiểm tra cũ (xe đến đích chỉ bằng 96,9% native, dưới ngưỡng 98%). Theo định nghĩa của cổng mới (tỷ lệ đến đích không giảm quá 2 điểm phần trăm) thì mức giảm trung bình là 0,88 điểm, nên vẫn qua. Riêng seed 101 giảm 3,9 điểm. Ở run 600 giây, tỷ lệ đến đích chủ yếu phản ánh độ dài chuyến nên ít ý nghĩa.
- **(c) Không gây kẹt cứng:** **không qua**. Ngưỡng = max(1,1 × 21; 21 + 5) = 26, DQN có 40 teleport.
- **(d) Không làm tệ ngã tư nào:** không có dữ liệu theo ngã tư.

**Kết luận:** DQN online cũ không qua cổng thăng cấp. Trượt chắc chắn ở (c), trượt (a) theo đại lượng thay thế, và trượt (b) theo kiểm tra cũ. Cũng chưa thắng được native actuated, đúng như tài liệu đã cảnh báo.

### DQN một ngã tư (`outputs/rl_first_result`)

Thí nghiệm sumo-rl trên một ngã tư mẫu, 300 giây, 2000 bước huấn luyện, so với đèn **chu kỳ cố định** (không phải actuated). Thời gian chờ hiện tại trung bình 11,4 giây so với 146,9 giây. Không so sánh trực tiếp được với bản đồ thật, chỉ chứng minh pipeline DQN chạy được.

## Ba đoạn đáng tham khảo

Xem bằng `git show legacy-online-dqn:<đường dẫn>`. Chỉ tham khảo ý tưởng; code mới phải theo hợp đồng trong `packages/core`.

1. **`read_network()`** – `packages/rl/src/intellilight_rl/scenario.py`, dòng 44–95. Đọc `tlLogic` và `connection` từ `net.xml`: tìm pha xanh (có `G`/`g`, không có `y`), làn vào và làn ra mà mỗi pha xanh phục vụ, kiểm tra giữa hai pha xanh có pha vàng, phát hiện đèn nhiều chương trình hoặc pha rẽ nhánh. Dùng cho Scenario Builder, `green_phases()`, `dim_tls` và `dim_lane`.
2. **`encode_observation()`** – `packages/rl/src/intellilight_rl/sumo.py`, dòng 60–80. Xoay vòng để pha đang xanh đứng đầu, điền 0 cho pha thiếu. Dùng cho `features.encode()` (đổi đặc trưng theo D-002 và bảng State).
3. **`TrafficWorld.reset()` và `_read()`** – `packages/rl/src/intellilight_rl/sumo.py`, dòng 101–163. Khởi động `libsumo` (một mô phỏng mỗi tiến trình), dựng chương trình static bằng `setProgramLogic` giữ nguyên pha vàng của native, subscription làn và đèn để đọc nhanh. Dùng cho Simulation Worker và bộ điều khiển đèn.

## Không lặp lại

- Gọi `setPhase` trực tiếp mà không ghi hành động bị từ chối: kiến trúc mới cần `action_requested`, `action_applied`, `rejected_reason`.
- Chuyển sang chương trình RL ngay đầu run thay vì tại biên pha xanh.
- Hằng số rải trong code (`max_green = 60` trong `WorldConfig`, hệ số reward 10, sức chứa 7,5 m mỗi xe, sai với xe máy).
- Đánh giá trên cùng tuyến xe với lúc huấn luyện, chỉ 3 seed, không warm-up.
