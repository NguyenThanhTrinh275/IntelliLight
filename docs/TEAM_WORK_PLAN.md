# Phân công IntelliLight khi dùng SUMO-RL

> Đây là phân công **đề xuất** cho thiết kế mới. Tài liệu kiến trúc là [ArchitectDoc.md](ArchitectDoc.md); quy tắc chạy và hợp đồng dữ liệu lần lượt ở [RUNTIME_SPEC.md](RUNTIME_SPEC.md) và [ModuleDescribe.md](ModuleDescribe.md).

## Mục tiêu chung

Làm chạy một giao lộ bằng SUMO-RL và DQN của Stable-Baselines3; so sánh với fixed-time trên cùng scenario/seed. Sau đó mới ghép API, giao diện và đường dữ liệu phục vụ môn Cloud Computing & Big Data. Không tự cài environment, DQN hoặc giao thức lệnh đèn nếu MVP không yêu cầu.

| Người phụ trách | Phần việc | Bàn giao tối thiểu |
|---|---|---|
| TV1 — Scenario/SUMO | Chuẩn bị `.net.xml`, `.rou.xml`, `ts_id`; kiểm tra phase, lane, min-green/yellow và chạy headless | Scenario catalog + test `reset()`/`step()` |
| TV2 — RL/Policy | Factory environment, fixed baseline, DQN train/eval, model metadata, so sánh nhiều seed | Model có thể nạp lại + bảng kết quả |
| TV3 — Runner/Telemetry | Quản lý một run, gọi environment/policy, đóng SUMO, chuyển step/result thành record | Runner + `run.step`/`run.finished` fixtures |
| TV4 — API/Manager | Tạo/start/stop run, trạng thái và kết quả; mỗi Runner một process/job | API contract + lifecycle test |
| TV5 — UI | Tạo run, xem trạng thái và các metric qua API | Màn demo baseline/DQN |
| TV6 — Data/Deployment | Đóng gói môi trường, lưu telemetry, Kafka/Spark/Parquet nếu vào giai đoạn hạ tầng | Compose/job config + pipeline kiểm chứng dữ liệu |

## Thứ tự tích hợp

1. TV1 bàn giao scenario một đèn với phase/lane order cố định.
2. TV2 chạy fixed baseline và DQN local trên scenario đó; cùng lúc TV3 làm Runner bằng random policy hoặc model mẫu.
3. TV2 và TV3 thống nhất observation/action/reward/config metadata theo `RUNTIME_SPEC.md`.
4. TV4/TV5 ghép lifecycle và hiển thị; TV6 đưa Runner vào container và sau đó nối data pipeline.
5. Chỉ mở rộng ngã 3/ngã 5 hoặc multi-agent khi MVP một đèn đã chạy và đo được.

## Điều kiện hoàn thành MVP

- Một `run_id` tạo được một phiên SUMO, chạy đến time limit, đóng tài nguyên và có kết quả.
- Fixed baseline và DQN dùng cùng scenario, route, seed, thời lượng và metric.
- Model nạp lại có đúng observation/action shape và phase/lane order.
- Telemetry ghi đủ `run_id`, step index, simulation time, requested action, phase thực tế, reward và terminal status.
- Hai run đồng thời không dùng chung environment/TraCI connection trong cùng Runner.

Mọi thay đổi state/action/reward/phase timing phải cập nhật cả runtime spec, contract, fixture và metadata model trước khi so sánh kết quả.
