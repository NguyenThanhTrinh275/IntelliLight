# IntelliLight – hướng dẫn cho Claude

Pipeline học và triển khai model RL điều khiển đèn giao thông, kiểm chứng trên SUMO, chạy trên Kubernetes (AWS EKS).
Tài liệu kiến trúc đầy đủ: `docs/architecture.md`. Đọc mục liên quan trước khi sửa bất kỳ module nào.
Quyết định đã chốt và còn mở: `docs/decisions-log.md`. Code cũ và bài học: `docs/legacy-audit.md`.
Từ điển mọi tên biến, cột và thuật ngữ: `docs/glossary.md`.

## Bản đồ repo

- `packages/core/` – phần dùng chung: schema bronze, `features` (state, `queue_ratio`), reward, đọc ghi model, lưu trữ fsspec. Mọi dịch vụ import từ đây.
- `services/sim-worker/` – Scenario Builder, bộ điều khiển đèn, Simulation Worker, Live Simulator, Replay Producer (cần SUMO).
- `services/spark-jobs/` – `etl.py`, `analytics.py`, `streaming.py`.
- `services/trainer/` – Discrete CQL / Double DQN offline và lệnh `promote`.
- `services/policy-service/` – FastAPI `POST /v1/act`.
- `services/backend/`, `services/web/` – API cho web và giao diện.
- `infra/terraform/`, `infra/helm/`, `infra/local/` – hạ tầng; không sửa khi đang làm code ứng dụng.
- `tests/e2e/` – test trọn vòng. `experiments/` – kết quả thí nghiệm và script vẽ biểu đồ.

## Bất biến – không được phá

1. State, `queue_ratio` và reward chỉ được tính trong `packages/core`. Không viết lại công thức ở nơi khác. Spark dựng reward từ `REWARD_SPEC` và phải qua `contracts/reward_vectors.json` (D-011).
2. Worker ghi đúng vector state đã đưa vào model; Spark không tính lại state.
3. Không đổi schema bronze, `metadata.json` hay OpenAPI của Policy Service nếu không được yêu cầu rõ. Nếu phải đổi: sửa schema trong `core`, chạy `make contracts` và commit các tệp golden trong `intellilight_core/contracts/`, sửa test hợp đồng, ghi rõ trong mô tả PR.
4. Hành động trong log là `action_applied` (hành động thật sự xảy ra), không phải `action_requested`.
5. Reward của quyết định lúc t là tổng có chiết khấu của reward 5 giây tại mọi mốc lưới trong (t, t\_next], với t\_next là điểm quyết định kế tiếp (dòng `forced_reason` null) của cùng đèn (D-015, D-016). Bỏ dòng cuối mỗi run.
6. Bộ điều khiển đèn là nơi duy nhất đổi đèn. Luôn giữ min green 10 s, max green 120 s, pha vàng và đỏ toàn phần của chương trình native.
7. Mọi đường dẫn lưu trữ đi qua fsspec. Không hard-code `s3://`, tên bucket hay đường dẫn máy cá nhân.
8. Worker ghi vào thư mục của chính run và ghi `_SUCCESS` sau cùng; chạy lại chỉ ghi đè đúng thư mục đó.
9. Policy Service không đọc Kafka hay data lake; chỉ đọc `models/` và bảng `overrides`.
10. Không đưa khóa truy cập, mật khẩu hay token vào code, image hay test.

## Lệnh

- `make test` – test đơn vị và test hợp đồng (phải xanh trước khi báo xong).
- `make lint` – ruff check và format.
- `make contracts` – sinh lại các tệp golden của hợp đồng; `make test` báo đỏ nếu tệp golden cũ.
- `make sim-smoke` – chạy worker trọn vòng trên bản đồ 2 đèn trong vài giây.
- `make run-native MAP=<map>` – một run native ghi 5 bảng bronze vào lake (`g0-collect-000`).
- `make run-random MAP=<map>` – một run chính sách ngẫu nhiên mức `high` qua bộ điều khiển đèn (`g0-collect-001`, mốc 5).
- `make gen0` – manifest thế hệ 0 (nửa native, nửa random) và chạy song song trên máy; `make etl G=<g>` – Spark ra `gold/transitions` (cần Java 17); `make train G=<g> V=<vN>` – Trainer ra `models/<vN>/` (mốc 6).
- `make exam G=<g>` – thêm kỳ thi của ứng viên `v<g>` vào manifest và chạy; `make analytics G=<g>` – Spark ra các bảng gold của kỳ thi và `promotion_decision`; `make promote G=<g>` – ghi `models/current.json` nếu đạt (mốc 7, D-041).
- `make run-measure MAP=<map>` – 6 run native, sinh `experiments/m3_run/<map>/report.md`.
- `make map-static MAP=<map>` – dựng `static/<map>/` (detector, `dim_tls`, `dim_lane`, bindings) vào lake.
- `make map-check MAP=<map>` – chạy native mức `high` trên 8 kịch bản thi và sinh `experiments/m2_map/<map>/report.md`.
- `make aws-check` – kiểm tài khoản AWS chỉ đọc (mốc 4); `make aws-smoke-up` / `aws-smoke-down` tạo rồi xóa cụm EKS thử (tốn tiền, hỏi trước).
- `make loop` – chạy thế hệ 0 và 1 cỡ nhỏ trên laptop, trên lake riêng `data-loop/` dựng lại từ đầu, ra `experiments/m7_loop/<map>/report.md`.
- `make local-up` – build 6 image và dựng cụm kind `intellilight` (MinIO, Argo, Spark Operator, Strimzi, Postgres, chart `infra/helm/intellilight` gồm Policy Service và Live Simulator trong namespace `serving`, Backend và Web trong `platform`); `make local-down` xóa cụm.
- `make gen G=<n>` – chạy một thế hệ trên kind/EKS từ WorkflowTemplate `generation`, ghi thời gian từng bước vào `experiments/m8_kind/<map>/g<n>.json` (mốc 8, D-042); `make rollback V=<vN> REASON='...'` – quay lui qua WorkflowTemplate `rollback`.
- `make aws-bootstrap`, `make aws-data BUDGET_EMAIL=...` – một lần: bucket state; lake, ECR, cảnh báo ngân sách (mốc 10, D-045). Mỗi buổi trên EKS (tốn tiền, hỏi trước): `make images-push` → `make aws-up` (`WEB_PUBLIC=1` thêm load balancer cho Web, chỉ mở cho IP máy hoặc `WEB_ALLOW`, D-049) → `make aws-gen G=<g>` → `make aws-down` (xuất số liệu, xóa `platform` rồi `cluster`, kiểm tài nguyên sót); `make aws-report` ra `experiments/m10_aws/<map>/report.md`.
- `make m11-live` – trên kind: thế hệ 0, 1, chờ vòng Live của v1, thế hệ 2 (log Live vào `transitions`), 3 (FQE cạnh kỳ thi), ra `experiments/m11_live/<map>/` (mốc 11, D-046); `make e8b` – thí nghiệm E8b trên máy trong `data-e8b/` (khoảng 3 giờ, `FROM=<bước>` để chạy tiếp); `make ui` – mở Web (màn Thế hệ, Live) qua port-forward ở cổng 8088, `make ui-password` in mật khẩu người trực. `make ui-dev` – chỉ chạy Web ở cổng 5173 trên Backend dữ liệu giả (mật khẩu `dev`), không cần cụm, để sửa giao diện.
- `make m12-stream` – trên kind khi Live đang chạy: bật `streaming.enabled` (Kafka, Spark Streaming), phát lại run kẹt `g0-collect-011` ×10 thành vùng `r0`, giết driver Spark giữa chừng, đối chiếu cảnh báo với tính lô từ bronze, ra `experiments/m12_stream/<map>/report.md` (mốc 12, D-047).
- Mốc 13 (D-050), `M13_REPORT=experiments/m13_aws/<map>`: `make aws-e1` – E1, E4, E5b (chạy lại 64 run thu thập của thế hệ 0 với 32 → 1 worker, xóa một node giữa chừng); `make e2` – k6 trong cụm đánh Policy Service, HPA tắt rồi bật; `make e3` – `etl` 8 → 1 executor trên 10/50/100 % run, ghi `bench/e3/`; `make final-test G=<g>` – tập kiểm tra cuối một lần sau thế hệ cuối; `make e6` – chi phí từ node-giờ; `make plots` – biểu đồ và `summary.md`; `make grafana` – dashboard IntelliLight trên EKS. Lệnh nào cũng nhận `KUBE_CONTEXT`, và `LAKE_WRAP=infra/local/with-lake.sh` khi chạy trên kind.
- `make live-fault` – khi Live đang chạy trên kind, hạ Policy Service về 0 bản sao `DOWN` giây (mặc định 120) rồi bật lại, đo FALLBACK và hồi phục, ra `experiments/m9_live/<map>/report.md` (mốc 9, D-043); `make live-logs` – theo dõi sự kiện JSON của Live.
- `infra/local/with-lake.sh <lệnh>` – chạy lệnh trên máy với lake MinIO của cụm kind (ví dụ `INTELLILIGHT_E2E_GENERATION=1 infra/local/with-lake.sh uv run pytest tests/e2e`).

## Cách làm việc

- Mỗi phiên làm đúng một mốc trong `docs/architecture.md` (mục Cấu trúc repo và thứ tự implement).
- Trước khi code: đọc mục kiến trúc liên quan, đề xuất kế hoạch ngắn (file sẽ tạo hoặc sửa, test sẽ viết), chờ duyệt.
- Viết test trước, rồi code đến khi test xanh. Dùng các ví dụ số trong tài liệu làm test (ví dụ reward một mốc −0,27, reward bài học NEXT 600 → 615 là −0,68).
- Trước khi kết thúc: chạy `make lint`, `make test`, và tự chạy dòng "Xong khi" của mốc.
- Không thêm thư viện mới khi chưa hỏi. Không sửa file ngoài thư mục của mốc trừ khi cần và đã nói rõ.
- Gặp chỗ tài liệu mơ hồ hoặc mâu thuẫn: dừng lại và hỏi, không tự đoán.

## Quy ước code

- Python 3.12, quản lý bằng uv workspace; mỗi dịch vụ khai báo `intellilight-core` là phụ thuộc nội bộ.
- Tên import: `intellilight_core` cho `packages/core`, `intellilight_<dịch vụ>` cho mỗi dịch vụ (ví dụ `intellilight_sim_worker`). Không dùng tên trần `core`.
- Kiểu dữ liệu rõ ràng (type hints); schema bảng bằng pyarrow, cấu hình và payload bằng Pydantic.
- Hằng số (min green, max green, chu kỳ 5 s, γ…) đặt trong cấu hình của `core`, không rải trong code.
- Suy luận model bằng numpy đọc `model.npz`; không import PyTorch ở worker hay Policy Service.

## Chỗ dễ sai – kiểm tra kỹ

- Lệch một bước thời gian khi ghép `transitions` (code vẫn chạy, reward sai). Quyết định và `lane_obs` cùng lưới 5 s; `dt` luôn là bội số của 5.
- Chỉ dòng `forced_reason` null là điểm quyết định; mốc bị ép (trước min green, chạm max green) được gộp vào bước và không hỏi chính sách. Sau NEXT luôn có k = dt / 5 ≥ 3 (D-016).
- Sự kiện phát lại phải mang tiền tố vùng trên `tls_id`, `edge_id`, `lane_id`, kể cả vùng đầu tiên; nếu không, chúng trộn với sự kiện live và ghi đè tự động chạm vào đèn đang chạy live (D-033).
- Watermark của Spark chỉ tiến, còn mỗi vòng Live và mỗi lần phát lại bắt đầu lại từ giây 0: cửa sổ chạy trên đồng hồ luồng `stream_clock` (theo `run_id`), không trên `event_time` trần; Live và phát lại là hai query riêng. Phát lại lại cùng một run cần checkpoint `replay` mới (D-047).
- Ghép `lane_obs` với `dim_lane` theo (`lane_id`, `tls_id`) và chỉ lấy `role = "in"` cho reward. Một làn có thể vừa là làn ra của đèn này vừa là làn vào của đèn kế; ghép chỉ theo `lane_id` sẽ trộn hai đèn.
- Đổi pha giữa chương trình `native` và `rl` không đúng biên pha xanh. Biên pha xanh là giây cuối của pha vàng hoặc đỏ toàn phần ngay trước một pha xanh (SUMO không bao giờ cho thấy `spent` = 0 ở pha mới). Về native phải `setPhaseDuration(minDur)`, vì chương trình actuated cắt pha xanh đầu tiên; về `rl` phải `setProgram("rl")`, vì `setProgramLogic` lần hai không bật chương trình (D-043).
- Trên EKS không có khóa S3: quyền đi qua EKS Pod Identity theo service account (role trong `infra/terraform/cluster`). Thêm workload đọc ghi lake thì thêm role cùng lúc; test chart đối chiếu. s3a cần `aws-java-sdk-bundle` ≥ 1.12.797 (D-045).
- Khóa tạm của `aws configure export-credentials` chỉ được nằm trong subshell của đúng lệnh cần nó; để lọt ra script thì hết hạn giữa `terraform destroy` (D-045). Tag image truyền bằng `--set-string`.
- Mỗi vòng Live chỉ vào `transitions` của đúng một thế hệ (`gold/live_rounds/generation=<g>/rounds.json`); Trainer đọc chung 3 thế hệ gần nhất nên một vòng ở hai thế hệ là học hai lần (D-046). Bảng Postgres của web chỉ định nghĩa ở `intellilight_core.webdb`.
- Policy Service không bao giờ đọc `POLICY_MODEL_VERSION` trên EKS: biến ghim này chỉ có trong `values-kind.yaml` và test, để thử đường điều khiển khi chưa có model thắng kỳ thi (D-043).
- Bronze có cả warm-up và giai đoạn xả (D-037). `transitions` và KPI chỉ lấy khoảng đo [900, 4500) qua `in_measure_window` của core; lọc điểm quyết định sau khi lấy `lead`, để quyết định cuối khoảng vẫn có t\_next (D-038).
- Thống kê bootstrap của cổng thăng cấp và ngưỡng teleport khi giá trị gốc bằng 0. d\_i là log tỷ lệ với sàn 1 giây, bootstrap phân tầng theo mức lưu lượng (D-023).

## Ngôn ngữ
- Code, comment, docstring, commit message, tên nhánh: tiếng Anh.
- Trả lời, giải thích kế hoạch, mô tả PR: tiếng Việt.
