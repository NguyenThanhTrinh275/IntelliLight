# IntelliLight — Quy tắc chạy với SUMO-RL (thiết kế v2)

> Đặc tả này thay `runtime-v1` dùng countdown/KEEP/SWITCH. Đây là quy tắc dự kiến cho code sẽ triển khai, chưa phải hành vi IntelliLight đã chạy.

## 1. Cấu hình một run

MVP chọn một traffic light trong một scenario và chạy `SumoEnvironment(single_agent=True, ts_ids=[ts_id], use_gui=False)`. Scenario gồm `.net.xml` và `.rou.xml`; các file/ID/phase được quản lý bằng `scenario_id`, không lấy đường dẫn tùy ý từ client.

| Trường | Ý nghĩa | Giá trị MVP đề xuất |
|---|---|---|
| `delta_time` | Số giây SUMO giữa hai quyết định | 5 |
| `yellow_time` | Thời gian vàng khi đổi phase | 2 (mặc định SUMO-RL) |
| `min_green` | Thời gian xanh tối thiểu trước khi có thể đổi phase | 5 (mặc định) |
| `num_seconds` | Giới hạn thời lượng mô phỏng kể từ `begin_time` | 3600 |
| `reward_fn` | Hàm reward | `diff-waiting-time` |
| `enforce_max_green` | Có ép sang phase kế tiếp ở `max_green` không | `false` trong MVP; `max_green` không có tác dụng khi false |
| `seed` | Seed SUMO và các nguồn ngẫu nhiên của policy | Số nguyên cố định cho từng run |

Luôn ghi giá trị thực của các trường trên vào metadata. Nếu cần giới hạn xanh tối đa, bật `enforce_max_green=true` và kiểm thử trường hợp policy bị ép đổi phase. SUMO-RL không có `max_red` hay action mask; không công bố rằng chúng đã được đảm bảo.

## 2. Vòng lặp thời gian

1. Runner tạo environment; `reset(seed)` mở một phiên SUMO và trả observation ở đầu episode.
2. Policy chọn `action` từ `Discrete(num_green_phases)`.
3. `env.step(action)` yêu cầu giữ/chuyển phase rồi tự gọi `simulationStep()` từng bước cho đến mốc hành động tiếp theo, thường cách `delta_time` giây.
4. Nếu đổi phase hợp lệ, vàng bắt đầu ngay tại decision point; sau `yellow_time` giây phase mới xanh. Không có countdown xanh 5 giây.
5. Environment trả `next_observation`, `reward`, `terminated`, `truncated`, `info`. Runner ghi một `run.step` rồi lặp.

Nếu action yêu cầu đổi quá sớm, SUMO-RL giữ phase hiện tại và không có cờ override tích hợp. Runner có thể suy pha thực tế sau step để ghi telemetry; không được mặc định action yêu cầu đã được thực hiện. Với `enforce_max_green=true`, environment cũng có thể ép sang phase kế tiếp.

## 3. Định nghĩa state/action/reward

Cho traffic signal có `P` green phase và `L` incoming lane duy nhất, observation mặc định là vector float32 dài `P + 1 + 2L`:

```text
[one_hot_green_phase (P), min_green_flag (1), lane_density (L), lane_queue (L)]
```

Density và queue là số xe / sức chứa ước lượng của lane, được chặn ở 1. Queue dùng số xe halting do SUMO cung cấp. Thứ tự lane lấy từ `getControlledLanes()` sau khi loại trùng; thứ tự phase lấy từ chương trình đèn của `.net.xml`. Model chỉ được nạp khi hai thứ tự và kích thước này khớp metadata lúc train.

Action `a ∈ {0, ..., P-1}` là chỉ số **green phase đích**. Không diễn giải `0=KEEP`, `1=SWITCH` một cách cố định: giữ hay đổi phải so `a` với phase hiện tại.

Reward mặc định tại mỗi decision point:

```text
W_t = tổng accumulated waiting time của xe trên các incoming lane / 100
reward_t = W_trước - W_t
```

Giá trị này không phải queue-area tích lũy từng giây. Nếu đổi reward, phải tạo `reward_version` mới và train lại model.

## 4. Kết thúc và lỗi

SUMO-RL trả `terminated=False`; khi `sim_step >= begin_time + num_seconds` thì `truncated=True`. Nó không tự kết thúc vì hết nhu cầu xe. Runner tự quản lý `CREATED → RUNNING → COMPLETED | STOPPED | FAILED`:

- `COMPLETED`: đạt time limit sau một `step()` hợp lệ.
- `STOPPED`: người dùng yêu cầu dừng; đóng environment, không tạo reward/next-state giả cho bước chưa hoàn tất.
- `FAILED`: SUMO, policy hoặc ghi dữ liệu bắt buộc gặp lỗi; lưu nguyên nhân và đóng tài nguyên.

Mỗi `reset()` của SUMO-RL mở episode mới. `run_id` do IntelliLight cấp, độc lập với `episode`/connection label nội bộ của thư viện. Không tái sử dụng model/scenario/seed khác trong cùng một run đã bắt đầu.

## 5. Training và so sánh

- Train DQN bằng Stable-Baselines3 trên cùng factory environment với lúc đánh giá. Lưu model cùng scenario version, `ts_id`, thứ tự lane/phase, observation/action shape, reward và các tham số thời gian.
- Dùng fixed-time SUMO làm baseline trên cùng route, seed và thời lượng. `fixed_ts=True` đi theo chương trình đèn trong network SUMO; kiểm chứng state/metric trước khi dùng vào báo cáo.
- Báo ít nhất reward, queue/stopped, waiting time, số xe arrived, teleported và thời gian chạy. `system_total_arrived` là số xe kết thúc route trong SUMO, không mặc nhiên là số xe qua riêng giao lộ.
- So sánh trên nhiều seed; không đánh giá chỉ từ một episode.

## 6. Mở rộng nhiều đèn

Một environment vẫn chứa toàn bộ bản đồ. PettingZoo `env()`/`parallel_env()` trả observation/reward/action theo `ts_id`. Ngã 3 và ngã 5 có thể có `P`, `L` khác nhau nên phải kiểm tra shape từng đèn và chọn policy phù hợp. Không giả định một model DQN single-agent dùng được cho mọi đèn. Các phase xanh do SUMO-RL suy ra từ network; kiểm tra xung đột và all-red trước khi train.
