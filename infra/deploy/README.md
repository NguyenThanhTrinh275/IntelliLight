# Deploy

Chưa có Dockerfile/Compose/manifest triển khai. Khi API, web và worker được xây, lưu cấu hình image/build/service ở đây, với build context là root repository để truy cập package dùng chung.

Image API, web, RL worker và data job có dependency/runtime riêng. RL worker cần SUMO binary bên cạnh thư viện Python; scenario/config/artifact nằm trên volume hoặc artifact storage. Pin model/checksum/config trước khi khởi động; mỗi worker process sở hữu một world và một output directory riêng.

`uv.lock` là lock dùng phát triển Python trong workspace, không phải yêu cầu đưa toàn bộ dependency workspace vào mọi image. Frontend dùng lock Node riêng. Chọn manifest theo môi trường triển khai thực tế trước khi thêm Kubernetes hoặc công cụ cloud.
