# IntelliLight

Học và triển khai model RL điều khiển đèn giao thông, kiểm chứng trên SUMO, chạy trên Kubernetes (AWS EKS).

Tài liệu chính:

- `docs/architecture.md`: kiến trúc, các mốc và điều kiện "Xong khi" của từng mốc.
- `docs/decisions-log.md`: các quyết định đã chốt (D-001, D-002, …).
- `docs/glossary.md`: nghĩa của mọi tên biến, tên cột và thuật ngữ.
- `CLAUDE.md`: các bất biến không được phá và quy ước code.

## Hiện trạng

| Mốc | Nội dung | Trạng thái |
| --- | --- | --- |
| 1 | Repo, Makefile, khung test, bốn hợp đồng trong `packages/core` | Xong |
| 2 | Bản đồ `dbp` 56 đèn chạy được: detector, lưu lượng xe, kiểm teleport | Xong ([báo cáo](experiments/m2_map/dbp/report.md)) |
| 3 | Một run native ghi đủ 5 bảng bronze | Xong ([báo cáo](experiments/m3_run/dbp/report.md), D-037, D-038) |
| 4 | Kiểm tra tài khoản AWS | Xong ([báo cáo](experiments/m4_aws/report.md); cụm EKS thử lên rồi xóa sạch) |
| 5 | Bộ điều khiển đèn và `PolicyClient` (chính sách ngẫu nhiên, model ε-greedy) | Xong (D-039) |
| 6 | Spark `etl` ra `transitions`, Trainer (Discrete CQL, Double DQN) ra `model.npz` | Xong (D-040) |
| 7 | Cột mốc 1: `make loop` chạy thế hệ 0 và 1, kỳ thi, Spark `analytics`, quyết định thăng cấp | Xong ([báo cáo](experiments/m7_loop/dbp/report.md), D-041; v1 không thăng cấp) |

## Cài đặt (một lần)

Cần Linux hoặc WSL2 (Ubuntu 22.04/24.04).

**1. uv** (quản lý Python 3.12 và thư viện):

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

**2. SUMO 1.27.1:**

```bash
sudo add-apt-repository ppa:sumo/stable
sudo apt update
sudo apt install sumo sumo-tools
sumo --version          # dòng đầu phải là: Eclipse SUMO sumo 1.27.1
```

Cả nhóm cần dùng **cùng một phiên bản SUMO**. Mỗi kịch bản ghi phiên bản SUMO vào `scenario.json`, và phiên bản khác có thể sinh tuyến xe khác. PPA hiện đã có bản 1.28; nếu máy bạn cài bản khác 1.27.1, báo nhóm trước khi chạy kiểm tra hay đẩy kết quả.

SUMO được tìm qua biến `SUMO_HOME`, mặc định là `/usr/share/sumo` (đúng với bản cài bằng apt). Cài ở chỗ khác thì đặt biến này:

```bash
export SUMO_HOME=/đường/dẫn/tới/sumo
```

**3. Lấy code và cài thư viện:**

```bash
git clone git@github.com:NguyenThanhTrinh275/IntelliLight.git
cd IntelliLight
git checkout dev
uv sync
```

## Chạy thử

Mọi lệnh chạy ở thư mục gốc repo.

```bash
make test         # test đơn vị và test hợp đồng; phải xanh trước khi báo xong việc
make lint         # ruff check + format
```

Dữ liệu ghi vào data lake, chỉ định bằng biến `INTELLILIGHT_LAKE_URL`. Trên máy dùng thư mục `data/` (không đưa vào git); trên cloud là `s3://<bucket>`. Các lệnh `make` tự đặt `file://$PWD/data`; khi chạy thẳng `uv run python -m ...` thì đặt trước:

```bash
export INTELLILIGHT_LAKE_URL=file://$PWD/data
```

**Dựng dữ liệu tĩnh của bản đồ** (detector, `dim_tls`, `dim_lane`, `bindings.json`):

```bash
make map-static                      # ghi vào data/static/dbp/
```

**Sinh một kịch bản** (tuyến xe cho một mức lưu lượng và một seed):

```bash
uv run python -m intellilight_sim_worker.scenario scenario --map dbp --demand mid --seed 101
# → data/scenarios/dbp-mid-hcm-r101/  (routes.rou.xml, vtypes.add.xml, scenario.json)
```

`--demand` nhận `low`, `mid` hoặc `high`. Kịch bản đã có thì được dùng lại; thêm `--force` để sinh lại.

**Kiểm bản đồ** (điều kiện "Xong khi" của mốc 2, khoảng 30 giây):

```bash
make map-check                       # 8 run native mức high, seed 1001–1008
# → experiments/m2_map/dbp/report.md
```

**Chạy một run native và ghi 5 bảng bronze** (mốc 3, khoảng 10–15 giây):

```bash
make run-native                      # dbp, mức mid, seed 1 → data/bronze/<bảng>/generation=0/run_id=g0-collect-000/
make run-measure                     # 6 run đo số dòng và thời gian → experiments/m3_run/dbp/report.md
make run-random                      # mốc 5: chính sách ngẫu nhiên điều khiển 48 đèn, mức high → g0-collect-001
make sim-smoke                       # test trọn vòng trên bản đồ 2 đèn, vài giây
```

**Thế hệ 0, bài học và model đầu tiên** (mốc 6; cần Java 17 cho Spark: `sudo apt install -y openjdk-17-jre-headless`):

```bash
make gen0                            # 12 run (6 native, 6 random) song song → runs/generation=0/manifest.json, bronze
make etl G=0                         # Spark: bronze thế hệ 0 → data/gold/transitions/generation=0/
make train G=1 V=v1                  # Discrete CQL 50.000 bước → data/models/v1/ (model.npz, metadata.json, bindings.json)
```

**Kỳ thi, quyết định thăng cấp và vòng lặp trên laptop** (mốc 7, cột mốc 1; D-041):

```bash
make exam G=1                        # thêm 48 run thi (v1 và native × 24 kịch bản) vào manifest thế hệ 1 rồi chạy
make analytics G=1                   # Spark: run_kpi, node_delay, policy_compare, promotion_decision, generation_summary
make promote G=1                     # đạt bốn điều kiện thì ghi data/models/current.json
make loop                            # cả vòng thế hệ 0 và 1 trên lake riêng data-loop/ → experiments/m7_loop/dbp/report.md
```

Worker dùng `libsumo` của chính bản SUMO đã cài (nạp từ `$SUMO_HOME/tools`), không cần cài thêm gói Python. Trên Kubernetes, mỗi pod chạy `python -m intellilight_sim_worker.worker run --generation <g>` và đọc dòng manifest theo `JOB_COMPLETION_INDEX`.

**Xem mô phỏng bằng giao diện SUMO** (chạy `make map-check` hoặc lệnh `scenario` trước để có kịch bản):

```bash
sumo-gui -n data/static/dbp/net.xml \
  -a data/static/dbp/detectors.add.xml,data/scenarios/dbp-high-hcm-r1001/vtypes.add.xml \
  -r data/scenarios/dbp-high-hcm-r1001/routes.rou.xml --delay 20
```

Bấm ▶ để chạy. Tìm một đèn bằng menu *Edit → Locate → Traffic Lights*.

## Kiểm tra tài khoản AWS (mốc 4)

Cần AWS CLI v2, Terraform ≥ 1.6, kubectl và credential của tài khoản nhóm (`aws configure` hoặc `AWS_PROFILE`). Không đưa khóa vào repo.

```bash
make aws-check        # chỉ đọc, thử chạy máy bằng --dry-run → experiments/m4_aws/report.md
```

Script kiểm gói tài khoản (Free hay Paid, tín dụng còn lại), hạn mức vCPU on-demand (cần 12) và Spot (cần 32, tối thiểu 16), loại máy t3.large, c6i.large, c6i/c6a/c5.2xlarge ở `us-east-1`, quyền EKS và AWS Budgets.

Nếu đạt, tạo thử một cụm EKS thật rồi **xóa ngay** (khoảng 15–20 phút mỗi chiều, dưới $0,5 tổng cộng):

```bash
make aws-smoke-up     # hỏi xác nhận trước khi tạo: 1 node t3.large on-demand + 1 node Spot 8 vCPU
aws eks update-kubeconfig --region us-east-1 --name intellilight-smoke
kubectl get nodes     # phải thấy 2 node Ready
make aws-smoke-down   # xóa hết; kiểm lại trên console không còn cụm EKS hay máy EC2
```

Stack `smoke` dùng default VPC và giữ state trên máy (`infra/terraform/smoke/terraform.tfstate`, không đưa vào git); đừng xóa thư mục này trước khi chạy `make aws-smoke-down`.

## Sửa lưu lượng xe

Lưu lượng của bản đồ nằm trong `scenarios/dbp/scenarios.toml`. Sau khi sửa, kịch bản cũ trong lake không còn khớp, nên lệnh sẽ báo `StaleScenario`. Sinh lại và kiểm lại bằng:

```bash
uv run python -m intellilight_sim_worker.scenario check --map dbp --demand high \
  --seeds 1001-1008 --force --report experiments/m2_map/dbp
```

Mức gốc hiện tại (2400 xe mỗi giờ) đã được hiệu chỉnh: mức 2700 đã vượt ngưỡng 1% teleport (D-036). Đổi mức gốc thì ghi lý do vào `docs/decisions-log.md`.

## Cấu trúc repo

```text
packages/core/        hợp đồng dùng chung: schema bronze, state, reward, model, lưu trữ fsspec
services/sim-worker/  Scenario Builder, Simulation Worker chạy native (đã có); bộ điều khiển đèn, Live Simulator (sắp làm)
services/spark-jobs/  etl, analytics, streaming (chưa làm)
services/trainer/     Discrete CQL và lệnh promote (chưa làm)
services/policy-service/  FastAPI POST /v1/act (chưa làm)
scenarios/dbp/        bản đồ net.xml.gz, scenarios.toml, dữ liệu OSM gốc
experiments/          báo cáo và kết quả thí nghiệm
docs/                 kiến trúc, nhật ký quyết định, từ điển
```

## Quy trình làm việc

- Tạo nhánh từ `dev` mới nhất, mở PR vào `dev`. `main` chỉ nhận khi đủ bộ tính năng.
- Trước khi mở PR: `make lint` và `make test` phải xanh. Nếu đổi hợp đồng trong `packages/core`, chạy `make contracts`, commit các tệp golden và ghi rõ trong mô tả PR.
- Không thêm thư viện mới khi chưa hỏi nhóm. Không đưa khóa, mật khẩu hay token vào code.
- Code, comment và commit viết bằng tiếng Anh; tài liệu và mô tả PR viết bằng tiếng Việt.

## Lỗi thường gặp

| Lỗi | Cách sửa |
| --- | --- |
| `set SUMO_HOME to a SUMO installation` | Chưa cài SUMO, hoặc cài ngoài `/usr/share/sumo`: đặt `export SUMO_HOME=...` |
| `set INTELLILIGHT_LAKE_URL` | Chạy qua `make`, hoặc `export INTELLILIGHT_LAKE_URL=file://$PWD/data` |
| `StaleScenario: ... rerun with --force` | `scenarios.toml` đã đổi; thêm `--force` để sinh lại kịch bản |
| Test có chữ `skipped` | Máy chưa có SUMO; các test cần SUMO tự bỏ qua, cài SUMO để chạy đủ |
| `libsumo not importable` | SUMO cài thiếu `libsumo` hoặc `SUMO_HOME` sai; bản apt của PPA `sumo/stable` có sẵn `libsumo` trong `$SUMO_HOME/tools/libsumo` |
