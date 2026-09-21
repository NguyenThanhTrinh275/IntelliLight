# IntelliLight — Input/output các module (contract v1)

Tài liệu này quy định dữ liệu theo [RUNTIME_SPEC.md](RUNTIME_SPEC.md). Timeline, công thức mask/reward, ownership và archive tuân theo đặc tả đó; không còn các lựa chọn “cần chốt” ở bản cũ. Đây là hợp đồng để triển khai, chưa phải schema/code đã được xây dựng.

## 1. Event và envelope chung

| Topic | Producer | Consumer chính |
|---|---|---|
| `traffic.raw` | Worker/Collector | Analytics, Archival |
| `traffic.snapshot` | Worker/Collector | Feature processor, Archival |
| `traffic.feature` | Feature processor | Controller, Analytics, Archival |
| `signal.status` | Worker | State projector/API, Archival |
| `signal.command` | Controller | Worker mục tiêu, Archival |
| `signal.result` | Worker/Actuator | Manager/projector, Analytics, Archival |
| `control.transition` | Worker | Đánh giá, Archival; Training Environment dùng cùng cấu trúc trực tiếp |
| `episode.finished` | Worker | Manager, các producer cần đóng stream, Archival |
| `rl.metrics` | Trainer | MLflow adapter, Analytics/archive của training run |
| `stream.closed` | Mỗi producer | Producer downstream và Archival |

Mọi event được truyền bằng envelope gồm các field sau. Các ví dụ từ mục 3 trở đi là **payload**, không phải toàn bộ Kafka message; publisher phải bọc envelope này.

```json
{
  "schema_version": 1,
  "event_type": "traffic.snapshot",
  "event_id": "ev_snapshot_24",
  "producer_id": "worker_01",
  "producer_seq": 25,
  "simulation_id": "sim_001",
  "episode_id": "ep_001",
  "config_version": "config-v1-a",
  "ownership_epoch": 1,
  "simulation_time": 120,
  "payload": {}
}
```

`payload` phải là object đúng loại event; `{}` ở ví dụ chỉ minh họa envelope, không phải snapshot hợp lệ. Event ID/producer sequence và retry theo RUNTIME_SPEC mục 4. `simulation_time` là thời điểm mô phỏng event được tạo; command copy thời gian của snapshot nguồn, không lấy thời gian máy controller. Envelope result/transition dùng thời điểm hoàn tất tương ứng.

Event điều khiển theo episode bắt buộc đủ context trên. `rl.metrics` thay context simulation/episode/config/epoch bằng `training_run_id`, `training_episode_index`, `model_version`, và `simulation_time` là thời gian môi trường tương ứng. `stream.closed` dùng context theo scope episode hoặc training_run, không ép scope training có simulation ID giả.

Trong payload vòng điều khiển, dùng `intersection_id`, `snapshot_seq`, `decision_id` thay cho `decision_step`. Snapshot/feature busy hoặc final có `decision_id=null`; result/transition giữ decision đã thực thi. `snapshot_seq` tính từ 0 ở t=0 và tăng mỗi 5 s; không suy ra số quyết định từ nó.

Số count là integer không âm, thời lượng giây không âm, queue không âm; số thực phải hữu hạn. Null chỉ được dùng ở field có nghĩa thiếu/không áp dụng được mô tả; thiếu dữ liệu bắt buộc phải báo lỗi. Consumer version 1 từ chối version không hỗ trợ. Schema và fixtures máy đọc được sẽ được nhóm triển khai theo tài liệu này.

## 2. Simulation Manager

Request tạo simulation:

```json
{
  "request_id": "req_create_001",
  "scenario_id": "intersection_01",
  "controller": "DQN",
  "model_version": "dqn-v1",
  "seed": 123,
  "observation_interval": 5,
  "episode_duration": 3600,
  "limits": {"min_green": 10, "max_green": 60, "max_red": 90}
}
```

Baseline dùng `controller="RULE_BASED"`, `model_version=null`. API không nhận alias `decision_interval` của bản cũ. Manager kiểm tra config khả thi, metadata model, scenario rồi tạo immutable config và assignment:

```json
{
  "simulation_id": "sim_001",
  "episode_id": "ep_001",
  "config_version": "config-v1-a",
  "runtime_version": "runtime-v1",
  "state_version": "state-v1",
  "reward_version": "queue-area-v1",
  "worker_id": "worker_01",
  "controller_owner_id": "controller_01",
  "ownership_epoch": 1,
  "scenario_id": "intersection_01",
  "controller": "DQN",
  "model_version": "dqn-v1",
  "seed": 123,
  "simulation_step_length": 1,
  "observation_interval": 5,
  "green_countdown": 5,
  "yellow_duration": 3,
  "limits": {"min_green": 10, "max_green": 60, "max_red": 90},
  "episode_duration": 3600,
  "command_timeout_wall_s": 30,
  "io_timeout_wall_s": 10,
  "close_timeout_wall_s": 60,
  "simulation_status": "CREATED"
}
```

Manager lưu expected producer/topic roster của episode để kiểm tra archive. Lease/heartbeat theo RUNTIME_SPEC mục 8. Start/stop/reset nội bộ mang `request_id`, episode, worker, epoch và config version; retry cùng request không nhân đôi tác động. Reset phải đóng/cách ly episode cũ trước khi cấp ID/epoch mới.

## 3. Collector và trạng thái đèn

### 3.1. `traffic.raw`

Thu mỗi bước SUMO 1 s; số lane mô tả giá trị cuối khoảng. Ví dụ raw kết thúc ở t=121, envelope có simulation_time=121:

```json
{
  "intersection_id": "J01",
  "interval_start": 120,
  "interval_end": 121,
  "lanes": [
    {"lane_id": "N1", "direction": "NORTH", "vehicle_count": 8, "halting_count": 4, "mean_speed": 4.0},
    {"lane_id": "N2", "direction": "NORTH", "vehicle_count": 6, "halting_count": 3, "mean_speed": 3.0},
    {"lane_id": "S1", "direction": "SOUTH", "vehicle_count": 10, "halting_count": 5, "mean_speed": 5.0},
    {"lane_id": "E1", "direction": "EAST", "vehicle_count": 25, "halting_count": 20, "mean_speed": 2.0},
    {"lane_id": "W1", "direction": "WEST", "vehicle_count": 22, "halting_count": 18, "mean_speed": 2.0}
  ],
  "crossings": [{"vehicle_id": "veh_42", "exit_boundary_id": "out_east", "crossed_at": 121, "waiting_time_s": 3}],
  "unfinished_vehicle_count": 71,
  "unfinished_waiting_time_s": 212,
  "teleported_vehicle_ids": [],
  "removed_vehicle_ids": []
}
```

`mean_speed` đơn vị m/s, null nếu lane rỗng. `crossings` chỉ chứa xe mới qua outgoing boundary trong khoảng đó; waiting là bộ đếm tích lũy của từng xe từ lúc vào vùng đo. `unfinished_*` là trạng thái toàn bộ xe đã vào vùng đo nhưng chưa crossing/teleport/remove ở cuối khoảng, gồm cả xe ở internal lane; không cộng các giá trị này giữa các raw. Lane vehicle_count chỉ đếm xe trên incoming lanes nên không nhất thiết bằng unfinished count. Ví dụ trên giả sử không có xe còn ở internal lane.

Teleport/remove không được biến thành crossing; loại trùng dựa trên ID. Không còn field lane `waiting_time` không rõ ngữ nghĩa. Định nghĩa vùng đo, ngưỡng halting, cách lấy mẫu và công thức analytics ở RUNTIME_SPEC mục 7.

### 3.2. `traffic.snapshot`

Ví dụ snapshot ổn định t=120 (NS bắt đầu xanh ở t=98):

```json
{
  "intersection_id": "J01",
  "snapshot_seq": 24,
  "decision_id": "dec_120",
  "decision_required": true,
  "is_final": false,
  "current_phase": "NS_GREEN",
  "transition_state": "STABLE",
  "green_elapsed": 22,
  "red_elapsed_ns": 0,
  "red_elapsed_ew": 22,
  "transition_ends_at": null,
  "worker_id": "worker_01",
  "controller_owner_id": "controller_01",
  "control_config": {
    "observation_interval": 5,
    "green_countdown": 5,
    "yellow_duration": 3,
    "min_green": 10,
    "max_green": 60,
    "max_red": 90
  },
  "lanes": [
    {"lane_id": "N1", "direction": "NORTH", "vehicle_count": 8, "halting_count": 4, "mean_speed": 4.0},
    {"lane_id": "N2", "direction": "NORTH", "vehicle_count": 6, "halting_count": 3, "mean_speed": 3.0},
    {"lane_id": "S1", "direction": "SOUTH", "vehicle_count": 10, "halting_count": 5, "mean_speed": 5.0},
    {"lane_id": "E1", "direction": "EAST", "vehicle_count": 25, "halting_count": 20, "mean_speed": 2.0},
    {"lane_id": "W1", "direction": "WEST", "vehicle_count": 22, "halting_count": 18, "mean_speed": 2.0}
  ]
}
```

Snapshot chứa đủ config và bộ đếm để Spark không ghép thêm signal.status. Config trong payload phải khớp phiên bản immutable trong envelope. Tại t=125 của SWITCH: seq=25, decision=null, required=false, phase=NS_YELLOW, transition=YELLOW, green_elapsed=27, red_elapsed_ew=27, transition_ends_at=128. Lane vẫn phải có dữ liệu mới tại t=125, không dùng lại dữ liệu t=120.

Snapshot t=130: seq=26, phase=EW_GREEN, green_elapsed=2, red_elapsed_ns=2, red_elapsed_ew=0. Nếu còn chạy thì mở decision mới; nếu kết thúc thì decision=null, required=false, is_final=true. Busy snapshot có is_final=false.

### 3.3. `signal.status`

Phát khi trạng thái thay đổi và tại snapshot để UI có giá trị thời gian. Không thay thế snapshot đầu vào điều khiển. Ví dụ t=125:

```json
{
  "intersection_id": "J01",
  "status_seq": 41,
  "active_decision_id": "dec_120",
  "current_phase": "NS_YELLOW",
  "transition_state": "YELLOW",
  "green_elapsed": 27,
  "red_elapsed_ns": 0,
  "red_elapsed_ew": 27,
  "transition_ends_at": 128
}
```

`status_seq` tăng riêng trong episode; projector loại bản cũ. `active_decision_id` dùng liên kết action interval đang thực hiện, không phải lời mời phát command; null khi chưa có action hoặc interval đã đóng.

## 4. Spark Feature Processing

Mỗi snapshot → một feature, kể cả busy/final, giữ context envelope nguồn. Tính queue bằng tổng halting count từng hướng, mask bằng hàm chung RUNTIME_SPEC mục 3; không chờ cửa sổ analytics. Feature t=120:

```json
{
  "source_event_id": "ev_snapshot_24",
  "intersection_id": "J01",
  "snapshot_seq": 24,
  "decision_id": "dec_120",
  "decision_required": true,
  "is_final": false,
  "worker_id": "worker_01",
  "controller_owner_id": "controller_01",
  "queue_north": 7,
  "queue_south": 5,
  "queue_east": 20,
  "queue_west": 18,
  "total_queue": 50,
  "current_phase": "NS_GREEN",
  "transition_state": "STABLE",
  "green_elapsed": 22,
  "red_elapsed_ns": 0,
  "red_elapsed_ew": 22,
  "state_version": "state-v1",
  "state": [7, 5, 20, 18, 0, 22],
  "can_keep": true,
  "can_switch": true,
  "force_switch": false,
  "action_mask": [true, true]
}
```

Busy feature có state=null, mask=[false,false], ba cờ false, decision_required=false. Final stable feature có state và legal mask nhưng decision_required=false. Controller luôn kiểm tra decision_required trước, không chỉ thấy can_keep=true là phát lệnh. Feature giữ simulation_time của snapshot. Mất lane hoặc dữ liệu invalid gây lỗi liên quan episode, không tự điền queue=0.

## 5. Traffic Controller và `signal.command`

Controller chỉ xử lý feature yêu cầu decision đúng owner/epoch. Một decision một output logic; retry cùng command ID. Baseline hoặc model DQN phải ghim từ start, dùng action mask. Ví dụ:

```json
{
  "source_feature_event_id": "ev_feature_24",
  "intersection_id": "J01",
  "snapshot_seq": 24,
  "decision_id": "dec_120",
  "command_id": "cmd_120",
  "worker_id": "worker_01",
  "controller_owner_id": "controller_01",
  "requested_action": "SWITCH",
  "controller": "DQN",
  "model_version": "dqn-v1"
}
```

Epoch/config/simulation/episode nằm trong envelope. Worker so toàn bộ định danh và deadline với decision đang frozen; không tin chỉ một command_id. Không dispatch từ busy/final feature. Model mismatch/loading failure là lỗi start, không dùng baseline ngầm.

## 6. Signal Actuator và `signal.result`

Actuator kiểm tra command, tính mask lại, thực thi qua Coordinator. SWITCH kết thúc tại 128:

```json
{
  "intersection_id": "J01",
  "snapshot_seq": 24,
  "decision_id": "dec_120",
  "command_id": "cmd_120",
  "requested_action": "SWITCH",
  "executed_action": "SWITCH",
  "execution_status": "COMPLETED",
  "overridden": false,
  "reason": null,
  "previous_phase": "NS_GREEN",
  "new_phase": "EW_GREEN",
  "started_at": 120,
  "completed_at": 128,
  "transition_duration": 8
}
```

KEEP result có completed_at=t+5 và transition_duration=0 (không có countdown/vàng); thời lượng giữ thực tế là completed_at-started_at. Bỏ field `success` mơ hồ trong bản cũ: `execution_status=COMPLETED` cho biết hành động thực tế đã hoàn tất, `overridden` cho biết có khác yêu cầu hay không.

Nếu yêu cầu SWITCH nhưng chỉ KEEP hợp lệ: executed_action=KEEP, overridden=true, reason=`MIN_GREEN_NOT_REACHED`. Nếu yêu cầu KEEP nhưng buộc SWITCH: reason=`LIMIT_REQUIRES_SWITCH`. Không có legal action thì fail episode. Command sai epoch/ID, đang busy, trễ hoặc schema sai được ghi diagnostic (`STALE_COMMAND`, `BUSY`, `INVALID_COMMAND`), không tạo result giả cho decision khác. Lỗi giữa thực thi có thể phát result execution_status=FAILED, completed_at/new_phase=null và reason; không dùng làm transition thành công.

## 7. Coordinator và `control.transition`

Coordinator sở hữu timeline và reward. Tại t=130 mới đủ transition của SWITCH 120; envelope simulation_time=130:

```json
{
  "intersection_id": "J01",
  "decision_id": "dec_120",
  "command_id": "cmd_120",
  "start_snapshot_seq": 24,
  "end_snapshot_seq": 26,
  "started_at": 120,
  "ended_at": 130,
  "elapsed_simulation_time": 10,
  "state_version": "state-v1",
  "reward_version": "queue-area-v1",
  "state": [7, 5, 20, 18, 0, 22],
  "action_mask": [true, true],
  "requested_action": 1,
  "executed_action": 1,
  "reward": -428,
  "queue_delta": 16,
  "next_state": [9, 7, 10, 8, 1, 2],
  "next_action_mask": [true, false],
  "terminated": false,
  "truncated": false,
  "valid_for_training": true,
  "reason": null
}
```

Reward ví dụ dùng đúng chuỗi 10 mẫu queue `[50,50,50,50,40,40,40,40,34,34]`, không suy từ hai state. next_state.green_elapsed=2, không phải 0 hoặc 5. Transition được chốt trước khi mở decision tiếp theo; không cần chờ controller/Spark trả feature mới để Worker tính reward, vì dùng cùng hàm feature cục bộ.

Thực thi chuyển pha xong không đồng nghĩa transition xong. Không tạo transition cho snapshot busy. Hủy/override thì valid_for_training=false; lỗi thiếu observation cuối không phát transition giả. Bộ đếm và cách tổng reward theo RUNTIME_SPEC mục 5–6.

## 8. Analytics và dữ liệu API

Analytics đọc raw, result, transition và terminal context. Snapshot/feature phục vụ đối chiếu; metric thời gian phải dựa trên raw 1 s, không chỉ snapshot 5 s. Ví dụ kết quả tạm:

```json
{
  "simulation_id": "sim_001",
  "episode_id": "ep_001",
  "intersection_id": "J01",
  "window_start": 0,
  "window_end": 130,
  "measured_duration_s": 130,
  "coverage": 1.0,
  "average_waiting_time": 3.0,
  "average_queue_length": 14.2,
  "mean_speed": 7.8,
  "throughput": 1,
  "throughput_per_hour": 27.6923076923,
  "unfinished_vehicle_count": 34,
  "unfinished_waiting_time_s": 212,
  "teleported_vehicle_count": 0,
  "quality_flags": [],
  "analytics_status": "PROVISIONAL",
  "archive_status": "WRITING",
  "manifest_id": null
}
```

Đây là ví dụ shape kết quả cả cửa sổ, không phải kết quả suy ra chỉ từ một raw ở mục 3. average waiting có mẫu số là xe đã crossing; chưa có crossing thì null. Queue/speed/time weighting và quality flags theo RUNTIME_SPEC mục 7. FINAL yêu cầu manifest COMPLETE và đủ sample cho cửa sổ. API phải trả rõ requested/actual duration và cửa sổ khi so sánh.

## 9. Archival, `stream.closed` và manifest

Archive tất cả event episode trong roster, gồm cả `signal.status`, `control.transition`, `episode.finished` ngoài bốn topic điều khiển. `rl.metrics` lưu theo training run riêng. Không coi marker là bằng chứng đủ event nếu còn lỗ hổng seq.

Payload marker cho một stream:

```json
{
  "scope": "episode",
  "producer_id": "worker_01",
  "topic": "traffic.snapshot",
  "last_seq": 27,
  "event_count": 27,
  "ledger_digest_algorithm": "sha256",
  "ledger_digest": "<sha256-of-canonical-ledger>"
}
```

Chuỗi trong dấu `<...>` chỉ là placeholder trong tài liệu; implementation phải dùng 64 ký tự hex thật. Ledger canonical là JSON UTF-8 dạng compact của danh sách `[producer_seq,event_id,event_sha256]` sắp xếp theo seq. `event_sha256` tính từ envelope đầy đủ bằng JSON key-sorted, không whitespace, không NaN, không thay đổi nội dung khi retry. V1 chọn publisher phát chính các byte canonical đó; verifier dùng cùng byte đã lưu để tránh sai số serialize float giữa ngôn ngữ.

Manifest archive đã commit chứa `manifest_id`, scope/episode, config version, toàn bộ expected producer ledgers, `objects[]` (key, sha256, row_count, topic), tổng unique count và thời gian verify. Parquet giữ thêm cột `canonical_event_json` là byte event gốc để kiểm tra digest. Marker từng topic với stream rỗng dùng 0/0. Producer đóng theo chuỗi Worker → Feature → Controller ở RUNTIME_SPEC mục 9; không tự đóng vì hết timeout hoặc hết Kafka lag.

Ledger marker và manifest được lưu bền vững cùng dữ liệu audit. Sau 60 s thiếu producer/event: INCOMPLETE, không FINAL. Sau phục hồi có thể verify lại và tạo manifest version mới. Archive tắt trong demo là DISABLED. Marker training dùng scope=training_run và ID run thay vì episode giả.

## 10. RL Training Environment và Trainer

Environment dùng instance SUMO riêng và cùng Coordinator/Actuator/feature/reward. Giao diện:

```text
reset(seed) -> (observation, info)
step(action) -> (next_observation, reward, terminated, truncated, info)
```

`observation` gồm state sáu phần tử và action_mask. `info` chứa decision/command ID, executed action, elapsed_simulation_time, state/reward/config version, queue_delta và valid_for_training. Shape transition ở mục 7 dùng được trực tiếp, không bắt training local đi qua Kafka để hoàn thành step.

KEEP step thường 5 s, SWITCH step 10 s; controller/training không ra quyết định ở snapshot busy. Model dùng gamma theo elapsed time và mask cho next-state target. Time limit hợp lệ vẫn bootstrap; demand exhausted không bootstrap. Hủy có observation hợp lệ thì truncated và không train; lỗi hệ thống raise lỗi, không trả reward/next_state giả.

### `rl.metrics`

Context envelope: training_run_id, training_episode_index, model_version và producer sequence theo scope run/topic. Payload:

```json
{
  "episode_reward": -4280,
  "average_reward": -4510,
  "reward_version": "queue-area-v1",
  "state_version": "state-v1",
  "loss": 0.031,
  "epsilon": 0.18,
  "gamma_5s": 0.99,
  "average_waiting_time": 30.7,
  "valid_transition_count": 80,
  "training_status": "RUNNING"
}
```

average_reward là trung bình tối đa 100 episode training hoàn chỉnh gần nhất trong cùng run; episode lỗi/thiếu reward không tham gia. `loss` null trước lần update đầu, không giả số 0. waiting metric null nếu chưa đo/không có crossing. Metadata artifact phải gồm runtime/state/reward version, state order, phase/action mapping, preprocessing, gamma và config/scenario tương thích. MLflow/MinIO giữ version bất biến, không dùng alias thay đổi giữa episode.

## 11. `episode.finished`

Worker phát sau khi ngừng decision mới, đóng interval hợp lệ và flush event trước terminal. Payload bắt buộc:

| Field | Ý nghĩa |
|---|---|
| `status` | COMPLETED, STOPPED hoặc FAILED |
| `reason` | DEMAND_EXHAUSTED, TIME_LIMIT, USER_STOP, RESET hoặc mã lỗi cụ thể |
| `requested_duration` / `actual_duration` | Horizon cấu hình và thời gian đã chạy thực sự |
| `total_snapshots` | Gồm initial, busy và final snapshot nếu có |
| `total_decisions` | Số decision thật sự đã mở, kể cả decision bị hủy/timeout |
| `total_executed_actions` | Số action thực thi hoàn tất, không tăng cho action dở |
| `total_transitions` | Số interval có đầy đủ state/reward/next-state |
| `total_reward` | Tổng transition nếu reward_complete=true; ngược lại null |
| `partial_reward` / `reward_complete` | Tổng đã biết và cờ đầy đủ; không dùng 0 thay cho mất dữ liệu |
| `terminated` / `truncated` | Terminal tự nhiên hoặc time limit/hủy; lỗi dùng false/false và status=FAILED |

Normal horizon 3600 có thể actual_duration=3605 nếu SWITCH bắt đầu 3595. Không ghi total_decisions=720 cố định. Worker chết không thể phát event thì Manager ghi FAILED vào DB cùng nguyên nhân; không giả làm Worker để phát ledger hoặc total_reward.

## 12. API cho frontend và lifecycle

| Endpoint | Contract tối thiểu |
|---|---|
| `GET /api/scenarios`, `GET /api/models` | Danh mục scenario/model và version tương thích |
| `POST /api/simulations` | Request/response mục 2, HTTP 201; retry request ID trả cùng resource |
| `GET /api/simulations`, `GET /api/simulations/{id}` | Cấu hình, active episode và ba status độc lập |
| `POST /api/simulations/{id}/start` | HTTP 202 khi nhận yêu cầu start; chưa đồng nghĩa RUNNING |
| `POST /api/simulations/{id}/stop` | HTTP 202; STOPPING đến khi Worker đóng có trật tự |
| `POST /api/simulations/{id}/reset` | HTTP 202 + operation ID; trả episode mới khi operation hoàn tất |
| `GET /api/operations/{operation_id}` | PENDING, COMPLETED hoặc FAILED; result chứa ID episode mới khi reset xong |
| `GET /api/simulations/{id}/metrics?episode_id=...` | Metric + cửa sổ, coverage, archive/analytics status và manifest |
| `WS /api/simulations/{id}/events` | Update có episode_id, update_seq, type và payload |

Request thao tác dùng `request_id`; cùng ID khác nội dung trả 409. Cấu hình không hợp lệ trả 422, ID không tồn tại 404, lifecycle không hợp lệ 409; lỗi có dạng `{code,message,details,request_id}`. Enum status ở RUNTIME_SPEC mục 9. UI không coi HTTP 202 là đã xong thao tác.

WS `update_seq` tăng theo simulation, không reset khi đổi episode. Projector loại dữ liệu episode cũ và status_seq cũ. Khi reconnect, subscribe và buffer WS, gọi GET lấy snapshot cùng update_seq, áp dụng các update mới hơn; phát hiện gap thì refetch. WS chỉ là cập nhật UI, không phải nguồn điều khiển đèn hoặc nguồn tính metric chuẩn.

## 13. Checklist đồng bộ implementation

- Không còn dùng decision_interval/decision_step/phase_elapsed hoặc reward queue_delta của bản cũ trong contract mới.
- Thống nhất snapshot/feature busy, terminal mask và nullability; có fixture 120→125→128→130.
- Có test mask theo hai lớp mốc xanh 0/2, override, timeout, duplicate và stale epoch.
- Có fixture reward -428, next green_elapsed=2, delta=16, time-limit bootstrap.
- Có test raw sample gap/duplicate, crossing/teleport, stream rỗng, marker đến trước data và archive thiếu producer.
- JSON Schema/OpenAPI/fixtures và source sẽ được các chủ module triển khai theo đặc tả này; bộ tài liệu không thay thế việc chạy integration test.
