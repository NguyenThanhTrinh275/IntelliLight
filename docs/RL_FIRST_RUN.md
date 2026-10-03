# Chạy kết quả RL đầu tiên

Máy cần có binary `sumo`, biến `SUMO_HOME` và dependency trong `pyproject.toml`/`uv.lock`. Bản SUMO-RL hiện được cài dạng editable từ `RL/sumo-rl`; thư mục này phải có mặt trên máy chạy.

Từ thư mục gốc IntelliLight:

```bash
uv sync --locked
uv run python scripts/rl_first_result.py
```

Script huấn luyện Stable-Baselines3 DQN trên giao lộ mẫu `single-intersection` trong 2.000 bước environment, mỗi episode 300 giây SUMO. Sau đó nó **nạp lại model đã lưu** và đánh giá DQN cùng đèn fixed-time trên các seed 42, 43, 44. Cùng seed nghĩa là cùng nguồn ngẫu nhiên của SUMO cho từng cặp đánh giá; các chính sách có thể tạo trạng thái giao thông khác nhau khi chạy.

Kết quả mặc định được ghi ở `outputs/rl_first_result/`:

- `dqn_single_intersection.zip`: model đã huấn luyện.
- `metadata.json`: scenario, hash của network/route, tham số và shape.
- `summary.csv`: kết quả từng policy/seed.
- `comparison.json`: trung bình theo policy qua ba seed.
- `traces/*.csv`: reward và metric sau từng bước đánh giá.

Chạy nhanh hơn để kiểm tra pipeline:

```bash
uv run python scripts/rl_first_result.py --train-steps 200 --episode-seconds 120 --eval-seeds 42
```

Các chỉ số chính: `total_reward` (cao hơn tốt hơn), `mean_stopped` (thấp hơn tốt hơn), `arrived` (cao hơn tốt hơn) và `teleported` (thấp hơn tốt hơn). `mean_current_waiting_time_s` là trung bình các snapshot thời gian chờ của **xe đang có trong mô phỏng**, không phải tổng thời gian chờ của mọi xe trong episode. Kết quả ít bước huấn luyện chỉ chứng minh pipeline chạy được; chưa đủ để khẳng định DQN tốt hơn baseline.
