# Cấu trúc repository IntelliLight

Repository là monorepo: các thành phần cùng Git nhưng có source, dependency và điểm chạy riêng. RL đã được chuyển thành package Python cài được; API, web, pipeline dữ liệu và hạ tầng hiện chỉ có README xác định trách nhiệm, chưa có service chạy được. Thiết kế này không thay observation/action/reward hay model hiện tại.

## 1. Vị trí từng thành phần

```text
IntelliLight/
├── apps/
│   ├── api/                         # FastAPI, chưa triển khai
│   └── web/                         # React, chưa triển khai
├── packages/
│   ├── rl/
│   │   ├── pyproject.toml           # Dependency và CLI riêng của RL
│   │   ├── configs/shared_dqn.json
│   │   └── src/intellilight_rl/
│   │       ├── cli/train.py         # Train/evaluate/view/audit/benchmark/plot
│   │       ├── cli/predict.py       # Thử model bằng vector
│   │       ├── scenario.py
│   │       ├── sumo.py
│   │       ├── shared_dqn.py
│   │       ├── reporting.py
│   │       └── paths.py             # Tìm root chứa dữ liệu ngoài package
│   └── contracts/
│       ├── schemas/
│       └── examples/
├── services/data-pipeline/          # Consumer/job phân tích, chưa triển khai
├── infra/
│   ├── deploy/                      # Image/Compose/manifest, chưa triển khai
│   └── monitoring/                  # Scrape/dashboard/alert, chưa triển khai
├── experiments/rl/hcm_dqn.py         # Thử nghiệm một đèn bằng SUMO-RL
├── scenarios/hcm_dien_bien_phu/
├── outputs/                         # Artifact/model/cache/log, Git bỏ qua
├── docs/
├── pyproject.toml                   # Root uv workspace
└── uv.lock                          # Lock chung cho Python workspace
```

`apps` là ứng dụng người dùng truy cập; `packages` là thư viện/contract dùng lại; `services` là tiến trình/job nền; `infra` là cấu hình vận hành. Không cần triển khai thành microservice riêng cho mọi module Python. Chỉ thêm service khi có lifecycle/process/runtime riêng thực sự cần thiết.

## 2. Ranh giới dependency

| Thành phần | Dùng gì | Trách nhiệm |
|---|---|---|
| RL | SUMO, SB3, Torch và cấu hình model | Simulation, encode, predict, training và evaluation |
| Contract | Schema và fixture trung lập ngôn ngữ | Catalog/state/profile/decision/result có version |
| API | Contract, job manager, storage; RL trong worker khi cần | Lifecycle, model binding và truy vấn |
| Web | API, type sinh từ contract khi có code generation | Hiển thị giao lộ/pha/làn và trạng thái vận hành |
| Data pipeline | Contract, broker/storage và analytics runtime | Ingestion, deduplicate, lịch sử và tổng hợp |
| Infra | Image/config của các thành phần | Deploy, monitoring và cấu hình broker/cluster |

RL không import FastAPI/React/Spark. API không nhân đôi encoder để tạo một vector 15 riêng. Contract traffic giữ raw lists bất kể số pha; tensor riêng của model nằm ở adapter trong RL. Web không gọi TraCI. Kafka/Spark nằm ngoài vòng control; worker/actuator giữ quyền đổi đèn và tiến clock.

Training và libsumo phải chạy trong worker process; request HTTP chỉ điều phối. Chưa thêm `services/rl-worker/` vì implementation worker/job manager chưa có; khi xây, worker import `intellilight_rl`, không chuyển hoặc chép lại thuật toán.

## 3. Python, React và Spark

Root `pyproject.toml` là project điều phối không đóng gói, phụ thuộc local `intellilight-rl` để lệnh phát triển vẫn ngắn. Package RL có `pyproject.toml` và source layout riêng. Workspace hiện chỉ đăng ký `packages/rl`; thư mục contract và các README placeholder không tự trở thành Python project.

`uv sync --locked` ở root cài module RL editable. Khi API được tạo, thêm `apps/api/pyproject.toml` và workspace member rõ ràng; khai báo dependency theo nhu cầu thực tế. `uv sync --package <tên>` chọn dependency của member, nhưng môi trường phát triển trong workspace vẫn dùng chung `.venv` và `uv.lock`. Mỗi image deploy chọn dependency của thành phần cần chạy.

React giữ `package.json` và lock Node tại `apps/web`. Spark job có thể là project riêng với lock/môi trường riêng khi dependency/Python không tương thích. Không ép Java/Spark/Node vào venv của RL. Cách quản lý nhiều package và lock chung theo [uv workspaces](https://docs.astral.sh/uv/concepts/projects/workspaces/); source layout của RL theo [setuptools package discovery](https://setuptools.pypa.io/en/latest/userguide/package_discovery.html).

SUMO-RL chuyển thành extra `legacy`; runner Shared DQN không cần extra này. Thử nghiệm cũ giữ tại `experiments/rl` và có [lệnh riêng](../experiments/rl/README.md).

## 4. Lệnh và đường dẫn sau migration

Từ root:

```bash
uv sync --locked
uv run intellilight-rl audit
uv run intellilight-rl train
uv run intellilight-rl evaluate --model outputs/<run_id>/best_model.zip
uv run intellilight-rl view --model outputs/<run_id>/best_model.zip
uv run intellilight-rl plot --output outputs/<run_id>
uv run intellilight-predict --model outputs/<run_id>/best_model.zip
```

Cũng có thể dùng `uv run python -m intellilight_rl.cli.train audit` hoặc `uv run python -m intellilight_rl.cli.predict --model ...`. Python import dùng `from intellilight_rl.sumo import TrafficWorld` sau khi sync. Không cần thêm source directory vào `sys.path`.

| Đường dẫn cũ | Vị trí/lệnh mới |
|---|---|
| `intellilight/*.py` | `packages/rl/src/intellilight_rl/*.py` |
| `scripts/train_shared_dqn.py` | `intellilight-rl` → `packages/rl/src/intellilight_rl/cli/train.py` |
| `scripts/predict_dqn.py` | `intellilight-predict` → `packages/rl/src/intellilight_rl/cli/predict.py` |
| `scripts/hcm_dqn.py` | `experiments/rl/hcm_dqn.py` |
| `configs/shared_dqn.json` | `packages/rl/configs/shared_dqn.json` |
| `docs/schemas/`, `docs/examples/` | `packages/contracts/schemas/`, `packages/contracts/examples/` |

Các thư mục source cũ không còn; chuyển automation sang lệnh/package mới. Scenario, route cache và các model/output đã sinh giữ nguyên vị trí. Artifact lịch sử giữ config/path tại lúc chạy, không sửa lại để giả đã dùng cấu trúc mới. Với cấu hình ngoài repo trỏ tới file config mặc định cũ, cập nhật đường dẫn khi chạy lại.

CLI tự tìm root từ editable checkout; đường `scenario` trong config và output mặc định tính từ root, không từ current working directory. Các tham số người dùng `--config`, `--model`, `--resume`, `--output` là Path theo working directory khi nhập tương đối. Khi chạy executable từ thư mục khác, dùng đường tuyệt đối cho các tham số đó.

Wheel chứa Python source/CLI, không chứa scenario/config/model. Đặt `INTELLILIGHT_ROOT` tới root dữ liệu đã mount khi dùng CLI từ wheel; root này cần `packages/rl/configs/shared_dqn.json` nếu dùng config mặc định, `scenarios/` và quyền ghi `outputs/`. Runtime library nhận Path/config từ caller và không cần tự dò checkout.

## 5. Chỗ thêm code tiếp theo

1. Validator/collector và adapter parity theo contract; giữ [ModuleDescribe](ModuleDescribe.md) làm đặc tả semantics.
2. API/job manager/worker với start/stop/status; worker import package RL và giữ một world/process.
3. React UI dùng API và fixture contract để render mọi số pha.
4. Telemetry publisher/consumer và pipeline lịch sử; storage/metric tách scope world/intersection.
5. Docker/Compose cho các thành phần đã chạy, rồi monitoring cho metric đã thống nhất.

Thêm test cạnh project sở hữu code, ví dụ `packages/rl/tests`, `apps/api/tests`, hoặc test UI trong `apps/web`. Integration tests hệ thống có thể thêm ở root khi đã có ít nhất hai thành phần để tích hợp. Không tạo service/manifest giả chỉ để làm đầy cây thư mục. Backlog chức năng tiếp tục theo [ROADMAP](ROADMAP.md).
