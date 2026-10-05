# Hạ tầng vận hành

Chưa có stack deploy/monitoring chạy được. Thư mục này dành cho cấu hình vận hành, tách khỏi source ứng dụng và job dữ liệu.

- [deploy/](deploy/README.md): Dockerfile, Compose và manifest triển khai khi có service thực.
- [monitoring/](monitoring/README.md): scrape config, dashboard và alert rule khi có metrics endpoint.

Broker Kafka, Spark cluster và storage được bổ sung cấu hình ở đây khi triển khai pipeline. Credential lấy từ môi trường hoặc secret manager, không commit vào repository; `.env.example` có thể ghi tên biến và giá trị mẫu.
