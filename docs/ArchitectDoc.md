# IntelliLight — Kiến trúc hệ thống

## 1. Mục tiêu và phạm vi

IntelliLight mô phỏng điều khiển đèn giao thông thông minh bằng SUMO. Collector thu trạng thái xe, Spark tạo feature, controller chọn KEEP/SWITCH, Actuator thực thi qua Step Coordinator. Mục tiêu đánh giá là giảm tổng thời gian xếp hàng và waiting time, đồng thời theo dõi throughput.

Đây là kiến trúc cần triển khai, chưa phải hệ thống đã chạy. Quy tắc chuẩn nằm trong [RUNTIME_SPEC.md](RUNTIME_SPEC.md); payload ở [ModuleDescribe.md](ModuleDescribe.md), trách nhiệm ở [TEAM_WORK_PLAN.md](TEAM_WORK_PLAN.md).

MVP dùng một giao lộ hai nhóm NS/EW, scenario không có movement xung đột, một worker/episode và controller baseline trước khi thêm DQN. Mở rộng nhiều worker vẫn phải giữ ownership, routing và cách ly episode.

## 2. Sơ đồ hiện hành

![Kiến trúc IntelliLight runtime-v1](ArchitectPicture.svg)

Sơ đồ SVG là bản hiện hành có thể sửa bằng mã nguồn. File `ArchitectPicture.jpg` được giữ làm bản tham khảo lịch sử, không dùng để xác định contract hoặc quy tắc vận hành v1.

Luồng điều khiển:

```text
React → FastAPI → Simulation Manager → SUMO Worker

Worker/Collector → Kafka traffic.snapshot → Spark Feature Processing
                 → Kafka traffic.feature → Traffic Controller
                 → Kafka signal.command → Worker/Actuator

Worker → signal.result         (hành động thực thi xong)
Worker → control.transition    (đủ state/reward/next-state cho một quyết định)
```

Trong Worker, chỉ Coordinator gọi `simulationStep()`. Collector đọc dữ liệu; Actuator quản lý countdown/vàng, yêu cầu thay signal trên cùng luồng sở hữu TraCI. Kafka không sở hữu đồng hồ mô phỏng.

Nhánh dữ liệu và model:

```text
Kafka → Spark Analytics → PostgreSQL → FastAPI → React
Kafka → Spark Archival → Parquet/MinIO → verified manifest → final analytics

RL Trainer ↔ Training Environment ↔ SUMO instance riêng
RL Trainer → MLflow/Model Registry → model version cố định → Controller
Services/exporters → Prometheus → Grafana
```

## 3. Thời gian và quy tắc đèn

### 3.1. Quan sát 5 giây, quyết định khi ổn định

SUMO tiến từng bước 1 giây. Snapshot phát ở `0,5,10,...` giây mô phỏng; controller chỉ nhận yêu cầu quyết định ở snapshot STABLE với `decision_required=true`. Trong lúc đợi command, SUMO đứng yên; chờ quá mặc định 30 giây thực thì episode FAILED.

KEEP giữ xanh 5 giây. SWITCH gồm 5 giây xanh countdown và 3 giây vàng; không có quyết định chen giữa. Ví dụ SWITCH ở 120:

| Thời gian mô phỏng | Đèn và xử lý |
|---|---|
| 120–125 | Xanh countdown, hướng đối diện đỏ |
| 125 | Bắt đầu vàng; snapshot busy, không yêu cầu command |
| 125–128 | Vàng, hướng đối diện vẫn đỏ |
| 128 | Hướng mới xanh; phát `signal.result` |
| 130 | Xanh mới được 2 s; chốt `control.transition`, mở quyết định tiếp nếu episode còn chạy |

Vì vậy, không mô tả hệ thống là “luôn có quyết định mỗi 5 giây”. Snapshot, decision, action hoàn tất và transition là các đối tượng khác nhau. `snapshot_seq` và `decision_id` thay cho một bộ đếm `decision_step` dùng chung.

### 3.2. Giới hạn tính theo đèn thực tế

- `min_green`: tối thiểu trước lúc bắt đầu vàng; countdown được tính là xanh.
- `max_green`: tổng thời gian xanh tối đa, gồm countdown và không gồm vàng.
- `max_red`: đỏ liên tục tối đa đến lúc hướng đó thật sự nhận xanh.

Với xanh hiện tại g và đỏ đối diện r, SWITCH cần `min_green <= g+5 <= max_green` và `r+8 <= max_red`. KEEP chỉ hợp lệ nếu sau khi giữ thêm một hoặc nhiều nhịp để đủ min-green, vẫn có thể SWITCH trước các giới hạn. Công thức và validator cho các mốc xanh 0/2 giây nằm ở RUNTIME_SPEC mục 3.

Controller tôn trọng action mask; Actuator kiểm tra lại trạng thái thực. Nếu chỉ một hành động hợp lệ, thực hiện hành động đó và ghi rõ override nếu khác yêu cầu. Không có hành động hợp lệ ở STABLE thì fail, không bỏ vàng hoặc nới limits. Trong busy, mask false là bình thường và không mở decision.

## 4. Trách nhiệm module

| Module | Trách nhiệm |
|---|---|
| Simulation Manager | Lifecycle, immutable config, worker/controller assignment, lease/epoch, start/stop/reset |
| SUMO Worker | Một episode; journal command, producer ledger và kết quả cuối |
| Collector | Raw mỗi bước 1 s, snapshot mỗi 5 s, crossing ID và waiting accumulator |
| Step Coordinator | Owner duy nhất của thời gian SUMO; lịch observation, thực thi, kết thúc và reward interval |
| Signal Actuator | Kiểm tra action, countdown/vàng và result; không tự tiến thời gian |
| Spark Feature Processing | Snapshot tự đủ dữ liệu → queue/flags; không chờ cửa sổ analytics |
| Traffic Controller | Baseline hoặc inference model đã ghim; bỏ qua snapshot busy/final |
| Training Environment | Cùng state/action/reward và scheduler; chạy SUMO riêng, không tranh instance đánh giá |
| RL Trainer | DQN/replay buffer, mask, chiết khấu theo thời gian, đánh giá baseline/model cùng điều kiện |
| Spark Analytics | Metric tạm, coverage và batch cuối sau khi archive được xác minh |
| Spark Archival | Parquet, đối chiếu producer ledger, commit manifest; không suy ra đầy đủ từ terminal event |
| PostgreSQL | Experiment/lifecycle, kết quả và metadata; database/tài khoản MLflow tách biệt |
| MinIO/S3 | Parquet, manifest và model artifact/checkpoint |
| MLflow | Training run, metadata và model version; không đổi model của episode đang chạy |
| FastAPI + React | Điều khiển experiment, hiển thị trạng thái đèn, kết quả tạm/cuối; API lấy dữ liệu từ PostgreSQL và đẩy WS |
| Prometheus + Grafana | Health, latency, timeout, backlog, coverage và trạng thái lỗi |

## 5. State, action và reward

State v1, chỉ dùng ở STABLE:

```text
[queue_north, queue_south, queue_east, queue_west, phase_code, green_elapsed]
phase_code: NS_GREEN=0, EW_GREEN=1
 action:    KEEP=0, SWITCH=1
```

Queue mỗi hướng bằng tổng halting count trên các incoming lanes thuộc hướng đó. Action mask `[can_keep,can_switch]` đi cùng state. Model metadata ghim thứ tự, mapping, preprocessing, runtime/config/reward version; không dùng model sai metadata.

Reward `queue-area-v1` là âm tổng queue × thời lượng từng bước 1 s trong khoảng giữa hai observation quyết định:

```text
reward = -sum(total_queue_j * dt_j)
```

Worker tính reward cho cả baseline và DQN bằng hàm dùng chung với Training Environment. Ví dụ queue 50 trong 4 mẫu, 40 trong 4 mẫu, 34 trong 2 mẫu: reward=-428 xe·giây. `queue_delta=50-34=16` chỉ là metric phụ, không còn là reward.

KEEP tạo interval RL 5 s; SWITCH tạo interval 10 s (gồm cả đoạn xanh mới chờ đến snapshot kế tiếp). DQN dùng `gamma_5s ** (elapsed_simulation_time/5)` và next action mask. Không dùng busy snapshot làm decision giả. Mẫu override, hủy hoặc lỗi không được đưa vào replay như một transition policy hợp lệ.

## 6. Kết thúc, lỗi và tính đầy đủ

Demand hết là terminal tự nhiên; horizon là truncation. Kết thúc ở observation STABLE: horizon 3600 rơi vào SWITCH bắt đầu 3595 thì đóng ở 3605. Báo cả thời lượng yêu cầu/thực tế và cửa sổ đo; không giả định 720 quyết định. Final observation phục vụ bootstrap time-limit nhưng không tạo command mới.

Stop/reset đóng có trật tự; reset tạo episode/epoch mới. Lỗi SUMO, mất lease, model không tải được hoặc command timeout gây FAILED, không có fallback controller ngầm và không tạo reward giả. Mất đoạn dữ liệu khiến `total_reward=null`, có `partial_reward` và `reward_complete=false`.

Command đúng worker/episode/decision/epoch mới được nhận. Trùng command không thực thi lại. Worker crash sau tác động lên SUMO làm episode fail; MVP không replay lệnh để cố tiếp tục episode cũ.

Tách ba trạng thái:

```text
simulation_status: vòng đời mô phỏng
archive_status:     đầy đủ và bền vững của event đã lưu
analytics_status:   metric tạm hoặc đã tính trên dữ liệu xác minh
```

Worker, feature processor và controller đóng từng stream bằng ledger/`stream.closed`; Archival kiểm tra sequence/count/checksum rồi commit manifest. `episode.finished` không đồng nghĩa archive COMPLETE. Chỉ batch trên manifest hợp lệ mới được xuất FINAL; demo tắt archive chỉ có PROVISIONAL.

## 7. Metric và mở rộng

Throughput đếm xe thực sự qua outgoing boundary, không phải tổng số xe đang ở lane; loại trùng bằng ID, không đếm teleport. Waiting tích lũy theo từng xe trong vùng incoming lanes; báo riêng xe đã qua và xe còn chờ. Queue trung bình có trọng số thời gian; mean speed có trọng số vehicle-time. Công thức/cửa sổ/null/coverage ở RUNTIME_SPEC mục 7.

Camera/CV là hướng mở rộng nguồn quan sát sau này. Để thay Collector, adapter phải cung cấp đủ contract v1, đặc biệt trạng thái đèn/giới hạn từ bộ điều khiển tín hiệu. Scheduler lockstep của SUMO không áp dụng nguyên trạng cho giao lộ thực; cần thiết kế điều khiển thời gian thực riêng.

Các thành viên triển khai theo [TEAM_WORK_PLAN.md](TEAM_WORK_PLAN.md) và bộ ca nghiệm thu ở RUNTIME_SPEC mục 10. Thay đổi contract phải đồng bộ tài liệu, schema/fixture, test và model metadata.
