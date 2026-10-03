# Bản đồ OSM tải ngày 03/10/2026

Scenario được chuyển từ thư mục gốc vào `scenarios/2026-10-03-10-22-11/`.
Network có 56 chương trình đèn giao thông; dữ liệu nhu cầu gồm bus, xe máy và ô tô.

Mở mô phỏng từ thư mục gốc IntelliLight:

```bash
sumo-gui -c scenarios/2026-10-03-10-22-11/osm.sumocfg
```

## Đường dẫn cho SUMO-RL / DQN

- `net_file`: `scenarios/2026-10-03-10-22-11/osm.net.xml.gz`
- `route_file`: chuỗi các đường dẫn dưới đây, phân cách bằng dấu phẩy:
  - `scenarios/2026-10-03-10-22-11/osm.bus.trips.xml`
  - `scenarios/2026-10-03-10-22-11/osm.motorcycle.trips.xml`
  - `scenarios/2026-10-03-10-22-11/osm.passenger.trips.xml`

Các tệp `.trips.xml` chứa nhu cầu xe; SUMO tìm đường khi chạy mô phỏng.
`osm_bbox.osm.xml.gz` là bản đồ OSM gốc; `osm.poly.xml.gz` chứa hình dạng để hiển thị.

`scripts/rl_first_result.py` hiện cố định bản đồ `single-intersection` và ID đèn `t`.
Để chạy DQN trên scenario này cần đổi network, route và chọn một ID đèn có trong network
(ví dụ `411918820`) cho chế độ `single_agent=True`. Model cũ cần được huấn luyện lại
với observation/action space của đèn được chọn. Điều khiển nhiều đèn cần runner multi-agent;
không thể áp dụng trực tiếp script một đèn cho toàn bộ 56 chương trình đèn.

`osm.sumocfg` dùng đường dẫn tương đối nên vẫn mở được sau khi chuyển thư mục.
`osm.ogcfg` đã được cập nhật thư mục đầu ra sang vị trí mới.
