# Module RL

Package Python `intellilight-rl`, import bằng `intellilight_rl`. Code nằm trong `src/`; module không import FastAPI, React hoặc Spark. Đã có SUMO world, encoder, Shared DQN, train/evaluate và reporting. Registry/router đa model và canonical collector chưa triển khai.

Chạy từ root repository:

```bash
uv sync --locked
uv run intellilight-rl audit
uv run intellilight-rl train
uv run intellilight-predict --model outputs/<run_id>/best_model.zip
```

`configs/shared_dqn.json` thuộc module RL, còn trường `scenario` tính từ root repository. Scenario và artifact được giữ tại `scenarios/` và `outputs/` ở root. CLI tự tìm root từ editable checkout, nên có thể chạy từ thư mục làm việc khác bằng executable trong `.venv/bin/`. Khi cài wheel, đặt `INTELLILIGHT_ROOT` tới thư mục chứa `packages/rl/configs/`, `scenarios/` và `outputs/`; các dữ liệu này không đóng gói trong wheel.

- `src/intellilight_rl/scenario.py`: đọc network, route cache và manifest.
- `src/intellilight_rl/sumo.py`: SUMO world, observation, action, reward và telemetry.
- `src/intellilight_rl/shared_dqn.py`: VecEnv, policy, evaluation pool và checkpoint.
- `src/intellilight_rl/reporting.py`: báo cáo và biểu đồ.
- `src/intellilight_rl/cli/`: entry point train/evaluate/view/audit/benchmark/plot và predict.

API tương lai dùng package này trong worker hoặc gọi worker qua job interface. Mỗi process chỉ sở hữu một libsumo world; training không chạy trong request HTTP. Tạo worker service khi có implementation, thay vì nhân đôi code RL trong API.

Thử nghiệm cũ cần extra `legacy`; xem [experiments/rl](../../experiments/rl/README.md). Hướng dẫn đầy đủ: [DQN_GUIDE](../../docs/DQN_GUIDE.md); ranh giới hệ thống: [REPOSITORY_STRUCTURE](../../docs/REPOSITORY_STRUCTURE.md).
