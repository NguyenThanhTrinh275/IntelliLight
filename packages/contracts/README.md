# Contract dùng chung

Đây là nguồn schema và fixture dùng chung cho RL, API, UI và pipeline dữ liệu. Chưa có validator runtime hoặc package Python/TypeScript; hiện không phải uv workspace member.

- `schemas/traffic-contract.v1.schema.json`: catalog/state/profile/decision/actuation mục tiêu.
- `examples/`: dữ liệu giả lập cho nút 0/1/2/4/6 pha và model profile.

Contract giao thông dùng danh sách làn/pha dài tùy ý; vector DQN là dữ liệu dẫn xuất trong module RL. Consumer không tự hardcode 15 feature. Mọi phiên bản schema và fixture được sửa tại đây; có thể thêm code generation khi API/UI cần type, thay vì chép schema vào từng ứng dụng.

Runner hiện tại chưa xuất contract này. Semantic rules ở [ModuleDescribe](../../docs/ModuleDescribe.md); hướng dẫn kiểm tra và ví dụ ở [examples](examples/README.md).
