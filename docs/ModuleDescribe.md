# IntelliLight — Module và contract dữ liệu chuẩn

Cập nhật 06/10/2026. Đây là **contract mục tiêu** để hạ tầng nhận mọi số pha và thay được model. JSON Schema/fixture đã có trong `packages/contracts/`, nhưng runner hiện tại chưa xuất/nhận contract này. Telemetry hiện hành schema_version=3 được mô tả ở [RUNTIME_SPEC](RUNTIME_SPEC.md); không thay tên/version của file cũ để coi là đã migrate.

## 1. Ranh giới input/output

| Module | Input | Output |
|---|---|---|
| Catalog | Network/controller plan + geometry/calibration | traffic-catalog/v1 theo intersection |
| Collector | Catalog + nguồn SUMO/camera/controller | traffic-state/v1 raw snapshot |
| State Validator | Catalog + snapshot + freshness config | State hợp lệ hoặc reason; không sửa dữ liệu thiếu thành 0 |
| Registry/Router | Catalog/state + binding + model profile | Model/adapter release đã pin hoặc native/observe mode |
| Observation Adapter | State hợp lệ + catalog + profile | Tensor đúng input_shape, dtype, feature semantics |
| Policy Runtime | Tensor + artifact | Raw model output theo action contract |
| Action Decoder | Output + state/catalog/profile | policy-decision/v1 theo operation chuẩn |
| Actuator | Decision + trạng thái controller hiện tại | actuation-result/v1, giữ transition/clock authority |
| Telemetry/Storage | Catalog revision, state, decision, result, summary | Lịch sử có khóa/version, metric world và intersection |
| API/UI | Catalog/state/result/model bindings | Hiển thị danh sách pha/làn dài tùy ý và lifecycle |

Các module có thể nằm trong cùng process trước khi tách service. Registry/API/Kafka/Spark chưa có implementation trong repository.

## 2. Version và schema

Schema: [traffic-contract.v1.schema.json](../packages/contracts/schemas/traffic-contract.v1.schema.json), theo JSON Schema Draft 2020-12. Root chọn một trong năm loại bằng trường `schema_version`:

| Namespace | Đối tượng |
|---|---|
| traffic-catalog/v1 | Cấu trúc một nút giao, nguồn topology và timing |
| traffic-state/v1 | Snapshot measurements và signal state |
| model-profile/v1 | Profile cụ thể của họ encoder vector hiện tại KEEP/NEXT |
| policy-decision/v1 | Đề xuất sau decode hoặc chọn fallback |
| actuation-result/v1 | Việc controller/actuator thực sự chấp nhận/thực hiện |

Catalog/state dùng mảng, không có maxItems theo model. Số lượng nhánh đường không được dùng để dựng cố định bốn cột hoặc bốn action. V1 profile ở schema này chỉ cụ thể hóa adapter đang cần tương thích với Shared DQN; model/tensor/action adapter khác cần profile schema đã đăng ký riêng, còn traffic contract giữ nguyên nếu raw semantics không đổi.

Schema kiểm tra kiểu, trường bắt buộc, range cơ bản và điều kiện mode. Các quan hệ giữa record/ID và điều kiện điều khiển là semantic validation ở mục 7; validate JSON Schema thành công chưa có nghĩa model dùng được hoặc action được phép thực hiện. [Tham khảo JSON Schema](https://json-schema.org/learn/getting-started-step-by-step).

## 3. Catalog không phụ thuộc số pha

Ví dụ đầy đủ: [0 pha](../packages/contracts/examples/catalog.p0.json), [1 pha](../packages/contracts/examples/catalog.p1.json), [2 pha](../packages/contracts/examples/catalog.p2.json), [4 pha](../packages/contracts/examples/catalog.p4.json), [6 pha](../packages/contracts/examples/catalog.p6.json).

| Trường | Ý nghĩa / đơn vị |
|---|---|
| intersection_id | ID nút giao ổn định, tách khỏi branch count/phase index |
| catalog_revision | Phiên bản topology/program/timing; snapshot bắt buộc tham chiếu đúng |
| calibration_revision | Phiên bản vùng đo, mapping sensor và cách đo |
| network_sha256 | Hash nguồn network; thiết bị thực cần catalog nguồn tương đương được pin |
| controller_type / program_id | SIGNALIZED với program thực; UNSIGNALIZED không có chương trình đèn |
| lanes[] | lane_id, lane_length_m, measurement_length_m, counting_zone_id |
| movements[] | movement_id và incoming/outgoing_lane_id được phép nối |
| phases[] | phase_id, kind GREEN/YELLOW/ALL_RED/OTHER, duration_s, served_movement_ids |
| green_cycle[] | Thứ tự pha xanh ổn định cho program linear; dùng để sắp relative groups |
| transitions[] | from_green_phase_id, to_green_phase_id, via_phase_ids của clearance |
| timing | min_green_s, max_green_s, decision_interval_s; null cho nút không có đèn |

ID được reference theo tên, không dựa vào vị trí JSON array như phase_id ngầm. `green_cycle` không đủ để biểu diễn program branched; transitions giữ graph đầy đủ và adapter phải kiểm tra capability. Đồ thị có thể có nhiều transition từ một pha; model linear-only sẽ bị từ chối dù schema đọc được.

`duration_s` mô tả timing của pha theo catalog nguồn đã pin; timing green của program RL có thể được cấu hình lại trong binding được kiểm chứng. Pha vàng/toàn đỏ vẫn được catalog đủ, không tính vào P_i của vector xanh. Pha YELLOW/ALL_RED trong fixture có served_movement_ids rỗng; trạng thái/constraints thực tế phải được catalog adapter xác nhận, không suy conflict-free chỉ từ kind.

Làn có lane_length_m 150 nhưng camera chỉ quan sát 30 m phải ghi measurement_length_m 30 và zone tương ứng. Adapter dùng count cả lane/length như model hiện tại không được tự chia count vùng ngắn cho lane dài. Cần scope/calibration phù hợp hoặc adapter/model mới đã validation.

UNSIGNALIZED có phases/green_cycle/transitions rỗng, program_id/timing null; vẫn có thể có lanes/movements để quan sát. Fixture p0 tối giản có cả lane list rỗng. Nút 1 pha vẫn catalog đầy đủ, chế độ chọn pha dùng native.

## 4. Snapshot raw state

Ví dụ [state 2 pha](../packages/contracts/examples/state.p2.json), [4 pha](../packages/contracts/examples/state.p4.json), [6 pha](../packages/contracts/examples/state.p6.json), [dữ liệu thiếu](../packages/contracts/examples/state.missing.json).

| Trường | Ý nghĩa |
|---|---|
| state_id | ID snapshot; decision phải gắn state này |
| run_id / episode_index / step_index | Ngữ cảnh run/episode/bước; không dùng seed đơn lẻ làm ID run |
| intersection_id / catalog_revision | Catalog chính xác để giải nghĩa lane/phase |
| time_base | SIMULATION hoặc UNIX_TIME; mọi thời điểm số trong record theo cùng domain |
| sample_time_s | Giây simulation hoặc Unix seconds của snapshot logic |
| collected_at_utc | Wall timestamp ISO 8601 UTC để theo dõi thu thập, không dùng thay simulation clock |
| source_id | Nguồn SUMO/collector cảm biến |
| lane_values[] | lane_id, vehicle_count, halting_count, sample_time_s riêng measurement, quality |
| signal | current_phase_id, reference_green_phase_id, phase_elapsed_s, quality; null cho nút không có đèn |

vehicle_count là số xe hiện có trên vùng đếm; halting_count là phần xe được nguồn đo xác định đang dừng. Đơn vị vehicle, giá trị nguyên không âm khi đo hợp lệ; lane length là m; thời gian s. Ngưỡng halting của collector cần được giữ tương thích với nguồn SUMO và pin trong calibration. Lưu lượng xe qua vạch/phút là metric khác, không thay cho vehicle_count.

`reference_green_phase_id` là current green khi đang xanh; là green vừa kết thúc khi ở clearance. Nếu chưa xác định được ở thời điểm khởi động, giá trị null và adapter linear hiện tại phải từ chối inference đến khi xác định được. Không suy last-green từ số nhánh đường.

Quality từng measurement/signal: VALID, MISSING, STALE, INVALID. Dữ liệu thiếu dùng null. Dữ liệu cũ có thể giữ số đo nhưng quality=STALE; policy không coi là snapshot mới. Missing lane chưa được catalog vào phase required cũng phải có record quality rõ, không bỏ lane khỏi list rồi lấy trung bình trên số lane còn lại.

Collector phải bảo đảm snapshot phù hợp trong một cửa sổ lệch thời gian được cấu hình. Với SUMO, mọi subscribe result được đọc ở cùng simulation boundary. Camera/controller có đồng hồ khác cần đồng bộ/kiểm tra độ trễ trước encode. Frame nhận được trên broker không tự xác định freshness.

## 5. Decision và actuation result

Ví dụ [model đề xuất NEXT](../packages/contracts/examples/decision.model-p3.json), [4 pha fallback vì model P3](../packages/contracts/examples/decision.fallback-p4.json), [nút không có đèn](../packages/contracts/examples/decision.observe-p0.json), [actuator chấp nhận](../packages/contracts/examples/actuation.accepted.json).

Decision chứa decision_id, state_id, run/episode/step, intersection/catalog revision, time_base, issued_at_s, valid_until_s, mode, operation, target_phase_id, binding, raw_action, reason_code.

| Operation chuẩn | Ý nghĩa |
|---|---|
| KEEP | Cho program hiện tại tiếp tục; vẫn có chuyển tự động/constraints |
| ADVANCE_TO_NEXT | Yêu cầu đi theo transition kế tiếp được program cho phép |
| REQUEST_PHASE | Yêu cầu phase_id xanh cụ thể; cần decoder/profile hỗ trợ và transition hợp lệ |
| USE_NATIVE | Giữ/khôi phục chương trình native đã pin khi không dùng model |
| OBSERVE_ONLY | Thu thập dữ liệu; không phát lệnh tín hiệu |

MODEL có binding model_id/release/adapter_id/version và raw_action theo profile. NATIVE/OBSERVE_ONLY có binding/raw_action null. REQUEST_PHASE có target_phase_id bắt buộc; các operation khác dùng null. reason_code MODEL_PREDICTION dành cho MODEL; fallback ghi NO_MODEL, UNSUPPORTED_PHASE_COUNT, UNSUPPORTED_PROGRAM, INCOMPATIBLE_MODEL, INVALID_STATE, STALE_STATE, POLICY_ERROR, DEADLINE_EXCEEDED hoặc SINGLE_GREEN_PHASE; UNSIGNALIZED dành cho OBSERVE_ONLY.

Actuation result có cùng decision/state/catalog context, result_time_s, status ACCEPTED/IGNORED/REJECTED/OVERRIDDEN, reason_code, operation_applied và phase_after_id đọc từ controller. NEXT có thể được chấp nhận nhưng phase_after_id vẫn là yellow; không có nghĩa đã green ngay. KEEP có thể bị controller tự chuyển do max-green/priority và phải báo trạng thái thực. NONE dùng khi không thực hiện operation. Đề xuất model và việc thực thi luôn là hai dữ liệu khác nhau.

Deadline dùng cùng time_base và chỉ được áp dụng khi state/program hiện tại còn phù hợp. Actuator kiểm tra lần cuối; message trùng có decision_id để chống thực thi lặp. Với native fallback sau một lỗi model, phải khôi phục program gốc khi trước đó đã chuyển sang program RL.

## 6. Model profile, binding và dữ liệu dẫn xuất

[Profile P3](../packages/contracts/examples/model-profile.p3.json) và [P6](../packages/contracts/examples/model-profile.p6.json) là fixture giả lập; checksum toàn số 0, artifact URI giả và EXPERIMENTAL. Chúng không chứng minh có model P6 đã train hoặc release đã được nghiệm thu.

Profile khóa normalization/feature semantics, max_green_phases, input_shape, timing, action version/count, adapter version, scope network/intersection/calibration và validation evidence. Công thức kiểm tra shape ở [DQN_MODEL_CONTRACT](DQN_MODEL_CONTRACT.md). Binding pin release vào run; trường run-context và binding có trong decision để truy vết vector nào do adapter nào tạo.

Tensor là dữ liệu dẫn xuất có profile, không phải định dạng chính của state. Khi archive tensor, ghi model/profile/adapter version, state_id, dtype và shape; không dùng bảng có đúng 15 cột làm schema cho toàn bộ hệ thống. Root schema ở docs chưa định nghĩa tensor archive hay API job lifecycle; các interface đó cần đặc tả riêng khi triển khai theo roadmap.

## 7. Semantic validation bắt buộc

JSON Schema không so sánh được mọi quan hệ bên dưới. Catalog/state validator, router và actuator phải thực hiện:

1. **ID/reference:** lane/movement/phase ID không trùng; lane references trong movement tồn tại; phase movement references tồn tại. Transition from/to là GREEN, via IDs tồn tại và là clearance hỗ trợ; green_cycle chứa đúng green IDs, không thêm/bỏ.
2. **Timing/program:** min_green <= max_green; duration/decision interval hợp lệ. Transition và program phải được kiểm chứng; không gọi schema hợp lệ là program an toàn. Linear adapter yêu cầu đúng một đường kế tiếp mỗi green theo cycle.
3. **Measurements:** đúng catalog revision/IDs, đủ các lane cần thiết; 0 <= halting_count <= vehicle_count; dữ liệu hợp lệ hữu hạn, vùng đo/độ dài đúng scope. Quality VALID yêu cầu đủ số liệu; STALE/MISSING/INVALID chặn inference với adapter hiện tại.
4. **Signal:** phase hiện tại có trong catalog; reference green đúng GREEN/cycle. Khi đang green, reference bằng current; khi clearance, reference phải nối tới clearance trên transition hợp lệ. Null signal chỉ dùng với nút không có đèn hoặc bản ghi thiếu đã bị chặn điều khiển.
5. **Clock:** measurement không ở tương lai so với snapshot; lệch thời gian và độ cũ trong ngưỡng cấu hình. Không trộn SIMULATION với UNIX_TIME. valid_until >= issued_at và còn hạn khi thực thi.
6. **Model:** profile scope/timing/calibration/adapter/shape/action đúng artifact; input_shape=[4P_model+3] với profile vector v1. P_i ngoài khả năng model trả reason và chọn model khác/native; shape giống nhau chưa đủ.
7. **Decision:** state/run/episode/step/intersection/catalog/time_base khớp; binding release đã pin; decode đúng raw action. target phase hợp lệ, có transition được phép; quyết định lỗi hoặc quá hạn không được thực hiện.
8. **Result:** cùng context/decision_id, phase_after có trong catalog hoặc null do không có/không đọc được tín hiệu; lấy trạng thái thực, không suy từ action. Ghi reason và counter lỗi; không tạo reward/state giả.

## 8. Hạ tầng dữ liệu và UI

Contract có thể được publish qua topic riêng theo loại record, hoặc envelope bus có event_type/payload cùng version. Topic names, delivery semantics và API endpoints chưa được triển khai. Partition/order tối thiểu theo run/episode/intersection; khóa logic state dùng run_id, episode_index, step_index, intersection_id và catalog_revision, kèm state_id để xử lý publish lại. Model batch không thay đổi khóa này.

Kafka/Spark/storage giữ array hoặc bảng con theo phase_id/lane_id, không assume vector 15 hoặc bốn hướng. UI tra catalog revision để render các pha, lanes, model binding và reason fallback. Dữ liệu thiếu là null có quality, không biểu diễn như 0 xe. Lưu metric cấp world riêng, ghi unit/scope; không nhân arrived/stopped toàn world với số nút giao hoặc số model batch.

Schema mới phải có namespace/version mới nếu đổi nghĩa dữ liệu; migration tạo record mới có lineage tới nguồn schema_version=3, không sửa ngầm archive cũ. Model mới dùng traffic-state/v1 qua adapter mới thì không cần đổi contract traffic nếu raw semantics giữ nguyên.
