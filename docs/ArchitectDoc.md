# IntelliLight — Kiến trúc Shared DQN và hạ tầng thay được model

Cập nhật 06/10/2026. Tài liệu phân biệt code đang chạy với kiến trúc mục tiêu. Contract chi tiết ở [ModuleDescribe](ModuleDescribe.md), model ở [DQN_MODEL_CONTRACT](DQN_MODEL_CONTRACT.md), quy tắc thực thi ở [RUNTIME_SPEC](RUNTIME_SPEC.md).

## 1. Mục tiêu

Hạ tầng nhận, lưu, hiển thị và vận hành nút giao có số nhánh/làn/pha khác nhau mà không hardcode bốn hướng hoặc vector 15. Model là thành phần có thể thay; mỗi release khai báo input, output, adapter và phạm vi đã kiểm chứng.

Số nhánh đường không quyết định số pha xanh. Catalog đọc chương trình đèn thực tế, mapping movement/lane và transition. Với nút giao chưa có model phù hợp, hệ thống vẫn thu thập đầy đủ dữ liệu và giữ điều khiển native; nút không có tín hiệu là OBSERVE_ONLY. Mục tiêu hỗ trợ dữ liệu bất kỳ số pha không phải cam kết một DQN dùng được cho mọi nút giao.

## 2. Implementation hiện tại

```mermaid
flowchart LR
    C[Config JSON và scenario] --> S[scenario.py: network và route cache]
    S --> W[TrafficWorld: một SUMO world]
    W --> E[Encoder: 4P_max + 3]
    E --> D[Shared DQN của SB3]
    D --> A[KEEP hoặc NEXT]
    A --> W
    W --> T[JSONL tùy chọn và kết quả episode]
    T --> R[CSV, report và biểu đồ]
```

- `packages/rl/src/intellilight_rl/cli/train.py` sở hữu lifecycle; `TrafficWorld` sở hữu SUMO/TraCI/libsumo.
- Một simulation chạy toàn network; 48 signal slots chia sẻ một mạng DQN và replay buffer, các slot tương quan trong cùng giao thông.
- 8 đèn dưới hai pha xanh giữ program gốc; 48 đèn RL dùng program static riêng giữ native yellow/all-red, đặt thời lượng green bằng max_green.
- Encoder dùng P_max của cả scenario; input local hiện 15, action luôn Discrete(2). Runner chưa chọn nhiều model khác shape trong một world.
- Native baseline giữ chương trình actuated từ network, không gọi là fixed-time.
- Telemetry `run.step` schema_version=3 và các artifact là định dạng hiện hành; chúng chưa phải traffic contract mới.

API, registry/router, chuẩn traffic state, Kafka/Spark và thiết bị đèn ngoài thực tế chưa được triển khai.

Source đã tách thành monorepo: RL trong `packages/rl`, schema/fixture tại `packages/contracts`, ứng dụng tại `apps/api` và `apps/web`, pipeline tại `services/data-pipeline`, cấu hình vận hành tại `infra/deploy` và `infra/monitoring`. Các phần ngoài RL/contract hiện là README định hướng. Ranh giới source, dependency và worker được mô tả ở [REPOSITORY_STRUCTURE](REPOSITORY_STRUCTURE.md).

## 3. Kiến trúc mục tiêu

```mermaid
flowchart TB
    CAT[Catalog: lane, movement, phase, transition] --> VAL[Validate snapshot và chất lượng]
    SRC[Collector SUMO hoặc cảm biến] --> STATE[Traffic state chuẩn: danh sách dài tùy ý]
    STATE --> VAL
    VAL --> ROUTE[Router: binding theo nút giao]
    REG[Registry: model release và adapter profile] --> ROUTE
    ROUTE --> ENC[Observation adapter riêng từng profile]
    ENC --> POL[Policy: DQN hoặc model khác]
    POL --> DEC[Action decoder: operation chuẩn]
    DEC --> ACT[Actuator: kiểm tra và thực hiện transition]
    ACT --> SRC
    ROUTE --> FB[Native fallback hoặc OBSERVE_ONLY]
    FB --> ACT
    STATE --> TEL[Telemetry bất đồng bộ]
    ACT --> TEL
    TEL --> DATA[Kafka, Spark và storage]
    DATA --> API[API và UI theo catalog]
```

Collector đọc raw state; observation adapter tính feature đúng model. Kafka/Spark phục vụ lưu trữ/phân tích ngoài vòng ra quyết định. Nếu cần replay từ dữ liệu lịch sử, runner dùng clock/replay mode rõ ràng; không coi event chậm trên Kafka là state mới để đổi đèn.

## 4. Ranh giới module

| Module | Trách nhiệm | Tình trạng |
|---|---|---|
| Catalog | Geometry, program, lane/movement/phase IDs, graph chuyển pha, calibration revision | Hiện trích một subset từ network; catalog chuẩn cần xây |
| Collector | Snapshot raw count và trạng thái phase, timestamps/quality | Đã đọc SUMO; collector chuẩn/cảm biến chưa có |
| Observation Adapter | Đọc profile, kiểm tra support, normalize/pad/encode | Có encoder nội bộ; adapter chuẩn chưa có |
| Policy Runtime | Nạp artifact, predict tensor theo profile | Có SB3 DQN local |
| Registry / Router | Pin release/binding mỗi intersection, batch cùng profile, fallback | Chưa có |
| Actuator | Owner duy nhất của việc đổi đèn và tiến clock; validate/ghi kết quả thực | Có đường SUMO KEEP/NEXT; interface chuẩn/thiết bị chưa có |
| Run Manager / API | Config, start/stop, process isolation, quyền truy cập | Có CLI lifecycle; API chưa có |
| Telemetry / Analytics | Lưu raw state/decision/result, metric với đơn vị/phạm vi | Có JSONL/CSV/file; broker/Spark/storage service chưa có |
| UI | Hiển thị danh sách giao lộ/pha theo catalog, trạng thái model/fallback | Chưa có Web UI; có report/chart local |

Một process chỉ sở hữu một world libsumo. Evaluate hiện dùng process pool với world riêng. Registry và inference có thể là module local trước khi tách service; một chu kỳ quyết định không phải chờ batch analytics.

## 5. Hai lớp chuẩn hóa

**Chuẩn giao thông:** catalog và snapshot có mảng `lanes`, `movements`, `phases`, `green_cycle`, `transitions`; không giới hạn số phần tử theo model. ID ổn định thay cho các cột north/east/south/west. Snapshot lưu raw measurements và quality; dữ liệu thiếu là null có reason.

**Chuẩn model:** profile khóa `input_shape`, adapter version, feature semantics, normalization, output decoder, timing và scope. Profile P_model=3 tạo 15 số; P_model=4 tạo 19; P_model=6 tạo 27 nếu dùng cùng họ encoder. Một model khác có thể dùng tensor/dict qua adapter riêng đã đăng ký.

Đây là interface dữ liệu chuẩn, không phải vector chung cho mọi mạng. Model đã train giữ shape cố định. Cùng shape vẫn cần scope/semantics phù hợp; model 15 không được cắt pha của nút 4/6 pha để chạy.

## 6. Xử lý một quyết định trong hệ thống mục tiêu

1. Collector tạo snapshot với intersection_id, catalog revision, state_id, clock và quality.
2. Validate references/freshness; router xác định binding đã pin hoặc fallback reason.
3. Adapter kiểm tra program, timing, phase count, vùng đo, encode tensor đúng profile.
4. Policy predict; decoder trả KEEP, ADVANCE_TO_NEXT hoặc REQUEST_PHASE theo action contract.
5. Actuator kiểm tra state có còn đúng/deadline/transition/min-green, rồi chấp nhận hoặc từ chối. Native program giữ authority với clearance và yêu cầu ưu tiên/người đi bộ khi được tích hợp.
6. Sau bước thành công, ghi raw state trước/sau, decision và actuation result. Consumer analytics nhận dữ liệu đã hoàn tất, system metric ghi một lần trên world.

Một run hỗn hợp có thể có đèn 2 pha dùng DQN15, đèn 4 pha dùng DQN19, đèn 6 pha native. Toàn bộ state vẫn cùng traffic contract. Khả năng này là chặng triển khai mới, chưa có trong CLI hiện tại.

## 7. Kiểm chứng, phát hành và mở rộng

Shape/schema hợp lệ là điều kiện kỹ thuật; còn phải kiểm chứng chất lượng điều khiển trên scenario/demand/timing thật. Registry tách release EXPERIMENTAL và APPROVED theo chế độ chạy; run train hoàn tất không tự phê duyệt model. Đổi model là thay binding tại decision boundary, giữ state/phase hiện tại, có rollback về release trước/native.

Map/phase topology không hỗ trợ hiện bị factory từ chối. Thiết kế mục tiêu sẽ catalog đủ và giữ native cho phần chưa điều khiển được, thay vì bỏ qua pha. Điểm đo thiếu/clock chậm phải báo fallback. Thực tế còn cần collector, actuator thiết bị và validation riêng; file model local chưa đạt test checks theo [RESULTS](RESULTS.md).

## 8. Thứ tự xây dựng

[ROADMAP](ROADMAP.md) chốt việc theo thứ tự: traffic contract + fixtures → catalog/collector → adapter parity với vector cũ → router/fallback → nhiều model → API/UI/BigData → đánh giá thực tế. Không cần đoán trước sẽ có bao nhiêu model; cần pin contract và khả năng kiểm tra support trước inference.
