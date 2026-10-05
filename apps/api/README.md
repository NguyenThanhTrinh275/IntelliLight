# API — FastAPI

Thư mục dành cho API; chưa có ứng dụng FastAPI chạy được. Code tiếp theo sẽ nằm trong `src/intellilight_api/`, dependency tại `pyproject.toml` riêng; thêm vào uv workspace khi project được tạo.

API quản lý run, trạng thái job, catalog, model release/binding và truy vấn metric. Dùng contract tại [packages/contracts](../../packages/contracts/README.md), không thiết kế endpoint theo vector 15. Request start/stop gửi tới worker sở hữu SUMO; API không chạy training trong request và không giữ đồng thời nhiều libsumo world trong một process.

Nếu API chỉ điều phối worker qua job interface, API không cần dependency Torch/SUMO. Nếu cần code RL trực tiếp trong worker, worker khai báo dependency `intellilight-rl` từ workspace. Cấu hình image/deploy nằm ở [infra/deploy](../../infra/deploy/README.md).
