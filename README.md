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
| 8 | Cùng vòng lặp trên kind + Argo: image, Helm chart, `make gen`, Postgres `models`/`promotions`, `promote --rollback` | Xong ([báo cáo](experiments/m8_kind/dbp/report.md), D-042) |
| 9 | Policy Service (`POST /v1/act`, ε\_live, `overrides`, `/metrics`) và Live Simulator 48 đèn trên kind; tắt dịch vụ thì đèn về FALLBACK rồi tự hồi phục | Xong ([báo cáo](experiments/m9_live/dbp/report.md), D-043) |
| 10 | Cột mốc 2: cùng vòng lặp trên EKS (Terraform 4 stack, Spot tự co giãn, Pod Identity), `make aws-down` xóa sạch | Xong ([báo cáo](experiments/m10_aws/dbp/report.md), D-045) |
| 11 | Web (màn Thế hệ, Live), ghi đè tay, log Live vào `transitions`, FQE cạnh kỳ thi, thí nghiệm E8b | Xong ([tóm tắt](experiments/m11_live/dbp/summary.md), [E8b](experiments/e8b/dbp/report.md), D-046) |
| 12 | Streaming: Kafka (Strimzi), Spark Structured Streaming, Replay Producer, cảnh báo kẹt cứng và ghi đè tự động | Xong ([báo cáo](experiments/m12_stream/dbp/report.md), D-047) |
| 13 | Chạy thật và đo trên EKS | Đang làm: cổng thăng cấp nới (D-048), web công khai tùy chọn (D-049), phạm vi thu gọn (D-050); việc còn lại ở `docs/architecture.md`, mục Việc của mốc 13 |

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

Cả nhóm cần dùng **cùng một phiên bản SUMO**. Mỗi kịch bản ghi phiên bản SUMO vào `scenario.json`, và phiên bản khác có thể sinh tuyến xe khác. PPA đã lên 1.28 và không còn tệp 1.27.1, nên máy cài mới bằng apt sẽ ra 1.28. Khi đó dùng đúng cách của image `sim-worker` (D-042): giải nén wheel chính thức 1.27.1 rồi trỏ `SUMO_HOME` và `PATH` vào đó (bản này cho bronze giống hệt bản apt 1.27.1, đã kiểm ở mốc 8):

```bash
mkdir -p ~/.local/sumo-1.27.1 && cd ~/.local/sumo-1.27.1
uv run --no-project --with pip pip download --no-deps --only-binary=:all: --python-version 3.12 \
  --platform manylinux2014_x86_64 eclipse-sumo==1.27.1 libsumo==1.27.1 -d wheels
unzip -q wheels/eclipse_sumo-*.whl -d . && unzip -q wheels/libsumo-*.whl -d sumo/tools
sudo apt install -y libgl1 libx11-6 libxext6 libxrender1 libexpat1   # thư viện hệ thống wheel cần
export SUMO_HOME=~/.local/sumo-1.27.1/sumo PATH=~/.local/sumo-1.27.1/sumo/bin:$PATH
sumo --version          # Eclipse SUMO sumo 1.27.1
```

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

## Chạy trên Kubernetes trên laptop (mốc 8)

Cần Docker, `kind` (≥ 0.33), `kubectl` và `helm` (≥ 3.14). Cụm cần khoảng 8 GB RAM trống; tắt các cụm Kubernetes khác trước khi chạy.

```bash
make local-up                        # build 4 image, dựng cụm kind `intellilight` (MinIO, Argo, Spark Operator, Postgres, Policy Service, Live Simulator)
make gen G=0                         # thế hệ 0 trên Argo: static → plan-collect → collect (12 run) → etl
make gen G=1                         # thế hệ 1: train v1 → kỳ thi 48 run → analytics → promote → thu thập 12 run → etl
make rollback V=v1 REASON='...'      # quay lui về một phiên bản đã từng là current (cần đã có lần thăng cấp)
make local-down                      # xóa cụm cùng lake MinIO và Postgres
```

`make gen` in từng bước khi đổi trạng thái rồi ghi thời gian các bước vào `experiments/m8_kind/<map>/g<G>.json`. Xem giao diện Argo: `kubectl --context kind-intellilight -n platform port-forward svc/argo-workflows-server 2746`, rồi mở http://localhost:2746. Đọc lake MinIO từ máy: `infra/local/with-lake.sh <lệnh>` (port-forward và đặt sẵn biến môi trường), ví dụ `INTELLILIGHT_E2E_GENERATION=1 infra/local/with-lake.sh uv run pytest tests/e2e -q`.

Sửa code thì chạy lại `make local-up`: lệnh build lại image (tag theo commit, thêm `-dirty` nếu còn thay đổi chưa commit), nạp vào cụm và cập nhật chart; cụm, lake và Postgres giữ nguyên.

## Đường điều khiển trên kind (mốc 9)

`make local-up` cài thêm namespace `serving`: Policy Service (`POST /v1/act`) và Live Simulator, chạy bản đồ `dbp` nhanh gấp 4 lần thời gian thật. Mỗi điểm quyết định, từng đèn hỏi Policy Service qua mạng trong cụm. Chưa có model nào thắng kỳ thi nên `current.json` chưa có; trên kind, Policy Service ghim v1 (`POLICY_MODEL_VERSION`, chỉ trong `values-kind.yaml`, D-043), cần chạy `make gen G=1` trước để có `models/v1/` trong lake MinIO.

```bash
make live-logs                       # sự kiện JSON của Live: link (CLOUD/FALLBACK), program (rl/native), status mỗi 60 giây mô phỏng
make live-fault                      # tắt Policy Service 120 giây rồi bật lại → experiments/m9_live/dbp/report.md
make live-fault DOWN=30              # thời gian tắt khác
```

Thử Policy Service từ máy: `kubectl --context kind-intellilight -n serving port-forward svc/policy-service 8080`, rồi `curl localhost:8080/healthz` hoặc `curl localhost:8080/metrics`. Mỗi vòng Live (4500 giây mô phỏng và giai đoạn xả, khoảng 20 phút thật ở k = 4) ghi 5 bảng vào `bronze/live/<bảng>/date=<ngày>/run_id=g<g>-live-<NNN>/`. Tạm dừng Live mà không xóa cụm: `kubectl --context kind-intellilight -n serving scale deployment/live-simulator --replicas=0`.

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

## Web và nối Live với vòng học (mốc 11)

Sau `make local-up` (6 image, có Backend và Web):

```bash
make ui                    # Web ở http://localhost:8088: màn Live (bản đồ 48 đèn) và màn Thế hệ
make ui-password           # mật khẩu người trực, cần khi chạy thế hệ, ghi đè hay tắt Policy Service
make m11-live              # khoảng 1,5 giờ: log Live vào transitions, FQE cạnh kỳ thi → experiments/m11_live/dbp/
make e8b                   # khoảng 3 giờ, không cần cụm: thí nghiệm E8b → experiments/e8b/dbp/report.md
```

Trên màn Live, bấm một đèn để ghi đè về native trong vài phút (phải ghi lý do); "Tắt Policy Service" là demo chịu lỗi: các đèn chuyển FALLBACK rồi tự về CLOUD khi bật lại.

## Giám sát streaming (mốc 12)

Sau `make local-up` (có Strimzi), khi Live đang chạy:

```bash
make m12-stream            # khoảng 25 phút: bật Kafka và Spark Streaming, phát lại run kẹt g0-collect-011 ×10
                           # thành vùng r0, giết driver Spark giữa chừng → experiments/m12_stream/dbp/report.md
```

Lệnh bật `streaming.enabled` trên chart (Kafka một node, 3 topic, SparkApplication `streaming`, WorkflowTemplate `replay`). Trên màn Live, tab "Ùn tắc (streaming)" tô màu bản đồ theo mức ùn tắc của phút vừa chốt, chọn nguồn Live hoặc vùng phát lại; mỗi cảnh báo kẹt cứng tự tạo ghi đè 10 phút mô phỏng cho đúng đèn của nó.

## Đo đạc trên cloud (mốc 13)

Công cụ đo nằm trong `infra/measure/` và `experiments/plots.py`; mọi kết quả ghi vào `experiments/m13_aws/<map>/results.csv`. Kịch bản lệnh của từng buổi EKS (tốn tiền, hỏi trước) và lần chạy thử trên kind ở `docs/architecture.md`, mục **Việc của mốc 13** (D-050).

```bash
make aws-e1                # E1, E4, E5b: 64 run thu thập với 32 → 1 worker, xóa một node giữa chừng
make e2 KUBE_CONTEXT=intellilight-eks          # E2: k6 100 → 5.000 đèn, HPA tắt rồi bật
make e3 KUBE_CONTEXT=intellilight-eks          # E3: Spark etl 8 → 1 executor × 10/50/100 % dữ liệu
make final-test G=5 KUBE_CONTEXT=intellilight-eks   # E8: tập kiểm tra cuối, một lần
make e6                    # E6: chi phí từ node-giờ (COST_FROM/COST_TO thêm Cost Explorer)
make plots                 # biểu đồ PNG và summary.md
make grafana               # dashboard IntelliLight của cụm EKS ở http://localhost:3000
```

## Chạy trên AWS (mốc 10)

**Tốn tiền từ `make aws-up` đến khi `make aws-down` xong** (khoảng $0,43 mỗi giờ cụm, cộng máy Spot). Đăng nhập trước bằng `aws login` trong terminal.

Một lần cho cả kỳ (gần như không tốn tiền):

```bash
make aws-bootstrap                         # bucket chứa Terraform state
make aws-data BUDGET_EMAIL=<email>         # bucket lake, ECR, cảnh báo ngân sách $50/$100/$150
```

Mỗi buổi:

```bash
make images-push      # build 4 image (tag theo commit) và đẩy lên ECR; nên commit trước để tag không có -dirty
make aws-up           # khoảng 25–30 phút: VPC, EKS, node group, Argo, Spark Operator, Prometheus, chart
make aws-gen G=0      # một thế hệ 16 run + etl; pool batch tự lên node Spot rồi tự về 0
make aws-down         # chờ batch về 0, xuất số liệu, xóa platform rồi cluster, kiểm tài nguyên sót
make aws-report       # experiments/m10_aws/dbp/report.md
```

Web công khai trong buổi demo: `make aws-up WEB_PUBLIC=1` tạo load balancer `web-public` (cổng 80) và in địa chỉ web. Mặc định chỉ IP của máy đang chạy lệnh mở được; thêm địa chỉ khác bằng `WEB_ALLOW=<CIDR>,<CIDR>` (ví dụ IP của thầy). Web chạy HTTP thường, mật khẩu người trực đi qua mạng không mã hóa, nên đổi mật khẩu sau buổi demo; `make aws-down` xóa load balancer trước khi xóa cụm (D-049).

`make aws-down` dừng lại nếu không xuất được số liệu Prometheus (`SKIP_EXPORT=1` để bỏ qua). Lake, ECR và ngân sách (stack `data`) được giữ lại. Lỡ bị ngắt giữa chừng thì chạy lại `make aws-down`; nếu Terraform báo khóa state, gỡ bằng `infra/aws/tf.sh cluster force-unlock <ID>` khi chắc không còn lệnh Terraform nào đang chạy, rồi chạy `make aws-leftovers` để kiểm.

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
services/sim-worker/  Scenario Builder, Simulation Worker, bộ điều khiển đèn, Live Simulator (`live/`); Dockerfile
services/spark-jobs/  etl, analytics; streaming (mốc 12); Dockerfile cho Spark Operator
services/trainer/     Discrete CQL, Double DQN, lệnh promote và rollback; Dockerfile
services/policy-service/  FastAPI POST /v1/act, nạp nóng model, bảng overrides; Dockerfile
infra/local/          cụm kind, MinIO, script make local-up / gen / live-fault
infra/helm/intellilight/  chart: WorkflowTemplate generation và rollback, Postgres, Policy Service, Live Simulator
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
| `make gen`: bước `collect` chờ mãi, pod `Pending` | Node `batch` thiếu tài nguyên hoặc image chưa nạp: `kubectl --context kind-intellilight -n jobs describe pod <pod>`; chạy lại `make local-up` |
| `rollback records its reason in the promotions table` | `promote --rollback` cần Postgres (biến `PG*`); chạy bằng `make rollback` trên cụm |
