# Hiểu và chạy hcm_dqn.py

`scripts/hcm_dqn.py` kết nối DQN của Stable-Baselines3 với môi trường SUMO-RL.
SUMO mô phỏng xe, SUMO-RL đọc trạng thái và điều khiển đèn, còn DQN học cách
chọn pha xanh để giảm thời gian chờ. Script điều khiển một đèn; toàn bản đồ
vẫn chạy và các đèn khác dùng chương trình SUMO gốc.

## Chỉnh tham số trực tiếp trong file

Mở `scripts/hcm_dqn.py`, sửa vùng `CHỈNH THAM SỐ TẠI ĐÂY` rồi chạy file bằng
Python của `.venv` trong IDE, hoặc từ thư mục gốc dự án:

```bash
uv run python scripts/hcm_dqn.py
```

Không cần truyền thêm tham số terminal.

| Tham số | Ý nghĩa |
|---|---|
| `MODE = "train"` | Học model mới và lưu file; chạy không GUI. |
| `MODE = "view"` | Nạp model đã lưu, chạy một episode trong GUI, ghi log; không học thêm. |
| `TS_ID` | ID đèn được điều khiển. Mặc định `411926415`, Điện Biên Phủ – Trần Quốc Thảo. |
| `NET_FILE` | Network gồm đường, làn, đèn và các pha đèn. |
| `ROUTE_FILES` | Nhu cầu xe bus, xe máy, ô tô. SUMO tìm đường từ các trip. |
| `OUTPUT` | Thư mục lưu model và log. |
| `TRAIN_STEPS` | Số bước environment dùng để học; mặc định 200 để thử chạy. |
| `EPISODE_SECONDS` | Thời lượng một episode; mặc định 120 giây SUMO. |
| `DELTA_TIME` | Số giây mô phỏng giữa hai quyết định; mặc định 5. |
| `YELLOW_TIME`, `MIN_GREEN` | Tham số chuyển vàng và thời gian xanh tối thiểu của SUMO-RL. |
| `REWARD_FN` | Mặc định `diff-waiting-time`: thưởng theo mức giảm thời gian chờ. |
| `SEED` | Seed ngẫu nhiên cho DQN và SUMO. |
| `GUI_DELAY_MS` | Độ chậm hiển thị của GUI, không phải thời gian mô phỏng. |

`DQN_PARAMS` là tham số thuật toán, cũng sửa trực tiếp trong file:

- `learning_rate`: tốc độ cập nhật mạng neural.
- `learning_starts`: số bước thu thập trước khi bắt đầu cập nhật mạng.
- `buffer_size`: số trải nghiệm tối đa giữ trong replay buffer.
- `batch_size`: số trải nghiệm lấy cho mỗi lần cập nhật.
- `gamma`: hệ số chiết khấu reward tương lai.
- `target_update_interval`: khoảng cập nhật mạng target, tính bằng bước environment.
- `exploration_fraction`: phần thời gian train dùng để giảm mức khám phá.
- `exploration_final_eps`: xác suất chọn action ngẫu nhiên cuối giai đoạn giảm khám phá.

Với `DELTA_TIME = 5`, episode 120 giây có 24 bước. Học 200 bước sẽ đi qua nhiều
episode; mỗi episode mới chạy lại nhu cầu từ đầu. Stable-Baselines3 có thể làm
tròn số bước lên theo chu kỳ thu thập dữ liệu. Train ít bước chỉ kiểm tra
pipeline, chưa chứng minh model học tốt. Để thử lâu hơn, sửa `TRAIN_STEPS = 20_000`
và `EPISODE_SECONDS = 1800`. Đặt `learning_starts` nhỏ hơn `TRAIN_STEPS` để có
cập nhật mạng trong lượt train.

## Input của script và của DQN

Script đọc `osm.net.xml.gz` cùng ba file `osm.*.trips.xml` trong thư mục scenario,
và các hằng số ở đầu file. Nó không đọc `osm.sumocfg`: các tham số environment
được đặt trong `make_env()`.

Input mà DQN nhận ở mỗi bước là vector observation do SUMO-RL tạo:

```text
[pha xanh hiện tại, cờ đủ thời gian xanh tối thiểu,
 mật độ xe từng lane đi vào, hàng đợi từng lane đi vào]
```

Đèn mặc định có 2 pha xanh và 5 lane đi vào, nên vector dài
`2 + 1 + 2 × 5 = 13`. Giá trị mật độ/hàng đợi được chuẩn hóa theo sức chứa lane.

DQN chọn action `0` hoặc `1`: **chỉ số pha xanh đích**, không phải KEEP/SWITCH
cố định. Chọn pha đang xanh là giữ; chọn pha khác yêu cầu đổi. SUMO-RL quyết định
khi nào yêu cầu được thực hiện và xử lý chuyển vàng. Nếu chọn đèn có 3 pha xanh,
action có thể là `0`, `1`, `2`.

Reward mặc định là `W_trước - W_hiện_tại`, với `W` là accumulated waiting time
của xe trên các lane đi vào chia cho 100. DQN học từ observation, action,
reward và observation tiếp theo; script không tự viết lại thuật toán DQN.

## File làm gì theo từng phần?

1. Vùng cấu hình xác định dữ liệu, đèn, thời gian và tham số học.
2. `OneSignalEnv` chọn một đèn trên SUMO-RL 1.4.5 đang cài. Bản này chưa hỗ trợ
   `ts_ids` trong constructor nên cần dictionary reward và thu hẹp các ID.
3. `make_env()` tạo môi trường SUMO-RL. Nó mở toàn bản đồ và kết nối qua TraCI.
4. `train()` tạo mạng DQN, gọi `learn()` rồi `save()`. Thư viện tự lặp
   `reset()`/`step()`, lưu trải nghiệm và cập nhật mạng neural.
5. `view()` nạp model, gọi `predict()` → `env.step(action)` đến hết episode.
   `deterministic=True` chọn theo giá trị Q đã học, không khám phá ngẫu nhiên.
6. `main()` chọn train/view và đóng SUMO bằng `finally` khi chạy xong hoặc lỗi.

## Output và cách xem

Với `TS_ID = "411926415"`, output mới nằm trong `outputs/hcm_dqn/`:

- `MODE = "train"`: `dqn_411926415.zip`, chứa model DQN đã học, cùng thông tin
  không gian observation/action và tham số thuật toán do Stable-Baselines3 lưu.
  Terminal hiển thị tiến độ và reward episode.
- `MODE = "view"`: cửa sổ SUMO GUI và `steps_411926415.csv`.

CSV có các cột:

| Cột | Ý nghĩa |
|---|---|
| `time_s` | Thời điểm SUMO sau bước chạy. |
| `action` | Pha xanh DQN yêu cầu. |
| `signal_state` | Trạng thái đèn thực tế sau bước chạy (`G/g`, `y`, `r`...). |
| `reward` | Reward của bước vừa chạy. |
| `stopped` | Số xe dừng trên các lane đi vào đèn này. |
| `waiting_s` | Tổng accumulated waiting time được SUMO-RL quy về xe trên các lane đi vào. |

`waiting_s` là snapshot tại mỗi bước, không phải thời gian chờ trung bình mỗi
chuyến. Action yêu cầu có thể khác pha thực tế nếu chưa đủ thời gian xanh tối
thiểu. Tên file dùng ID đèn để tránh lấy nhầm model giữa các đèn.

Quy trình: chạy với `MODE = "train"`; sau khi model lưu xong, đổi thành
`MODE = "view"` và chạy lại cùng file. Mỗi lần train tạo model mới và ghi đè
file cùng tên; mỗi lần view ghi đè log cùng tên. Nếu muốn giữ nhiều thử nghiệm,
đổi `OUTPUT` trước khi chạy. Nếu đổi network, lane, pha đèn hoặc reward, hãy
train lại. Kiểm tra kích thước của model không phát hiện mọi thay đổi ngữ nghĩa
khi kích thước vẫn giữ nguyên.

Bản ngắn gọn này tập trung train và xem một đèn; nó không tự so sánh baseline
hoặc đánh giá nhiều seed. Quan sát xe chạy trong GUI chưa đủ kết luận DQN tốt
hơn chương trình đèn gốc.

Ví dụ ID khác: `411926403` (Điện Biên Phủ – Lê Quý Đôn, 2 pha xanh),
`411926532` (Điện Biên Phủ – Nam Kỳ Khởi Nghĩa, 3 pha xanh).

Tài liệu: [SUMO-RL](https://github.com/LucasAlegre/sumo-rl),
[Stable-Baselines3 DQN](https://stable-baselines3.readthedocs.io/en/master/modules/dqn.html).
