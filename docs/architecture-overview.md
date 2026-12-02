# IntelliLight – Kiến trúc hệ thống

**Hình 1 – Luồng hoạt động** (logic: ba đường, hai điểm nối, các bước của một thế hệ)

![Luồng hoạt động](diagrams/architecture-flow.png)

**Hình 2 – Triển khai trên AWS** (hạ tầng: Region, VPC, EKS, node group, namespace)

![Triển khai trên AWS](diagrams/aws-deployment.png)

Bản chỉnh sửa được: `diagrams/*.drawio` (mở bằng draw.io). Dựng lại: `python3 docs/diagrams/gen_flow.py`, `python3 docs/diagrams/gen_aws_deployment.py`, rồi `python3 docs/diagrams/render_drawio.py <file.drawio> <file.png>`.

## 1. Hệ thống làm gì

IntelliLight là một **pipeline học tăng cường offline** điều khiển đèn giao thông. Model học từ log mô phỏng đã qua Spark, chỉ được triển khai khi thắng một kỳ thi ghép cặp, và được phục vụ qua một dịch vụ có fallback. Toàn bộ chạy trên Kubernetes (AWS EKS, `us-east-1`) và được kiểm chứng trên SUMO 1.27.1 với bản đồ `dbp` (khu Điện Biên Phủ, TP.HCM).

Đây không phải hệ thống mang ra đường ngay. Nó là pipeline được thiết kế theo ràng buộc của triển khai thật:

- đèn không bao giờ chờ cloud,
- học từ log thay vì thử sai trên đường,
- kiểm chứng trước khi thay model.

## 2. Ba đường tách biệt, hai điểm nối

| | Điều khiển (online) | Giám sát (streaming) | Học (batch) |
| --- | --- | --- | --- |
| Trả lời | Đèn này KEEP hay NEXT ngay bây giờ? | Ngã tư nào đang kẹt phút này? | Model nào tốt hơn, tốt hơn ở đâu? |
| Độ trễ | Mili giây (hạn 200 ms) | 10–30 giây | Khoảng 15 phút mỗi thế hệ trên EKS |
| Thành phần | Policy Service, Live Simulator | Kafka, Spark Structured Streaming, Replay Producer | Argo, Simulation Worker, Spark `etl`/`analytics`, Trainer, Promoter |
| Co giãn theo | HPA 1–8 bản sao | Partition Kafka, executor Spark | Số pod Indexed Job, executor, node Spot |
| Khi hỏng | Đèn tự về chương trình gốc (native) | Kafka giữ sự kiện 24 giờ, Spark đọc tiếp checkpoint | Argo chạy lại bước hỏng, model cũ vẫn phục vụ |

Học và điều khiển chỉ nối nhau ở hai điểm, cả hai đi qua S3:

1. **Model đi xuống:** Promoter ghi `models/current.json`; Policy Service đọc lại tệp này mỗi 10 giây và nạp model mới mà không khởi động lại pod.
2. **Log đi lên:** Live Simulator ghi `bronze/live/` kèm xác suất chọn hành động; `etl` của thế hệ sau gộp vào bài học (`source = live`).

Quyết định của đèn không đi qua Kafka (Kafka là hàng đợi một chiều, không hợp hỏi–đáp mili giây). Việc học không dùng streaming (model chỉ đổi mỗi thế hệ, phải so trên cùng bộ kịch bản; lô rẻ và tái lập được).

## 3. Đường học: một thế hệ trên Argo

Mỗi thế hệ là một Workflow từ WorkflowTemplate `generation`. Các bước chạy nối tiếp, mỗi bước là một Job hoặc SparkApplication có nhãn `generation` và `step`. Template `generation`, `rollback` và `final-test` dùng chung `synchronization.mutexes`, nên mỗi lúc chỉ một thế hệ chạy.

| # | Bước | Làm gì | Chạy dưới dạng | Ghi ra |
| --- | --- | --- | --- | --- |
| 1 | `static` | Dựng bảng tĩnh của bản đồ nếu chưa có | Job | `static/dbp/` |
| 2 | `train` | Học ứng viên `v<g>` từ `transitions` của 3 thế hệ trước | Job PyTorch CPU | `models/v<g>/` |
| 3 | `fqe` | Ước lượng giá trị ứng viên trên log Live (tham khảo) | Job | `models/v<g>/fqe.json` |
| 4–5 | `plan-exam`, `exam` | 24 kịch bản cố định × (ứng viên, current, native), ε = 0 | Indexed Job | `bronze/` của kỳ thi |
| 6 | `analytics` | KPI, so sánh ghép cặp, `node_delay`, quyết định thăng cấp | SparkApplication | `gold/...` |
| 7 | `promote` | Đạt cả 4 điều kiện thì ghi `current.json` mới | Job (image `trainer`) | `models/current.json`, `models/history/` |
| 8 | `sync` | Đồng bộ bảng gold vào Postgres cho Web | Job | Postgres |
| 9–10 | `plan-collect`, `collect` | Thu thập run mới bằng model current với ε của thế hệ | Indexed Job | `bronze/` |
| 11 | `etl` | Biến log thu thập + log Live thành bài học | SparkApplication | `gold/transitions/generation=<g>/` |

- **Thế hệ 0** chỉ có `static` → `plan-collect` → `collect` → `etl`: một nửa run native, một nửa random (NEXT với xác suất 0,5).
- **Kỳ thi** có 48 run khi current là native (thế hệ 1–3), 72 run khi đã có model current (thế hệ 4–5).
- **ε thu thập** = max(0,05; 0,30 − 0,05 (g − 1)). Chưa có model current thì thu thập như thế hệ 0, vì native không nhận ε.
- **Thời gian thật trên EKS:** thế hệ 0 571 giây; thế hệ 1–5 từ 865 đến 1.000 giây (`experiments/m13_aws/dbp/g*.json`).

## 4. Mô phỏng và điều khiển đèn

### Bản đồ và nhu cầu

- `dbp` có 56 đèn, tất cả là `actuated` (đèn cảm ứng, đối thủ khó thắng). **48 đèn** có từ 2 pha xanh, do model điều khiển; 8 đèn chỉ có 1 pha xanh luôn chạy native.
- Nhu cầu tự dựng: 2.400 xe mỗi giờ, 78 % xe máy, hệ số theo từng khoảng 500 giây; ba mức `low`, `mid`, `high` = 0,6; 1,0; 1,4 lần. Xe máy đi theo làn, không bật mô hình làn con (D-044).
- Một run: 900 giây warm-up, 3.600 giây đo `[900, 4500)`, tối đa 900 giây xả (không sinh xe mới). KPI và bài học chỉ lấy khoảng đo.

### Bốn tập seed không giao nhau

| Tập | Seed | Dùng cho |
| --- | --- | --- |
| Thu thập | 1–999, mới mỗi thế hệ (100 g + i + 1) | Dữ liệu học |
| Kỳ thi | 1001–1008 × 3 mức = 24 kịch bản | Chấm mọi thế hệ |
| Kiểm tra cuối | 2001–2008 × 3 mức | Chạy đúng một lần sau thế hệ cuối |
| Live | 3001–3999 | Vòng Live, không lộ đề thi vào dữ liệu học |

Cả `route_seed` (xe nào đi đường nào) và `sumo_seed` (hành vi tài xế) giống nhau giữa các chính sách, nên chênh lệch trong một cặp chỉ do chính sách.

### Luật pha và điểm quyết định

- Hành động: **KEEP** (giữ pha xanh thêm 5 giây) hoặc **NEXT** (vàng, đỏ toàn phần, rồi pha xanh kế).
- Mọi quyết định nằm trên lưới 5 giây. Luật an toàn: min green 10 giây, max green 120 giây, giữ nguyên vàng và đỏ toàn phần của native.
- **Điểm quyết định** là mốc mà cả KEEP lẫn NEXT đều hợp lệ (`green_elapsed` ≥ 10 và `green_elapsed` + 5 ≤ 120); chỉ ở đây mới hỏi chính sách. Mốc còn lại là **mốc bị ép**: vẫn ghi log (`forced_reason`), không hỏi model, không thành bài học riêng.
- Bộ điều khiển đèn là nơi duy nhất đổi đèn, cả trong Worker lẫn Live Simulator.
- Pha xanh của native được kẹp vào [15, 120] giây, để native đổi pha ở điểm quyết định như RL (D-038).

### State và reward

- `queue_ratio` = chiều dài hàng chờ / chiều dài detector (E2, tối đa 150 m), kẹp [0, 1]. Đo theo mét nên tự đúng với xe máy.
- **State 18 chiều** = 5 đặc trưng × 3 pha + 3 đặc trưng chung. Mỗi pha: `phase_exists`, `queue_max`, `occupancy`, `speed_ratio`, `downstream_occupancy`. Pha đang xanh luôn xoay lên đầu, nên một model dùng chung cho mọi đèn.
- **Reward một mốc:** r(τ) = −trung bình theo pha của (max `queue_ratio` các làn vào của pha), nằm trong [−1, 0].
- **Reward một bài học** dài k = dt / 5 bước: R = Σ γ^(j−1) r(t + 5j), γ = 0,9. Target của Trainer là R + γ^k · Q(s\_next).
- **Ví dụ:** NEXT lúc 600 → mốc 605, 610 bị ép → quyết định kế lúc 615 (k = 3): R = −0,267 + 0,9 × (−0,25) + 0,81 × (−0,23) ≈ **−0,68**.
- State, `queue_ratio` và reward chỉ được định nghĩa trong `packages/core`; Spark dựng reward từ `REWARD_SPEC` và phải khớp `contracts/reward_vectors.json`.

## 5. Dữ liệu

Data lake trên S3 là nguồn sự thật duy nhất; mọi đường dẫn đi qua fsspec (`file://` trên laptop, MinIO trên kind, S3 trên EKS).

| Vùng | Nội dung | Ai ghi |
| --- | --- | --- |
| bronze | 5 bảng log thô: `signal_decision`, `lane_obs`, `probe`, `trip`, `run_meta` | Worker, Live Simulator (`bronze/live/`) |
| silver | Bronze đã ép kiểu, bỏ trùng, nối bảng tĩnh | Spark `etl` |
| gold | `transitions` (bài học), `run_kpi`, `policy_compare`, `node_delay`, `tls_hotspot`, `promotion_decision`, `generation_summary` | Spark |

- **Khối lượng:** một run khoảng 1 triệu dòng, 8 MB Parquet; một thế hệ 136 run khoảng 132 triệu dòng, 1,06 GB.
- **Ghi đúng một lần:** Worker xóa prefix của run, ghi tên tệp tất định, ghi `_SUCCESS` sau cùng; Indexed Job dùng `podReplacementPolicy: Failed` và `podFailurePolicy` bỏ qua Spot bị thu hồi. Spark dùng S3A magic committer và bật decommission. Chạy lại cho đúng dữ liệu cũ (RNG seed theo `sha256(run_id \0 tls_id)`).
- **Ghép bài học:** `etl` lấy điểm quyết định, `lead` sang điểm kế tiếp cùng đèn, **rồi** mới lọc khoảng đo; gán mọi mốc `lane_obs` trong (t, t\_next] cho đúng điểm quyết định bằng window, không join chéo. Ghép làn theo (`lane_id`, `tls_id`), chỉ `role = in`.
- **Postgres** (trong cụm) chỉ giữ bảng nhỏ cho Web: `models`, `promotions`, `generations`, `kpi_summary`, `live_state`, `overrides`, `live_congestion`, `alerts`. Mất Postgres thì bước `sync` dựng lại từ S3.

## 6. Học và thăng cấp

- **Trainer:** tự viết Discrete CQL bằng PyTorch (D-040), mạng 18 → 128 → 128 → 2, Huber loss + phạt CQL α = 1, Double DQN target với chiết khấu γ^k theo từng dòng; lr 1e-3, batch 512, 50.000 bước, seed = số thế hệ. Mỗi thế hệ **một ứng viên** (D-050; bỏ vòng loại 4 ứng viên của D-038).
- **Suy luận:** trọng số xuất ra `model.npz`; Worker và Policy Service chạy bằng numpy, không có PyTorch.
- **Hợp đồng model:** `metadata.json` mang chữ ký = 12 ký tự đầu sha256 của hợp đồng state; lệch chữ ký thì Policy Service trả 409.
- **Thống kê:** d\_i = ln(W\_ứng viên / W\_current) trên 24 cặp, W = thời gian chờ + thời gian chờ chèn vào mạng, sàn 1 giây. CI 95 % bằng bootstrap phân tầng 10.000 lần.

**Bốn điều kiện thăng cấp** (bản hiện hành, sau D-048 và D-051):

1. **Chờ ít hơn:** trung bình d < 0 (CI vẫn báo cáo ở `wait_ci_high`).
2. **Không bỏ sót xe:** tỷ lệ đến đích không giảm quá 2 điểm phần trăm.
3. **Không gây kẹt cứng:** tổng teleport ≤ max(1,1 × current, current + 5).
4. **Không làm tệ ngã tư:** một ô (đèn × hướng vào, ≥ 200 xe) là xấu khi vượt cả 1,2 × native lẫn native + 5 giây; tối đa 10 % số ô xấu.

Đạt cả bốn thì Promoter chép con trỏ cũ vào `models/history/` rồi ghi `current.json`. Ngoại lệ duy nhất không qua kỳ thi là `promote --rollback` về một phiên bản từng là current, bắt buộc ghi lý do vào Postgres.

## 7. Đường điều khiển

**Policy Service** (FastAPI, namespace `serving`, Deployment + HPA 1–8 bản sao theo CPU 70 %, chạy trên pool `system`):

- `POST /v1/act {tls_id, state, signature, sim_time?}` → `{action: KEEP | NEXT | NATIVE, source: model | explore | binding | override, prob, model_version}`.
- Thứ tự mỗi request: kiểm chữ ký → tra `bindings.json` → tra bảng `overrides` → chạy numpy → khám phá an toàn ε\_live = 0,05.
- Chưa có `current.json` thì mọi đèn nhận `NATIVE`. Postgres lỗi thì dùng tiếp bản `overrides` trong bộ nhớ, không chặn request.
- Chỉ đọc `models/` trên S3 và bảng `overrides`; không bao giờ đọc Kafka hay data lake (quyền IAM chặn cứng).

**Live Simulator** (một pod, cùng namespace): chạy 48 đèn `dbp` nhanh gấp k = 4 lần thời gian thật, từng vòng 4.500 giây với kịch bản mới.

- Mỗi mốc lưới gửi request của mọi đèn cùng lúc, chờ tối đa 200 ms thật.
- **Quá hạn một bước:** áp dụng hành động mặc định theo thời lượng pha native, ghi `mode = fallback`.
- **3 lỗi liên tiếp:** đèn vào FALLBACK, đổi sang chương trình native tại biên pha xanh.
- **5 lần thành công liên tiếp:** về CLOUD, đổi lại chương trình `rl` tại biên pha xanh kế.
- **Ghi đè** chỉ có một chiều: rút đèn về native. Người trực đặt hạn theo giờ thật; cảnh báo streaming tự tạo ghi đè 10 phút mô phỏng.

## 8. Đường giám sát streaming

1. Live Simulator gửi sự kiện `lane_obs`, `signal_decision` vào **Kafka** (Strimzi, 1 broker KRaft, giữ 24 giờ; topic `lane_obs` 12 partition, `probe` 12, `signal_decision` 6). **Replay Producer** phát lại bronze cũ ×10, luôn thêm tiền tố vùng (`r0-`) vào mã đèn, cạnh và làn.
2. **Spark Structured Streaming:** micro-batch 10 giây, cửa sổ 1 phút, watermark 30 giây, checkpoint trên S3. Mức ùn tắc = trung bình −r(τ) dùng lại `REWARD_SPEC`; xanh < 0,3, vàng 0,3–0,7, đỏ > 0,7. Đèn đỏ 3 cửa sổ liên tiếp sinh một cảnh báo.
3. Mỗi vòng Live bắt đầu lại từ giây 0, còn watermark chỉ tiến, nên cửa sổ chạy trên **đồng hồ luồng** = (g × 1000 + NNN) × 10.800 + `event_time`, với hai query `live` và `replay` riêng (D-047).
4. Kết quả upsert vào Postgres (`live_congestion`, `alerts`); Backend đẩy lên Web qua WebSocket và tạo ghi đè tự động. Nhờ tiền tố vùng, cảnh báo từ dữ liệu phát lại không bao giờ chạm đèn đang chạy Live.

Kafka và Spark Streaming chỉ bật khi cần (`streaming.enabled`, mặc định tắt).

## 9. Hạ tầng AWS

### Dịch vụ AWS đã dùng

| Dịch vụ | Dùng làm gì |
| --- | --- |
| Amazon EKS 1.36 | Cụm Kubernetes; add-on Pod Identity Agent, EBS CSI, metrics-server |
| Amazon EC2 (managed node group, Auto Scaling Group, Spot) | Ba pool node, bảng dưới |
| Amazon S3 | Bucket data lake (giữ lại sau mỗi buổi, `prevent_destroy`) và bucket Terraform state |
| Amazon EBS gp3 | Ổ đĩa Postgres, Prometheus, Kafka |
| Amazon ECR | 6 image: `sim-worker`, `spark-jobs`, `trainer`, `policy-service`, `backend`, `web`; giữ 5 bản mỗi kho |
| Amazon VPC | 10.40.0.0/16, 2 subnet công khai, Internet Gateway, S3 Gateway Endpoint, **không NAT Gateway** |
| Elastic Load Balancing (Classic LB) | Chỉ khi `WEB_PUBLIC=1`: mở Web cổng 80, giới hạn theo IP (D-049) |
| AWS IAM + EKS Pod Identity | 9 role theo workload, mỗi bước chỉ ghi đúng prefix S3 của mình; không có access key |
| AWS Budgets, Cost Explorer | Ngân sách $200, cảnh báo $50/$100/$150 tính trước tín dụng; chi phí theo tag `project` |

Chạy trên EKS nhưng **tự cài, không dùng dịch vụ managed**: Spark Operator (thay EMR), Kafka Strimzi (thay MSK), Postgres StatefulSet (thay RDS), Argo Workflows (thay Step Functions), Prometheus + Grafana (thay CloudWatch), Cluster Autoscaler.

### Node pool và namespace

| Pool | Máy | Số node | Chạy gì |
| --- | --- | --- | --- |
| `system` | t3.large on-demand | 3–4 | Policy Service, Live Simulator, Backend, Web, Postgres, Argo, Spark driver, giám sát, Kafka |
| `batch` | Spot c6i/c6a/c5.2xlarge, có taint | 0–4, tự về 0 sau 2 phút rảnh | Worker, Spark executor, Trainer, Replay, k6 |
| `serving` | c6i.large on-demand | 0–2 | Dành cho E2; thực tế không dùng |

Namespace: `platform` (Backend, Web, Postgres, Argo), `serving` (Policy Service, Live), `streaming` (Kafka, Spark Streaming), `jobs` (mọi bước của thế hệ), `observability` (Prometheus, Grafana).

### Terraform, Helm và vòng đời một buổi

- **Bốn stack Terraform:** `bootstrap` (bucket state, một lần), `data` (lake, ECR, Budgets; không destroy), `cluster` (VPC, EKS, node group, IAM), `platform` (Cluster Autoscaler, Argo, Spark Operator, kube-prometheus-stack, Strimzi).
- **Một Helm chart `intellilight`** cài ứng dụng, cùng chart cho kind (`values-kind.yaml`) và EKS.
- **Image** build trên laptop rồi `make images-push` đẩy lên ECR, tag theo commit. **Chưa có CI/CD** (GitHub Actions trong thiết kế bị hoãn ở D-045 và không làm).
- **Mỗi buổi:** `make aws-up` (khoảng 20 phút) → `make aws-gen G=<g>` → `make aws-down` (khoảng 20 phút): xuất số liệu Prometheus lên S3, xóa Service LoadBalancer và PVC, destroy `platform` rồi `cluster`, quét tài nguyên sót theo tag.
- Trên laptop có bản sao gần đầy đủ: cụm kind + MinIO (`make local-up`).

## 10. Giám sát và đo

- **Grafana**, dashboard `IntelliLight` (7 panel, refresh 10 giây): node theo pool, pod theo bước của thế hệ, pod chờ chỗ chạy, độ trễ Policy Service p50/p95/p99, câu trả lời mỗi giây theo nguồn, request bị từ chối, số bản sao HPA.
- **Nguồn số liệu:** Argo cho thời gian từng bước; `run_meta` cho từng run; Prometheus + kube-state-metrics cho node và pod; histogram `act_latency_seconds` cho Policy Service.
- Prometheus mất theo cụm, nên `make export-metrics` lưu số liệu của buổi vào `reports/sessions/` trên S3 trước khi destroy.
- **Web** (React + Leaflet): màn **Live** (bản đồ 56 đèn theo trạng thái CLOUD/FALLBACK/ghi đè/native, lớp ùn tắc, cảnh báo, nút tắt/bật Policy Service) và màn **Thế hệ** (đường cong học, bảng kỳ thi, nút chạy thế hệ). Thao tác thay đổi cần basic auth.

## 11. Kết quả chính (mốc 13 trên EKS)

| Thí nghiệm | Kết quả |
| --- | --- |
| E8 RL | v3 được thăng cấp ở thế hệ 3 (−16,1 % so với native); v4, v5 kém v3 nên bị cổng chặn. **Tập kiểm tra cuối: −15,5 % [−17,9; −13,2]**; `high` −44,3 %, `mid` −7,3 %, nhưng `low` **+16,7 %** |
| E1 Mở rộng mô phỏng | 32 worker nhanh gấp 13,9 lần 1 worker (2.114 so với 152 run mỗi giờ) |
| E2 Phục vụ | 1 bản sao: 5.000 đèn, p95 9,0 ms; HPA 8 bản sao: 20.000 đèn, p95 48,7 ms, 0 % lỗi |
| E3 Spark | Nhanh nhất 1,48 lần ở 4 executor; dữ liệu 64 run còn quá nhỏ để Spark phát huy |
| E4 Co giãn | Pool `batch` từ 0 node: pod đầu chạy sau 385 giây; về 0 sau 320 giây |
| E5 Chịu lỗi | 48/48 đèn vào FALLBACK sau 7,1 giây, về CLOUD sau 24,1 giây; mất 1 node Spot chỉ thêm 59 giây, 64/64 run giống hệt; giết driver Spark, chạy lại sau 30,1 giây, không mất, không trùng |
| E6 Chi phí | Hai buổi EKS tốn **$4,72**; mỗi thế hệ $0,11–0,20 |
| E8b, E9 (trên kind) | Log phục vụ lệch phân phối chưa giúp model tốt hơn v1; streaming khớp tính lô 4.144/4.144 cửa sổ, p95 đến Postgres khoảng 31 giây |

Báo cáo đầy đủ: `experiments/m13_aws/dbp/report.md`.

## 12. Điểm khác với thiết kế ban đầu

| Thiết kế ban đầu | Thực tế | Quyết định |
| --- | --- | --- |
| K = 4 ứng viên + vòng loại seed 4001–4999 | Một ứng viên CQL α = 1 mỗi thế hệ | D-050 |
| Điều kiện 1: cận trên CI 95 % < 0 | Trung bình d < 0 (v3 vẫn đạt cả luật cũ) | D-051 |
| Điều kiện 4: tối đa 1 ô vượt 1,2 × native | Ô xấu phải vượt cả 1,2 × lẫn +5 giây; tối đa 10 % số ô | D-048 |
| Web qua ALB, HTTPS, chứng chỉ ACM | Classic LB cổng 80, giới hạn IP; không có AWS Load Balancer Controller | D-049 |
| GitHub Actions build và đẩy image | `make images-push` từ laptop; không có CI/CD | D-045 |
| Policy Service trên pool `serving` trong E2 | Chạy trên `system` cả buổi | D-050 |
| Có thể dùng d3rlpy | Tự viết CQL bằng PyTorch (92 dòng) | D-040 |
| Ba buổi EKS, khoảng $15–25 | Hai buổi, $4,72 | D-050 |
| E7 (lưu trữ), DuckDB trong E3 | Bỏ | D-050 |

## 13. Giới hạn cần nói thẳng

- Dữ liệu là mô phỏng; nhu cầu xe tự dựng, chưa hiệu chỉnh bằng số đếm thật (D-044).
- v3 tốt hơn native ở giờ đông nhưng **kém hơn ở giờ vắng** (`low` +16,7 %); chưa thay được native mọi khung giờ.
- Model không tiến đều theo thế hệ (v4, v5 kém v3); cổng thăng cấp là thứ giữ chất lượng.
- Hai luật thăng cấp được nới sau khi đã thấy kết quả v1 (D-048, D-051).
- Spark chưa cần thiết ở quy mô một thế hệ hiện tại (E3); nó cần khi dữ liệu nhân lên nhiều vùng, nhiều thế hệ.
- Quy mô thành phố của Policy Service đo bằng k6 giả lập; E2 chạy trên t3.large dùng chung, mỗi ô đo một lần.
- Khoảng tin cậy với 8 seed mỗi mức hơi hẹp hơn thật.

## 14. Tra cứu tiếp

- Thiết kế chi tiết từng thành phần: `docs/architecture.md`.
- Lý do và lịch sử từng quyết định: `docs/decisions-log.md` (D-001..D-051).
- Tên biến, cột, thuật ngữ: `docs/glossary.md`.
- Hợp đồng dạng mã: `packages/core/src/intellilight_core/contracts/`.
