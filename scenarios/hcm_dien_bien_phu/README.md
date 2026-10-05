# Scenario Điện Biên Phủ

Network OSM tải ngày 03/10/2026; cập nhật hướng dẫn 06/10/2026. Có 56 program đèn actuated: 46 đèn 2 pha xanh, 2 đèn 3 pha và 8 đèn 1 pha. Nhu cầu gồm 271 bus, 13.526 xe máy và 2.029 ô tô; trips phát tới gần 3.600 giây.

## Chạy Shared DQN

Từ root IntelliLight:

```bash
uv run intellilight-rl audit
uv run intellilight-rl train
```

Config chính là `packages/rl/configs/shared_dqn.json`. Runner dùng 48 đèn đủ điều kiện với shared model input 15; 8 đèn còn lại giữ native. Đường dẫn và lệnh model/evaluate/view ở [DQN_GUIDE](../../docs/DQN_GUIDE.md). Input/action và giới hạn map khác ở [DQN_MODEL_CONTRACT](../../docs/DQN_MODEL_CONTRACT.md).

## Input scenario hiện tại

- `osm.net.xml.gz`: network/program/lane/movement.
- `osm.bus.trips.xml`, `osm.motorcycle.trips.xml`, `osm.passenger.trips.xml`: nhu cầu xe.

`prepare_scenario()` chạy duarouter strict để dựng route trong `outputs/scenario_cache/`, khóa input hash/routing seed/binary version. Các route `.rou.xml` riêng từng loại xe sinh bởi script dựng scenario không phải đầu vào runner hiện tại. Episode mặc định 600 giây chỉ dùng một phần khoảng nhu cầu; [RESULTS](../../docs/RESULTS.md) nêu phạm vi kết luận.

## Mở bản đồ SUMO gốc

```bash
sumo-gui -c scenarios/hcm_dien_bien_phu/osm.sumocfg --ignore-route-errors false --start --delay 100
```

Lệnh này chạy chương trình đèn gốc, không nạp DQN. `osm.sumocfg` dùng đường dẫn tương đối tới trips, polygons và output.add.xml; SUMO tạo lại tripinfos.xml/stats.xml/edgeData.xml khi chạy. `osm_bbox.osm.xml.gz` là OSM nguồn, `osm.poly.xml.gz` dùng hiển thị. `.netccfg`/`.polycfg` phục vụ dựng lại map; `build.bat` hiện chứa lệnh Bash gọi randomTrips và có thể thay nhu cầu khi chạy. `osm.ogcfg` giữ cấu hình wizard gốc, có đường output cũ; không dùng để tái tạo mà chưa kiểm tra đường dẫn.

`experiments/rl/hcm_dqn.py` là thử nghiệm SUMO-RL cũ trên bản đồ này, không phải runner hiện tại hoặc giao diện tích hợp hạ tầng.
