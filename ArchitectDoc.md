# IntelliLight – Kiến trúc hệ thống

## 1. Mục tiêu

Hệ thống mô phỏng điều khiển đèn giao thông thông minh tại giao lộ bằng **SUMO**.

Trong thực tế, mỗi giao lộ có thể có 4 camera gửi trạng thái giao thông về hệ thống mỗi **5 giây**. Trong phiên bản hiện tại, **SUMO thay camera** và cung cấp dữ liệu giao thông qua TraCI.

Mỗi 5 giây:

```text
SUMO
→ đọc trạng thái giao thông
→ xử lý thành feature
→ Controller quyết định KEEP / SWITCH
→ thực thi tín hiệu đèn
→ SUMO chạy tiếp
```

---

## 2. Quy tắc điều khiển

### Action

```text
KEEP   → giữ pha hiện tại
SWITCH → chuyển quyền đi sang hướng đang đỏ
```

### Khi SWITCH

Ví dụ Bắc–Nam đang xanh, Đông–Tây đang đỏ:

```text
0–5s:
Bắc–Nam  → xanh, đếm ngược 5s
Đông–Tây → đỏ, đếm ngược 8s

5–8s:
Bắc–Nam  → vàng 3s
Đông–Tây → đỏ còn 3s

Sau 8s:
Bắc–Nam  → đỏ
Đông–Tây → xanh
```

Mỗi pha có giới hạn:

```text
min_green → thời gian xanh tối thiểu
max_green → thời gian xanh tối đa
max_red   → thời gian đỏ tối đa
```

Controller không được giữ hoặc chuyển pha tùy ý ngoài các giới hạn này.

---

## 3. Kiến trúc tổng quát

```text
React
  ↓
FastAPI
  ↓
Simulation Manager
  ↓
SUMO Worker
  │
  ├── SUMO
  ├── TraCI Collector
  ├── Step Coordinator
  └── Signal Actuator
  │
  ↓
traffic.snapshot
  ↓
Kafka
  ↓
Spark
  ↓
traffic.feature
  ↓
Kafka
  ↓
Traffic Controller
  ↓
signal.command
  ↓
Kafka
  ↓
Signal Actuator
  ↓
SUMO
```

Nhánh lưu trữ:

```text
Kafka
├── Spark Analytics → PostgreSQL
└── Spark Archival  → MinIO/S3
```

Nhánh huấn luyện:

```text
RL Trainer
↕
Training Environment
↕
SUMO

RL Trainer
→ MLflow
→ Model Registry
→ Traffic Controller
```

Monitoring:

```text
Services
→ Prometheus
→ Grafana
```

---

## 4. Chức năng module

### Simulation Manager
Quản lý start, stop, reset, tạo simulation và episode.

### SUMO Worker
Chạy một simulation độc lập.

### SUMO
Mô phỏng xe, lane, giao lộ và đèn giao thông.

### TraCI Collector
Đọc trạng thái SUMO và tạo dữ liệu giao thông.

### Step Coordinator
Điều phối simulation theo từng decision point 5 giây.

### Kafka
Truyền event giữa các module.

### Spark
Biến snapshot thành feature, tính analytics và lưu lịch sử.

### Traffic Controller
Nhận feature và quyết định:

```text
KEEP
hoặc
SWITCH
```

### Signal Actuator
Kiểm tra giới hạn thời gian và thực thi chuyển pha trong SUMO.

### RL Trainer
Huấn luyện model RL.

### MLflow
Quản lý model, metric và training run.

### PostgreSQL
Lưu experiment, trạng thái và kết quả tổng hợp.

### MinIO/S3
Lưu dữ liệu lớn, Parquet, model và checkpoint.

### React + FastAPI
Quản lý experiment và hiển thị kết quả.

### Prometheus + Grafana
Giám sát hệ thống.

---

## 5. State và Action

State đề xuất:

```text
[
  queue_north,
  queue_south,
  queue_east,
  queue_west,
  current_phase,
  phase_elapsed
]
```

Trong đó:

```text
queue_* = tổng halting_count của các lane thuộc cùng một hướng
```

Action:

```text
0 = KEEP
1 = SWITCH
```

---

## 6. Reward đề xuất ban đầu

```text
reward = previous_total_queue - current_total_queue
```

Có thể mở rộng thêm waiting time sau.

---

## 7. Một decision step

```text
1. SUMO chạy đến decision point
2. Collector đọc trạng thái
3. traffic.snapshot → Kafka
4. Spark tạo traffic.feature
5. Controller chọn KEEP / SWITCH
6. signal.command → Actuator
7. Actuator thực thi
8. SUMO chạy tiếp
```

---

## 8. Mở rộng camera sau này

Hiện tại:

```text
SUMO + TraCI
→ traffic.snapshot
```

Tương lai:

```text
4 Cameras
→ Computer Vision
→ traffic.snapshot
```

Các module phía sau `traffic.snapshot` không cần thay đổi nếu contract được giữ nguyên.

---

## 9. Tóm tắt

> **Mỗi 5 giây, hệ thống đọc trạng thái giao thông, tạo feature, quyết định KEEP/SWITCH, thực thi tín hiệu đèn và tiếp tục mô phỏng. SUMO được dùng thay camera thật trong giai đoạn hiện tại.**
