# IntelliLight – Input / Output các module

## 1. Các event chính

```text
traffic.raw
traffic.snapshot
traffic.feature
signal.status
signal.command
signal.result
rl.metrics
episode.finished
```

---

# 2. Simulation Manager

## Input

```json
{
  "scenario_id": "intersection_01",
  "controller": "DQN",
  "model_version": "dqn-v1",
  "seed": 123,
  "decision_interval": 5,
  "episode_duration": 3600
}
```

| Thuộc tính | Ý nghĩa |
|---|---|
| `scenario_id` | Scenario SUMO cần chạy |
| `controller` | Loại controller sử dụng |
| `model_version` | Version model RL nếu có |
| `seed` | Seed để tái lập traffic |
| `decision_interval` | Chu kỳ ra quyết định, hiện tại là 5 giây |
| `episode_duration` | Thời lượng một episode |

## Output

```json
{
  "simulation_id": "sim_001",
  "episode_id": "ep_001",
  "scenario_id": "intersection_01",
  "seed": 123,
  "decision_interval": 5,
  "min_green": 10,
  "max_green": 60,
  "max_red": 90,
  "green_countdown": 5,
  "yellow_duration": 3
}
```

| Thuộc tính | Ý nghĩa |
|---|---|
| `simulation_id` | ID simulation |
| `episode_id` | ID episode |
| `scenario_id` | Scenario đang chạy |
| `seed` | Seed simulation |
| `decision_interval` | Chu kỳ decision |
| `min_green` | Thời gian xanh tối thiểu |
| `max_green` | Thời gian xanh tối đa |
| `max_red` | Thời gian đỏ tối đa |
| `green_countdown` | Countdown trước khi rời pha xanh |
| `yellow_duration` | Thời gian đèn vàng |

---

# 3. TraCI Collector

## Input

Collector đọc trực tiếp SUMO qua TraCI.

Các dữ liệu chính:

| Thuộc tính | Ý nghĩa |
|---|---|
| `lane_id` | ID lane |
| `vehicle_count` | Tổng số xe trên lane |
| `halting_count` | Số xe đang gần như đứng yên |
| `mean_speed` | Tốc độ trung bình trên lane |
| `waiting_time` | Thời gian chờ |
| `current_phase` | Pha đèn hiện tại |
| `phase_elapsed` | Pha hiện tại đã chạy bao lâu |
| `simulation_time` | Thời gian simulation |

## Output 1 – `traffic.raw`

```json
{
  "simulation_id": "sim_001",
  "episode_id": "ep_001",
  "intersection_id": "J01",
  "simulation_time": 120,
  "lanes": [
    {
      "lane_id": "N1",
      "vehicle_count": 12,
      "halting_count": 7,
      "mean_speed": 3.2,
      "waiting_time": 41.5
    }
  ]
}
```

### Ý nghĩa

| Thuộc tính | Ý nghĩa |
|---|---|
| `simulation_id` | Simulation tạo event |
| `episode_id` | Episode hiện tại |
| `intersection_id` | Giao lộ |
| `simulation_time` | Thời gian SUMO |
| `lanes` | Danh sách lane |
| `lane_id` | Lane cụ thể |
| `vehicle_count` | Tổng xe trên lane |
| `halting_count` | Xe đang dừng/chờ |
| `mean_speed` | Tốc độ trung bình |
| `waiting_time` | Thời gian chờ |

Mục đích:

```text
analytics
debug
archive
```

---

## Output 2 – `traffic.snapshot`

```json
{
  "simulation_id": "sim_001",
  "episode_id": "ep_001",
  "intersection_id": "J01",
  "decision_step": 24,
  "simulation_time": 120,
  "current_phase": "NS_GREEN",
  "phase_elapsed": 20,
  "lanes": [
    {
      "lane_id": "N1",
      "direction": "NORTH",
      "vehicle_count": 12,
      "halting_count": 7,
      "mean_speed": 3.2
    }
  ]
}
```

### Ý nghĩa

| Thuộc tính | Ý nghĩa |
|---|---|
| `decision_step` | Lần ra quyết định thứ bao nhiêu |
| `simulation_time` | Thời gian simulation |
| `current_phase` | Pha hiện tại |
| `phase_elapsed` | Pha đã chạy bao lâu |
| `lane_id` | Lane cụ thể |
| `direction` | NORTH / SOUTH / EAST / WEST |
| `vehicle_count` | Tổng xe |
| `halting_count` | Xe đang chờ |
| `mean_speed` | Tốc độ trung bình |

Mục đích:

```text
dữ liệu đầu vào cho Spark tại decision point
```

---

## Output 3 – `signal.status`

```json
{
  "simulation_id": "sim_001",
  "intersection_id": "J01",
  "current_phase": "NS_GREEN",
  "phase_elapsed": 20,
  "red_elapsed_ew": 20,
  "transition_state": "STABLE"
}
```

### Ý nghĩa

| Thuộc tính | Ý nghĩa |
|---|---|
| `current_phase` | Pha xanh hiện tại |
| `phase_elapsed` | Pha hiện tại đã chạy bao lâu |
| `red_elapsed_ew` | Hướng EW đã đỏ bao lâu |
| `transition_state` | `STABLE`, `GREEN_COUNTDOWN`, `YELLOW`... |

---

# 4. Spark Feature Processing

## Input

```text
traffic.snapshot
```

Spark tổng hợp lane thành queue theo hướng.

Ví dụ:

```text
N1 halting_count = 4
N2 halting_count = 3

queue_north = 7
```

## Output – `traffic.feature`

```json
{
  "simulation_id": "sim_001",
  "episode_id": "ep_001",
  "intersection_id": "J01",
  "decision_step": 24,
  "queue_north": 7,
  "queue_south": 5,
  "queue_east": 20,
  "queue_west": 18,
  "total_queue": 50,
  "current_phase": "NS_GREEN",
  "phase_elapsed": 20,
  "can_keep": true,
  "can_switch": true,
  "force_switch": false
}
```

### Ý nghĩa

| Thuộc tính | Ý nghĩa |
|---|---|
| `queue_north` | Tổng xe chờ hướng Bắc |
| `queue_south` | Tổng xe chờ hướng Nam |
| `queue_east` | Tổng xe chờ hướng Đông |
| `queue_west` | Tổng xe chờ hướng Tây |
| `total_queue` | Tổng hàng chờ toàn giao lộ |
| `current_phase` | Pha hiện tại |
| `phase_elapsed` | Pha đã chạy bao lâu |
| `can_keep` | Có được giữ pha không |
| `can_switch` | Có được đổi pha không |
| `force_switch` | Có bắt buộc đổi pha do giới hạn không |

---

# 5. Traffic Controller

## Input

```text
traffic.feature
```

State RL:

```text
[
  queue_north,
  queue_south,
  queue_east,
  queue_west,
  current_phase,
  phase_elapsed
]
```

## Output – `signal.command`

```json
{
  "simulation_id": "sim_001",
  "episode_id": "ep_001",
  "intersection_id": "J01",
  "decision_step": 24,
  "requested_action": "SWITCH",
  "controller": "DQN",
  "model_version": "dqn-v1"
}
```

### Ý nghĩa

| Thuộc tính | Ý nghĩa |
|---|---|
| `simulation_id` | Simulation nhận command |
| `episode_id` | Episode nhận command |
| `intersection_id` | Giao lộ cần điều khiển |
| `decision_step` | Decision step tương ứng |
| `requested_action` | `KEEP` hoặc `SWITCH` |
| `controller` | Controller tạo quyết định |
| `model_version` | Model RL đã dùng |

---

# 6. Signal Actuator

## Input

```text
signal.command
signal.status
min_green
max_green
max_red
green_countdown
yellow_duration
```

### Logic

```text
KEEP
→ giữ pha

SWITCH
→ xanh countdown 5s
→ vàng 3s
→ đổi pha
```

Actuator phải kiểm tra giới hạn pha trước khi thực thi.

## Output – `signal.result`

```json
{
  "simulation_id": "sim_001",
  "episode_id": "ep_001",
  "intersection_id": "J01",
  "decision_step": 24,
  "requested_action": "SWITCH",
  "executed_action": "SWITCH",
  "previous_phase": "NS_GREEN",
  "new_phase": "EW_GREEN",
  "success": true,
  "transition_duration": 8,
  "reason": null
}
```

### Ý nghĩa

| Thuộc tính | Ý nghĩa |
|---|---|
| `requested_action` | Controller yêu cầu gì |
| `executed_action` | Actuator thực tế đã làm gì |
| `previous_phase` | Pha trước khi thực thi |
| `new_phase` | Pha sau khi thực thi |
| `success` | Thành công hay không |
| `transition_duration` | Thời gian chuyển pha |
| `reason` | Lý do từ chối/thất bại |

Ví dụ:

```json
{
  "requested_action": "SWITCH",
  "executed_action": "KEEP",
  "success": false,
  "reason": "MIN_GREEN_NOT_REACHED"
}
```

---

# 7. Step Coordinator

## Input

```text
decision_interval
signal.result
simulation status
```

## Output

Không cần Kafka event riêng trong MVP.

Nhiệm vụ:

```text
SUMO chạy
→ đủ 5 giây
→ tạo decision point
→ chờ command
→ cho simulation chạy tiếp
```

---

# 8. Spark Analytics

## Input

```text
traffic.raw
traffic.snapshot
signal.result
```

## Output

```json
{
  "simulation_id": "sim_001",
  "average_waiting_time": 31.4,
  "average_queue_length": 14.2,
  "mean_speed": 7.8,
  "throughput": 642
}
```

### Ý nghĩa

| Thuộc tính | Ý nghĩa |
|---|---|
| `average_waiting_time` | Thời gian chờ trung bình |
| `average_queue_length` | Hàng chờ trung bình |
| `mean_speed` | Tốc độ trung bình |
| `throughput` | Số xe đi qua giao lộ |

---

# 9. Spark Archival / MinIO

## Input

Các event cần lưu dài hạn:

```text
traffic.raw
traffic.snapshot
traffic.feature
signal.command
signal.result
rl.metrics
```

## Output

```text
Parquet files
→ MinIO/S3
```

---

# 10. RL Training Environment

## Input

```text
action = KEEP / SWITCH
```

## Output

```text
next_state
reward
terminated
truncated
info
```

Ví dụ:

```json
{
  "state": [7, 5, 20, 18, 0, 20],
  "action": 1,
  "reward": 12,
  "next_state": [9, 7, 10, 8, 1, 5],
  "terminated": false,
  "truncated": false
}
```

### Ý nghĩa

| Thuộc tính | Ý nghĩa |
|---|---|
| `state` | Trạng thái trước action |
| `action` | `0=KEEP`, `1=SWITCH` |
| `reward` | Điểm đánh giá action |
| `next_state` | Trạng thái sau action |
| `terminated` | Episode kết thúc bình thường |
| `truncated` | Episode bị dừng bởi lỗi/giới hạn |

---

# 11. `rl.metrics`

## Input

Được tạo bởi RL Trainer.

## Output

```json
{
  "training_run_id": "run_001",
  "episode": 500,
  "episode_reward": 84.2,
  "average_reward": 71.5,
  "loss": 0.031,
  "epsilon": 0.18,
  "average_waiting_time": 30.7
}
```

### Ý nghĩa

| Thuộc tính | Ý nghĩa |
|---|---|
| `training_run_id` | ID lần train |
| `episode` | Episode training |
| `episode_reward` | Tổng reward episode |
| `average_reward` | Reward trung bình |
| `loss` | Loss DQN |
| `epsilon` | Mức exploration |
| `average_waiting_time` | Waiting time trung bình |

---

# 12. `episode.finished`

## Producer

```text
SUMO Worker
```

## Output

```json
{
  "simulation_id": "sim_001",
  "episode_id": "ep_001",
  "status": "COMPLETED",
  "end_simulation_time": 3600,
  "total_decision_steps": 720,
  "total_reward": 825.4
}
```

### Ý nghĩa

| Thuộc tính | Ý nghĩa |
|---|---|
| `status` | `COMPLETED`, `FAILED`, `STOPPED` |
| `end_simulation_time` | Thời điểm simulation kết thúc |
| `total_decision_steps` | Tổng số decision point |
| `total_reward` | Tổng reward episode |

---

# 13. 4 contract quan trọng nhất

```text
traffic.snapshot
traffic.feature
signal.command
signal.result
```

Đây là 4 contract nên chốt trước để các team có thể phát triển độc lập.

Luồng:

```text
SUMO / Collector
→ traffic.snapshot
→ Spark
→ traffic.feature
→ Controller
→ signal.command
→ Actuator
→ signal.result
→ SUMO
```
