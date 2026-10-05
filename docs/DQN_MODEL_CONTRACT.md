# Contract giữa dữ liệu giao thông và model

Cập nhật 06/10/2026. Mục 1–3 mô tả implementation hiện tại. Mục 4–8 là thiết kế mục tiêu để thay model và hỗ trợ nút giao có số pha khác nhau; registry/router/adapter chuẩn chưa được triển khai. Contract dữ liệu và JSON Schema ở [ModuleDescribe](ModuleDescribe.md).

## 1. Số nhánh đường, số pha và kích thước model

Một nút giao ngã tư/ngã năm/ngã sáu mô tả hình học đường. Pha xanh là một nhóm movement được phép đi cùng lúc trong chương trình đèn. Số nhánh và số pha không có quan hệ một-một. Một pha có thể phục vụ nhiều hướng/rẽ; một nhánh có thể được phục vụ ở nhiều pha.

Gọi `P_i` là số pha xanh có thể phục vụ của đèn i. Encoder hiện tại chọn `P_max = max(P_i)` trên tập đèn có `P_i >= 2` của scenario. Mỗi observation có:

```text
D = 4 × P_max + 3
```

| P_max của scenario hiện tại | Input mỗi đèn | Output DQN KEEP/NEXT |
|---:|---:|---:|
| 2 | 11 | 2 Q-values |
| 3 | 15 | 2 Q-values |
| 4 | 19 | 2 Q-values |
| 5 | 23 | 2 Q-values |
| 6 | 27 | 2 Q-values |

Output KEEP/NEXT vẫn có hai lựa chọn với mọi số pha vì chỉ giữ hoặc chuyển theo thứ tự chương trình. Model chọn trực tiếp một pha đích sẽ có contract action khác; cần adapter riêng.

Model MLP đã train có tầng input/output và trọng số cố định. Thay map không tự kéo dài mạng 15 thành 19. Có thể train model mới 19/27, hoặc thiết kế model mới có encoder/mask phù hợp rồi huấn luyện; việc đó độc lập với contract hạ tầng. SB3 DQN dùng action `Discrete`, không phải joint `MultiDiscrete`; world hiện dùng nhiều slot local để chia sẻ một DQN. [Tài liệu DQN chính thức](https://stable-baselines3.readthedocs.io/en/master/modules/dqn.html).

## 2. Observation hiện tại

`packages/rl/src/intellilight_rl/sumo.py::encode_observation()` trả float32 trong [0,1]. Mỗi nhóm pha gồm:

| Offset trong nhóm | Giá trị | Ý nghĩa |
|---:|---|---|
| 0 | `phase_exists` | 1 khi có pha; cả bốn số bằng 0 khi là padding |
| 1 | `incoming_density` | Trung bình tỷ lệ tổng xe trên làn vào pha phục vụ |
| 2 | `incoming_queue` | Trung bình tỷ lệ xe dừng trên làn vào pha phục vụ |
| 3 | `outgoing_density` | Trung bình tỷ lệ tổng xe trên làn ra pha phục vụ |

Nhóm đầu là pha xanh hiện tại; tiếp theo theo chu kỳ pha xanh. Trong vàng/toàn đỏ, code dùng nhóm pha xanh vừa kết thúc bằng thứ tự index của chương trình linear. Danh sách lane mỗi nhóm được loại trùng; lane có thể xuất hiện trong nhiều nhóm pha.

```text
capacity(lane) = max(length_m / 7.5, 1)
density(lane)  = min(vehicle_count / capacity(lane), 1)
queue(lane)    = min(halting_count / capacity(lane), 1)
phase_metric  = mean(metric(lane) for each distinct lane in the group)
```

SUMO cung cấp raw vehicle/halting count và phase/spent-duration. Lane length lấy từ network; code IntelliLight tính tỷ lệ. Sức chứa là ước tính, trung bình không có trọng số theo chiều dài/số làn. Tỷ lệ xe dừng dùng capacity làm mẫu số, không dùng tổng xe hiện có. Làn ra chưa có thì trung bình trả 0 theo implementation; dữ liệu cảm biến bị thiếu trong thiết kế mục tiêu phải được đánh dấu chất lượng, không coi là đường trống.

Ba phần tử cuối:

1. `green_elapsed_norm = min(spent / max_green, 1)` khi xanh, bằng 0 lúc clearance.
2. `min_green_reached = 1` khi đang xanh và spent >= min_green.
3. `in_clearance = 1` khi phase hiện tại không phải pha xanh.

Ví dụ đèn 2 pha trong model P_max=3, A đã xanh 30 giây, min/max=10/120:

```text
[1,.4,.2,.6, 1,.7,.5,.1, 0,0,0,0, .25,1,0]
```

Ý nghĩa từng vị trí: 1/5/9 tồn tại pha; 2/6/10 mật độ đầu vào; 3/7/11 hàng chờ; 4/8/12 mật độ đầu ra; 13 thời gian xanh chuẩn hóa; 14 đủ min-green; 15 đang clearance. Nếu là đèn 3 pha thì nhóm 9–12 có dữ liệu thật.

## 3. Model hiện có và kiểm tra thực thi

Checkpoint local ở `outputs/shared_dqn_20261005T073708_173400Z/best_model.zip` có Q-network `15 → 128 → 128 → 2`, ReLU. `DQN.predict(..., deterministic=True)` chọn action có Q lớn nhất, không khám phá epsilon. Q là ước lượng discounted return, không phải xác suất hoặc thời lượng xanh.

`signature()`/`load_model()` kiểm tra network SHA-256, danh sách/thứ tự ID đèn điều khiển, observation version/size, action version/count, reward version và delta/min-green/max-green/teleport. Network hash gián tiếp khóa phase/lane/program của bản đồ. Metadata còn ghi route hash đã train, nhưng `load_model()` hiện không so route hash; route mới vẫn cần đánh giá độc lập. Metadata checksum của file model có ghi khi lưu; loader hiện chưa tự kiểm tra checksum bên ngoài.

Map mới cùng shape vẫn không qua loader nếu khác signature. `predict_dqn.py` chỉ kiểm tra shape/range/action version để thử mạng; không thay thế kiểm tra triển khai. Số đèn không phải độ dài một input: batch `(48,15)` có 48 local observations, không phải một vector 720. Các slot dùng chung một world và có tương tác giao thông, không độc lập như 48 SUMO instances.

## 4. Hai contract tách biệt trong thiết kế mục tiêu

**Traffic contract** chứa catalog/snapshot theo danh sách lane, movement, phase có độ dài tùy ý. Định dạng này được dùng cho API, telemetry, storage, UI và adapter. Mọi nút giao đều được mô tả, kể cả 0/1 pha hoặc chưa có model.

**Model input contract** khai báo cách đọc traffic contract thành vector/tensor. `input_shape` và `max_green_phases` thuộc model profile, không phải thuộc schema toàn hệ thống. Định dạng traffic không đổi khi model input đổi 15 → 19 → 27 hoặc chuyển sang tensor/dict qua adapter mới.

Với adapter tương đương encoder hiện tại, profile có capacity `P_model`, shape `[4P_model+3]`. Đèn có `P_i <= P_model` được padding nếu đã nằm trong phạm vi nghiệm thu của model. `P_i > P_model` trả `UNSUPPORTED_PHASE_COUNT`; giữ đầy đủ traffic state và chọn model khác/fallback. Không cắt bớt pha, gộp tùy tiện hoặc thay đổi ý nghĩa cột để ép model cũ nhận.

Khác biệt quan trọng: code hiện dùng P_max của cả scenario; adapter mục tiêu dùng P_model đã khóa trong profile. Nhờ vậy một đèn 2 pha có thể dùng model 15, một đèn 6 pha dùng model 27 trong cùng run khi router đa model được triển khai.

## 5. Model profile và phạm vi hỗ trợ

Profile tối thiểu gồm:

| Nhóm | Thuộc tính cần khóa |
|---|---|
| Định danh | model_id, release, checksum artifact, runtime/framework |
| Input | traffic contract version, adapter ID/version, observation version, dtype, input_shape |
| Feature | thứ tự nhóm/cột, missing-data policy, normalization, vùng đếm/độ dài lane |
| Hỗ trợ | min/max pha, linear-cycle/branch capability, timing, delta và scope scenario/intersection |
| Output | action version, action count, decoder ID và mapping thành operation chuẩn |
| Nghiệm thu | validation status, bộ scenario/demand đã thử, evidence và chế độ được phép |

Schema profile tham chiếu ở [traffic-contract.v1.schema.json](../packages/contracts/schemas/traffic-contract.v1.schema.json); [ví dụ profile](../packages/contracts/examples/model-profile.p3.json) là giả lập cho thiết kế, không phải release được phép triển khai của checkpoint local. V1 profile cụ thể hóa adapter vector KEEP/NEXT; adapter tensor/target-phase tương lai phải có schema profile riêng trong cùng envelope registry, không tự nhận hỗ trợ vì khai báo một chuỗi mới.

Shape giống nhau chưa đủ: phải đúng cách đo, normalization, semantics, phase order, timing, adapter và phạm vi đã validation. Profile của model hiện tại cần giữ scope network hash/ID đèn như signature; chỉ mở rộng scope sau đánh giá và phát hành release mới. Ví dụ padding đèn 2 pha vào model P_model=3 chỉ hợp lệ khi model đã train/đánh giá với kiểu padding này.

## 6. Router và giao diện adapter cần triển khai

Giao diện khái niệm, chưa phải API có sẵn:

```python
support = adapter.supports(catalog, profile)  # reason codes, không chỉ shape
tensor = adapter.encode(snapshot, catalog, profile)
output = policy.predict(tensor)
decision = adapter.decode(output, snapshot, catalog, profile)
result = actuator.apply(decision)
```

Router chọn binding `intersection_id → model release + adapter version`, pin vào run. Chọn theo cấu hình và phạm vi nghiệm thu; không chọn model mới nhất hoặc cùng số cột một cách tự động. Những nút giao dùng cùng profile có thể được batch; không stack vector 15 và 27 vào cùng ndarray, không cộng lặp system metric theo từng batch.

Quy trình tương thích:

1. Validate traffic schema, catalog revision, freshness và mapping lane/phase.
2. Kiểm tra topology/program/timing/feature scope theo profile.
3. Kiểm tra số pha, khả năng biểu diễn transition và vùng đo.
4. Encode đúng input_shape/dtype/range; không điền dữ liệu thiếu bằng 0.
5. Decode output đúng action schema; kiểm tra phase đích hợp lệ và deadline.
6. Actuator quyết định accepted/ignored/rejected/overridden và ghi trạng thái thực tế.

Nhóm KEEP/NEXT được decode thành `KEEP` hoặc `ADVANCE_TO_NEXT`. Model chọn pha đích được decode thành `REQUEST_PHASE` với phase_id ổn định; actuator vẫn dùng transition hợp lệ. SB3 DQN hiện chưa có action mask tích hợp ở runner; chọn model target-phase/masked cần triển khai decoder và kiểm chứng masking trước khi đưa vào registry.

## 7. Thiếu model và đổi model

| Trường hợp | Hành vi mục tiêu |
|---|---|
| 4 pha, chỉ có model 15/P_model=3 | Giữ chương trình gốc, reason `UNSUPPORTED_PHASE_COUNT` |
| 4 pha, model 19 đúng scope/adapter/timing | Cho model 19 dự đoán, actuator kiểm tra action |
| 6 pha, không có release đã nghiệm thu | Native fallback; tiếp tục telemetry đầy đủ |
| Nút không có đèn/0 pha | OBSERVE_ONLY; không tạo lệnh đèn |
| 1 pha xanh | Native; không cần bài toán chọn giữa nhiều pha |
| Branched transition, model chỉ linear KEEP/NEXT | Native với `UNSUPPORTED_PROGRAM` |
| Sensor stale, sai catalog, inference lỗi/chậm | Fallback đã cấu hình, ghi reason; không tiếp tục dùng state cũ |

Native fallback phải thực sự giữ/khôi phục chương trình gốc đã khóa, không gọi KEEP vô hạn sau khi runner đã đổi sang program RL. Hot-swap chỉ tại ranh giới quyết định: validate/load release mới trước, pin adapter/schema, xác nhận actuator state, ghi sự kiện đổi binding và có rollback. Train/resume không tự đổi model đang phục vụ.

## 8. Từ model mô phỏng tới dữ liệu thực

Collector camera/radar phải cung cấp đúng số xe hiện có trên vùng lane và xe halting, không thay bằng lưu lượng xe/phút. Mapping vùng đo/chiều dài, định nghĩa halting, timestamp và chất lượng phải có version. Phase state lấy từ bộ điều khiển; dữ liệu thiếu không được suy thành đường trống. Khi thay 7.5 m/xe hoặc vùng đo, phải kiểm tra input distribution và train/validation lại khi semantics đổi.

Contract tổng quát giúp hạ tầng nhận và vận hành mọi nút giao bằng chế độ phù hợp. Nó không chứng minh model tổng quát hóa sang map mới hoặc thiết bị thực. Roadmap có chặng chạy quan sát, đánh giá và tích hợp actuator riêng; model local hiện [chưa đạt checks trên test](RESULTS.md).
