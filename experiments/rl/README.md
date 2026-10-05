# Thử nghiệm RL cũ

`hcm_dqn.py` là thử nghiệm SUMO-RL điều khiển một đèn trên bản đồ Điện Biên Phủ; khác runner Shared DQN hiện tại. Giữ ở đây để tham khảo, không dùng làm entry point của hệ thống.

Nếu cần chạy thử nghiệm cũ, từ root:

```bash
uv sync --locked --package intellilight-rl --extra legacy
uv run --locked --package intellilight-rl --extra legacy python experiments/rl/hcm_dqn.py --help
```

SUMO-RL là extra `legacy`, không phải dependency bắt buộc của Shared DQN. Artifact của các thử nghiệm vẫn nằm trong `outputs/`.
