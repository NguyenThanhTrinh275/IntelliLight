# Bản đồ OSM tải ngày 03/10/2026

Scenario nằm trong `scenarios/hcm_dien_bien_phu/`.
Network có 56 chương trình đèn giao thông; dữ liệu nhu cầu gồm bus, xe máy và ô tô.

Mở mô phỏng từ thư mục gốc IntelliLight:

```bash
sumo-gui -c scenarios/hcm_dien_bien_phu/osm.sumocfg --ignore-route-errors false --start --delay 100
```

## Đường dẫn cho SUMO-RL / DQN

- `net_file`: `scenarios/hcm_dien_bien_phu/osm.net.xml.gz`
- `route_file`: chuỗi các đường dẫn dưới đây, phân cách bằng dấu phẩy:
  - `scenarios/hcm_dien_bien_phu/osm.bus.trips.xml`
  - `scenarios/hcm_dien_bien_phu/osm.motorcycle.trips.xml`
  - `scenarios/hcm_dien_bien_phu/osm.passenger.trips.xml`

Các tệp `.trips.xml` chứa nhu cầu xe; SUMO tìm đường khi chạy mô phỏng.
`osm_bbox.osm.xml.gz` là bản đồ OSM gốc; `osm.poly.xml.gz` chứa hình dạng để hiển thị.

`scripts/hcm_dqn.py` train DQN trên scenario này, mặc định chọn đèn `411926415`
tại Điện Biên Phủ – Trần Quốc Thảo. Xem [hướng dẫn train và chạy GUI](../../docs/HCM_DQN_RUN.md).

Chỉnh `MODE`, `TRAIN_STEPS`, `EPISODE_SECONDS` và các tham số ngay đầu file
`scripts/hcm_dqn.py`. Chạy từ thư mục gốc IntelliLight:

```bash
uv run python scripts/hcm_dqn.py
```

`scripts/rl_first_result.py` vẫn dành cho bản đồ mẫu `single-intersection`, đèn `t`.
Model mẫu cần train lại cho network và đèn được chọn. Điều khiển nhiều đèn đồng
thời cần runner nhiều agent.

`osm.sumocfg` dùng đường dẫn tương đối nên vẫn mở được sau khi chuyển thư mục.
`osm.ogcfg` đã được cập nhật thư mục đầu ra sang vị trí mới.
