# SUMO-RL hoạt động như thế nào?

**SUMO-RL biến mô phỏng giao thông SUMO thành môi trường học tăng cường (RL).** Nó mở SUMO, đọc tình trạng xe, điều khiển đèn và trả kết quả cho thuật toán học. DQN/PPO đến từ thư viện khác; repo chỉ có Q-learning dạng bảng làm ví dụ.

## Environment và agent

Một `SumoEnvironment` chạy **cả bản đồ**:

- `.net.xml`: đường, làn, giao lộ, đèn và các pha đèn.
- `.rou.xml`: tuyến đường và luồng xe.

Mỗi đèn được điều khiển là một `TrafficSignal` (một agent). Bản đồ có một hay nhiều giao lộ đều dùng được, kể cả ngã 3/ngã 5, miễn SUMO đã định nghĩa các pha hợp lệ. Các giao lộ có thể có số làn và số pha khác nhau.

## State, action, reward, policy

| Thành phần | Mặc định trong SUMO-RL |
|---|---|
| **State** | Pha xanh hiện tại, cờ đã đủ thời gian xanh tối thiểu, mật độ và hàng đợi trên từng làn đi vào đèn đó. |
| **Action** | Chọn **chỉ số pha xanh đích**. Chọn pha đang xanh là giữ; chọn pha khác thì chuyển vàng rồi sang pha mới nếu đủ `min_green`. |
| **Reward** | Mức thay đổi tổng thời gian chờ. Có thể đổi sang queue, speed, pressure, CO₂ hoặc hàm tự viết. |
| **Policy** | Q-learning mẫu trong repo, hoặc DQN của Stable-Baselines3/RLlib PPO ở bên ngoài. |

## Một bước chạy

```text
SUMO → SUMO-RL đọc state → policy chọn action
     → env.step(action) cho SUMO chạy thêm delta_time giây
     → state mới + reward → lặp lại
```

`reset()` mở một episode. SUMO-RL dùng TraCI để đọc xe và đổi đèn. Nếu action đổi pha hợp lệ, vàng bắt đầu ngay và nằm trong khoảng `delta_time`.

## Áp dụng cho IntelliLight

**Có.** MVP một đèn có thể dùng `SumoEnvironment(single_agent=True, ts_ids=[id_đèn])` và DQN của Stable-Baselines3. Với nhiều đèn, dùng API PettingZoo của SUMO-RL và policy phù hợp cho từng đèn.

[Kiến trúc IntelliLight mới](ArchitectDoc.md) đã chọn state/action/reward mặc định của SUMO-RL. Thiết kế cũ dùng `KEEP/SWITCH`, countdown 5 giây và reward queue-area không còn là contract MVP; muốn giữ các quy tắc đó phải tùy biến environment.

Mã nguồn: [`SumoEnvironment`](../RL/sumo-rl/sumo_rl/environment/env.py), [`TrafficSignal`](../RL/sumo-rl/sumo_rl/environment/traffic_signal.py), [`DefaultObservationFunction`](../RL/sumo-rl/sumo_rl/environment/observations.py), [ví dụ DQN](../RL/sumo-rl/experiments/dqn_2way-single-intersection.py).
