# Pipeline dữ liệu

Thư mục dành cho consumer, ingestion và job phân tích; chưa có Kafka consumer hoặc Spark job chạy được. Mỗi project khai báo dependency riêng khi triển khai. Job PySpark cần môi trường/Spark runtime riêng nếu dependency không tương thích với uv workspace hiện tại.

Code xử lý event thuộc service này: validate/version, deduplicate theo run/episode/intersection/state, lưu raw data, tổng hợp metric và tạo dữ liệu lịch sử. Contract nguồn nằm tại [packages/contracts](../../packages/contracts/README.md). Không cộng metric world một lần cho mỗi giao lộ.

Kafka/Spark/storage chạy như hạ tầng được cấu hình tại [infra](../../infra/README.md). Pipeline nhận telemetry bất đồng bộ, không nằm trong đường ra quyết định mỗi 5 giây của RL.
