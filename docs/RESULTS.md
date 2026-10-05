# Bằng chứng Shared DQN hiện có

Đối chiếu artifact local ngày 06/10/2026. Run `shared_dqn_20261005T073708_173400Z` hoàn tất ngày 05/10/2026. Các artifact trong `outputs/` được Git bỏ qua, nên bản clone có thể không có chúng. Số liệu dưới đây là bản ghi kết quả local, không phải kết quả tự tái tạo trên mọi máy.

## 1. Cấu hình thực nghiệm

| Thuộc tính | Giá trị |
|---|---|
| Scenario | `hcm_dien_bien_phu`, 56 đèn: 48 DQN / 8 native |
| Pha xanh | 46 đèn có 2, 2 đèn có 3, 8 đèn có 1 |
| Observation / action | 15 float32 / 2 KEEP/NEXT |
| Mạng dự đoán của checkpoint | `15 → 128 → 128 → 2`, ReLU |
| Backend | libsumo, SUMO 1.27.1 |
| Ngân sách | 30 episodes × 600 giây, delta 5 giây |
| Green timing | min 10 giây, max 120 giây; clearance lấy từ network |
| Training seed đầu | 123 |
| Validation seeds | 42, 43, 44 |
| Test seeds | 101, 102, 103 |
| Routing seed | 1234; cùng route đã dựng cho mọi policy |
| Tổng transitions / gradient updates cuối | 172.800 / 3.500 |
| Checkpoint được chọn | Episode 20, 115.200 transitions |

Nguồn: `outputs/shared_dqn_20261005T073708_173400Z/{config,manifest,run.finished,best_model,best_validation,test_comparison}.json`.

## 2. Validation và test

Validation chọn episode 20, queue reduction khoảng **8,27%**, tất cả checks của run này đạt trên validation. Test cùng checkpoint cho kết quả:

| Metric trung bình qua test seeds | Native actuated | DQN |
|---|---:|---:|
| Xe dừng toàn mạng trung bình | 476,543 | 479,507 |
| Queue-area (vehicle·s) | 285.925,667 | 287.704,000 |
| Xe hoàn tất route | 1.096,333 | 1.062,667 |
| Xe đã xuất phát | 2.498,667 | 2.472,333 |
| Teleport starts | 7,000 | 13,333 |
| Collision events | 0,000 | 0,333 |

Queue reduction test **−0,622%**, tức hàng chờ tăng khoảng 0,62%. Checks `queue_lower`, `arrived_at_least_98pct`, `teleports_not_higher`, `collisions_not_higher` không đạt; `departed_at_least_98pct` đạt. `improved_under_checks=false`.

**Pipeline train/lưu/nạp/evaluate đã chạy, nhưng model chưa chứng minh cải thiện trên test.** Không dùng kết quả validation thay cho kết luận test hoặc gọi model này là đã đủ điều kiện triển khai ngoài đường. Collision/teleport ở đây là sự kiện mô phỏng, không phải số vụ giao thông thực.

## 3. Phạm vi kết luận

- Validation/test thay đổi SUMO seed nhưng dùng cùng bộ route/nhu cầu; chưa kiểm chứng nhu cầu chưa thấy, map khác hoặc tín hiệu cảm biến thực.
- Trips phát tới gần 3.600 giây nhưng episode hiện chỉ 600 giây; còn nhu cầu chưa phát và xe chưa hoàn tất. Báo cáo phải giữ `waiting_to_depart`/`running` và phạm vi thời gian.
- Reward là âm hàng chờ chuẩn hóa tại làn vào từng đèn; metric queue-area toàn mạng là phép đo khác. Reward tăng không tự bảo đảm queue-area giảm.
- Giá trị trip-wait/duration đang `null` vì world hiện không xuất tripinfo; không thay `null` bằng số 0.
- Nhu cầu và sức chứa `length/7.5` chưa được hiệu chỉnh bằng dữ liệu thực tại TP.HCM.

## 4. Tái đánh giá

Nếu artifact local tồn tại:

```bash
uv run intellilight-rl evaluate \
  --model outputs/shared_dqn_20261005T073708_173400Z/best_model.zip \
  --eval-seeds 101 102 103 --test-seeds 201 202 203
```

Lệnh dùng 101–103 để đối chiếu lại test local. `--test-seeds 201 202 203` giữ hai nhóm config rời nhau cho validation config; nhánh `evaluate` chỉ chạy `eval_seeds`, không tự chạy nhóm `test_seeds`. Muốn đánh giá tổng quát cần nhu cầu/map độc lập và training seed mới, không chỉ chạy lại ba seed đã biết. Xem [hướng dẫn](DQN_GUIDE.md) và [roadmap](ROADMAP.md).
