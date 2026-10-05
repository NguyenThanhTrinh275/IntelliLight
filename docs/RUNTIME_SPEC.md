# IntelliLight — Runtime Shared DQN

Cập nhật 06/10/2026. Mục 1–6 mô tả code hiện tại. Mục 7 là quy tắc cho hạ tầng mục tiêu chưa triển khai. Tham chiếu [model contract](DQN_MODEL_CONTRACT.md) và [module contract](ModuleDescribe.md).

## 1. Cấu hình và clock hiện tại

| Trường trong packages/rl/configs/shared_dqn.json | Giá trị hiện tại | Ý nghĩa |
|---|---:|---|
| episodes | 30 | Ngân sách episode training |
| seconds | 600 | Giới hạn mỗi episode; dương và chia hết cho delta |
| delta | 5 | Khoảng giữa hai quyết định chung |
| min_green / max_green | 10 / 120 s | Thời gian xanh tối thiểu để NEXT có hiệu lực / thời lượng green program RL |
| teleport | 300 s | time-to-teleport của SUMO; là cơ chế mô phỏng |
| backend | libsumo | Có thể đổi traci; view luôn dùng traci |
| sumo_threads / eval_workers | 1 / 2 | Luồng SUMO / process đánh giá |
| train_seed | 123 | Seed đầu của episode train và DQN lúc khởi tạo |
| eval_seeds / test_seeds | 42,43,44 / 101,102,103 | Validation / held-out SUMO seeds |
| routing_seed | 1234 | Seed dựng route cache |
| telemetry | false | Bật để ghi steps.jsonl |

SUMO bước 1 giây. Clearance lấy nguyên phase state và duration từ network; không có tham số `yellow_time` chung trong config mới. Thời gian simulation và wall-clock được đo riêng. Registry/timing theo từng nút giao chưa có; world hiện áp min/max/delta chung.

## 2. Chu kỳ reset và step

1. prepare_scenario hash network/trips, chạy duarouter strict khi cache thiếu, trích đèn/lane/phase; có ít nhất một đèn với >=2 pha xanh.
2. TrafficWorld.reset mở SUMO; native baseline giữ program gốc. Chế độ RL tạo program static cho đèn đủ điều kiện, green duration=max_green và giữ native clearance.
3. Subscribe lane vehicle/halting count, signal phase/spent-duration và counters simulation; đọc observation đầu episode.
4. Policy nhận một observation mỗi đèn; training qua SharedSignalVecEnv, evaluate/view dùng deterministic predict.
5. world.step kiểm tra mảng action shape `(N,)`, chỉ 0/1; xử lý yêu cầu trước khi tiến clock.
6. Chạy delta lần simulationStep(1 giây), cộng arrived/departed/teleport mỗi giây; đọc state mới, tính local reward và metrics.
7. Nếu bật telemetry, ghi run.step; trả `(observations, rewards, done, metrics)`. Khi time >= seconds thì done=true.

SharedSignalVecEnv trả done đồng thời cho các slot, lưu terminal_observation và TimeLimit.truncated, rồi reset world cho episode mới theo SB3. Các slot cùng một simulation, không phải các environment độc lập.

## 3. Action KEEP/NEXT

| Action | Điều kiện/hành vi |
|---:|---|
| 0 — KEEP | Không gọi setPhase; SUMO tiếp tục program và có thể tự chuyển khi hết green duration |
| 1 — NEXT | Nếu đang green và spent >= min_green, setPhase sang native phase index kế tiếp; nếu không thì bỏ qua yêu cầu |

NEXT bắt đầu clearance kế tiếp, rồi SUMO tự qua vàng/toàn đỏ đến green tiếp theo. Nó không chọn trực tiếp green target và không cắt clearance. KEEP không giữ xanh vô hạn: thời lượng green trong program RL là max_green. Mốc quyết định có thể rơi trong vàng/toàn đỏ; lúc đó yêu cầu NEXT không có hiệu lực.

Factory hiện từ chối nhiều program cho một ID đèn, phase có `next` branched, thiếu yellow giữa hai green, clearance duration không nguyên/dương hoặc green không có làn vào. Những kiểm tra này chưa phải kiểm chứng toàn bộ movement conflict, ưu tiên hoặc max-red.

## 4. Observation và reward

Observation version: `relative-phase-density-queue-downstream-v1`; size `4P_max+3`. Xem công thức, thứ tự và padding trong [DQN_MODEL_CONTRACT](DQN_MODEL_CONTRACT.md). Action version `keep-next-native-clearance-v1`.

Reward version `negative-mean-normalized-queue-x10-v1`. Với incoming lanes duy nhất của đèn i:

```text
r_i(t) = -10 × mean(min(halting_count(lane,t) / capacity(lane), 1))
capacity(lane) = max(length_m / 7.5, 1)
```

Reward là snapshot tại decision point, trong [-10,0]; cao hơn tức ít hàng chờ chuẩn hóa hơn. Nó không phải diff-waiting-time hoặc tích phân queue-area. SB3 replay buffer nhận local reward từng slot. Mean reward trong report được tổng hợp qua đèn và bước, không phải reward joint cho cả mạng.

## 5. Metric, telemetry và kết thúc

| Metric | Phạm vi/đơn vị/cách lấy |
|---|---|
| mean_stopped | Toàn world: mean halting từ SUMO summary từng giây, vehicle |
| queue_area_vehicle_s | Tổng halting mỗi giây × 1 s trên whole world |
| arrived / departed / teleport_starts | Counter tích lũy sự kiện từng giây, reset mỗi episode |
| running / waiting_to_depart | Snapshot số xe đang chạy / chưa được chèn |
| collision_events | SUMO statistics; null nếu không có dữ liệu |
| per-signal mean_stopped | Mean tổng halting trên incoming lanes của signal tại các quyết định; có thể trùng lane giữa signal |
| completed_trip_wait_s / duration_s | Null hiện tại khi không xuất tripinfo; không thay bằng 0 |

Không cộng local stopped theo đèn để gọi là metric toàn mạng. Baseline là native actuated trên scenario hiện có. Training, validation và test SUMO seed được cấu hình rời nhau nhưng nhu cầu/route vẫn cùng bộ.

Telemetry hiện có `schema_version:3, event:run.step`; world ghi một object chứa `signals` map theo ts_id và `system_metrics` một lần. Trong mỗi signal có controller, requested_action, observation_before/after, reward, signal_state_after, phase_index_after, stopped. System có counters, running và waiting_to_depart. Event có simulation_time_before/after, step_index, episode_index, terminated=false và truncated=done.

Các file nằm trong thư mục episode. Training dùng run_id của root run; evaluate world hiện có thể dùng tên thư mục seed làm run_id. Consumer cần gắn root run/directory context trước khi coi ID event là duy nhất; `(run_id,step_index)` hiện không bảo đảm unique toàn kho. Telemetry chưa ghi canonical raw counts, model release, quality, actuation acceptance hoặc thời điểm phase bắt đầu clearance. Không coi requested_action là action đã thực hiện.

`run.finished.json` schema_version=3 của CLI có COMPLETED/STOPPED/FAILED và wall_seconds. Training COMPLETED nghĩa callback đủ episode và có gradient updates; STOPPED khi ngừng trước budget; exception ghi FAILED và error_code/message. File terminal của từng episode/result khác cấu trúc terminal run; consumer phải xác định loại artifact. finally đóng world/process pool. Ctrl+C là yêu cầu dừng, không bảo đảm mọi interrupt đều được ghi STOPPED.

## 6. Lưu/nạp và chọn checkpoint

Lưu best/last/checkpoints kèm signature và model SHA-256. load_model kiểm tra signature như [model contract](DQN_MODEL_CONTRACT.md); không tự kiểm tra SHA-256 artifact ngoài metadata. Resume có thể nạp replay buffer cạnh model nhưng không khôi phục toàn bộ callback/seed/lifecycle.

Validation chọn best theo tuple: ưu tiên đạt các checks ngoài queue_lower, sau đó mean_stopped nhỏ nhất. Vẫn có thể chọn best trong nhóm không đạt checks; tên best không đồng nghĩa được phép triển khai. Test cuối dùng best, paired native với test_seeds. Runner evaluate độc lập dùng eval_seeds; tên file test_comparison không thay đổi ý nghĩa bộ seed.

## 7. Quy tắc hạ tầng mục tiêu

Các quy tắc dưới đây cần triển khai theo [ROADMAP](ROADMAP.md):

- Một owner tiến clock và đổi đèn. Collector/adapter/model/actuator nhận cùng state_id và catalog revision; Kafka/Spark nhận telemetry sau quyết định.
- Route binding theo từng intersection, batch cùng profile. Snapshot có clock domain và freshness; quyết định trễ hoặc khác state/program bị từ chối.
- Traffic contract giữ tất cả phase/movement/lane; model profile có shape cố định và support predicate. Không truncate pha để chạy model nhỏ.
- Actuator kiểm tra transition graph, min/max timing, clearance và constraints của controller; ghi accepted/ignored/rejected/overridden cùng lý do và state thực tế sau bước.
- Không có model hợp lệ/inference lỗi/thiếu sensor: native fallback đã pin; 0 pha: OBSERVE_ONLY. Một lỗi policy không làm bỏ dữ liệu các nút còn lại.
- Đổi catalog/model/schema chỉ tại ranh giới đã xác định, version mới và rollback; không dùng feature semantics mới với trọng số cũ mà chưa validation.
- Contract mới dùng string namespace traffic-*/v1; không coi schema_version=3 của JSONL hiện có là traffic contract v1.
