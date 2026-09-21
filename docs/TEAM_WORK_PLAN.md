# Phân công IntelliLight cho 6 thành viên

## 1. Mục tiêu và căn cứ

Phân công dựa trên [ArchitectDoc.md](ArchitectDoc.md), input/output trong [ModuleDescribe.md](ModuleDescribe.md), [sơ đồ hiện hành](ArchitectPicture.svg) và các quy tắc đã chốt trong [RUNTIME_SPEC.md](RUNTIME_SPEC.md).

Mục tiêu là cả 6 người có đầu việc để viết code, test và demo ngay từ đầu. Các module vẫn phụ thuộc nhau khi chạy toàn hệ thống, nhưng việc phát triển không phải đợi implementation của nhau: dùng contract (định dạng dữ liệu/giao diện thống nhất), fixture (dữ liệu mẫu cố định) và mock (thành phần giả lập).

Repository hiện có tài liệu và project Python 3.12 dạng virtual project. Các thư mục, API, schema, mock, test và cấu hình Docker được nhắc dưới đây là **sản phẩm cần xây dựng**, chưa phải những thành phần đã có. Quy tắc vận hành và contract v1 trong bộ tài liệu đã được chốt; nhóm triển khai schema/fixture theo đó và review độ đúng, không phải tự chọn lại cách xử lý ở từng module.

## 2. Phân chia trách nhiệm

| Thành viên | Phần chịu trách nhiệm chính | Phạm vi file đề xuất | Demo độc lập đầu tiên |
|---|---|---|---|
| TV1 | SUMO Worker: scenario, Collector, Coordinator, Actuator | `sumo/`, `services/sumo-worker/` | SUMO headless xuất snapshot, nhận command từ file và thực hiện chuyển pha |
| TV2 | Spark Feature Processing, Analytics, Archival | `services/feature-processor/`, `services/analytics/`, `services/archival/` | Đọc snapshot mẫu, tạo feature đúng; replay event để tính metric và lưu Parquet |
| TV3 | Traffic Controller, RL Trainer, Training Environment, model | `services/traffic-controller/`, `services/rl-trainer/`, `packages/control-core/` | Feature mẫu → quyết định rule-based; vòng train nhỏ trên môi trường giả |
| TV4 | FastAPI, Simulation Manager, trạng thái experiment và API | `services/api/`, `services/simulation-manager/` | API tạo/start/stop/reset mô phỏng qua worker giả, trả trạng thái cho UI |
| TV5 | React dashboard và trải nghiệm chạy experiment | `frontend/` | Dashboard thao tác được với API giả, biểu đồ cập nhật bằng dữ liệu mẫu |
| TV6 | Docker Compose, dịch vụ nền, CI, monitoring, kiểm thử tích hợp | `infra/`, `monitoring/`, `.github/`, `tests/integration/`, cấu hình gốc | Khởi động hạ tầng tối thiểu và kiểm tra producer/consumer mẫu |

Mỗi người tự viết test, mock đầu vào, Dockerfile và hướng dẫn chạy cho module mình. TV6 ghép môi trường chung và CI, không phải người viết Dockerfile/test thay cho cả nhóm. Với code dùng chung, người phụ trách có trách nhiệm review, không phải người duy nhất được phép sửa.

### TV1 — Mô phỏng và thực thi đèn

- Tạo một scenario giao lộ, cấu hình lane → hướng, seed và thời lượng episode; chạy được SUMO headless.
- Collector xuất raw mỗi bước 1 s, snapshot mỗi 5 s và `signal.status`; Worker phát `signal.result`, `control.transition`, `episode.finished` và producer ledger/`stream.closed`.
- Coordinator là nơi duy nhất gọi `simulationStep()` trong mỗi worker; Collector đọc và Actuator yêu cầu thao tác qua cùng luồng sở hữu TraCI.
- Actuator dùng công thức mask/validator ở RUNTIME_SPEC mục 3: tính cả countdown/vàng, kiểm tra định danh/lease/lệnh trễ/trùng. Snapshot busy không yêu cầu command; result SWITCH ở t+8, transition và decision tiếp ở t+10.
- Cung cấp giao diện start/stop/reset cho TV4 và adapter chạy SUMO cục bộ cho môi trường training của TV3.
- Đầu vào giả: command `KEEP`, `SWITCH`, sai episode, trễ step, gửi lặp; cấu hình mô phỏng từ file. Tự viết một driver phát command, không đợi Kafka hoặc controller thật.
- Nghiệm thu: một episode seed cố định chạy hết với driver; test timeline 120→125→128→130, hai lớp mốc xanh 0/2, giới hạn pha, timeout và dừng/reset. Tích lũy reward/metric mỗi 1 s, có fixture và ledger kèm hướng dẫn chạy.

### TV2 — Feature, phân tích và lưu lịch sử

- Tách hàm `snapshot -> feature` để test độc lập, rồi bọc bằng job Spark đọc/ghi Kafka; tính queue mỗi hướng bằng tổng `halting_count`.
- Giữ nguyên định danh của snapshot khi tạo feature. Feature điều khiển được tạo ngay theo snapshot, không chờ cửa sổ analytics đóng.
- Tính các cờ `can_keep`, `can_switch`, `force_switch` bằng hàm dùng chung từ snapshot tự đủ dữ liệu; busy feature có state=null/mask false, final stable feature có legal mask nhưng không dispatch decision.
- Analytics ghi kết quả vào bảng PostgreSQL do TV2 quản lý; giao diện đọc với TV4 theo ModuleDescribe. Công thức waiting/queue/speed/throughput và coverage dùng đúng RUNTIME_SPEC mục 7, không cộng lặp giá trị chờ tích lũy.
- Archival ghi Parquet vào MinIO, đối chiếu toàn bộ roster/producer ledger rồi commit manifest; thiếu marker/event là INCOMPLETE. Analytics chỉ FINAL sau verify, ba trạng thái simulation/archive/analytics độc lập.
- Đầu vào giả: chuỗi JSON/JSONL gồm nhiều lane, hướng, step và episode. Giai đoạn đầu có thể ghi Parquet cục bộ và dùng database/container riêng khi cần.
- Nghiệm thu: fixture có kết quả queue dự kiến; không trộn các episode; test event thiếu/trùng, đầu vào sai schema và replay. Đọc lại được Parquet và kết quả lưu database.
- Thứ tự ưu tiên: feature vòng điều khiển trước, analytics cơ bản tiếp theo, archival và xác minh dữ liệu sau.

### TV3 — Quyết định điều khiển và học tăng cường

- Viết controller rule-based làm baseline trước DQN; nhận `traffic.feature`, xuất `signal.command` và tôn trọng các cờ hành động hợp lệ.
- Quản lý `packages/control-core/`: state sáu phần tử kết thúc bằng `green_elapsed`, NS=0/EW=1, KEEP=0/SWITCH=1, mask/validator, reward `queue-area-v1` và preprocessing; TV1/TV2 cùng dùng và review.
- Viết Training Environment với `reset(seed)` và `step(action)`; ban đầu dùng môi trường giả có kết quả xác định, sau đó nối adapter SUMO của TV1 trong một instance training riêng.
- Viết DQN, replay buffer, checkpoint và bộ đánh giá baseline/model trên cùng scenario, seed và thời lượng. Train trực tiếp với SUMO; đánh giá tích hợp qua vòng Kafka/Spark như sơ đồ.
- Ghi `rl.metrics`, lưu metadata/runtime/state/reward/config qua MLflow; cố định model version trong episode. Model không tải được hoặc metadata sai thì start fail, không fallback ngầm.
- Đầu vào giả: feature JSON, trạng thái chuyển tiếp và chuỗi transition được tính trước. Chạy controller với file và lưu model cục bộ trước khi MLflow chung sẵn sàng.
- Nghiệm thu: baseline chạy với fixture; reward -428 cho chuỗi queue chuẩn, KEEP/SWITCH có interval 5/10 s, discount theo thời gian và next action mask. Không train busy/override/cancel mẫu; bootstrap time-limit, không bootstrap terminal tự nhiên. Train ngắn lưu/load checkpoint và báo cáo so sánh cùng cửa sổ, không bắt DQN luôn tốt hơn baseline.
- Ưu tiên baseline ở MVP; DQN/MLflow ở mốc mở rộng để không dồn toàn bộ khối lượng vào vòng tích hợp đầu.

### TV4 — Backend và quản lý mô phỏng

- Viết API cho cấu hình, tạo experiment, start/stop/reset, trạng thái và kết quả; cung cấp OpenAPI cùng response/lỗi mẫu cho TV5.
- Simulation Manager quản lý lifecycle, worker/controller assignment, lease/epoch và model version; reset đóng/cách ly episode cũ trước khi tạo episode mới. Stop/reset là thao tác bất đồng bộ có operation ID; không báo xong chỉ vì HTTP 202.
- Quản lý migration cho bảng experiment/lifecycle; thống nhất quyền sở hữu bảng với TV2, đọc bảng analytics qua giao diện đã thống nhất.
- Xây WorkerClient với implementation giả và thật. API kiểm tra request trước khi chuyển cho Manager; Manager không trực tiếp điều khiển TraCI.
- Theo sơ đồ, FastAPI đọc trạng thái/kết quả từ PostgreSQL rồi phát cập nhật tới các client qua WebSocket; trước mắt mock repository/database để test logic.
- Đầu vào giả: WorkerClient mô phỏng thành công/lỗi/timeout, kho trạng thái in-memory và kết quả analytics mẫu. Không cần SUMO hay Spark thật để hoàn thiện API.
- Nghiệm thu: test tạo/start/stop/reset, thao tác lặp, ID không tồn tại, timeout; reset tách episode; API và WebSocket trả đúng contract mà frontend sử dụng.

### TV5 — Frontend

- Xây trang tạo experiment (scenario, controller, model, seed, thời lượng), danh sách và trang chi tiết.
- Hiển thị trạng thái mô phỏng, countdown/vàng, queue/waiting time và kết quả; phân biệt STOPPING, archive chưa đủ, metric tạm/cuối, null và coverage. Có start/stop/reset, loading, dữ liệu rỗng, lỗi và mất kết nối.
- Tạo lớp API client tách khỏi UI; dùng mock theo OpenAPI/response mẫu của TV4, chọn mock hoặc backend thật bằng cấu hình.
- Replay cập nhật theo thời gian để phát triển biểu đồ và WebSocket client; không tự quyết định đèn trên frontend.
- Đầu vào giả: request/response JSON và chuỗi cập nhật trạng thái theo ModuleDescribe mục 12; dựng form/layout/test bằng mock mà không đợi API thật.
- Nghiệm thu: demo trọn luồng bằng mock; test validation, start/stop/reset, trạng thái lỗi/mất kết nối; đổi sang backend thật mà không viết lại component.

### TV6 — Môi trường dùng chung và tích hợp

- Tạo Compose theo nhóm chạy: core cho vòng mô phỏng/backend; UI, analytics, training và monitoring có thể bật bổ sung. Máy yếu không phải chạy mọi service cùng lúc.
- Thiết lập Kafka/topic (gồm `control.transition`, `stream.closed`), PostgreSQL, MinIO, MLflow và monitoring theo mốc; consumer group/worker routing theo RUNTIME_SPEC mục 8, database nghiệp vụ/MLflow có tài khoản và volume rõ ràng.
- Thống nhất biến môi trường, cổng, healthcheck, named volume và mạng giữa service; chuẩn hóa image/version, đường dẫn và line ending để hỗ trợ nhiều hệ điều hành.
- Viết `.env.example`, `.dockerignore`, `.gitignore`, cấu hình CI và hướng dẫn khởi động; không đưa secret hoặc dữ liệu sinh ra vào repository.
- CI kiểm tra contract, test từng module và build image khi module có sẵn. Bộ test tích hợp dùng fixture trước, thay bằng service thật theo từng mốc.
- Thu thập metric từ service/exporter để Prometheus/Grafana hiển thị health, độ trễ, lỗi, backlog; mỗi chủ module tự cung cấp metric của mình.
- Đầu vào giả: producer/consumer tối thiểu, HTTP worker giả và health endpoint mẫu. Không chờ ứng dụng hoàn thiện mới viết CI/Compose.
- Nghiệm thu: môi trường dựng được từ clone mới theo tài liệu; healthcheck và smoke test đạt. Nhờ các thành viên kiểm tra trên Windows, macOS, Linux và ghi rõ OS/CPU đã thử; không khẳng định hỗ trợ nền tảng chưa kiểm tra.

## 3. Cách bắt đầu để không phải chờ nhau

Trong buổi khởi động, thống nhất phạm vi MVP: một giao lộ, một simulation/episode hoạt động cho bản demo đầu, SUMO headless, controller baseline, API và UI cơ bản. Thiết kế event vẫn giữ các ID để mở rộng; multi-worker, model nâng cao và xác minh archive đầy đủ là các mốc sau.

Ngay sau đó, mọi người làm song song:

| Thành viên | Việc bắt đầu ngay | Thứ tạm thay thế phần chưa có |
|---|---|---|
| TV1 | Scenario, TraCI và test chuyển pha | File command + driver cục bộ |
| TV2 | Hàm tổng hợp queue và fixture expected | Snapshot lấy từ ví dụ tài liệu |
| TV3 | Baseline, mã hóa state, reward và môi trường giả | Feature/transition mẫu |
| TV4 | API schema, lifecycle và unit test | WorkerClient + repository giả |
| TV5 | Layout, form và API client | Response mẫu + mock server |
| TV6 | Cấu hình môi trường, CI và test truyền event | Service mẫu và producer/consumer nhỏ |

Mỗi người đưa schema/fixture v1 đầu tiên vào PR nhỏ, review với bên tiêu thụ trong ngày làm việc đầu tiên. Dùng RUNTIME_SPEC và ví dụ ModuleDescribe làm chuẩn, không cần đợi service thật. Trong lúc review, tiếp tục các phần nội bộ đã liệt kê ở bảng.

Quy tắc thay mock: giữ nguyên giao diện, đổi adapter/cấu hình để kết nối service thật; chạy lại cùng bộ test. Mọi PR phải nói rõ phần nào đã kiểm tra với mock, phần nào đã kiểm tra tích hợp. Mock chạy được không đồng nghĩa cả hệ thống đã chạy được.

## 4. Giao diện chung và người chịu trách nhiệm

### 4.1. Contract và fixture

Thư mục chung đề xuất: `contracts/events/` cho JSON Schema, `contracts/http/` cho OpenAPI, `contracts/fixtures/` cho payload hợp lệ/không hợp lệ và expected output. Mỗi contract có một chủ trì và ít nhất một người tiêu thụ review; TV6 chỉ tự động hóa kiểm tra, không là người duyệt duy nhất.

| Giao diện | Chủ trì → người review/tiêu thụ | Fixture cần giao |
|---|---|---|
| `traffic.raw`, `traffic.snapshot`, `signal.status` | TV1 → TV2, TV3 | Đủ các hướng, nhiều lane, pha xanh/chuyển tiếp, ID và thời gian |
| `traffic.feature` | TV2 → TV3, TV1 | Queue dự kiến, flags tại các giới hạn pha |
| `signal.command` | TV3 → TV1 | KEEP/SWITCH, lệnh lặp, sai episode/step |
| `signal.result`, `control.transition`, `episode.finished` | TV1 → TV2, TV4, TV3 | Result t+8 khác transition t+10, reward, stop/lỗi và kết thúc episode |
| Training Environment và định nghĩa state/action/reward | TV3 → TV1, TV2 | Transition xác định, reset/seed và terminal flags |
| `rl.metrics`, model artifact/metadata | TV3 → TV2, TV6 | Run mẫu, model version và thứ tự input |
| API/WS cho dashboard | TV4 → TV5 | Request, response, error và update mẫu |
| Manager ↔ Worker | TV4 → TV1 | Start/stop/reset, ID, timeout và thao tác lặp |
| Bảng analytics, `stream.closed`, archive/manifest | TV2 → TV1, TV3, TV4, TV6 | Row/metric, roster, ledger, stream rỗng/thiếu và manifest mẫu |
| Bảng experiment/lifecycle | TV4 → TV2, TV6 | Row và migration; không để hai service tự sửa cùng bảng |
| Cấu hình chạy service | TV6 → tất cả | Tên biến, cổng, healthcheck, volume, command chạy |

Giữ bốn contract điều khiển `traffic.snapshot`, `traffic.feature`, `signal.command`, `signal.result`; bổ sung `control.transition` cho reward/state và `stream.closed` cho archive. Envelope chứa version, event ID, producer sequence, simulation/episode/config/epoch. Payload dùng `snapshot_seq` và `decision_id`, không dùng `decision_step`; command có `command_id`/worker/controller owner. Schema/fixture phải theo đúng ModuleDescribe.

`rl.metrics` dùng scope training run riêng. Consumer loại trùng, từ chối version không hỗ trợ và log lý do; TV6 triển khai partition key/group/routing đã chốt ở RUNTIME_SPEC mục 8. Analytics/archival có group riêng; actuator MVP dùng group theo worker và lọc target/epoch, không dùng group chung để route ngẫu nhiên command.

Ví dụ fixture vàng cho TV1/TV2/TV3: lane Bắc có `halting_count` là 4 và 3, Nam là 5, Đông là 20, Tây là 18 → queue `[7, 5, 20, 18]`, `total_queue=50`. Giữ nguyên ID/step qua feature và command; fixture kiểm tra flags phải cung cấp đủ trạng thái và giới hạn pha, không chỉ các queue này.

### 4.2. API tối thiểu cho TV4/TV5

Các đường dẫn sau theo ModuleDescribe mục 12, chưa được triển khai:

| Giao diện | Công dụng |
|---|---|
| `GET /api/scenarios`, `GET /api/models` | Lấy lựa chọn cho form; model list có thể rỗng khi chỉ có baseline |
| `POST /api/simulations` | Nhận request ID, scenario, controller/model, seed, observation interval và duration; trả ID/trạng thái ban đầu |
| `GET /api/simulations`, `GET /api/simulations/{id}` | Danh sách và trạng thái/cấu hình chi tiết |
| `POST /api/simulations/{id}/start`, `/stop`, `/reset` | HTTP 202 khi nhận thao tác; reset trả operation ID, episode mới chỉ có khi đóng lượt cũ xong |
| `GET /api/operations/{operation_id}` | Trạng thái thao tác và ID episode mới khi reset hoàn tất |
| `GET /api/simulations/{id}/metrics` | Kết quả tạm thời/cuối cùng và trạng thái xử lý |
| `WS /api/simulations/{id}/events` | Cập nhật cho UI, kèm loại update và ID/episode |

TV4/TV5 triển khai status enum, HTTP status/lỗi/idempotency và reconnect theo ModuleDescribe mục 12, dùng cùng mock/OpenAPI. Tách `simulation_status`, `archive_status`, `analytics_status`; metric FINAL chỉ từ manifest được xác minh. UI hiển thị cửa sổ/thời lượng thực và kết quả chưa đủ dữ liệu.

### 4.3. Các quyết định đã chốt và người triển khai

Quy tắc chi tiết ở [RUNTIME_SPEC.md](RUNTIME_SPEC.md); bảng này giao trách nhiệm thực hiện, không để mỗi module tự chọn cách xử lý khác nhau.

| Điểm | Quyết định v1 | Triển khai / review |
|---|---|---|
| Quan sát 5 s, SWITCH 8 s | Snapshot theo lịch 5 s; busy không mở decision. SWITCH t→t+8, observation/transition tiếp ở t+10; chỉ Coordinator tiến từng bước 1 s. | TV1 / TV2, TV3 |
| Snapshot đủ dữ liệu | Cả hai red timers, green_elapsed, transition state/end, limits/version, decision_required, snapshot_seq/decision_id; Spark không join status đến trễ. | TV1 / TV2 |
| Limits và countdown | Min/max-green tính đến lúc bắt đầu vàng; max-red đến khi nhận xanh. Mask dự phòng cả KEEP rồi SWITCH; validator xét lớp mốc xanh 0/2. | TV3 (hàm chung), TV1 (Actuator) / TV2 |
| State RL | Sáu phần tử, NS=0/EW=1, green_elapsed; chỉ stable, mask riêng; metadata cố định. | TV3 / TV1, TV2 |
| Reward | Âm tổng queue×1 s của interval; ví dụ -428. Queue_delta=16 chỉ là metric phụ; gamma theo elapsed time 5/10 s. | TV3 (hàm), TV1 (tích lũy) / TV2 |
| Terminal/truncation | Demand hết→terminated; horizon→truncated tại stable tick; hủy/lỗi không dùng train. Ghi thời lượng thực/cửa sổ đo. | TV3, TV1 / TV4 |
| Throughput/waiting | Crossing ID thật và waiting accumulator từng xe; loại teleport/trùng; báo riêng xe chưa qua, coverage và null. | TV1, TV2 / TV4, TV5 |
| Tổng reward | Worker/Environment dùng chung hàm; transition chốt riêng với result. Thiếu dữ liệu thì total=null, có partial_reward/reward_complete. | TV1, TV3 / TV2 |
| Ownership và archive | Manager cấp lease/epoch; command sai/trùng không thực thi. Roster + stream.closed/ledger → verified manifest mới COMPLETE/FINAL. | TV4, TV1, TV2 / TV3, TV6 |
| Timeout/model | Command chờ 30 s thực mặc định, SUMO frozen; timeout/mất lease/model lỗi→FAILED, không fallback ngầm. | TV1, TV3, TV4 / TV6 |

TV1/TV2/TV3 lấy ca nghiệm thu tại RUNTIME_SPEC mục 10 làm fixture chung. Người sản xuất/tiêu thụ review schema và implementation; thay đổi quyết định v1 phải cập nhật đồng bộ đặc tả, ví dụ và version, không tự ghi đè bằng cách hiểu cục bộ.

## 5. Mốc tích hợp

Các mốc là thứ tự kiểm chứng, không phải lịch bắt người sau đợi người trước. Cả 6 người cùng làm trong mỗi mốc; thời hạn do nhóm thống nhất theo khả năng thực tế.

| Mốc | Đầu ra chung | Công việc diễn ra song song |
|---|---|---|
| M0 — Contract ban đầu | Schema/fixture và API mẫu được review; issue có owner/tiêu chí | Mỗi người dựng module, mock và test của mình; TV6 dựng CI/hạ tầng tối thiểu |
| M1 — Demo độc lập | 6 phần đều demo bằng fixture/mock, có hướng dẫn chạy | TV1 chạy SUMO; TV2 biến đổi dữ liệu; TV3 baseline; TV4 API; TV5 UI; TV6 truyền event/build |
| M2 — Vòng điều khiển thật | SUMO → Kafka → Spark feature → controller baseline → actuator, chạy hết episode | TV1/2/3 ghép vòng điều khiển; TV4/5 ghép API/UI bằng worker giả rồi worker thật; TV6 tự động hóa smoke test |
| M3 — MVP sử dụng được | UI tạo/start/stop/reset, xem metric; baseline so sánh được; khởi động bằng Compose | TV2/4 ghép lưu/đọc kết quả; TV1 kiểm thử lỗi; TV3 chuẩn bị DQN; TV5 hoàn thiện UI; TV6 kiểm tra môi trường và monitoring |
| M4 — Mở rộng | DQN/MLflow, archival xác minh, metric cuối cùng và thử nhiều worker khi cần | TV3 hoàn thiện train; TV1 nối SUMO training; TV2 archival/batch; TV4 trạng thái model/kết quả; TV5 so sánh run; TV6 lưu trữ/monitoring/CI mở rộng |

Tích hợp sớm theo cặp: TV1–TV2 (snapshot), TV2–TV3 (feature), TV3–TV1 (command/result), TV4–TV5 (API), TV4–TV1 (lifecycle), TV2–TV4 (analytics). TV6 hỗ trợ môi trường khi ghép nhưng chủ module vẫn chịu trách nhiệm sửa lỗi nghiệp vụ của mình.

Sau M2, kiểm tra KEEP, timeline SWITCH/busy/transition, min-green tại lúc bắt đầu vàng, bắt buộc SWITCH trước giới hạn, command trùng/trễ/sai episode/epoch, timeout và stop/reset. Sau M3, thêm test UI/API, duration/coverage và phân biệt PROVISIONAL/FINAL; chưa triển khai verify archive thì chỉ hiển thị PROVISIONAL. Với M4, kiểm tra lưu/load model đúng metadata, archive thiếu/trùng/marker và cách ly worker.

## 6. Quy tắc phối hợp và hoàn thành task

- Theo quy trình Git trong [README](../README.md): nhánh nhỏ từ `dev`, PR về `dev`, review chéo và tích hợp thường xuyên; không giữ một nhánh cá nhân khổng lồ đến cuối dự án.
- Issue ghi đầu vào, đầu ra, contract version, fixture dùng, tiêu chí test và người review. Khi phụ thuộc chưa xong, ghi rõ adapter/mock đang dùng và tiếp tục phần việc độc lập.
- Mỗi ngày cập nhật ngắn: đã xong gì, tiếp theo làm gì, giao diện nào cần chốt. Mỗi mốc có một buổi demo; không chỉ báo cáo phần trăm tiến độ.
- Đổi contract: mở PR schema + fixture trước/cùng implementation, thông báo bên tiêu thụ, có phương án tương thích hoặc version mới khi đổi bắt buộc. Không tự đổi tên field/topic rồi đợi người khác sửa theo.
- Với file chung (`compose.yaml`, cấu hình root, CI), người cần thay đổi vẫn mở PR; TV6 review/điều phối. Với dependency Python thay đổi, cập nhật lockfile bằng uv, không chọn đại một bên khi conflict.
- Task hoàn thành khi code có thể chạy theo hướng dẫn, test liên quan đạt, input/output đúng contract, cấu hình mẫu đủ và có review. Task tích hợp phải chứng minh chạy với service thật, ngoài việc qua test mock.
- Nếu một người quá tải, tách task hỗ trợ trong chính phạm vi file đó: TV6 hỗ trợ Docker/CI, TV5 hỗ trợ fixture/UI test, các chủ giao diện pair-review. Giữ một chủ trì module để tránh phân tán quyết định.

Việc cần điền khi nhóm nhận kế hoạch: tên thật cho TV1–TV6, lịch M0–M4, người điều phối phát hành và issue cụ thể của từng người. Mỗi người đã có thể bắt đầu từ bảng mục 3, không cần chờ toàn bộ kiến trúc được triển khai.
