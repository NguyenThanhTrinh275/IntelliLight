# IntelliLight

> **Hệ thống Học tăng cường ngoại tuyến (Offline RL) điều khiển đèn giao thông trên kiến trúc Dữ liệu lớn & Đám mây** — kiểm chứng trên mô phỏng vi mô SUMO khu vực Điện Biên Phủ (TP.HCM, 56 nút đèn / 48 nút RL), triển khai tự co giãn trên Kubernetes (**Amazon EKS**).

![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![SUMO 1.27.1](https://img.shields.io/badge/SUMO-1.27.1-2E7D32)
![Apache Spark 3.5.9](https://img.shields.io/badge/Spark-3.5.9-E25A1C?logo=apachespark&logoColor=white)
![Kafka Strimzi](https://img.shields.io/badge/Kafka-KRaft-231F20?logo=apachekafka&logoColor=white)
![PyTorch CQL](https://img.shields.io/badge/Offline_RL-Discrete_CQL-EE4C2C?logo=pytorch&logoColor=white)
![Amazon EKS 1.36](https://img.shields.io/badge/AWS_EKS-1.36-FF9900?logo=amazoneks&logoColor=white)
![Terraform & Helm](https://img.shields.io/badge/IaC-Terraform_%2B_Helm-7B42BC?logo=terraform&logoColor=white)

---

## Mục lục

- [Tổng quan & Luồng hoạt động](#1-tổng-quan--luồng-hoạt-động)
- [Kiến trúc triển khai trên AWS EKS](#2-kiến-trúc-triển-khai-trên-aws-eks)
- [Giao diện vận hành (Web UI)](#3-giao-diện-vận-hành-web-ui)
- [Kết quả thực nghiệm nổi bật](#4-kết-quả-thực-nghiệm-nổi-bật)
- [Cấu trúc thư mục](#5-cấu-trúc-thư-mục)
- [Cài đặt môi trường](#6-cài-đặt-môi-trường-một-lần)
- [Hướng dẫn chạy (Laptop · Kind · AWS EKS)](#7-hướng-dẫn-chạy)
- [Tài liệu, Quy trình & Xử lý lỗi](#8-tài-liệu-quy-trình--xử-lý-lỗi)

---

## 1. Tổng quan & Luồng hoạt động

IntelliLight tách toàn bộ hệ thống thành **ba đường độc lập** xoay quanh **S3 Data Lake** (nguồn sự thật duy nhất, truy cập thống nhất qua `fsspec` cho cả `file://`, MinIO và AWS S3) và **PostgreSQL** (metadata cho Web & bảng ghi đè an toàn), trong đó đường học và đường điều khiển chỉ gặp nhau qua **hai điểm nối trên S3**:

<p align="center">
  <img src="docs/diagrams/architecture-flow.png" alt="IntelliLight – Luồng hoạt động" width="100%">
</p>

| Khối | Vai trò & Cơ chế cốt lõi | Độ trễ |
| --- | --- | --- |
| **① Đường học (Batch)** | Mỗi thế hệ là 1 **Argo Workflow** (có khóa `mutex`): chuẩn hóa bản đồ & kịch bản (`Scenario Builder`) → chạy mô phỏng SUMO song song (`Indexed Job` trên node Spot) → **Spark `etl`** biến log thô thành bài học `gold/transitions` → **Trainer** huấn luyện **Discrete CQL** xuất `model.npz` + **FQE** trên log vận hành → **Kỳ thi** ghép cặp trên 24 kịch bản cố định (`ε = 0`) → **Spark `analytics`** kiểm tra **4 điều kiện thăng cấp** → **Promoter + Sync** cập nhật `models/current.json` và đồng bộ bảng Web. | 9,5–17 phút / thế hệ |
| **② Đường điều khiển (Online)** | **`Live Simulator`** chạy liên tục 56 đèn ở tốc độ `4×` (48 đèn ≥ 2 pha xanh do RL điều khiển), bộ điều khiển cạnh đèn (`SignalController`) giữ cứng luật an toàn (`min_green = 10 s`, `max_green = 120 s`, không cắt ngang đèn vàng). **`Policy Service`** (`POST /v1/act`) chạy stateless bằng thuần `numpy`, tự co giãn **HPA 1–8 pod**, nạp nóng `models/current.json` mỗi **10 s** (*Điểm nối 1*) và đọc `overrides` mỗi **2 s**. Quá hạn `200 ms × 3` → đèn tự về `FALLBACK` (`native`) tại biên pha xanh; `5` lần thành công liên tiếp → tự hồi về `CLOUD`. Cuối mỗi vòng ghi 5 bảng về `bronze/live/` (*Điểm nối 2*). | `< 50 ms` (hạn `200 ms`) |
| **③ Đường giám sát (Streaming)** | Chỉ bật khi cần: **`Kafka (Strimzi)`** (1 broker KRaft, giữ 24 h) nhận sự kiện từ Live và **`Replay Producer`** (phát lại `bronze/` cũ $\times 10$ với tiền tố vùng `r0-, r1-, ...`). **`Spark Structured Streaming`** gom cửa sổ 1 phút (watermark 30 s, lưu checkpoint trên S3) tính mức ùn tắc vào PostgreSQL; đèn đỏ 3 cửa sổ liên tiếp sinh cảnh báo `alerts` và được Backend **tự động ghi đè về `native` 10 phút**. | 20–31 giây |

---

## 2. Kiến trúc triển khai trên AWS EKS

Toàn bộ hạ tầng ở `us-east-1` được mô tả bằng **Terraform** (4 stack tách theo vòng đời để gỡ cụm cuối buổi không mất S3/ECR) và **Helm**, không dùng NAT Gateway (đi thẳng S3 qua **S3 Gateway Endpoint** miễn phí) và không lưu khóa tĩnh (dùng **EKS Pod Identity** với 9 IAM role tối thiểu quyền):

<p align="center">
  <img src="docs/diagrams/aws-deployment.png" alt="Kiến trúc triển khai trên AWS EKS" width="100%">
</p>

- **3 Managed Node Groups:**
  - `system` (`3–4 × t3.large` On-Demand): chạy dịch vụ thường trực (`Policy Service`, `Live Simulator`, `Backend`, `Web`, `PostgreSQL`, `Argo`, `Spark Operator`, `Spark driver`, `promote/sync`, `Prometheus/Grafana`, `Kafka`).
  - `batch` (`0–4 × c6i/c6a/c5.2xlarge` **Spot**, có taint): chạy mô phỏng SUMO song song (≤ 32 pod), `Spark executor`, `Trainer/FQE`, `Scenario Builder`, `Replay Producer`. Tự lên từ `0` khi có việc và tự về `0` khi rảnh nhờ **Cluster Autoscaler**.
  - `serving` (`0–2 × c6i.large` On-Demand): nhóm dự phòng tách riêng cho thử tải lớn.

---

## 3. Giao diện vận hành (Web UI)

Giao diện **React** (chạy trên `nginx`, proxy `/api` và `/ws` sang **Backend FastAPI** có bảo vệ HTTP Basic Auth) gồm hai màn hình chính, cập nhật thời gian thực mỗi 2 giây qua WebSocket:

<table>
  <tr>
    <td width="50%" align="center">
      <img src="experiments/m11_live/dbp/live-zoomed.jpg" alt="Màn Live – các đèn do model điều khiển" width="100%">
      <br><sub><b>Màn Live:</b> Bản đồ 56 nút đèn theo trạng thái thực tế (<code>CLOUD</code>, <code>FALLBACK</code>, <code>override</code>, <code>native</code>) và nút tắt/bật Policy Service để demo chịu lỗi.</sub>
    </td>
    <td width="50%" align="center">
      <img src="experiments/m11_live/dbp/live-override.jpg" alt="Màn Live – ghi đè một nút đèn về native" width="100%">
      <br><sub><b>Ghi đè an toàn & Giám sát ùn tắc:</b> Bấm chọn ngã tư để rút đèn về chương trình <code>native</code> có thời hạn (kèm lý do), xem màu ùn tắc & cảnh báo từ Spark Streaming.</sub>
    </td>
  </tr>
</table>

<p align="center">
  <img src="experiments/m11_live/dbp/generations.jpg" alt="Màn Thế hệ – đường cong học và điều khiển Argo Workflow" width="92%">
  <br><sub><b>Màn Thế hệ:</b> Đường cong học qua từng thế hệ, bảng kết quả kỳ thi & bốn điều kiện thăng cấp, đối chiếu FQE trên log Live với kỳ thi, cùng bảng nộp và theo dõi thời gian từng bước của Argo Workflow.</sub>
</p>

---

## 4. Kết quả thực nghiệm nổi bật

Đo thực tế qua 2 buổi chạy trên **Amazon EKS** (6 thế hệ học `g0–g5` và đầy đủ các thí nghiệm `E1–E6`, `E8`, `E8b`, `E9` — chi tiết tại [`experiments/m13_aws/dbp/report.md`](experiments/m13_aws/dbp/report.md)):

| Hạng mục | Kết quả đo được |
| --- | --- |
| **Chất lượng điều khiển (E8)** | Model `v3` được tự động thăng cấp, giảm **15,5 %** thời gian chờ trên bộ kiểm tra cuối chưa từng thấy (**−44,3 %** ở giờ cao điểm, giảm kẹt cứng từ 15 xuống 2 xe); cổng thăng cấp tự chặn `v4`, `v5` kém hơn. |
| **Hiệu năng Policy Service (E2)** | 1 bản sao phục vụ **5.000 đèn** (`1.000 req/s`, p95 **9,0 ms**, 0 % lỗi); bật HPA (lên 8 bản sao) phục vụ **20.000 đèn** (`4.000 req/s`, p95 **48,7 ms**, 0 % lỗi). |
| **Mở rộng mô phỏng & Co giãn (E1, E4)** | 32 pod song song đạt **2.114 run/giờ** (tăng tốc **13,94×** so với 1 pod). Nhóm Spot tự mở từ 0 máy trong **6,4 phút** và tự về 0 sau **5,3 phút** khi hết việc. |
| **Khả năng chịu lỗi (E5)** | • Tắt `Policy Service`: **48/48 đèn** tự chuyển về `native` sau **7,1 s**, tự hồi về `CLOUD` sau **24,1 s** khi bật lại.<br>• Tắt nóng 1 máy Spot giữa chừng: chậm thêm **59 s**, **64/64 run** hoàn tất giống hệt từng byte.<br>• Xóa driver Spark Streaming: tự khôi phục từ checkpoint S3 sau **30,1 s**, không mất và không trùng cửa sổ. |
| **Xử lý lô & Luồng Spark (E3, E9)** | Mỗi vòng học ~132 triệu dòng (1,06 GB Parquet); Spark `etl` mất **1,2–2,5 phút**, `analytics` mất **2,9–3,9 phút**. Streaming khớp tính lô **4.144/4.144** cửa sổ 1 phút (sai lệch tối đa `2,8e-17`), độ trễ p95 **30,6 s**. |
| **Chi phí đám mây (E6)** | **0,11–0,20 USD / thế hệ** (trung vị **2,51 USD / 1.000 run**); tổng hóa đơn AWS cho cả 2 buổi chạy thật trên EKS là **4,72 USD**. |

<table>
  <tr>
    <td width="50%" align="center">
      <img src="experiments/m13_aws/dbp/charts/e8.png" alt="Đường cong học E8 qua các thế hệ" width="100%">
    </td>
    <td width="50%" align="center">
      <img src="experiments/m13_aws/dbp/charts/e2.png" alt="Độ trễ p95 của Policy Service theo số đèn" width="100%">
    </td>
  </tr>
</table>

<details>
<summary><b>Xem tiến độ toàn bộ 13 cột mốc phát triển (Mốc 1 → Mốc 13)</b></summary>

<br>

| Mốc | Nội dung | Trạng thái & Báo cáo |
| --- | --- | --- |
| 1 | Repo, Makefile, khung test, bốn hợp đồng trong `packages/core` | Hoàn thành |
| 2 | Bản đồ `dbp` 56 đèn: cảm biến E2 nối chuỗi, lưu lượng xe, kiểm teleport | Hoàn thành ([báo cáo](experiments/m2_map/dbp/report.md)) |
| 3 | Một run native ghi đủ 5 bảng bronze tất định | Hoàn thành ([báo cáo](experiments/m3_run/dbp/report.md)) |
| 4 | Kiểm tra hạn mức tài khoản AWS & cụm EKS smoke | Hoàn thành ([báo cáo](experiments/m4_aws/report.md)) |
| 5 | Bộ điều khiển đèn `SignalController` và `PolicyClient` (`random`, `model` ε-greedy) | Hoàn thành |
| 6 | Spark `etl` ra `gold/transitions`, Trainer (Discrete CQL, Double DQN) ra `model.npz` | Hoàn thành |
| 7 | Vòng lặp thế hệ 0 & 1 trên máy, kỳ thi 24 kịch bản, Spark `analytics`, cổng thăng cấp | Hoàn thành ([báo cáo](experiments/m7_loop/dbp/report.md)) |
| 8 | Vòng lặp trên `kind` + Argo Workflows, Helm chart, Postgres `models`/`promotions`, `rollback` | Hoàn thành ([báo cáo](experiments/m8_kind/dbp/report.md)) |
| 9 | `Policy Service` (`POST /v1/act`) + `Live Simulator` 48 đèn & cơ chế `FALLBACK`/`CLOUD` | Hoàn thành ([báo cáo](experiments/m9_live/dbp/report.md)) |
| 10 | Triển khai đầy đủ trên Amazon EKS (Terraform 4 stack, Spot tự co giãn, Pod Identity) | Hoàn thành ([báo cáo](experiments/m10_aws/dbp/report.md)) |
| 11 | Giao diện Web (`Live`, `Thế hệ`), ghi đè tay, nối log Live vào `transitions`, FQE, thí nghiệm `E8b` | Hoàn thành ([tóm tắt](experiments/m11_live/dbp/summary.md), [E8b](experiments/e8b/dbp/report.md)) |
| 12 | Giám sát streaming: Kafka (Strimzi), Spark Structured Streaming, Replay Producer, auto-override | Hoàn thành ([báo cáo](experiments/m12_stream/dbp/report.md)) |
| 13 | Đo đạc toàn diện trên EKS: 6 thế hệ, tập kiểm tra cuối, `E1–E6`, `E8` | Hoàn thành ([báo cáo](experiments/m13_aws/dbp/report.md)) |

</details>

---

## 5. Cấu trúc thư mục

```text
IntelliLight/
├── packages/core/             # Hợp đồng dùng chung: schema Parquet/JSON, 18 đặc trưng state, reward, model.npz, fsspec, Postgres DDL
├── services/
│   ├── sim-worker/            # Scenario Builder, Simulation Worker (batch), SignalController, Live Simulator, Replay Producer
│   ├── spark-jobs/            # PySpark: etl (bronze → transitions), analytics (chấm thi), final_test, streaming (Kafka → Postgres)
│   ├── trainer/               # PyTorch Discrete CQL & Double DQN, FQE, lệnh promote / rollback / sync
│   ├── policy-service/        # FastAPI POST /v1/act (thuần numpy), nạp nóng model (10 s) & bảng overrides (2 s), /metrics
│   ├── backend/               # FastAPI REST + WebSocket /ws/live, auto-override từ alerts, gọi K8s/Argo API
│   └── web/                   # Giao diện React + Vite đóng gói trên nginx (màn Live & màn Thế hệ)
├── infra/
│   ├── helm/intellilight/     # Helm chart: Deployment, HPA, StatefulSet Postgres, Strimzi Kafka, WorkflowTemplate (generation, rollback, final-test, replay)
│   ├── terraform/             # 4 stack AWS: bootstrap (state), data (S3 + ECR + Budgets), cluster (VPC + EKS + IAM), platform (controllers + Prometheus)
│   ├── local/                 # Dựng cụm kind + MinIO và kịch bản kiểm thử trên laptop
│   ├── aws/                   # Script aws-up, aws-down, đẩy image ECR, xuất metrics Prometheus, quét tài nguyên sót
│   └── measure/               # Kịch bản đo tự động E1, E2 (k6), E3, E6
├── scenarios/dbp/             # Bản đồ Điện Biên Phủ (net.xml.gz), cấu hình lưu lượng & tỷ lệ xe TP.HCM (scenarios.toml)
├── experiments/               # Số liệu gốc, báo cáo từng mốc và biểu đồ thực nghiệm
├── report-big-data/           # Báo cáo LaTeX môn Dữ liệu lớn
├── report-cloud-computing/    # Báo cáo LaTeX môn Điện toán đám mây
└── docs/                      # Tài liệu kiến trúc, sơ đồ draw.io, nhật ký quyết định (D-001..D-051), từ điển thuật ngữ
```

---

## 6. Cài đặt môi trường (một lần)

Yêu cầu **Linux** hoặc **WSL2** (Ubuntu 22.04 / 24.04), thêm **Java 17** khi chạy Spark cục bộ (`sudo apt install -y openjdk-17-jre-headless`).

### Bước 1 — Cài `uv` (quản lý Python 3.12 và thư viện)

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

### Bước 2 — Cài đúng **SUMO 1.27.1**

> **Quan trọng:** Cả nhóm cần dùng đúng **SUMO 1.27.1** (phiên bản được ghi vào `scenario.json` để đảm bảo tuyến xe tái tạo giống hệt từng byte).

Nếu PPA còn bản `1.27.1`:

```bash
sudo add-apt-repository ppa:sumo/stable && sudo apt update
sudo apt install -y sumo sumo-tools
sumo --version          # dòng đầu phải là: Eclipse SUMO sumo 1.27.1
```

Nếu `apt` đã lên `1.28+`, cài bản chuẩn `1.27.1` từ wheel chính thức (giống hệt cách build image `sim-worker`):

```bash
mkdir -p ~/.local/sumo-1.27.1 && cd ~/.local/sumo-1.27.1
uv run --no-project --with pip pip download --no-deps --only-binary=:all: --python-version 3.12 \
  --platform manylinux2014_x86_64 eclipse-sumo==1.27.1 libsumo==1.27.1 -d wheels
unzip -q wheels/eclipse_sumo-*.whl -d . && unzip -q wheels/libsumo-*.whl -d sumo/tools
sudo apt install -y libgl1 libx11-6 libxext6 libxrender1 libexpat1
export SUMO_HOME=~/.local/sumo-1.27.1/sumo PATH=~/.local/sumo-1.27.1/sumo/bin:$PATH
sumo --version          # Eclipse SUMO sumo 1.27.1
```

### Bước 3 — Clone repo & đồng bộ thư viện

```bash
git clone git@github.com:NguyenThanhTrinh275/IntelliLight.git
cd IntelliLight
uv sync
make test && make lint
```

---

## 7. Hướng dẫn chạy

Mọi lệnh đều chạy tại thư mục gốc repo. Các target `make` tự đặt `INTELLILIGHT_LAKE_URL=file://$PWD/data` (khi gọi lẻ `uv run python -m ...` thì `export INTELLILIGHT_LAKE_URL=file://$PWD/data` trước).

### 7.1. Chạy trực tiếp trên máy (không cần Docker / Kubernetes)

```bash
# Chuẩn bị bản đồ tĩnh & kiểm tra bản đồ
make map-static                      # sinh data/static/dbp/ (detectors, dim_tls, dim_lane, bindings.json)
make map-check                       # 8 run native mức high → experiments/m2_map/dbp/report.md

# Chạy thử từng bước mô phỏng
make sim-smoke                       # test trọn vòng trên bản đồ 2 đèn (vài giây)
make run-native                      # 1 run native mức mid → data/bronze/.../g0-collect-000/
make run-random                      # 1 run random điều khiển 48 đèn → g0-collect-001

# Chạy trọn vòng học (thế hệ 0 → ETL → train CQL → thi 24 kịch bản → analytics → promote)
make loop                            # chạy tự động thế hệ 0 & 1 trên data-loop/ → experiments/m7_loop/dbp/report.md

# Xem trực quan bằng giao diện SUMO GUI
sumo-gui -n data/static/dbp/net.xml \
  -a data/static/dbp/detectors.add.xml,data/scenarios/dbp-high-hcm-r1001/vtypes.add.xml \
  -r data/scenarios/dbp-high-hcm-r1001/routes.rou.xml --delay 20

# Xem nhanh giao diện Web với dữ liệu mẫu (không cần cụm hay Postgres, mật khẩu: dev)
make ui-dev
```

### 7.2. Chạy đầy đủ trên cụm Kubernetes cục bộ (`kind`)

Cần Docker, `kind ≥ 0.33`, `kubectl`, `helm ≥ 3.14` và ~8 GB RAM trống:

```bash
make local-up                        # build 6 image, dựng cụm kind (MinIO, Argo, Spark Operator, Strimzi, Postgres, Serving, Web)
make gen G=0                         # thế hệ 0 trên Argo: static → plan-collect → collect (12 run) → etl
make gen G=1                         # thế hệ 1: train v1 → fqe → exam (48 run) → analytics → promote → sync → collect → etl

# Mở giao diện Web & lấy mật khẩu người trực
make ui                              # mở http://localhost:8088 (màn Live & màn Thế hệ)
make ui-password                     # in mật khẩu admin để chạy thế hệ, ghi đè đèn hoặc tắt/bật Policy Service

# Thử nghiệm chịu lỗi & giám sát streaming trên kind
make live-logs                       # theo dõi log JSON của Live Simulator
make live-fault                      # tắt Policy Service 120 s rồi bật lại → experiments/m9_live/dbp/report.md
make m12-stream                      # bật Kafka + Spark Streaming, phát lại ×10 vùng r0, giết driver giữa chừng
make rollback V=v1 REASON='...'      # quay lui về một model đã từng được thăng cấp

make local-down                      # xóa sạch cụm kind
```

### 7.3. Triển khai & Đo đạc trên AWS EKS

> **Lưu ý chi phí:** Cụm bắt đầu tính phí từ `make aws-up` (~0,43 USD/giờ cho cụm + máy `system`, cộng máy Spot khi chạy batch) cho tới khi `make aws-down` hoàn tất.

```bash
# 0. Kiểm tra hạn mức tài khoản & tạo hạ tầng nền (1 lần cho cả dự án)
make aws-check                       # kiểm quota vCPU On-Demand/Spot, quyền EKS/Budgets (--dry-run)
make aws-bootstrap                   # tạo bucket lưu Terraform state
make aws-data BUDGET_EMAIL=<email>   # tạo bucket S3 data lake, 6 kho ECR, cảnh báo ngân sách $50/$100/$150

# 1. Đầu mỗi buổi làm việc
make images-push                     # build 6 image (gắn tag theo commit) và đẩy lên ECR
make aws-up                          # dựng VPC, EKS, node groups, controllers, Helm chart (~20–25 phút)
# (Tùy chọn demo từ xa) mở Classic LB cổng 80 giới hạn theo IP:
# make aws-up WEB_PUBLIC=1 WEB_ALLOW="IP_CUA_BAN/32,IP_CUA_THAY/32"

# 2. Vận hành, theo dõi & chạy thí nghiệm
make ui KUBE_CONTEXT=intellilight-eks
make grafana                         # mở dashboard Grafana của cụm EKS tại http://localhost:3000
make aws-gen G=0                     # chạy 1 thế hệ trên EKS (nhóm batch Spot tự tăng rồi tự về 0)
make final-test G=5 KUBE_CONTEXT=intellilight-eks

# 3. Cuối buổi: xuất số liệu Prometheus lên S3, gỡ sạch cụm & kiểm tra tài nguyên sót
make aws-down
make aws-leftovers
```

---

## 8. Tài liệu, Quy trình & Xử lý lỗi

### Tài liệu & Báo cáo chi tiết
- [`docs/architecture-overview.md`](docs/architecture-overview.md) & [`docs/architecture.md`](docs/architecture.md): đặc tả kiến trúc chi tiết và điều kiện nghiệm thu từng mốc.
- [`docs/decisions-log.md`](docs/decisions-log.md): nhật ký các quyết định thiết kế (`D-001` → `D-051`).
- [`docs/glossary.md`](docs/glossary.md): từ điển toàn bộ tên bảng, tên cột và thuật ngữ.
- [`report-big-data/`](report-big-data/) & [`report-cloud-computing/`](report-cloud-computing/): mã nguồn LaTeX hai báo cáo môn Dữ liệu lớn và Điện toán đám mây (`make -C report-big-data pdf`).

### Quy ước phát triển
- Làm việc trên nhánh `main`; trước khi push bắt buộc `make lint` và `make test` đều xanh.
- Nếu thay đổi schema/hợp đồng trong `packages/core`, chạy `make contracts` và commit kèm các tệp golden.
- Tuyệt đối không đưa khóa AWS, mật khẩu hay token vào mã nguồn hoặc Helm values.

### Lỗi thường gặp

| Lỗi | Cách khắc phục |
| --- | --- |
| `set SUMO_HOME to a SUMO installation` | Chưa cài SUMO hoặc cài ngoài `/usr/share/sumo` → `export SUMO_HOME=...` |
| `libsumo not importable` | Bản SUMO thiếu `libsumo` hoặc `SUMO_HOME` trỏ sai; cài lại theo hướng dẫn ở [Mục 6](#6-cài-đặt-môi-trường-một-lần) |
| `set INTELLILIGHT_LAKE_URL` | Chạy qua `make`, hoặc `export INTELLILIGHT_LAKE_URL=file://$PWD/data` |
| `StaleScenario: ... rerun with --force` | `scenarios/dbp/scenarios.toml` đã đổi so với kịch bản cũ trong lake → thêm `--force` để sinh lại |
| Test báo `skipped` | Máy chưa có SUMO nên các test cần SUMO tự bỏ qua; cài SUMO 1.27.1 để chạy đủ 100 % |
| `make gen`: pod `collect` ở trạng thái `Pending` lâu | Node `batch` thiếu RAM/CPU hoặc thiếu image → kiểm bằng `kubectl -n jobs describe pod <pod>` hoặc chạy lại `make local-up` |
| `rollback records its reason in the promotions table` | Lệnh `promote --rollback` bắt buộc có PostgreSQL (`PG*`); chạy qua `make rollback` trên cụm |
