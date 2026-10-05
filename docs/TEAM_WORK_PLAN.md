# Phân công IntelliLight — Shared DQN và contract đa model

Cập nhật 06/10/2026. TV1–TV6 là vai trò gợi ý, chưa gán tên người. Kiến trúc: [ArchitectDoc](ArchitectDoc.md); contract: [ModuleDescribe](ModuleDescribe.md); đầu vào model: [DQN_MODEL_CONTRACT](DQN_MODEL_CONTRACT.md).

## 1. Mục tiêu chung

Duy trì runner Shared DQN đang chạy và xây hạ tầng nhận mọi số pha/làn qua traffic contract. Model 15 là một profile có giới hạn; node chưa có model chạy native/OBSERVE_ONLY. Thêm model mới không phải sửa schema/API/UI theo độ dài vector.

Vị trí bàn giao: TV1/TV2/TV3 dùng `packages/rl` và `packages/contracts`; TV4 dùng `apps/api`; TV5 dùng `apps/web`; TV6 dùng `services/data-pipeline` và `infra`. API/web/data/infra chưa có implementation, xem [cấu trúc repo](REPOSITORY_STRUCTURE.md).

| Vai trò | Việc hiện có để tiếp nhận | Bàn giao tiếp theo |
|---|---|---|
| TV1 — Scenario/Catalog | Network/trips, scenario.py, route strict/cache, manifest | Catalog chuẩn cho mọi phase/program/transition; lane vùng đo/calibration; map 2/4/6 pha và nút 0/1 pha |
| TV2 — RL/Model | shared_dqn.py, encoder và best/last/checkpoints | Profile có version/scope/evidence; adapter parity; model khác shape khi có dữ liệu, không cam kết trước sẽ có đủ model |
| TV3 — Runtime/Actuator | TrafficWorld, CLI, JSONL/CSV, lifecycle | Collector chuẩn, decoder/actuator result, deadline, native fallback, owner clock và snapshot consistency |
| TV4 — Registry/API | Chưa có service | Bind intersection → model/adapter release, validate capability, lifecycle API và rollback |
| TV5 — UI | report.html, PNG/SVG/live chart local | UI render phase/lane list theo catalog, hiển thị model/quality/native reason; không hardcode 4 hướng/15 cột |
| TV6 — Data/Deployment | Artifact/output local, pyproject/lock | Schema validation pipeline, Kafka/Spark/storage theo mảng/ID, metric world không cộng trùng; process/container config |

## 2. Thứ tự tích hợp

1. TV1/TV2/TV3 thống nhất schema và semantic rules, chạy các fixture ở [examples](../packages/contracts/examples/README.md).
2. TV1/TV3 xuất catalog + raw state chuẩn từ SUMO, giữ số liệu hiện tại làm đối chiếu.
3. TV2/TV3 chứng minh adapter profile P3 tái tạo đúng 15 giá trị và action hiện có.
4. TV3/TV4 xây fallback/router: model không hỗ trợ thì native, telemetry vẫn đầy đủ; kiểm thử hỗn hợp 2/4/6 pha.
5. TV4/TV5/TV6 tích hợp API/UI/data bằng fixture và runner chuẩn; không chờ đủ model để render/lưu nhiều pha.
6. TV2 train/validation release P4/P6 hoặc model khác khi có nhu cầu; TV4 chỉ bật release đã đủ evidence cho chế độ tương ứng.

## 3. Ranh giới trách nhiệm

- SUMO/cảm biến cung cấp raw measurements; adapter chịu trách nhiệm feature/normalization đúng model.
- RL chịu trách nhiệm model shape, action semantics, training/evaluation và support scope; registry không suy scope từ shape.
- Runtime giữ quyền thực thi transition/clock. Mỗi model trả đề xuất, actuator ghi việc thực sự thực hiện.
- Data lưu canonical list và version; vector model chỉ là dữ liệu dẫn xuất có profile kèm theo. Spark phân tích ngoài vòng control.
- UI hiển thị branch geometry và phase plan riêng; số nhánh không được dùng để đoán số pha.

## 4. Tiêu chí bàn giao

| Chặng | Điều kiện |
|---|---|
| Contract | Schema validate fixture 0/2/4/6 pha; semantic checks bắt sai reference/count/transition/clock |
| Adapter | Golden test 15 giá trị parity với code hiện tại; P_i > P_model bị từ chối, không mất pha |
| Router/fallback | Chọn đúng binding, giữ/khôi phục program gốc, đèn chưa có model vẫn phát state |
| Runtime | State trước/sau, requested/applied action tách biệt; đóng tài nguyên sau lỗi/dừng; một owner clock |
| Data/UI | Array có độ dài tùy ý, stable IDs, metric units/scope, idempotence key đầy đủ |
| Model | Artifact/checksum/profile/evidence; scope/time/feature tương thích; kết luận test trung thực |

## 5. Quy trình thay đổi

Đổi traffic schema tạo version contract và fixture/migration mới; đổi cách encode/action/reward tạo adapter/model release mới. Đổi model binding cần kiểm tra scope và runtime, không đổi traffic schema nếu semantics dữ liệu không thay đổi. Checklist triển khai cụ thể và trạng thái ở [ROADMAP](ROADMAP.md).
