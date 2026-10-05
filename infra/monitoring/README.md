# Monitoring

Chưa có Prometheus/Grafana stack hoặc metrics endpoint. Khi triển khai, cấu hình collector/scrape, dashboard và alert rule ở đây; code phát metric nằm trong ứng dụng/service sở hữu phép đo.

Theo dõi API latency/error, run/worker status, inference duration/deadline, dữ liệu thiếu/stale, native fallback, broker backlog và lỗi pipeline. Metric giao thông tách world/intersection; không cộng trùng counters. Chưa có metric contract triển khai, cần thống nhất tên/đơn vị với các service trước khi dựng dashboard.
