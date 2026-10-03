# Kết quả RL đầu tiên — SUMO-RL + DQN

Ngày chạy: 2026-09-30. Scenario mẫu `single-intersection` trong bản SUMO-RL local, một đèn `t`, hai action. DQN của Stable-Baselines3 được train 2.000 bước environment với seed 123; mỗi episode giới hạn 300 giây SUMO, quyết định mỗi 5 giây. Model đã được lưu rồi nạp lại trước khi đánh giá.

Đánh giá DQN và đèn cố định trên cùng các seed 42, 43, 44; mỗi lượt 300 giây mô phỏng:

| Policy | Reward trung bình | Xe dừng trung bình tại mỗi bước | Xe đến đích trung bình | Teleport |
|---|---:|---:|---:|---:|
| Fixed-time | -4,4433 | 10,5889 | 176 | 0 |
| DQN | -0,3467 | 2,9889 | 182 | 0 |

Ở cấu hình thử nghiệm này, DQN có ít xe dừng hơn khoảng 72%. Đây là kết quả **sơ bộ trên một giao lộ và ba seed**, chưa chứng minh DQN sẽ tốt hơn ở bản đồ hoặc nhu cầu giao thông khác. Reward mặc định `diff-waiting-time` cần được đọc cùng các metric khác; `arrived` là xe hoàn tất route trong SUMO.

Tệp thực tế:

- [Model DQN](../outputs/rl_first_result/dqn_single_intersection.zip)
- [Bảng kết quả từng seed](../outputs/rl_first_result/summary.csv)
- [Trung bình hai policy](../outputs/rl_first_result/comparison.json)
- [Cấu hình và hash scenario](../outputs/rl_first_result/metadata.json)
- Trace mỗi lượt: `outputs/rl_first_result/traces/`.

Các tệp trong `outputs/` được bỏ qua bởi Git; chạy lại theo [hướng dẫn](RL_FIRST_RUN.md) để tái tạo trên máy khác. Muốn đưa model vào bản phát hành, cần lưu artifact ở nơi được quản lý thay vì chỉ giữ trong `outputs/`.
