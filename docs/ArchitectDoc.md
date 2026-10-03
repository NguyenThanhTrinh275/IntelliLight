# IntelliLight — Kiến trúc đề xuất dùng SUMO-RL

> Trạng thái: **thiết kế, chưa triển khai**. Tài liệu này thay thiết kế điều khiển cũ bằng vòng lặp của SUMO-RL. Quy tắc chạy nằm trong [RUNTIME_SPEC.md](RUNTIME_SPEC.md), hợp đồng module và dữ liệu nằm trong [ModuleDescribe.md](ModuleDescribe.md).

## 1. Quyết định kiến trúc

IntelliLight dùng bản SUMO-RL trong `RL/sumo-rl` làm môi trường giao thông. Thuật toán RL dùng Stable-Baselines3 DQN cho MVP một đèn. Policy và environment chạy cùng một Runner:

```text
observation → DQN chọn pha xanh → env.step(action) → observation mới + reward
```

SUMO-RL tự gọi TraCI, tiến thời gian SUMO, điều khiển đèn và tính observation/reward. Vì vậy không tách Collector, Step Coordinator, Signal Actuator và Traffic Controller thành các service trên đường ra quyết định. Kafka/Spark có thể nhận dữ liệu **sau** mỗi bước để phân tích; chúng không chọn action cho SUMO.

![Sơ đồ kiến trúc đề xuất](ArchitectPicture.svg)

## 2. Các module

| Module | Vai trò |
|---|---|
| Scenario Catalog | Giữ `.net.xml`, `.rou.xml`, ID đèn, thứ tự pha/làn và phiên bản scenario. Kiểm tra trước khi chạy. |
| Run Manager / API | Nhận cấu hình, tạo Runner cho từng run, quản lý trạng thái và truy vấn kết quả. |
| SUMO-RL Runner | Sở hữu một `SumoEnvironment` và một phiên SUMO; gọi `reset()`/`step()`, ghi kết quả, đóng tài nguyên khi kết thúc. |
| Policy | Fixed-time baseline, random/heuristic baseline hoặc model DQN. Với DQN, dùng Stable-Baselines3; SUMO-RL chỉ cung cấp environment. |
| Telemetry Adapter | Chuyển dữ liệu `observation/action/reward/info` thành bản ghi có `run_id`, `step_index`, `simulation_time`. |
| Analytics / Storage | Tùy giai đoạn: đọc bản ghi để tính và lưu kết quả; Kafka/Spark là đường mở rộng cho nhiều run. |
| Web UI | Tạo run, xem trạng thái và biểu đồ qua API; không gọi TraCI trực tiếp. |

MVP có thể đặt Run Manager, Telemetry Adapter và API trong cùng ứng dụng, nhưng Runner phải là process/job riêng để cô lập phiên SUMO. Một Runner sở hữu một environment; muốn chạy nhiều run song song thì tạo nhiều Runner.

## 3. Hai luồng hoạt động

### Huấn luyện

```text
Scenario + seed + cấu hình environment
  → Runner tạo SumoEnvironment(single_agent=True, ts_ids=[đèn được chọn])
  → Stable-Baselines3 DQN.learn()
  → lưu model + metadata scenario/state/action/reward/config
```

### Đánh giá hoặc demo

```text
Run Manager → Runner nạp scenario + model đã lưu
  → env.reset(seed) → policy.predict(observation) → env.step(action)
  → ghi step/result → lặp đến time limit → đóng SUMO
```

`fixed_ts=True` dùng chương trình đèn sẵn trong SUMO để làm baseline. DQN train/eval phải dùng cùng thứ tự observation, phase action, reward và các tham số `delta_time`, `yellow_time`, `min_green`.

## 4. State, action và reward được chọn cho MVP

MVP dùng mặc định của SUMO-RL:

- **State:** one-hot pha xanh, cờ đã đủ `min_green`, mật độ và hàng đợi chuẩn hóa của từng incoming lane. Độ dài là `số_pha_xanh + 1 + 2 × số_incoming_lane`.
- **Action:** số nguyên `0..số_pha_xanh-1`, là chỉ số pha xanh đích. Chọn pha hiện tại là giữ; chọn pha khác có thể bị giữ nếu chưa đủ `min_green`.
- **Reward:** `diff-waiting-time`, tức mức giảm tổng thời gian chờ tích lũy của xe ở các lane do đèn điều khiển (chia 100). Metric queue/waiting/arrived vẫn báo riêng để đánh giá.

Không tự viết state sáu phần tử, `KEEP/SWITCH`, action mask hay reward queue-area trong MVP. Những lựa chọn đó cần custom environment/observation/reward và một phiên bản thiết kế mới nếu nhóm quyết định bổ sung.

## 5. Nhiều giao lộ, kể cả ngã 3/ngã 5

Một environment chứa cả bản đồ; mỗi traffic light được điều khiển có một `TrafficSignal`. SUMO-RL đọc số phase và lane của từng đèn từ `.net.xml`, vì vậy ngã 3 và ngã 5 đều có thể chạy. Chúng có thể có observation/action space khác nhau; khi mở rộng, dùng PettingZoo API và policy riêng theo đèn hoặc theo nhóm đèn có cùng shape. Không mặc định chia sẻ một DQN giữa các giao lộ khác shape.

Trước khi dùng một scenario, phải xác nhận chương trình đèn trong SUMO có các green phase hợp lệ và không có movement xung đột. Logic pha động của bản SUMO-RL này không hỗ trợ all-red phức tạp; trường hợp đó cần chỉnh environment hoặc chọn scenario khác.

## 6. Những gì thay đổi so với kiến trúc cũ

| Trước đây | Thiết kế dùng SUMO-RL |
|---|---|
| Spark tạo feature rồi Kafka chuyển command đến Actuator | SUMO-RL tạo observation và thực hiện action ngay trong Runner |
| Action `KEEP/SWITCH`, 5 giây countdown + 3 giây vàng | Action là phase index; đổi phase thì vàng bắt đầu ngay, nằm trong `delta_time` |
| State queue theo bốn hướng, reward queue-area | State/reward mặc định theo từng lane của SUMO-RL |
| Tự viết DQN và replay buffer | Dùng DQN của Stable-Baselines3 |
| Nhiều event bắt buộc cho một quyết định | Một bản ghi `run.step` sau mỗi `env.step()`; mở rộng raw event khi thật sự cần |

Thiết kế cũ không còn là contract thực thi. `ArchitectPicture.jpg` là hình lịch sử và không mô tả kiến trúc mới.

## 7. Điều kiện để bắt đầu triển khai

1. Có SUMO binary, `SUMO_HOME`, Python package SUMO-RL và các dependency; pin phiên bản SUMO-RL và Stable-Baselines3.
2. Chọn một `.net.xml` + `.rou.xml` có đúng đèn cần điều khiển; ghi rõ `ts_id`, thứ tự pha/làn.
3. Chạy thử `reset()`/`step()` headless, kiểm tra observation shape, action count và chuyển vàng.
4. Huấn luyện DQN, lưu model cùng metadata; chạy đánh giá trên nhiều seed và so với fixed-time baseline.
5. Sau khi vòng RL chạy ổn mới nối telemetry với các module hạ tầng.

Khi triển khai, thêm dependency và lockfile sau khi kiểm tra tương thích. Quản lý SUMO-RL bằng package/submodule hoặc vendor source có ghim version/commit; một thư mục clone chưa được theo dõi trong Git sẽ không xuất hiện trên máy thành viên khác. Nếu vendor code, giữ giấy phép MIT của upstream.
