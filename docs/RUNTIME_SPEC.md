# IntelliLight — Đặc tả vận hành v1

Đây là nguồn quy tắc chuẩn đã được duyệt cho thời gian mô phỏng, điều khiển, reward, lifecycle và tính đầy đủ của dữ liệu. [Kiến trúc](ArchitectDoc.md), [contract module](ModuleDescribe.md) và [phân công](TEAM_WORK_PLAN.md) phải tuân theo tài liệu này. Phiên bản `runtime-v1` mô tả yêu cầu cần triển khai; repository hiện chưa có hệ thống chạy thực tế.

## 1. Phạm vi và cấu hình

MVP dùng một giao lộ hai nhóm hướng NS/EW, SUMO headless, một worker sở hữu một episode, các tuyến đi qua giao lộ một lần. Scenario phải xác định incoming lanes, outgoing boundary, mapping hướng và các movement không xung đột. Không có người đi bộ, dừng đỗ tự nguyện, vòng quay lại hoặc pha rẽ trái riêng trong MVP. Mô hình countdown/vàng dưới đây chỉ áp dụng cho scenario mô phỏng này; mở rộng signal plan cần phiên bản cấu hình và bộ kiểm tra riêng.

| Tham số | Giá trị v1 | Ý nghĩa |
|---|---|---|
| `simulation_step_length` | 1 s | Bước SUMO và bước tích lũy metric/reward |
| `observation_interval` | 5 s | Mốc snapshot cố định theo thời gian episode |
| `green_countdown` | 5 s | Tiếp tục xanh sau khi bắt đầu SWITCH |
| `yellow_duration` | 3 s | Vàng trước khi hướng đối diện nhận xanh |
| `min_green` | Mặc định 10 s | Xanh vật lý tối thiểu trước khi bắt đầu vàng |
| `max_green` | Mặc định 60 s | Xanh vật lý tối đa, gồm countdown, không gồm vàng |
| `max_red` | Mặc định 90 s | Đỏ liên tục tối đa đến khi thực sự nhận xanh |
| `episode_duration` | Mặc định 3600 s | Mốc yêu cầu kết thúc, không phải số quyết định |
| `command_timeout_wall_s` | Mặc định 30 s | Chờ command theo đồng hồ thực |
| `io_timeout_wall_s` | Mặc định 10 s | Giới hạn mỗi thao tác publish/TraCI I/O |
| `close_timeout_wall_s` | Mặc định 60 s | Chờ đủ bản kê producer sau khi episode kết thúc |

Ba thời lượng 1/5/5+3 cố định trong v1. Giới hạn xanh/đỏ là số nguyên giây dương; horizon là bội dương của 5. Cấu hình, scenario, model version và định nghĩa reward được ghim suốt episode qua `config_version`; muốn thay thì tạo episode mới. Ban đầu NS xanh, EW đỏ, thời gian xanh/đỏ bằng 0, không nạp lịch sử đèn tùy ý.

Tên cũ `decision_interval` được thay bằng `observation_interval`; không hỗ trợ ngầm cả hai tên. `decision_step` được thay bằng `decision_id` và `snapshot_seq` vì chúng không còn cùng nhịp.

## 2. Thời gian, quan sát và thực thi

### 2.1. Ba nhịp riêng

- Chỉ Step Coordinator gọi `simulationStep()` trong một worker. Collector, Actuator và Training Environment yêu cầu thao tác qua cùng owner này.
- SUMO tiến từng bước 1 giây; snapshot phát tại `t=0,5,10,...`. Kafka/HTTP chậm không làm SUMO tự chạy bù theo đồng hồ thực.
- Tại mốc snapshot ổn định và episode còn chạy, tạo `decision_id`, đặt `decision_required=true`, đóng băng thời gian SUMO và chờ command hợp lệ.
- Trong countdown/vàng vẫn lấy raw mỗi bước và snapshot đúng lịch, nhưng `decision_required=false`, `decision_id=null`. Không chờ command và không mở timeout command tại đây.
- Sau chuyển pha, tự tiến đến mốc snapshot kế tiếp; không mở quyết định ngoài lịch tại lúc vừa đổi xanh.

Worker khởi động controller/model, Spark query và đường truyền trước khi bắt đầu episode. Thời hạn chờ command bắt đầu khi snapshot yêu cầu quyết định được broker xác nhận; thời gian publish trước đó bị giới hạn riêng bởi `io_timeout_wall_s`.

### 2.2. Timeline chuẩn

Ví dụ tại `t=120`, NS đã xanh 22 s (bắt đầu ở t=98), Worker nhận SWITCH hợp lệ:

| Mốc | Trạng thái sau khi xử lý mốc | Snapshot / kết quả |
|---|---|---|
| 120 | `GREEN_COUNTDOWN`, NS xanh, EW đỏ | Snapshot mở quyết định đã phát trước khi nhận command |
| 125 | `YELLOW`, NS vàng, EW đỏ | Snapshot có `decision_required=false`; không phát command mới |
| 128 | `STABLE`, EW xanh, NS đỏ; xanh mới = 0 | Phát `signal.result`, SWITCH hoàn tất đúng 8 s |
| 130 | `STABLE`, EW xanh được 2 s | Chốt transition trước; nếu tiếp tục thì mở quyết định tiếp theo |

KEEP bắt đầu tại `t` giữ xanh đến `t+5`, phát result và chốt transition ở mốc đó. SWITCH phát result tại `t+8`, nhưng transition RL kéo dài đến `t+10`. Một khoảng chỉ có một command được nhận; không xếp hàng command đến trong lúc chuyển pha.

Thứ tự tại cùng timestamp: hoàn tất bước SUMO và tích lũy raw cho khoảng vừa qua → cập nhật bộ đếm/đổi trạng thái đèn đến hạn → phát result nếu hoàn tất → tại mốc 5 s, chốt transition và kiểm tra kết thúc → xuất snapshot. Snapshot cuối vẫn có `decision_required=false`, không tạo một command thừa.

## 3. Trạng thái đèn và giới hạn

### 3.1. Định nghĩa

`transition_state` là `STABLE`, `GREEN_COUNTDOWN` hoặc `YELLOW`. `current_phase` là `NS_GREEN`, `EW_GREEN`, `NS_YELLOW`, `EW_YELLOW`; countdown vẫn dùng phase xanh tương ứng. `green_elapsed` tăng khi nhóm đang xanh, giữ giá trị cuối trong vàng, reset 0 khi nhóm mới nhận xanh.

`red_elapsed_ns`/`red_elapsed_ew` tăng chỉ khi nhóm tương ứng thực sự đỏ, reset 0 khi nhận xanh và bằng 0 khi nhóm đó xanh/vàng. Khi đổi từ NS vàng sang EW xanh, NS bắt đầu đỏ từ 0. Snapshot phải chứa cả hai bộ đếm, cấu hình limits và `transition_ends_at` (null ở STABLE, timestamp kết thúc toàn SWITCH khi đang chuyển).

### 3.2. Action mask dùng chung

Tại snapshot STABLE, gọi `g=green_elapsed`, `r=red_elapsed` của hướng đối diện; `D=5`, `C=5`, `Y=3`. Hàm chuẩn trong `packages/control-core/` (cần triển khai) tính:

```text
can_switch = (min_green <= g+C <= max_green) and (r+C+Y <= max_red)

k = max(1, ceil((min_green-g-C) / D))
can_keep = (g+k*D+C <= max_green) and (r+k*D+C+Y <= max_red)

force_switch = can_switch and not can_keep
```

`k` là số nhịp KEEP tối thiểu, ít nhất một, trước lần có thể bắt đầu SWITCH. Công thức KEEP bảo đảm vẫn có đường chuyển pha hợp lệ trong tương lai, kể cả khi chưa đạt min-green. Không chỉ kiểm tra giới hạn ngay tại lúc nhận lệnh. Dấu bằng ở giới hạn được phép.

Trong countdown/vàng: cả ba cờ false; đây là trạng thái bình thường và controller phải bỏ qua vì `decision_required=false`. Ở snapshot STABLE cuối episode vẫn tính legal mask để bootstrap RL khi truncation, nhưng không dispatch command vì `decision_required=false`.

| Legal mask `[KEEP, SWITCH]` | Xử lý |
|---|---|
| `[true,true]` | Controller tự chọn |
| `[true,false]` | Chỉ KEEP |
| `[false,true]` | Bắt buộc SWITCH |
| `[false,false]` ở STABLE | `FAILED / NO_LEGAL_ACTION`, không tiến mô phỏng tiếp |

Actuator tính lại mask từ trạng thái nội bộ. Command đúng định danh nhưng yêu cầu hành động không hợp lệ được thay bằng hành động hợp lệ duy nhất, ghi `overridden=true` và `reason`. Lỗi định danh/schema không được sửa thành một hành động khác: từ chối và tiếp tục chờ đến deadline. Không bỏ qua vàng hoặc kéo dài đỏ để đáp ứng một command.

Ví dụ limits 10/60/90: ở `g=r=0` chỉ KEEP; ở 5 SWITCH đã hợp lệ vì vàng bắt đầu khi xanh đủ 10 s; ở 50 còn KEEP; ở 55 buộc SWITCH và xanh kết thúc tại 60 s. Sau một SWITCH, các mốc xanh là 2,7,12,...: ở 52 phải SWITCH vì giữ đến 57 rồi countdown sẽ vượt 60.

### 3.3. Kiểm tra cấu hình trước khi chạy

Vì SWITCH 8 s nằm giữa lưới quan sát 5 s, hai lớp mốc xanh có thể bắt đầu tại `b=0` (khởi tạo) và `b=2` (sau SWITCH). Với từng b:

```text
g_first = b + D * max(0, ceil((min_green-C-b) / D))
require g_first+C <= max_green
require g_first+C+Y <= max_red
```

Kiểm tra này áp dụng cho cấu hình đối xứng hai hướng và bộ đếm khởi tạo đã quy định. Ví dụ `min_green=max_green=10` phải bị từ chối: lớp mốc b=2 không thể kết thúc xanh đúng 10 s với countdown cố định. Kiểm tra thêm mapping signal không xung đột và tính hợp lệ duration/scenario. Training và production dùng cùng validator; trạng thái runtime vi phạm vẫn phải fail thay vì cố chữa bằng cách nới limits.

## 4. Contract, định danh và timeout

Event dùng envelope chung trong [ModuleDescribe.md](ModuleDescribe.md), có `schema_version=1`, `event_id`, `producer_id`, `producer_seq`, `simulation_time` và payload. Event theo episode còn có `simulation_id`, `episode_id`, `config_version`, `ownership_epoch`. `producer_seq` tăng từ 1 theo từng `(episode_id, producer_id, topic)`; retry giữ nguyên ID, số thứ tự và nội dung.

- `snapshot_seq` bắt đầu 0, tăng ở mọi snapshot, kể cả busy/final.
- `decision_id` là ID duy nhất trong episode cho mỗi lần thực sự cần quyết định; không suy ra bằng cách chia thời gian cho 5.
- Feature giữ `source_event_id`, `snapshot_seq`, `decision_id` và định danh nguồn; không lấy trạng thái từ topic status khác.
- Command giữ decision, snapshot, worker và epoch; mỗi decision có tối đa một command logic từ owner controller.
- Result báo thực thi; `control.transition` báo đủ state/reward/next-state, không gộp hai thời điểm này thành một event.

Consumer từ chối schema version không hỗ trợ, ID/config không khớp hoặc giá trị không hợp lệ, ghi diagnostic. Sai dữ liệu vòng điều khiển khiến episode liên quan fail/timeout; không chặn các episode khác. Cùng logical key mà payload khác nhau là `CONFLICTING_EVENT`, không áp dụng chiến lược “bản cuối thắng”.

Chờ command tối đa 30 giây thực, có thể cấu hình trước episode. Hết hạn: `FAILED / COMMAND_TIMEOUT`, SUMO không tự tiến, không âm thầm đổi DQN sang baseline. Lỗi I/O/TraCI hoặc hết lease cũng fail và không tạo transition giả. Không áp dụng timeout command khi busy; thao tác tiến SUMO vẫn có watchdog I/O riêng.

## 5. State, reward và training

### 5.1. Observation và model

`state_version=state-v1`, gồm float32 theo thứ tự:

```text
[queue_north, queue_south, queue_east, queue_west, phase_code, green_elapsed]
```

`phase_code`: NS_GREEN=0, EW_GREEN=1. State chỉ cấp cho policy ở STABLE. Hướng không có lane được cấu hình rõ là queue=0; lane bị thiếu dữ liệu không được tự xem là 0. V1 dùng giá trị thô, không chuẩn hóa ngầm; thay preprocessing phải đổi metadata/version.

`action_mask=[can_keep,can_switch]` đi cùng state, không phải phần tử thứ bảy. Controller dùng mask khi chọn action, DQN dùng next mask khi tính target. `0=KEEP`, `1=SWITCH`. Runtime và training dùng chung feature/action rules; config và scenario được ghim cho model v1. Sáu phần tử là observation cơ bản, không khẳng định mô tả đầy đủ mọi trạng thái giao thông ẩn.

Metadata model bắt buộc: state/reward/runtime version, state order, phase/action mapping, preprocessing, config/scenario tương thích, `gamma_5s` và model version bất biến. Mặc định `gamma_5s=0.99`. Model sai metadata hoặc không tải được khiến start fail; không đổi model giữa episode. Baseline là controller được chọn tường minh.

### 5.2. Reward chuẩn

`reward_version=queue-area-v1`:

```text
reward = -sum(total_queue_j * dt_j)
queue_delta = total_queue_at_start - total_queue_at_end
```

Mỗi `dt_j=1 s`; lấy queue cuối mỗi bước SUMO cho khoảng vừa kết thúc, cùng quy ước lấy mẫu ở raw/analytics. Reward có đơn vị xe·giây âm, không chia cho số bước. Đây là phép tổng rời rạc, không giả định biết thời gian dừng chính xác bên trong một bước SUMO.

Reward tính từ decision hiện tại đến mốc observation ổn định kế tiếp, bao gồm countdown, vàng và đoạn xanh mới trước mốc đó. Ví dụ SWITCH 120→130 có 10 mẫu queue `[50,50,50,50,40,40,40,40,34,34]`: reward=-428, queue_delta=50-34=16. Chỉ biết state đầu/cuối không đủ tính reward; số 12 trong ví dụ cũ không còn được dùng.

Worker tích lũy reward và phát `control.transition`; Training Environment dùng cùng hàm trong cùng worker adapter. Trainer không tính lại bằng công thức riêng, không dùng snapshot busy thành một action giả. Transition ghi cả requested/executed action; replay buffer chỉ dùng mẫu `valid_for_training=true` và không có override, tránh dạy model từ một action khác action nó chọn.

KEEP có `elapsed_simulation_time=5`, SWITCH có 10 trong v1. Target được định nghĩa theo chi phí của action interval và thời gian thực sự mô phỏng:

```text
discount = gamma_5s ** (elapsed_simulation_time / 5)
target = reward + (0 if terminated else discount * max_legal_Q(next_state))
```

Không dùng `terminated or truncated` để tắt bootstrap cho time limit hợp lệ. [Gymnasium giải thích sự khác biệt termination/truncation](https://gymnasium.farama.org/main/tutorials/handling_time_limits/). Reward v1 là lựa chọn của dự án; throughput/waiting time vẫn phải được báo cáo độc lập.

### 5.3. Tổng reward

`total_reward` là tổng reward các transition hoàn chỉnh, bao gồm cả transition bị override nhưng đã chạy đủ; replay buffer có thể loại những mẫu này. `reward_complete=true` chỉ khi mọi khoảng từ đầu đến cuối lượt chạy đều được ghi đủ. Khi còn đoạn dở/mất dữ liệu: `total_reward=null`, `partial_reward` là tổng đã biết, `reward_complete=false`. Episode rỗng hợp lệ có total=0, không phải dữ liệu mất được thay bằng 0.

## 6. Lifecycle và kết thúc

Manager quản lý `CREATED → STARTING → RUNNING → STOPPING → COMPLETED | STOPPED | FAILED`; có thể RUNNING→COMPLETED/FAILED trực tiếp. Mỗi reset kết thúc episode cũ rồi tạo episode mới ở CREATED, không tái dùng decision/epoch cũ. Start cùng request ID trả cùng kết quả, không tạo worker thứ hai.

Horizon là giới hạn thử nghiệm bên ngoài, không phải terminal tự nhiên của bài toán. Chỉ kiểm tra kết thúc tại mốc snapshot STABLE; nếu horizon rơi trong chuyển pha thì tiếp tục đến mốc STABLE kế tiếp. Với horizon là bội 5, thời lượng thực tế không vượt horizon quá 5 s trong v1 khi chạy bình thường. Không mở decision mới khi đã đến điều kiện kết thúc.

| Kết thúc | Simulation status / reason | RL và dữ liệu |
|---|---|---|
| Không còn xe và không còn xe dự kiến vào | `COMPLETED / DEMAND_EXHAUSTED` | `terminated=true`, `truncated=false` |
| Đến horizon tại mốc stable | `COMPLETED / TIME_LIMIT` | `terminated=false`, `truncated=true`; có final observation và mask để bootstrap |
| Người dùng stop/reset | `STOPPED / USER_STOP` hoặc `RESET` | Dừng có trật tự ở mốc stable; mẫu đóng do hủy không dùng train |
| SUMO/Kafka/lease/command lỗi | `FAILED / <error_code>` | Không tạo next_state/reward giả; đoạn dở không dùng train |

Nếu demand hết cùng horizon, ưu tiên DEMAND_EXHAUSTED. Nếu stop đến trong lúc chờ command, hủy decision đang chờ và kết thúc ngay tại thời gian frozen; nếu đang thực thi thì hoàn tất tới mốc stable kế tiếp, trừ lỗi hệ thống phải fail ngay. Reset chỉ tạo worker mới sau khi worker cũ đã đóng hoặc bị cách ly và lease hết hạn.

`reset(seed)` trả `(observation, info)`; `step(action)` chạy đến observation stable kế tiếp và trả `(observation, reward, terminated, truncated, info)`. Hủy chủ động trả truncated nếu có observation cuối hợp lệ nhưng `valid_for_training=false`. Lỗi hệ thống làm adapter raise lỗi có mã và ghi FAILED, không giả vờ trả transition Gym hợp lệ. Nếu episode rỗng ngay lúc reset, runner kết thúc mà không gọi step.

`total_snapshots`, `total_decisions`, `total_executed_actions`, `total_transitions` được đếm độc lập. 720 không phải hằng số số quyết định cho horizon 3600. Kết quả ghi requested duration, actual duration và measurement window. So sánh controller bằng cửa sổ chung `[0, episode_duration]` nếu cả hai hoàn tất; run kết thúc sớm báo cửa sổ thực và coverage, không tự điền phần thiếu bằng 0.

## 7. Metric giao thông

Collector thu raw mỗi bước 1 giây, kể cả busy. Scenario định nghĩa vùng đo gồm các lane đầu vào và ranh giới ra sau giao lộ. Mỗi bản raw có `[interval_start, interval_end]`, lane count/halting/speed ở cuối bước, xe mới qua ranh giới, tổng waiting tích lũy của xe đó, và số xe teleport/bị loại.

- `total_queue`: tổng `halting_count` trên incoming lanes. Dùng cùng ngưỡng dừng của Collector cho reward và analytics (v1: tốc độ <0.1 m/s).
- `waiting_time_s` của một xe: cộng 1 s mỗi mẫu cuối bước xe đang dừng trên incoming lane; giữ bộ đếm qua các lane trong vùng đo, không reset mỗi lần xe di chuyển. Không dùng tổng lặp lại của các giá trị waiting time vốn đã tích lũy.
- `throughput`: số ID xe qua outgoing boundary hợp lệ, duy nhất theo `(episode_id, intersection_id, vehicle_id)`. Theo dõi đường đi cả khi xe qua internal lane giữa hai mẫu; teleport/remove không được coi là crossing. Scenario v1 không cho quay lại giao lộ.
- `average_waiting_time`: tổng waiting của xe đã crossing trong cửa sổ chia throughput; không có crossing thì null. Xe đã vào vùng đo nhưng chưa qua outgoing boundary (kể cả đang ở internal lane) báo `unfinished_vehicle_count` và `unfinished_waiting_time_s` riêng. Loại xe đã crossing/teleport/remove khỏi unfinished; xe teleport/remove báo riêng để không che phần chờ bị loại khỏi mẫu số.
- `average_queue_length`: `sum(total_queue_j*dt_j) / sum(dt_j)` trên cửa sổ, gồm cả chuyển pha.
- `mean_speed`: `sum(lane_mean_speed_j * vehicle_count_j * dt_j) / sum(vehicle_count_j * dt_j)` trên incoming lanes. Bỏ đóng góp lane rỗng; mẫu số 0 thì null, không báo tốc độ âm sentinel của SUMO.
- `throughput_per_hour`: `throughput * 3600 / measured_duration_s`; duration=0 thì null.

`traffic.raw.lanes[].waiting_time` mơ hồ trong bản cũ được thay bằng per-vehicle accumulator/crossing waiting có định nghĩa trên. `getWaitingTime` của SUMO có ngữ nghĩa riêng và không được xem mặc nhiên là bộ đếm này; xem [Vehicle Value Retrieval](https://sumo.dlr.de/docs/TraCI/Vehicle_Value_Retrieval.html).

Analytics phải kiểm tra đủ sample theo lưới 1 s và không trùng interval. Thiếu raw thì metric tạm có `coverage<1`, không công bố FINAL. Có teleport thì báo cờ chất lượng `TELEPORT_PRESENT`; loại run đó khỏi so sánh chuẩn dù vẫn có thể lưu đủ event.

## 8. Ownership, routing và chống thực thi lặp

Manager lưu assignment và lease trong PostgreSQL, cấp `worker_id`, `controller_owner_id`, `ownership_epoch` tăng theo simulation. Heartbeat mỗi 5 giây thực, lease mặc định 15 giây thực; worker dùng monotonic deadline bảo thủ từ lúc gửi yêu cầu renew, không kéo dài lease từ thời điểm nhận response trễ. Kiểm tra lease trước nhận command và trước mỗi bước TraCI. Không tiếp quản episode đã crash trong MVP: fail episode cũ, dọn/cách ly worker rồi tạo episode mới.

Heartbeat và nhận stop/reset vẫn chạy trong khi SUMO frozen chờ command; vòng chờ không được khóa toàn bộ worker. Lease hết hạn vẫn phải fail ngay, không chờ hết command timeout 30 s.

Worker chỉ nhận command đúng toàn bộ `(simulation, episode, intersection, config, decision, worker, epoch, controller_owner)`, đang chờ ở snapshot đó, trước deadline. Command khác decision hoặc đến khi busy bị từ chối, không đợi để chạy sau. Với command đã nhận trùng ID/payload, trả lại trạng thái/result lưu sẵn nếu có; không áp dụng Actuator lần hai. Cùng ID khác payload gây lỗi giao thức.

Transport chấp nhận at-least-once; consumer/DB/Parquet loại trùng bằng logical key/event ID. Worker lưu command/result journal trước acknowledge; nếu crash giữa tác động SUMO và ghi result thì episode FAILED, không replay action lên instance mới. Kafka không tự bảo đảm exactly-once cho tác động bên ngoài như SUMO; xem [Kafka delivery semantics](https://kafka.apache.org/41/design/design/).

Kafka key cho event episode là `simulation_id|episode_id|intersection_id` (event toàn episode dùng intersection `null` và suffix `episode`). Không giả định có ordering giữa các topic. Feature processor, controller, analytics, archival và state projector có consumer group riêng. Trong MVP mỗi worker dùng group command riêng `actuator.<worker_id>`, lọc target ID/epoch và bỏ qua command của worker khác; không dùng một group chung rồi hy vọng Kafka tự route đúng worker. Khi mở rộng mới thay bằng dispatcher có kiểm thử routing.

Feature/controller retry dùng cùng logical output và outbox/checkpoint; không sinh nhiều command khác nhau cho một decision. State projector không ghi đè episode mới bằng status của episode cũ. Event stale được lưu diagnostic, không làm phase đổi.

## 9. Đóng stream và xác nhận archive

### 9.1. Producer ledger

Manifest khởi tạo của Manager ghim danh sách `(producer_id, topic)` cần đóng cho mỗi episode: worker (raw/snapshot/status/result/transition/finished), feature processor (feature), controller (command). Training mode trực tiếp có roster riêng, không chờ producer Kafka không được khởi chạy; `rl.metrics` thuộc training run, có archive scope riêng thay vì bắt simulation chờ toàn bộ training run.

Mỗi producer giữ outbox/ledger bền vững gồm seq và event ID. Topic mới `stream.closed` mang scope, producer, topic, `last_seq`, `event_count` và digest của event ledger; stream không có event phải đóng với last_seq=count=0. Marker không tính vào chính stream nó mô tả.

Thứ tự đóng không phụ thuộc ordering giữa topic:

1. Worker ngừng mở decision, flush event và `episode.finished`, rồi phát marker cho các stream của nó sau khi các event được broker xác nhận.
2. Feature processor chờ xử lý đủ snapshot tới worker ledger, flush output rồi đóng stream feature.
3. Controller xử lý đủ feature tới ledger, không tạo command cho busy/final snapshot, flush và đóng stream command.
4. Archival chờ toàn bộ roster đóng; đã nhận marker vẫn phải kiểm tra event trước đó đủ seq/ID, không chỉ kiểm tra consumer lag bằng 0.

Marker và event được retry idempotently. Nếu producer chết không có marker sau 60 giây thực kể từ terminal status, archive=`INCOMPLETE`; không suy ra count bằng im lặng. Có thể retry đối chiếu sau khi phục hồi dữ liệu, với audit/version mới. Manager có thể ghi trạng thái FAILED khi worker chết nhưng không được giả lập ledger của worker.

### 9.2. Commit manifest

Archival ghi Parquet vào các object tạm/duy nhất, giữ thêm `canonical_event_json` chứa chính byte event gốc để đối chiếu ledger mà không serialize lại float. Đọc kiểm tra schema, sequence, unique count và checksum; sau đó publish một manifest bất biến liệt kê object key, SHA-256, row count và producer ledgers. DB cập nhật con trỏ tới manifest đã commit bằng thao tác idempotent; reader chỉ đọc object được manifest tham chiếu. Không giả định rename nhiều object MinIO là một transaction.

| Trạng thái | Giá trị |
|---|---|
| `simulation_status` | CREATED, STARTING, RUNNING, STOPPING, COMPLETED, STOPPED, FAILED |
| `archive_status` | PENDING, WRITING, VERIFYING, COMPLETE, INCOMPLETE, FAILED, DISABLED |
| `analytics_status` | PENDING, PROVISIONAL, FINAL, INCOMPLETE, FAILED |

Batch final metrics chỉ chạy trên manifest COMPLETE và bộ sample hợp lệ. Kết quả tạm có cửa sổ/coverage rõ; archive DISABLED trong demo không được gắn FINAL. Một episode FAILED vẫn có thể có archive COMPLETE nếu toàn bộ dữ liệu thực sự phát ra được lưu đủ; điều đó không biến nó thành lượt đánh giá hợp lệ. Metrics scope thực và evaluation eligibility phải hiện riêng trên API/UI.

## 10. Bộ ca nghiệm thu bắt buộc

| Ca | Kết quả kỳ vọng |
|---|---|
| SWITCH tại 120, g=22 | Snapshot busy 125; đổi xanh/result 128; transition/decision tiếp 130, xanh mới=2 |
| KEEP tại 120 | Result/transition ở 125; thời lượng RL=5 |
| g=r=0, limits 10/60/90 | Chỉ KEEP; không cho vàng trước min-green |
| g=r=5, limits 10/60/90 | SWITCH hợp lệ, xanh vật lý=10 khi bắt đầu vàng |
| g=r=55 hoặc 52, limits 10/60/90 | KEEP không hợp lệ, SWITCH được buộc trước khi vượt max-green |
| g=r=12, limits 10/60/20 | SWITCH kết thúc đỏ đúng 20; KEEP bị cấm |
| min=max-green=10 | Reject cấu hình do lớp mốc xanh b=2 không khả thi |
| Snapshot đang vàng | Không command/timeout; mask false; không làm RL sample |
| Queue 50×4,40×4,34×2 trong 10 s | Reward=-428, delta=16, discount=0.99² |
| Horizon 3600, SWITCH tại 3595 | Kết thúc stable 3605, truncated, không tạo decision mới; metric so sánh chỉ tới 3600 |
| Command trùng, sai epoch, đến trễ | Không thực thi lặp; ghi lý do; episode khác không bị ảnh hưởng |
| Không có command sau deadline | FAILED, không tăng thời gian mô phỏng, không fallback ngầm |
| Reset trong busy | Đóng episode cũ tới mốc stable, episode mới có ID/epoch mới |
| Time limit so với demand exhausted | Bootstrap ở time limit hợp lệ; không bootstrap terminal tự nhiên |
| Xe đứng chờ 3 mẫu rồi crossing | Chờ=3 s; throughput=1; không đếm lại khi retry event |
| Không xe crossing | Average waiting=null; unfinished count/wait vẫn hiển thị |
| Có terminal event nhưng thiếu raw/marker | Archive INCOMPLETE, analytics không FINAL |
| Crash sau tác động SUMO trước result | Fail episode, không replay command để cố “khôi phục” |

Các ca này là tiêu chí triển khai, không phải tuyên bố hệ thống đã vượt qua kiểm thử tích hợp. Khi thay quy tắc, cập nhật đặc tả, ví dụ contract, fixture và version model cùng một thay đổi được review.
