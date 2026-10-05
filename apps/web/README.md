# Frontend — React

Thư mục dành cho frontend; chưa có ứng dụng React chạy được. Khi triển khai, đặt `package.json`, lockfile Node và `src/` tại đây. Dependency Node được quản lý riêng với uv/Python.

UI gọi API, render catalog/phase/lane dưới dạng danh sách, hiển thị chất lượng dữ liệu, model/native mode và metric đúng phạm vi. Dùng schema chung tại [packages/contracts](../../packages/contracts/README.md); không giả định mọi nút giao có bốn hướng hoặc model nhận 15 giá trị.

Frontend không import code RL hoặc gọi TraCI. Cấu hình build/image/deploy thuộc [infra/deploy](../../infra/deploy/README.md).
