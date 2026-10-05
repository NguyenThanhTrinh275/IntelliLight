# Kế hoạch xây hạ tầng theo contract, thay được model

Cập nhật 06/10/2026. Đây là backlog triển khai, không phải danh sách tính năng đã chạy. Thiết kế chốt trong [ArchitectDoc](ArchitectDoc.md), [ModuleDescribe](ModuleDescribe.md) và [DQN_MODEL_CONTRACT](DQN_MODEL_CONTRACT.md).

## 1. Điểm xuất phát

Shared DQN/TrafficWorld, route cache, CLI train/evaluate/view/audit/benchmark/plot, checkpoint và reporting đã có. Model local input 15, two-action KEEP/NEXT đã train nhưng chưa đạt test checks. Contract mục tiêu, schema và fixture trong `packages/contracts/` đã được đặc tả; chúng chưa được runtime sử dụng.

Thuật toán hiện hành là Shared DQN với observation/reward đã khóa theo checkpoint. Các model khác có thể bổ sung dưới profile/adapter riêng sau này. Hạ tầng phải hoạt động được trước khi có đủ model cho mọi số pha.

Source đã sắp xếp theo [monorepo](REPOSITORY_STRUCTURE.md): module RL cài được riêng, contract trung lập ngôn ngữ, phần dành cho API/web/data/infra có README. Việc tạo các thư mục này chưa hoàn tất các task API-01/UI-01/BIG-01/DEPLOY-01 bên dưới.

## 2. Công việc và tiêu chí nghiệm thu

| ID | Công việc cần triển khai | Điều kiện hoàn thành |
|---|---|---|
| DATA-01 | Chốt validator schema + semantic checks | Fixture 0/1/2/4/6 pha hợp lệ; sai reference, count, clock, phase kind hoặc shape bị bắt; null/quality giữ đúng nghĩa |
| CAT-01 | Catalog toàn network theo traffic-catalog/v1 | Đủ lane/movement/phase/transition, program/calibration revision; không bỏ đèn/pha vì model không hỗ trợ |
| CAT-02 | Mở rộng scenario factory ngoài bố cục HCM | Nhận net gzip/plain và route/trips theo manifest có version; lỗi route có báo cáo; no-signal map có chế độ observe/native thay vì lỗi max trên tập rỗng |
| STATE-01 | Collector chuẩn từ SUMO | Snapshot đồng bộ raw counts và signal/current/reference green, state_id, clock, quality; mỗi episode có ID riêng |
| ADAPT-01 | Adapter P3 tương đương encoder hiện tại | Golden input 15 khớp encode_observation, gồm 2/3 pha, padding, clearance, min/max timing; checksum/profile/scope khóa đúng |
| REG-01 | Model artifact registry + bindings | Pin release/runtime/adapter, shape/scope/timing/evidence; không chọn theo shape hoặc newest; không có artifact P6 thì không giả có model |
| ACT-01 | Actuator interface và native fallback | KEEP/NEXT/REQUEST_PHASE decode có điều kiện; giữ native gốc/khôi phục sau lỗi; reason + accepted/applied state rõ |
| ROUTE-01 | Router nhiều model trong một world | Group cùng profile; fixture hỗn hợp P2/P4/P6; thiếu model → native; traffic telemetry giữ đủ pha; một owner clock |
| DATA-02 | Telemetry contract và migration | State/decision/result liên kết, đầy đủ root run/episode/intersection key; record cũ schema_version=3 được mapping có lineage |
| QA-01 | Kiểm chứng runtime và lỗi | Inference chậm/lỗi, sensor thiếu/stale, model sai, deadline, program branched, stop/reset; không dùng state/reward giả, không rò SUMO |
| MODEL-01 | Train/validation các release theo nhu cầu | P4/P6 hoặc adapter khác nếu cần; demand/scenario/sensor phù hợp, timing/scope pin; test độc lập, không coi thêm pha là đã tổng quát hóa |
| API-01 | Run/model/catalog API | Create/start/stop/status/bind có version và quyền truy cập; API không nhận lệnh TraCI hoặc đường file tùy ý |
| UI-01 | UI render theo catalog | Bất kỳ số pha/làn, model/native/observe mode, quality/reason, metric đúng scope; không hardcode 4 hướng/15 cột |
| BIG-01 | Kafka/Spark/storage | Validate/version/deduplicate event, arrays hoặc bảng con, analytics ngoài vòng control; metric world không cộng trùng |
| DEPLOY-01 | Process/container và quản lý artifact | Một world libsumo/process, isolation output/controller, checksum/version, resource benchmark; chưa áp dụng model lên đèn thực |

DATA/CAT/STATE là nền tảng; ADAPT/REG/ACT mở đường cho ROUTE. API/UI/BigData có thể tích hợp sớm bằng fixture sau DATA-01, không phụ thuộc có model P6. Mỗi việc cần bằng chứng/test riêng trước khi đánh dấu hoàn tất; không có lịch/ngân sách train cố định khi chưa benchmark.

## 3. Các ca nghiệm thu trọng tâm

| Ca | Kết quả mong đợi |
|---|---|
| Ngã tư 2 pha, binding DQN15 phù hợp | Encode 15 với một nhóm padding; kiểm chứng action parity |
| Ngã tư 4 pha, chỉ có DQN15 | Catalog/state đủ 4 pha, native, UNSUPPORTED_PHASE_COUNT |
| Ngã năm 3 pha, model shape 15 nhưng ngoài scope | INCOMPATIBLE_MODEL/native; geometry không chứng minh tương thích |
| Ngã sáu 6 pha, profile/model P6 đã nghiệm thu | Input 27 qua adapter tương ứng, hai action nếu KEEP/NEXT |
| Nút 6 pha chưa có model | Native với telemetry đầy đủ; API/UI vẫn hiển thị được |
| Program branched hoặc clearance đặc biệt | Catalog graph giữ đủ; linear adapter từ chối, native hoặc adapter đã hỗ trợ |
| Nút 0/1 pha | OBSERVE_ONLY/native; không tạo policy chọn pha vô nghĩa |
| State thiếu hoặc quá hạn | Adapter/actuator chặn inference/action, fallback và quality/reason rõ |
| Hai model 15/27 cùng run | Batch riêng, quyết định cùng mốc, tiến SUMO một lần, system counters một lần |
| Hot-swap model release | Validate trước, đổi binding tại boundary, giữ phase/clearance, rollback có log |

## 4. Nâng chất lượng DQN

Thực nghiệm hiện tại dùng cùng route cho train/validation/test SUMO seeds; episode 600 giây trong khi nhu cầu phát gần 3.600 giây. Cần xây bộ demand độc lập, nhiều tải và training seed; thời lượng có thời gian thoát mạng; báo unfinished/departure backlog/teleport/collision. Chọn checkpoint bằng validation, đánh giá cuối trên demand/test chưa dùng lựa chọn. Cân nhắc reward/hyperparameter theo metric giao thông; đổi observation/reward/timing tạo model/adapter version mới.

Profile APPROVED cần bằng chứng đúng phạm vi vận hành; hoàn tất gradient updates, schema đúng hoặc validation tốt không tự đáp ứng điều đó. [RESULTS](RESULTS.md) là mốc đối chiếu hiện tại.

## 5. Tích hợp nguồn thực tế

Collector cảm biến cần mapping vùng đo/lane, count hiện có + halting thay vì chỉ flow/phút, phase state từ controller và đồng bộ clock. Adapter/model phải được kiểm chứng trên phân bố số liệu thực. Actuator thiết bị quản lý clearance, constraints người đi bộ/ưu tiên và chế độ dự phòng; kế hoạch thử nghiệm có đơn vị quản lý giao thông tham gia.

Trình tự: hiệu chỉnh simulation theo dữ liệu → inference đọc dữ liệu thật nhưng chỉ ghi đề xuất → thử có giám sát và đánh giá → vận hành theo phạm vi chấp thuận. Kafka/Spark phục vụ lịch sử/phân tích; quyết định đèn không phải chờ batch job. Chưa có phần nào trong repository tự kết nối đèn thực tế.
