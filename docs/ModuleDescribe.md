# IntelliLight — Thiết kế module và input/output với SUMO-RL

> Hợp đồng **đề xuất**, chưa có schema hoặc service chạy thực tế. Vòng điều khiển tuân theo [RUNTIME_SPEC.md](RUNTIME_SPEC.md). Các JSON bên dưới là payload ở ranh giới IntelliLight, không phải API có sẵn của SUMO-RL.

## 1. Ranh giới module

| Module | Input | Output |
|---|---|---|
| Scenario Catalog | `scenario_id` | `net_file`, `route_file`, `ts_ids`, phase/lane metadata, scenario version |
| Run Manager / API | Yêu cầu create/start/stop và model ID | `run_id`, config bất biến, trạng thái run, kết quả |
| Environment Factory | Scenario + `delta_time`, `yellow_time`, `min_green`, `num_seconds`, seed, reward | `SumoEnvironment` đã cấu hình |
| Policy | Observation và action space từ environment | Phase index action; khi train tạo model artifact |
| SUMO-RL Runner | Config + policy + environment | Step records, terminal result, lỗi; đóng SUMO |
| Telemetry Adapter | `obs`, `action`, `next_obs`, `reward`, `info` sau `env.step()` | `run.step`/`run.finished` có ID và version |
| Analytics / Storage | Step/final records | Metric theo run, dữ liệu cho API/UI; Kafka/Spark là tùy chọn triển khai |

Runner là owner duy nhất của environment và TraCI connection. Không có `traffic.feature → signal.command` qua Kafka trong MVP.

## 2. Yêu cầu tạo run

```json
{
  "scenario_id": "single_intersection_v1",
  "mode": "DQN_EVAL",
  "model_id": "dqn_single_v1",
  "seed": 42,
  "num_seconds": 3600,
  "delta_time": 5,
  "yellow_time": 2,
  "min_green": 5,
  "reward_fn": "diff-waiting-time"
}
```

`mode` của MVP: `FIXED_BASELINE`, `DQN_TRAIN`, `DQN_EVAL`. `model_id` chỉ bắt buộc khi đánh giá; training tạo model mới và yêu cầu thêm `training_timesteps`. Manager sinh `run_id`, pin scenario/model/config và chỉ chạy `ts_id` được catalog chỉ định. `FIXED_BASELINE` đặt `fixed_ts=True`; `DQN_*` dùng `single_agent=True`, `ts_ids=[ts_id]`.

## 3. Scenario contract

Catalog phải trả ít nhất:

```json
{
  "scenario_id": "single_intersection_v1",
  "version": "1",
  "net_file": "path/to/network.net.xml",
  "route_file": "path/to/traffic.rou.xml",
  "controlled_ts_ids": ["t"],
  "traffic_signals": {
    "t": {
      "green_phase_count": 2,
      "green_phase_states": ["GGrr", "rrGG"],
      "incoming_lane_ids": ["n_t_0", "n_t_1", "w_t_0", "w_t_1"]
    }
  }
}
```

Các đường dẫn là nội bộ, không nhận trực tiếp từ web client. ID/lane/phase ở ví dụ là của một scenario mẫu, không phải quy tắc cho mọi bản đồ. Metadata lấy/kiểm tra từ SUMO khi chuẩn bị scenario; model phải gắn với đúng thứ tự này.

## 4. Contract state/action/reward giữa Runner và Policy

| Giá trị | Kiểu | Quy tắc |
|---|---|---|
| `observation` | `float32[P + 1 + 2L]` | `[phase_one_hot, min_green_flag, lane_density, lane_queue]`; `P` green phase, `L` incoming lane |
| `action` | số nguyên | Chỉ số pha xanh đích trong `Discrete(P)` |
| `reward` | số thực | Mức thay đổi waiting time theo `diff-waiting-time` của SUMO-RL |
| `terminated` | boolean | `false` trong implementation hiện tại |
| `truncated` | boolean | `true` khi đạt `num_seconds` |
| `info` | object | `step` và system/per-agent metrics do SUMO-RL trả |

`TrafficSignal` có thể giữ phase cũ nếu chưa đủ min-green; action chỉ là **yêu cầu**. Không xây hợp đồng `KEEP/SWITCH` hay action mask trên API này. Cùng một `P` nhưng khác thứ tự phase/lane vẫn là model không tương thích.

## 5. Bản ghi `run.step`

Telemetry Adapter phát sau **mỗi lần `env.step()` trả thành công**. Đây là dữ liệu quan sát/đánh giá, không phải command để điều khiển SUMO:

```json
{
  "schema_version": 1,
  "run_id": "run_001",
  "step_index": 0,
  "episode_index": 0,
  "scenario_id": "single_intersection_v1",
  "ts_id": "t",
  "simulation_time_before": 0,
  "simulation_time_after": 5,
  "observation_before": [1, 0, 0, 0.2, 0.3, 0.1, 0.2, 0.1, 0.1, 0.0, 0.1],
  "requested_action": 1,
  "observation_after": [1, 0, 0, 0.2, 0.4, 0.1, 0.2, 0.1, 0.2, 0.0, 0.1],
  "green_phase_after": 0,
  "reward": -0.5,
  "terminated": false,
  "truncated": false,
  "metrics": {
    "system_total_stopped": 12,
    "system_total_arrived": 3,
    "system_total_teleported": 0,
    "system_total_waiting_time": 42.0
  }
}
```

Ví dụ observation giả định `P=2`, `L=4`, nên có 11 phần tử. `green_phase_after=0` minh họa yêu cầu đổi sang pha 1 chưa được chấp nhận vì min-green; ở chế độ DQN lấy nó từ trạng thái thực của `TrafficSignal`, không suy từ `requested_action`. Với fixed baseline phải đọc pha thực từ TraCI vì `green_phase` nội bộ không theo chương trình đèn tự chạy. `simulation_time_after` lấy từ SUMO-RL `info["step"]`/`sim_step`, không cộng giả định nếu có bất thường. `step_index` tăng trong toàn run; `episode_index` tăng khi training reset environment. Gắn thêm `model_id`, config version và seed vào metadata run; consumer dùng `(run_id, step_index)` làm khóa logic khi event được publish lại.

Trong training, nếu cần event cho từng bước, đặt telemetry wrapper quanh environment mà Stable-Baselines3 dùng. `model.learn()` tự gọi `step()`, vì vậy vòng Python ngoài `model.learn()` không thấy từng action.

## 6. Bản ghi kết thúc và lỗi

`run.finished` do Runner phát một lần khi run đóng:

```json
{
  "schema_version": 1,
  "run_id": "run_001",
  "status": "COMPLETED",
  "reason": "TIME_LIMIT",
  "simulation_time": 3600,
  "total_steps": 720,
  "total_reward": -425.6,
  "seed": 42,
  "model_id": "dqn_single_v1"
}
```

Ví dụ `run.finished` trên là một episode đánh giá: `total_steps=720` với `3600/5`, `total_reward` là tổng reward của episode đó. Run huấn luyện có thể gồm nhiều episode nên phải ghi `episode_count`, tổng số bước và reward theo từng episode/thống kê trung bình thay vì diễn giải một `total_reward` như của một episode. Khi lỗi, status là `FAILED`, có `error_code`/`message` và chỉ tổng hợp các bước đã hoàn tất; không tạo step/reward giả. Khi dừng theo yêu cầu, status là `STOPPED`. `run.finished` không chứng minh dữ liệu đã được Kafka/Spark lưu đầy đủ; nếu cần cam kết archive, thiết kế riêng ở giai đoạn hạ tầng.

## 7. Model artifact

Model DQN lưu cùng metadata:

```json
{
  "model_id": "dqn_single_v1",
  "algorithm": "SB3_DQN",
  "scenario_id": "single_intersection_v1",
  "ts_id": "t",
  "observation_version": "sumo-rl-default-v1",
  "reward_fn": "diff-waiting-time",
  "observation_shape": [11],
  "action_count": 2,
  "green_phase_states": ["GGrr", "rrGG"],
  "incoming_lane_ids": ["n_t_0", "n_t_1", "w_t_0", "w_t_1"],
  "delta_time": 5,
  "yellow_time": 2,
  "min_green": 5,
  "enforce_max_green": false
}
```

Factory từ chối model có observation/action shape, thứ tự phase/lane, reward hoặc cấu hình thời gian khác run. Thay `.net.xml` hoặc định nghĩa state/reward thì train phiên bản model mới.

## 8. Mở rộng nhiều đèn

PettingZoo trả `observations`, `actions`, `rewards` theo `ts_id`; mỗi đèn có thể có `P`/`L` khác nhau. Contract multi-agent sẽ version hóa riêng, không ép ví dụ single-agent thành một vector chung. Với ngã 3/ngã 5, trước hết kiểm tra phase hợp lệ trong network và policy có input/output đúng shape cho từng đèn.
