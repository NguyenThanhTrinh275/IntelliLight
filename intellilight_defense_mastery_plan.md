# Kế Hoạch Nắm Bắt 100% Dự Án IntelliLight Để Tự Tin Vấn Đáp

> [!IMPORTANT]
> Tài liệu này được biên soạn **trực tiếp từ toàn bộ mã nguồn, cấu hình Terraform/Helm, báo cáo thí nghiệm thực tế (M2–M13) và nhật ký quyết định (D-001..D-051)** của dự án (đã bỏ qua thư mục `docs/diagram`). Nếu bạn đi hết 7 giai đoạn và vượt qua các checklist kiểm tra ở cuối mỗi phần, bạn sẽ nắm **100% từ dòng code đến từng con số hiển thị trên Web AWS và AWS Console**.

---

## Tổng Quan Lộ Trình 7 Giai Đoạn

```mermaid
flowchart LR
    P1["GĐ 1: Bức tranh tổng thể<br/>3 đường & 10 bất biến"] --> P2["GĐ 2: SUMO, Bản đồ dbp<br/>Thời gian, State & Reward"]
    P2 --> P3["GĐ 3: Data Lake, Spark,<br/>Trainer CQL & Cổng thăng cấp"]
    P3 --> P4["GĐ 4: Đường điều khiển Online<br/>& Đường Streaming"]
    P4 --> P5["GĐ 5: Bảng TẤT CẢ Thời gian chạy,<br/>Thời gian chờ & Kết quả đo"]
    P5 --> P6["GĐ 6: Làm chủ 100% Web AWS<br/>(Web App, Grafana, Argo, AWS Console)"]
    P6 --> P7["GĐ 7: Luyện 25+ Câu Hỏi Xoáy<br/>& Thử nghiệm không tốn tiền"]
```

| Giai đoạn | Trọng tâm | Thời lượng học gợi ý | Nguồn gốc trong repo |
| :--- | :--- | :--- | :--- |
| **GĐ 1** | Tư duy kiến trúc, 3 đường, 2 điểm nối, 10 bất biến | 45 phút | [architecture.md](file:///home/trinhnguyen/Project/IntelliLight/docs/architecture.md), [CLAUDE.md](file:///home/trinhnguyen/Project/IntelliLight/CLAUDE.md) |
| **GĐ 2** | Bản đồ `dbp`, lưới 5s, điểm quyết định/bị ép, State 18 chiều, Reward | 60 phút | [glossary.md](file:///home/trinhnguyen/Project/IntelliLight/docs/glossary.md), [config.py](file:///home/trinhnguyen/Project/IntelliLight/packages/core/src/intellilight_core/config.py), [m2_map/report.md](file:///home/trinhnguyen/Project/IntelliLight/experiments/m2_map/dbp/report.md) |
| **GĐ 3** | Bronze/Silver/Gold, Spark `etl` & `analytics`, CQL/FQE, 4 điều kiện thăng cấp | 90 phút | [qlearning.py](file:///home/trinhnguyen/Project/IntelliLight/services/trainer/src/intellilight_trainer/qlearning.py), [workflow-generation.yaml](file:///home/trinhnguyen/Project/IntelliLight/infra/helm/intellilight/templates/workflow-generation.yaml) |
| **GĐ 4** | Policy Service, Live Simulator, FALLBACK, Kafka + Spark Streaming | 60 phút | [m9_live/report.md](file:///home/trinhnguyen/Project/IntelliLight/experiments/m9_live/dbp/report.md), [m12_stream/report.md](file:///home/trinhnguyen/Project/IntelliLight/experiments/m12_stream/dbp/report.md) |
| **GĐ 5** | Toàn bộ bảng số liệu: Thời gian chạy, Thời gian chờ, Kết quả E1–E9, Chi phí | 60 phút | [m13_aws/report.md](file:///home/trinhnguyen/Project/IntelliLight/experiments/m13_aws/dbp/report.md), [final_test/report.md](file:///home/trinhnguyen/Project/IntelliLight/experiments/m13_aws/dbp/final_test/report.md), [e8b/report.md](file:///home/trinhnguyen/Project/IntelliLight/experiments/e8b/dbp/report.md) |
| **GĐ 6** | Giải mã TỪNG PIXEL trên Web App, Grafana, Argo UI & AWS Console | 60 phút | [LivePage.tsx](file:///home/trinhnguyen/Project/IntelliLight/services/web/src/LivePage.tsx), [GenerationsPage.tsx](file:///home/trinhnguyen/Project/IntelliLight/services/web/src/GenerationsPage.tsx), [intellilight.json](file:///home/trinhnguyen/Project/IntelliLight/infra/helm/intellilight/dashboards/intellilight.json), [cluster/main.tf](file:///home/trinhnguyen/Project/IntelliLight/infra/terraform/cluster/main.tf) |
| **GĐ 7** | Phản biện các điểm yếu thật & Thực hành vấn đáp thử | 60 phút | [decisions-log.md](file:///home/trinhnguyen/Project/IntelliLight/docs/decisions-log.md) (D-001..D-051) |

---

## Giai Đoạn 1: Bức Tranh Tổng Thể, 3 Đường Tách Biệt & 10 Bất Biến

### 1.1. Định vị câu mở đầu khi thầy hỏi "Dự án này làm cái gì?"
- **Tên & mục tiêu:** IntelliLight là một **pipeline học tăng cường ngoại tuyến (Offline RL) và triển khai model điều khiển đèn giao thông**, kiểm chứng trên mô phỏng **SUMO 1.27.1** (bản đồ khu vực Điện Biên Phủ – TP.HCM, mã `dbp`), chạy trên **Kubernetes (AWS EKS)**.
- **Dùng chung cho 2 môn:** Cloud Computing & Big Data (cùng một thầy chấm).
- **Định vị trung thực (rất quan trọng khi vấn đáp):** Đây **không** phải hệ thống mang ra ngã tư thật ngay ngày mai. Đây là kiến trúc pipeline được thiết kế theo **đúng ràng buộc triển khai thực tế**: (1) đèn không bao giờ đứng chờ cloud, (2) model học từ log qua Big Data thay vì thử sai trên đường, (3) model mới chỉ được triển khai khi kiểm chứng ghép cặp chứng minh tốt hơn.

### 1.2. Ba ý cốt lõi & Ba đường tách biệt

```mermaid
flowchart TB
    subgraph BATCH["Đường 1: HỌC (Batch - hàng phút/giờ)"]
        SB["Scenario Builder"] --> SW["Simulation Worker (Indexed Job)"]
        SW -->|5 bảng Parquet| S3B[("S3 Data Lake<br/>bronze / silver / gold / models")]
        S3B --> ETL["Spark ETL"]
        ETL -->|gold.transitions| TR["Trainer (Discrete CQL / FQE)"]
        TR -->|model.npz| EXAM["Kỳ thi (48–72 run)"]
        EXAM --> ANA["Spark Analytics"]
        ANA -->|promotion_decision| PRO["Promoter"]
        PRO -->|1. Model đi xuống: models/current.json| S3B
    end

    subgraph ONLINE["Đường 2: ĐIỀU KHIỂN (Online - mili giây)"]
        S3B -.->|Reload mỗi 10s| PS["Policy Service (FastAPI + numpy)"]
        LS["Live Simulator (48 đèn, k=4)"] <-->|POST /v1/act < 200ms| PS
        LS -->|2. Log đi lên: bronze/live/| S3B
        PG[("PostgreSQL<br/>overrides, web tables")] -.->|Reload mỗi 2s| PS
    end

    subgraph STREAM["Đường 3: GIÁM SÁT (Streaming - giây/phút)"]
        LS -->|lane_obs, signal_decision| KF["Kafka (Strimzi, 3 topics)"]
        RP["Replay Producer (x10, tiền tố r0-)"] -->|replayed=true| KF
        KF --> SS["Spark Structured Streaming (1m window)"]
        SS -->|live_congestion, alerts| PG
        PG --> BE["Backend API (FastAPI + WS 2s)"]
        BE --> WEB["Web App (React + Leaflet)"]
        BE -->|Auto-override 600s sim / Manual override| PG
    end
```

| Tiêu chí | Đường Điều Khiển (Online) | Đường Giám Sát (Streaming) | Đường Học (Batch) |
| :--- | :--- | :--- | :--- |
| **Trả lời câu hỏi** | Đèn này `KEEP` hay `NEXT` ngay lúc này? | Ngã tư nào đang kẹt cứng phút này? | Model nào tốt hơn, tốt hơn ở đâu? |
| **Độ trễ mục tiêu** | Mili giây (`< 200 ms`, thực tế p95 ~2–9 ms) | Vài giây đến 1 phút (p95 tới Postgres ~30.6 s) | ~14–17 phút / thế hệ trên EKS |
| **Thành phần** | Policy Service, Live Simulator | Kafka (Strimzi), Spark Streaming, Replay Producer | Argo Workflows, Worker, Spark `etl`/`analytics`, Trainer, Promoter |
| **Co giãn theo** | HPA (1–8 bản sao theo CPU 70%) | Số partition Kafka (12/12/6), số executor Spark | Indexed Job (tối đa 32 pod), Spark executor, Spot Pool `batch` |
| **Khi hỏng** | Đèn tự về `FALLBACK` → chạy `native`, tự hồi phục | Kafka giữ sự kiện 24h, Spark đọc tiếp từ checkpoint S3 | Argo chạy lại bước hỏng, model cũ vẫn phục vụ bình thường |

- **Hai điểm nối duy nhất giữa Học và Điều khiển:**
  1. **Đi xuống:** Promoter ghi `models/current.json` → Policy Service tự đọc lại mỗi **10 giây** và nạp nóng vào RAM (không restart pod).
  2. **Đi lên:** Live Simulator ghi `bronze/live/<table>/date=<d>/run_id=<r>/` (có cột `prob` của khám phá $\varepsilon_{\text{live}} = 0.05$) → Spark `etl` thế hệ sau gom vào `gold/transitions` (`source = "live"`).

### 1.3. Mười bất biến không được phá ([CLAUDE.md](file:///home/trinhnguyen/Project/IntelliLight/CLAUDE.md))
Hãy học thuộc để trả lời các câu hỏi về thiết kế sạch và chống lệch dữ liệu:
1. **Single Source of Truth cho công thức:** State, `queue_ratio`, và Reward chỉ định nghĩa duy nhất trong `packages/core`. Spark dựng công thức từ `REWARD_SPEC` và phải qua test golden `contracts/reward_vectors.json`.
2. **Không tính lại state:** Worker ghi đúng vector `obs` đã đưa vào model; Spark không bao giờ tính lại state.
3. **Contract-first:** 5 tệp golden trong `packages/core/src/intellilight_core/contracts/`: `bronze_schema.json`, `gold_schema.json`, `event_schema.json`, `model_metadata.schema.json`, `policy_service.openapi.json`, `reward_vectors.json`.
4. **Học từ hành động thực tế:** Log ghi `action_applied` (cái xảy ra thật), không học từ `action_requested`.
5. **Reward gộp đủ mọi mốc lưới:** Reward của quyết định lúc $t$ là tổng chiết khấu của mọi mốc 5s trong $(t, t_{\text{next}}]$.
6. **An toàn tuyệt đối tại tủ đèn:** Chỉ bộ điều khiển đèn mới được đổi đèn; luôn giữ `min_green = 10s`, `max_green = 120s`, giữ nguyên pha vàng và đỏ toàn phần của `native`.
7. **Không hard-code lưu trữ:** Mọi I/O đi qua `fsspec` (`INTELLILIGHT_LAKE_URL`: `file://` trên máy, `s3://` với MinIO trên kind hoặc S3 trên AWS).
8. **Idempotent / Ghi đúng một lần:** Worker xóa sạch prefix run (`reset_dir`), ghi tên file tất định (`part-00000.parquet`), ghi `_SUCCESS` sau cùng.
9. **Cách ly Policy Service:** Policy Service **chỉ** đọc `models/` trong S3 (khóa cứng bằng IAM Pod Identity) và bảng `overrides` trong Postgres; không bao giờ chạm Kafka hay data lake.
10. **Không lộ bí mật:** Mật khẩu Postgres, mật khẩu Web (`backend-credentials`), khóa MinIO đều sinh ngẫu nhiên trong Kubernetes Secret; trên EKS dùng **EKS Pod Identity**, không có AWS Access Key trong code/image.

> **Checklist đạt GĐ 1:** Bạn có thể vẽ tay sơ đồ 3 đường, chỉ ra 2 điểm nối, và giải thích ngay tại sao quyết định đèn **không đi qua Kafka** và việc học **không dùng Streaming**.

---

## Giai Đoạn 2: Thế Giới SUMO, Bản Đồ `dbp`, Thời Gian Mô Phỏng, State & Reward

### 2.1. Bản đồ `dbp` (khu vực Điện Biên Phủ, TP.HCM)
- **Tổng số đèn (`dim_tls`):** **56 đèn**, **100% là loại `actuated`** (đèn cảm ứng tự kéo dài pha xanh theo xe — đối thủ khó thắng hơn đèn cố định `static` rất nhiều!).
  - **48 đèn** có $\ge 2$ pha xanh (46 đèn 2 pha, 2 đèn 3 pha) $\Rightarrow$ $P_{\max} = 3$, do **model RL điều khiển**.
  - **8 đèn** chỉ có 1 pha xanh $\Rightarrow$ luôn gán `native` trong `bindings.json` (không có lựa chọn `KEEP`/`NEXT`), chỉ ghi `lane_obs`, không ghi `signal_decision`, không vào `transitions` (D-005, D-037).
- **Làn & Detector E2 (`dim_lane`):**
  - **245 làn vào** (`role = "in"`), **248 làn ra** (`role = "out"`), tổng **427 detector E2** (dùng chung khi làn ra của đèn trước trùng đoạn phủ với làn vào của đèn sau).
  - Detector E2 nối nhiều làn ngược dòng (với làn vào) hoặc xuôi dòng (với làn ra) tối đa **150 m** (chọn hướng đi thẳng `dir = s` khi gặp chỗ nhập làn), tính cả chiều dài làn nội bộ bên trong nút giao (D-019, D-037).
  - Sau tối ưu, chỉ còn **7/245 làn vào < 50 m** (6 làn thuộc đèn 1 pha trên Nam Kỳ Khởi Nghĩa luôn chạy native; 1 làn trên vòng xoay Lê Duẩn – Phạm Ngọc Thạch bị vòng lặp).
- **Lưu lượng & Cơ cấu xe (`scenarios/dbp/scenarios.toml`, D-036):**
  - Cơ cấu `hcm`: **78% xe máy** (`motorcycle`), **18% ô tô** (`passenger`), **2% xe buýt** (`bus`), **2% xe tải** (`truck`). Xe máy đi theo làn (không bật sublane `--lateral-resolution` vì chậm hơn 1,6×, D-044).
  - Hồ sơ gốc: **2.400 xe/giờ** $\times$ 9 hệ số theo từng khung 500s của `[0, 4500)`: `(0.6, 0.75, 0.9, 1.0, 1.0, 0.95, 0.85, 0.75, 0.65)`. Xuất phát chủ yếu ở rìa bản đồ (`--fringe-factor 10`, dài tối thiểu 300 m).
  - 3 mức lưu lượng: `low` = **0.6×** (~1.491 xe/run), `mid` = **1.0×** (~2.486 xe/run), `high` = **1.4×** (~3.481 xe/run). Tại sao dừng ở 2.400? Vì 2.700 xe/giờ đã vượt ngưỡng 1% teleport, 3.000 xe/giờ kẹt cứng toàn mạng!
  - Mức thứ 4 (`shifted`, chỉ dùng ở E8b): hệ số 1.0× nhưng giờ cao điểm lệch trễ 30 phút (1800 s) và hướng chính tăng 50% xe (D-032).

### 2.2. Hai loại Seed & Bốn tập Seed tách biệt (chống rò rỉ đề thi)
- **`route_seed`**: quyết định xe nào sinh ra lúc nào, đi tuyến nào (`randomTrips.py` + `duarouter`).
- **`sumo_seed`**: quyết định hành vi ngẫu nhiên của tài xế khi lái. So sánh ghép cặp chỉ công bằng khi cả 2 seed giống hệt nhau.
- **4 tập seed không bao giờ giao nhau:**
  1. **Thu thập (`collect`)**: `1–999` (thế hệ $g$, run $i$ dùng seed $100g + i + 1$, xoay vòng `low`/`mid`/`high`).
  2. **Kỳ thi (`eval`)**: `1001–1008` $\times$ 3 mức = **24 kịch bản cố định** (dùng lại mỗi thế hệ để chấm điểm).
  3. **Tập kiểm tra cuối (`test`)**: `2001–2008` $\times$ 3 mức = **24 kịch bản sạch** (chạy **đúng 1 lần** sau thế hệ cuối để lấy số báo cáo không bị overfitting theo tập thi).
  4. **Live (`live`)**: `3001–3999` (để log Live không bao giờ làm lộ đề thi vào tập huấn luyện, D-022).

### 2.3. Cấu trúc Thời gian của 1 Run & Quy ước Lưới 5 giây
```text
0 ───────── 900 ──────────────────────────────── 4500 ─────────── ≤ 5400 (giây mô phỏng)
│  Warm-up  │          Cửa sổ đo (3600s)         │  Giai đoạn xả (tối đa 900s)  │
│ không tính│ KPI & transitions chỉ lấy xe/quyết │ không sinh xe mới; dừng sớm  │
│ KPI/học   │ định trong [900, 4500)             │ khi mạng trống; vẫn đếm      │
│           │                                    │ teleport & t_next/reward     │
```
- **Tại sao phải có giai đoạn xả (cooldown tối đa 900s) và bật `--write-unfinished`, `--write-undeparted` (D-018)?**
  - Nếu cắt cụt lúc 4500s và chỉ tính xe đã đến đích, chính sách làm kẹt xe sẽ giữ lại những xe chờ lâu nhất → trung bình chờ trông thấp giả tạo!
  - Công thức thời gian chờ KPI: $W = \text{waiting\_time} + \text{depart\_delay}$ (tính cả xe chưa chen được vào mạng).
- **Lưới quyết định (`decision_period_s = 5s`):**
  - Mọi `signal_decision` và `lane_obs` đều ở `sim_time` chia hết cho 5 (`lane_obs` tại $t$ tổng hợp khoảng $(t-5, t]$).
  - **Luật an toàn:** `min_green = 10s`, `max_green = 120s`.
  - **Điểm quyết định** (`forced_reason = null`): khi `green_elapsed >= 10` **và** `green_elapsed + 5 <= 120` (cả `KEEP` và `NEXT` đều hợp lệ → hỏi chính sách).
  - **Mốc bị ép** (`forced_reason = "min_green"` hoặc `"max_green"`): không hỏi model, tự áp dụng hành động duy nhất hợp lệ, `prob = 1.0`, vẫn ghi log để gộp reward, **không** thành bài học riêng (D-016).
  - **Tại sao `native` bị kẹp `[15, 120]s` (D-038)?** Ban đầu 48/106 pha xanh `dbp` có `minDur` = 5s hoặc 7s nên `native` đổi pha ở mốc bị ép (<10s), làm 75% lần đổi pha của `native` rơi vào mốc bị ép. Kẹp `minDur >= 15s` (= `min_green + 5`) đảm bảo mọi lần đổi pha của `native` đều rơi vào điểm quyết định và chịu cùng luật công bằng với RL!
  - **Sau `NEXT`, $dt \ge 15\text{s}$ ($k \ge 3$):** Ví dụ `NEXT` lúc $t = 600$ → vàng 3s + đỏ toàn phần 1s → pha mới xanh lúc 604 → mốc 605 (`green_elapsed=1`, bị ép), mốc 610 (`green_elapsed=6`, bị ép) → mốc 615 (`green_elapsed=11`, điểm quyết định kế tiếp) $\Rightarrow dt = 15\text{s}, k = 3$.

### 2.4. Vector State (18 chiều) & Reward 2 Tầng
- **`queue_ratio`** = $\text{clip}(\text{jam\_length\_m} / \text{detector\_len\_m},\; 0,\; 1)$. Đo theo **mét** thay vì đếm số xe nên tự động xử lý đúng xe máy (ngắn hơn ô tô) mà không cần hệ số PCU.
- **Vector State (`obs`)** dài $5 \times P_{\max} + 3 = 5 \times 3 + 3 = \mathbf{18}$ số:
  - **Xoay pha `current_first`:** Pha đang xanh **luôn đặt ở ô 0 (vị trí 0–4)**, pha kế tiếp ở ô 1 (5–9), pha thứ 3 ở ô 2 (10–14, điền 0 nếu đèn chỉ có 2 pha). Nhờ vậy 1 model dùng chung được cho tất cả 48 đèn!
  - **5 đặc trưng mỗi pha:** `phase_exists` (0/1), `queue_max` (max `queue_ratio` làn vào), `occupancy` (TB occupancy/100 làn vào), `speed_ratio` (TB tốc độ / tốc độ tối đa; làn trống = 1.0), `downstream_occupancy` (TB occupancy/100 của **làn ra** — biết phía sau đang tắc để không xả vô ích, D-007).
  - **3 đặc trưng chung:** `green_elapsed / 120`, `past_min_green` (luôn = 1 ở điểm quyết định, giữ để không phá contract), `n_green_phases / P_max`.
- **Chữ ký model (`signature`):** 12 ký tự hex đầu của `sha256` JSON chuẩn tắc hợp đồng state (KHÔNG hash `version`, `generation`, `algo` để client không bị lỗi 409 khi Policy Service reload model mới, D-009).
- **Reward 2 tầng (D-015):**
  - Tầng 1 tại mỗi mốc 5s $\tau$:
    $$r(\tau) = -\frac{1}{|P|} \sum_{p \in P} \max_{l \in \text{lanes}_{\text{in}}(p)} \text{queue\_ratio}_l(\tau) \in [-1, 0]$$
    *(Càng gần 0 càng tốt!)*
  - Tầng 2 cho bài học dài $k = dt / 5$ bước ($\gamma = 0.9$):
    $$R_t = \sum_{j=1}^{k} \gamma^{j-1} \, r(t + 5j)$$
  - **Ví dụ số kinh điển trong đề:** `NEXT` lúc 600 → $t_{\text{next}} = 615$ ($k=3$). Nếu $r(605)=-0.267,\; r(610)=-0.25,\; r(615)=-0.23$ thì $R_{600} = -0.267 + 0.9(-0.25) + 0.81(-0.23) = \mathbf{-0.678 \approx -0.68}$.
  - **Tại sao phải cộng đủ $k$ mốc?** Nếu chỉ lấy $r(t_{\text{next}})$, lệnh `NEXT` dài 15s chỉ bị phạt 1 lần nên trông "rẻ" hơn `KEEP` → model sẽ đảo pha liên tục!

> **Checklist đạt GĐ 2:** Bạn tính nhẩm được ví dụ $R_{600} = -0.68$, giải thích được 18 chiều state, tại sao có `downstream_occupancy`, tại sao cần cooldown 900s và 4 tập seed.

---

## Giai Đoạn 3: Data Lake, Spark Batch, Trainer (Discrete CQL / FQE) & Cổng Thăng Cấp

### 3.1. Kiến trúc Medallion (Bronze – Silver – Gold) & Cơ chế Ghi Đúng Một Lần
- **5 bảng Bronze** (1 run native `dbp` ≈ **972 nghìn dòng**, **8.0 MB Parquet**; 1 thế hệ 136 run ≈ **132 triệu dòng**, **1.06 GB**):
  1. `signal_decision` (~35k dòng/run): quyết định từng đèn mỗi 5s (`obs`, `action_requested`, `action_applied`, `prob`, `mode`, `forced_reason`, `rejected_reason`, `model_version`, `applied_sim_time`).
  2. `lane_obs` (~477k dòng/run — lớn nhất): số đo E2 theo `(lane_id, tls_id)` cả `in` và `out` mỗi 5s. *Lưu ý cực dễ sai:* phải join theo cả `(lane_id, tls_id)` và chỉ lấy `role = "in"` cho reward vì 1 làn có thể vừa là làn ra của đèn trước vừa là làn vào của đèn sau!
  3. `probe` (~458k dòng/run, ghi từ giây 900): vị trí từng xe mỗi 1s (từ `--fcd-output` CSV vì SUMO 1.27.1 crash khi ghi Parquet), dùng tính `node_delay`.
  4. `trip` (~2.5k dòng/run): kết quả từng chuyến (từ `--tripinfo-output` XML), gồm cả xe chưa xong (`finished = false`) và xe chưa vào mạng (`depart = null`, có `depart_delay`).
  5. `run_meta` (1 dòng/run): siêu dữ liệu run (`generation`, `stage`, `policy`, `n_teleports`, `sim_speed`, `pod`, `started_at`, `finished_at`).
- **Chống dữ liệu trùng / hỏng khi Spot bị thu hồi (D-014, D-029):**
  - Worker: xóa sạch prefix run (`reset_dir`) → ghi tên file tất định (`part-00000.parquet`) → ghi `_SUCCESS` cuối cùng.
  - Kubernetes Indexed Job: `podReplacementPolicy: Failed` (chờ pod cũ chết hẳn mới tạo pod mới tránh ghi đè chéo) + `podFailurePolicy` bỏ qua `DisruptionTarget` (Spot bị đòi lại không bị tính vào `backoffLimit`).
  - Spark: dùng **S3A Magic Committer** (tránh `rename` chậm và không nguyên tử trên S3), ghi đè cứng thư mục `generation=<g>/`, bật `spark.decommission.enabled = true` để di chuyển shuffle block khi Spot executor sắp bị thu hồi.

### 3.2. Spark `etl` → `gold/transitions` & Trainer ([qlearning.py](file:///home/trinhnguyen/Project/IntelliLight/services/trainer/src/intellilight_trainer/qlearning.py))
- **Spark `etl`:**
  - Lọc điểm quyết định (`forced_reason IS NULL`), dùng `Window.partitionBy("run_id", "tls_id").orderBy("sim_time")` lấy `lead(obs)` và `lead(sim_time)` **trước** rồi mới lọc `sim_time ∈ [900, 4500)` (để quyết định gần giây 4500 vẫn có `t_next` nằm trong giai đoạn xả).
  - Gán mỗi mốc `lane_obs` vào đúng điểm quyết định gần nhất trước nó bằng `F.last("t_mark", ignorenulls=True)` → tránh join Đề-các khổng lồ!
  - Đọc thêm các vòng Live đã hoàn tất chưa được lấy ở `bronze/live/`, ghi danh sách đã lấy vào `gold/live_rounds/generation=<g>/rounds.json` để không học trùng một vòng Live ở hai thế hệ (D-046).
- **Trainer (PyTorch CPU, tự viết ~92 dòng trong `qlearning.py`, không dùng `d3rlpy` — D-040):**
  - **Đầu vào:** `gold/transitions` của **3 thế hệ thu thập gần nhất** (`train_generations = 3`). Không bao giờ đọc log kỳ thi!
  - **Kiến trúc mạng:** MLP `18 → 128 (ReLU) → 128 (ReLU) → 2` (~19.200 tham số).
  - **Thuật toán Discrete CQL + Double DQN với chiết khấu theo từng dòng $\gamma^k$:**
    - Target Double DQN (lấy hành động tốt nhất từ mạng `online`, đánh giá giá trị từ mạng `target` để chống overestimate):
      $$y = R_t + \gamma^{k} \, Q_{\text{target}}\!\Big(s_{\text{next}},\; \arg\max_{a} Q_{\text{online}}(s_{\text{next}}, a)\Big)$$
    - Loss: Huber Loss (`SmoothL1Loss`) + Số hạng phạt bảo thủ CQL ($\alpha = 1.0$) kéo giá trị $Q$ của các hành động hiếm trong dữ liệu xuống:
      $$\mathcal{L} = \text{Huber}\big(Q(s, a_{\text{data}}),\; y\big) + \alpha \cdot \mathbb{E}\Big[\operatorname{logsumexp}_{a} Q(s, a) - Q(s, a_{\text{data}})\Big]$$
  - **Siêu tham số cố định (`config.py`):** Adam `lr = 1e-3`, `batch_size = 512`, `gradient_steps = 50.000`, `target_update_steps = 1.000`, khởi tạo lại từ đầu mỗi thế hệ theo `seed = generation` để tái lập 100%.
  - **Suy luận cực nhẹ:** Xuất trọng số ra `model.npz` (`W0, b0, W1, b1, W2, b2` float32). Worker và Policy Service chạy thuần **numpy** (3 phép nhân ma trận, **14 µs / request**), không cài PyTorch → image nhẹ, pod lên nhanh.
- **FQE (Fitted Q Evaluation, D-024, D-046):**
  - Chạy ngay sau `train`, trước kỳ thi. Học hàm $Q$ của chính sách tham lam $\pi(s)$ của ứng viên trên **bài học `live`**, ra một con số `fqe_value` (đơn vị reward chiết khấu), ghi `models/v<g>/fqe.json` để đặt cạnh `discounted_return` thực nghiệm trong kỳ thi (tham khảo độ khớp, không thay thế kỳ thi).

### 3.3. Spark `analytics`, Thống kê Ghép Cặp & 4 Điều Kiện Thăng Cấp
- **Thứ tự đúng của 1 thế hệ $g \ge 1$ trong Argo (`workflow-generation.yaml`):**
  1. `static` (dựng `static/dbp/` nếu chưa có)
  2. `train` (học `v<g>` từ 3 thế hệ trước)
  3. `fqe` (ước lượng ngoài chính sách trên log Live)
  4. `plan-exam` → `exam` (thi ghép cặp trên 24 kịch bản cố định: 48 run nếu `current == native`, **72 run** nếu đã có model `current` như ở g4, g5)
  5. `analytics` (tính 6 bảng gold: `run_kpi`, `policy_compare`, `node_delay`, `tls_hotspot`, `ope_compare`, `promotion_decision`, `generation_summary`)
  6. `promote` (kiểm 4 điều kiện; đạt thì backup `current.json` cũ sang `models/history/` rồi ghi `current.json` mới + ghi Postgres `models`, `promotions`)
  7. `sync` (đồng bộ bảng gold vào Postgres cho Web hiển thị)
  8. `plan-collect` → `collect` (thu thập 16–64 run bằng model `current` mới với $\varepsilon = \max(0.05,\; 0.30 - 0.05(g-1))$; nếu chưa có model nào thăng cấp thì thu thập cặp `native` + `random` như g0!)
  9. `etl` (biến log mới thu + log Live thành `gold/transitions/generation=<g>/`)
  - *Chú ý:* Thế hệ 0 chỉ chạy: `static` → `plan-collect` → `collect` → `etl`. Toàn bộ WorkflowTemplate `generation` và `rollback` dùng chung **`synchronization.mutexes: [generation]`** để không bao giờ có 2 thế hệ chạy đè lên nhau.
- **Thống kê ghép cặp (D-023):**
  - Với mỗi kịch bản $i \in \{1..24\}$: $d_i = \ln\!\big(\max(W_i^{\text{cand}}, 1) / \max(W_i^{\text{curr}}, 1)\big)$.
  - % thay đổi báo cáo = $e^{\bar{d}} - 1$ (âm là chờ ít hơn!).
  - Khoảng tin cậy 95%: **bootstrap phân tầng 10.000 lần** (lấy lại đúng 8 seed trong mỗi mức `low`/`mid`/`high` để giữ cơ cấu 3 mức).
- **4 Điều kiện thăng cấp (và lịch sử nới lỏng — CỰC QUAN TRỌNG KHI VẤN ĐÁP):**
  1. **Chờ ít hơn:** $\bar{d} < 0$ (nới ở **D-051** từ "cận trên CI 95% < 0"; *nhưng lưu ý:* **v3 trên EKS có cận trên CI = -0.118 nên đạt cả luật cũ lẫn luật mới!**).
  2. **Không bỏ sót xe:** Tỷ lệ đến đích trung bình không giảm quá **2 điểm phần trăm**.
  3. **Không gây kẹt cứng:** Tổng teleport 24 run $\le \max(1.1 \times \text{TP}_{\text{curr}},\; \text{TP}_{\text{curr}} + 5)$.
  4. **Không làm tệ ngã tư cục bộ (`node_delay`):** Xét các ô `(đèn × hướng vào)` có $\ge 200$ xe ở cả 2 chính sách. Một ô bị coi là **xấu** nếu độ trễ trung vị của ứng viên vượt **cả 1.2× `native` lẫn `native` + 5 giây**; cho phép tối đa **10%** số ô được chấm là xấu (nới ở **D-048** từ luật cũ "≤ 1 ô vượt 1.2× native" vì nhiều ô native chỉ trễ 3s nên 1.2× là 3.6s quá nhạy).

> **Checklist đạt GĐ 3:** Bạn đọc được công thức CQL trong `qlearning.py`, giải thích được thứ tự 11 bước thực tế của thế hệ $g \ge 1$ trên Argo, phân biệt `exam` 48 run vs 72 run, và nói rõ 4 điều kiện thăng cấp cùng lý do nới D-048/D-051.

---

## Giai Đoạn 4: Đường Điều Khiển Online & Đường Giám Sát Streaming

### 4.1. Policy Service (`services/policy-service`) & Live Simulator (`services/sim-worker/live`)
- **API `POST /v1/act`:**
  - Input: `{tls_id, state (18 float), signature, sim_time (tùy chọn)}`.
  - Output: `{action: KEEP|NEXT|NATIVE, source: model|explore|binding|override, prob, model_version}`.
  - Lỗi chuẩn: sai chữ ký → `409 signature_mismatch`; sai chiều state → `422 bad_state_dim`.
  - Thứ tự kiểm tra mỗi request: (1) check `signature` → (2) tra `bindings.json` (đèn 1 pha / chưa có `current.json` → `NATIVE`, `binding`) → (3) tra cache `overrides` (còn hạn `until` hoặc `until_sim_time` → `NATIVE`, `override`) → (4) chạy numpy `model.npz` → (5) với xác suất $\varepsilon_{\text{live}} = 0.05$ đổi sang hành động kia (`source = "explore"`, `prob = 0.05`; ngược lại `source = "model"`, `prob = 0.95`).
  - **Không bao giờ block request khi Postgres lỗi:** Cache `overrides` trong RAM (reload mỗi 2s), nếu Postgres sập thì dùng tiếp bản cũ và tăng metric `overrides_stale_seconds` (D-026). Reload `models/current.json` mỗi 10s.
- **Live Simulator (namespace `serving`, 48 đèn `dbp`, $k = 4$ — nhanh gấp 4 lần thời gian thật):**
  - Tại mỗi mốc lưới 5s, gửi song song request của tất cả đèn đang ở điểm quyết định, chờ tối đa **200 ms thật** ($\le 0.8\text{s}$ mô phỏng ở $k=4$, ghi thời điểm áp dụng thật vào `applied_sim_time`). Trước khi bắt đầu vòng, gửi tối đa 5 đợt warm-up (state toàn 0) để mở kết nối HTTP tránh vào FALLBACK oan (D-043).
  - **Chịu lỗi (3 cấp độ):**
    - *Quá hạn 1 bước:* Đèn đang ở `rl` không thể chuyển `native` giữa pha → tự áp dụng hành động mặc định (`KEEP` nếu `green_elapsed < native_duration`, ngược lại `NEXT`), ghi `mode = "fallback"`.
    - *3 lỗi liên tiếp:* Đèn chuyển trạng thái **`FALLBACK`** → chờ đến **biên pha xanh** (giây cuối của pha vàng/đỏ toàn phần trước pha xanh mới) rồi đổi `setProgram("native")` + `setPhaseDuration(minDur)` (tránh lỗi actuated cắt pha xanh đầu tiên!).
    - *Hồi phục:* Trong `FALLBACK` vẫn gửi request thăm dò ở điểm quyết định; đạt **5 lần thành công liên tiếp** → về **`CLOUD`** → đổi `setProgram("rl")` tại biên pha xanh kế tiếp.
  - **Ghi đè (`override`):** Chỉ có **1 chiều duy nhất: rút đèn về `native`**, không ai được gửi lệnh bật xanh/đỏ tùy ý! Ghi đè tay đặt hạn theo giờ thật (`until`), ghi đè tự động đặt hạn theo giây mô phỏng (`until_sim_time`) để không bị kéo dài gấp $k$ lần!

### 4.2. Đường Giám Sát Streaming (Mốc 12 — D-033, D-047)
- **Kiến trúc:** Kafka 1 broker KRaft (Strimzi, lưu giữ 24h) với 3 topic: `lane_obs` (12 partitions, key `tls_id`), `probe` (12 partitions, key `edge_id`), `signal_decision` (6 partitions, key `tls_id`).
- **Xử lý bằng Spark Structured Streaming (`streaming.py`):**
  - Micro-batch mỗi **10 giây**, cửa sổ sự kiện **1 phút (60s)**, **watermark 30 giây**, checkpoint lưu trên S3 (`checkpoints/streaming/<query>/`).
  - **Bài toán hóc búa "Watermark chỉ tiến nhưng mỗi vòng Live bắt đầu lại từ giây 0" (D-047):**
    - Giải pháp: tạo **đồng hồ luồng** `stream_clock = (g * 1000 + NNN) * 10800 + event_time` (10.800s > 5.400s của 1 run và chia hết cho 60) và tách thành **2 query độc lập**: `live` (`replayed = false`) và `replay` (`replayed = true`), mỗi query 1 watermark và 1 checkpoint riêng!
  - **Mức ùn tắc:** Dùng lại đúng `REWARD_SPEC` = trung bình $-r(\tau)$ trong cửa sổ 1 phút. Phân màu: **Xanh** `< 0.3`, **Vàng** `0.3–0.7`, **Đỏ** `> 0.7`.
  - **Cảnh báo & Ghi đè tự động:** Khi một đèn có **3 cửa sổ Đỏ liên tiếp** → sinh **1 cảnh báo** duy nhất trong đợt kẹt đó (đỏ tiếp không spam thêm). Backend quét mỗi 2s, chuyển cảnh báo thành dòng `overrides` trong **1 câu SQL atomic** với `until_sim_time` = cuối cửa sổ thứ 3 + **600 giây mô phỏng (10 phút mô phỏng)**.
  - **Chống lẫn Replay với Live:** Replay Producer **luôn gắn tiền tố vùng** (`r0-`, `r1-`, ...) vào `tls_id`, `edge_id`, `lane_id`. Do đó cảnh báo từ dữ liệu phát lại chỉ tạo override cho `r0-<tls_id>`, **không bao giờ chạm vào đèn thật đang chạy Live**! Web chỉ cắt tiền tố `r0-` lúc vẽ lên bản đồ.

---

## Giai Đoạn 5: Toàn Bộ Bảng Số Liệu — Thời Gian Chạy, Thời Gian Chờ & Kết Quả Thực Tế

> [!TIP]
> Đây là phần **ăn điểm cao nhất khi vấn đáp**. Hãy thuộc các con số chủ chốt (in đậm) và hiểu **tại sao** nó ra con số đó!

### 5.1. Tổng Hợp THỜI GIAN CHẠY (Wall-Clock Runtime)

#### A. Hạ tầng AWS EKS (Dựng / Gỡ cụm)
| Lệnh | Buổi M10 (26/10) | Buổi 1 M13 (28/10) | Buổi 2 M13 (04/11) | Làm gì trong khoảng đó? |
| :--- | :---: | :---: | :---: | :--- |
| **`make aws-up`** | 1.944 s (~32p)* | **1.160 s (~19.3 phút)** | **1.355 s (~22.6 phút)** | Terraform `cluster` (VPC, EKS, 3 node `t3.large`, add-ons) → `platform` (Argo, Spark Op, Prometheus/Grafana, CA, Strimzi) → Helm `intellilight` + rollout Postgres/Policy Service |
| **`make aws-down`** | 1.096 s (~18.3p) | **1.321 s (~22.0 phút)** | **1.295 s (~21.6 phút)** | (0) Chờ `batch`/`serving` về 0 → (1) Xuất metrics Prometheus lên S3 → (2) Xóa Workflow/LB/Helm/PVC chờ hết PV → (3) Destroy `platform` rồi `cluster` → (4) `leftovers.py` |

*\*Buổi M10 mất thêm vài phút do sửa lỗi Helm `--set` biến tag commit toàn số `8344753` thành kiểu int.*

#### B. Chi Tiết Từng Bước Của Cả 6 Thế Hệ Trên AWS EKS (Mốc 13) + Tập Kiểm Tra Cuối
| Bước Argo | G0 (`64 collect`) | G1 (`48 exam, 16 col`) | G2 (`48 exam, 16 col`) | **G3 (`48 exam` — v3 ĐẠT)** | G4 (`72 exam, 16 col`) | G5 (`72 exam, 16 col`) | Ghi chú vì sao nhanh/chậm |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| `static` | 164 s* | 73 s* | 63 s* | 4 s | 5 s | 5 s | *Khi pool `batch` đang 0 node phải chờ CA kéo node Spot + pull image; khi node ấm chỉ 4–5 s! |
| `train` | – | 143 s | 144 s | **136 s** | 127 s | 123 s | Discrete CQL 50.000 bước trên 4 vCPU Spot (~2–2.4 phút) |
| `fqe` | – | 6 s* | 105 s | **102 s** | 105 s | 101 s | *G1 chưa có log Live nên bỏ qua (6s); từ G2 chạy FQE (~1.7 phút) |
| `plan-exam` | – | 68 s* | 7 s | **5 s** | 6 s | 6 s | *G1 dựng mới 24 kịch bản thi vào S3 (68s); từ G2 tái sử dụng (5–7s) |
| `exam` | – | 109 s (48 run) | 122 s (48 run) | **114 s (48 run)** | 143 s (72 run) | 139 s (72 run) | G4–G5 có **72 run** (vì thi cả ứng viên + v3 current + native) |
| `analytics` | – | 199 s | 218 s | **174 s** | 224 s | 234 s | Spark tính 6 bảng gold (`node_delay` trên `probe` nặng nhất!) |
| `promote` | – | 33 s | 38 s | **9 s** | 7 s | 7 s | Ghi `current.json` + Postgres `models`/`promotions` |
| `sync` | – | 9 s | 10 s | **10 s** | 8 s | 8 s | Đồng bộ bảng gold sang Postgres cho Web |
| `plan-collect` | 72 s | 30 s | 30 s | **49 s** | 50 s | 52 s | Sinh 16 kịch bản thu thập mới mỗi thế hệ (seed mới) |
| `collect` | 153 s (64 run) | 98 s (16 run) | 89 s (16 run) | **89 s (16 run)** | 88 s (16 run) | 83 s (16 run) | Indexed Job song song tối đa 32 pod trên Spot |
| `etl` | 148 s | 83 s | 73 s | **75 s** | 74 s | 73 s | Spark ghép `gold/transitions` từ run collect + Live |
| **TỔNG THỜI GIAN** | **571 s (~9.5p)** | **963 s (~16.1p)** | **1.000 s (~16.7p)** | **865 s (~14.4p)** | **917 s (~15.3p)** | **921 s (~15.4p)** | **Chi phí mỗi thế hệ: \$0.11 – \$0.20!** |

- **`final-test` (E8, 48 run: v3 vs native trên seed 2001–2008):** Tổng **344 giây (~5.7 phút)** = `plan-test` (70s) + `test` (116s) + `report` (124s).
- **So sánh chạy trên Laptop / kind (miễn phí):**
  - 1 run SUMO đơn lẻ trên 1 lõi CPU (M3): `low` **7.6s** (xả 255s sim), `mid` **9.8s** (xả 235s sim), `high` **14.5–16.6s** (xả 445–600s sim), trung bình **11.2s/run** (~328–678× tốc độ thật). Bật làn con xe máy (`--lateral-resolution 0.8`) chậm thành **23.0s** (chậm hơn 1.6×).
  - `make loop` (G0 12 run + G1 48 run trên laptop): **~6 phút** (Trainer 167s, analytics 30s).
  - kind + Argo (M8): `make gen G=0` **105s**, `make gen G=1` **378s** (~6.3 phút).
  - 1 vòng Live 4500s + xả ở tốc độ $k=4$: **~20 phút thật**.
  - Các kịch bản dài trên máy/kind: `make m12-stream` (~25 phút), `make m11-live` (~1.5 giờ), `make e8b` (~3 giờ, 160 run thi).

---

### 5.2. Tổng Hợp THỜI GIAN CHỜ ĐỢI (Giao thông, API, Chịu lỗi, Autoscale)

#### A. Thời gian chờ giao thông ($W = \text{waiting\_time} + \text{depart\_delay}$) — Kết quả E8
**1. Hành trình 5 thế hệ trên EKS (kỳ thi 24 kịch bản seed 1001–1008):**

| Thế hệ | Ứng viên | So với `native` [CI 95%] | So với `v3` | Thăng cấp? | Lý do chính xác |
| :---: | :---: | :---: | :---: | :---: | :--- |
| 1 | `v1` | −2.4% [−7.3; +1.9] | – | ✗ Không | Trượt ĐK1 luật cũ: cận trên CI = `+0.019` (ở `low` +20.3%, `mid` −3.6%, `high` −20.0%) |
| 2 | `v2` | +0.5% [−3.8; +5.1] | – | ✗ Không | Trượt ĐK1 (chờ nhiều hơn `native`) và ĐK4 (13 ô nút xấu) |
| **3** | **`v3`** | **−16.1% [−20.4; −11.1]** | – | **✓ CÓ** | **Đạt cả 4 điều kiện** (thậm chí đạt cả luật cũ CI trên −0.118!). Phục vụ Live (`g0-live-008`: 21.341 quyết định) |
| 4 | `v4` | −13.2% [−17.0; −9.2] | +3.4% | ✗ Không | Trượt ĐK1: chờ nhiều hơn `v3` → **Cổng thăng cấp bảo vệ `v3`!** |
| 5 | `v5` | −9.8% [−14.1; −4.1] | +7.5% | ✗ Không | Trượt ĐK1: chờ nhiều hơn `v3` → **Cổng thăng cấp bảo vệ `v3`!** |

**2. Tập kiểm tra cuối sạch 100% (`final_test`, 24 kịch bản seed 2001–2008, chạy 1 lần duy nhất):**

| Mức lưu lượng | `v3` so với `native` [CI 95%] | Chờ TB `v3` / `native` (giây) | Thời gian đi `v3` / `native` (giây) | Đến đích | Teleport `v3` / `native` |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **Tất cả (24 cặp)** | **−15.5% [−17.9; −13.2]** | **51.0 s** / 68.4 s | **177.1 s** / 200.1 s | 100% / 100% | **2** / 15 |
| `low` (8 cặp) | **+16.7%** [+13.6; +20.2] | **40.4 s** / 34.6 s | 158.5 s / 150.0 s | 100% / 100% | 0 / 0 |
| `mid` (8 cặp) | **−7.3%** [−10.8; −4.3] | **43.0 s** / 46.5 s | 165.2 s / 169.9 s | 100% / 100% | 0 / 0 |
| `high` (8 cặp) | **−44.3%** [−48.1; −40.5] | **69.6 s** / 124.0 s | 207.5 s / 280.6 s | 100% / 100% | **2** / 15 |

> [!NOTE]
> **Insight cực đắt giá để nói với thầy:** `v3` giảm tới **44.3%** thời gian chờ giờ cao điểm (`high`: 69.6s vs 124.0s) và giảm teleport từ 15 xuống 2, nhưng ở giờ vắng (`low`) lại chậm hơn `native` **+16.7%** (+5.8 giây: 40.4s vs 34.6s) vì ở lưu lượng thấp hàng chờ nhỏ nên RL có xu hướng `KEEP` nhiều hơn một chút so với đèn actuated nhường pha nhanh. Do đó kết luận trung thực là **chưa thể thay `native` 24/24 ở mọi khung giờ** (giờ vắng nên để `native` hoặc cải tiến reward/state).

#### B. Thời gian chờ trong Phục vụ, Chịu lỗi, Streaming & Co giãn Hạ tầng (E1–E6, E8b, E9)
| Hạng mục / Thí nghiệm | Chỉ số đo được | Ý nghĩa cần giải thích |
| :--- | :--- | :--- |
| **E1: Mở rộng mô phỏng (64 run)** | 1 worker: **1.519 s** (152 run/h)<br/>2w: 749 s ($S=2.03$)<br/>4w: 396 s ($S=3.84$, 96%)<br/>8w: 223 s ($S=6.81$, 85%)<br/>16w: 137 s ($S=11.09$, 69%)<br/>**32w: 109 s** (2.114 run/h, **$S=13.94$**, 44%) | Hiệu suất giảm ở 32 worker vì giới hạn 4 node Spot $\times$ 8 vCPU = 32 vCPU (khớp trần quota Spot) + overhead lập lịch pod & kéo image + thời gian run nặng nhất (`high`) quyết định tail latency. |
| **E2: Hiệu năng Policy Service (k6)** | **HPA tắt (1 pod):**<br/>• 100 đèn (20 req/s): p95 **2.0 ms**, 0% lỗi<br/>• 1.000 đèn (200 req/s): p95 **2.0 ms**, 0% lỗi<br/>• **5.000 đèn (1.000 req/s): p95 9.0 ms**, 0% lỗi<br/>• 10.000 đèn (2.000 req/s): p95 **1.804 ms**, **23.4% lỗi**<br/>• 20.000 đèn (4.000 req/s): p95 **2.000 ms**, **81.1% lỗi**<br/>**HPA bật (tối đa 8 pod):**<br/>• 10.000 đèn: p95 **12.7 ms**, 0% lỗi (8 pod)<br/>• **20.000 đèn (4.000 req/s): p95 48.7 ms**, **0% lỗi** (8 pod) | 1 bản sao gánh tới **5.000 đèn** nhờ suy luận thuần numpy (~14 µs). HPA đưa lên 8 bản sao chịu **20.000 đèn** dưới ngưỡng 50 ms.<br/>*Lưu ý ô 100 đèn HPA bật có 39.2% lỗi:* **KHÔNG** phải lỗi do 100 đèn! Do script chuyển thẳng từ mức quá tải 20.000 đèn (1 pod) sang mà không chờ pod hồi phục (mất ~47s trong 120s). |
| **E3: Mở rộng Spark `etl` (64 run)** | 10% (7 run): 36 → 34 → 41 → 38 s<br/>50% (32 run): 57 → 48 → 50 → 52 s<br/>100% (64 run): **82 s (1 exec) → 62 s (2) → 55 s (4, speedup 1.48×) → 59 s (8, 1.39×)** | 64 run (~512 MB Parquet) còn nhỏ nên overhead khởi động/shuffle của Spark chiếm phần lớn; thêm từ 4 lên 8 executor không nhanh hơn. Phải nói thẳng điều này! |
| **E4: Co giãn tự động Spot (`batch`)** | Từ 0 node → pod đầu chạy: **385 s (~6.4 phút)**<br/>Từ lúc xong → về 0 node: **320 s (~5.3 phút)** | Cluster Autoscaler đã chỉnh `scale-down-unneeded-time = 2m` (thay vì mặc định 10m) để tiết kiệm tiền Spot; cộng thời gian terminate node ≈ 5.3 phút. |
| **E5a: Chịu lỗi Policy Service (M9, $k=4$)** | Tắt 120s → đèn đầu FALLBACK: **3.4 s**, 48/48 đèn FALLBACK: **7.1 s**, tất cả chạy `native`: **12.2 s**.<br/>Bật lại → trung vị về CLOUD: **20.4 s**, tất cả về CLOUD: **24.1 s**, tất cả về `rl`: **26.3 s**. | Cần 3 điểm quyết định lỗi để vào FALLBACK, 5 điểm thành công để về CLOUD; chuyển chương trình chỉ tại biên pha xanh nên trễ thêm tối đa 1 pha. (Bấm nút trên Web M11: 9s vào FALLBACK, 37s về CLOUD do tính cả thời gian khởi động pod). |
| **E5b: Mất 1 node Spot giữa 16 worker** | Tắt EC2 1 node giữa chừng: **196 s** vs trung vị **137 s** (**+59 s**). **64/64 run xong**, ETag 4 bảng bronze giống hệt 100%. | Nhờ `podReplacementPolicy: Failed`, `podFailurePolicy` bỏ qua `DisruptionTarget`, `reset_dir` + `_SUCCESS`, và RNG tất định theo `sha256(run_id\0tls_id)`. |
| **E5c & E9: Streaming (M12, phát lại ×10)** | Độ trễ chốt cửa sổ → Postgres: **p50 = 21.2 s**, **p95 = 30.6 s**.<br/>Giết driver Spark giữa chừng: tự khởi động lại sau **30.1 s**, đọc tiếp checkpoint.<br/>Khớp tính lô: **4.144/4.144 cửa sổ** (sai số ≤ $2.8 \times 10^{-17}$), **2/2 cảnh báo** (`r0-411926212` phút 44 → override tới 3300s; `r0-411925942` phút 61 → override tới 4320s), **0 đèn live bị chạm**. | Chứng minh xử lý thời gian thực có watermark, checkpoint chống mất/trùng, và cách ly vùng phát lại tuyệt đối khỏi Live. |
| **E6: Chi phí AWS** | Buổi 1 (28/10): ước tính \$1.68, hóa đơn **\$2.04** (tag 24%)<br/>Buổi 2 (04/11): ước tính \$2.36, hóa đơn **\$2.68** (tag **95%**)<br/>**Tổng 2 buổi: \$4.72** (kế hoạch dự kiến \$15–25!)<br/>Mỗi thế hệ: **\$0.11 – \$0.20**; trung vị **\$2.51 / 1.000 run**.<br/>Ước tính phục vụ 1.000 đèn/tháng: **~\$135/tháng** (1 node `c6i.large` + EKS control plane). | Nền cụm EKS tiêu chuẩn tốn ~**\$0.43/giờ** (\$0.10 control plane + 3–4 `t3.large` ~\$0.083/h/node). Sửa tag ASG `propagate_at_launch` nâng độ phủ Cost Explorer từ 24% lên 95%. |
| **E8b: Lệch phân phối `shifted` (160 run)** | Học từ 16 vòng "thành phố" `shifted` (184.856 bài học Live):<br/>• Trên `shifted` vs `v1`: (a) chỉ sim −0.6%, (b) sim+city +2.6%, (c) chỉ city +0.1% → không ai vượt `v1`.<br/>• Trên kịch bản thường: (c) chỉ city tốt hơn `v1` **−2.6%** (−14.0% vs native).<br/>• FQE (−0.115..−0.120) vs kỳ thi (−0.092..−0.097) lệch < 0.005, xếp hạng khác nhau (1/3 khớp). | **Kết quả âm có giá trị khoa học:** Với $\varepsilon_{\text{live}} = 0.05$ và chỉ 8 vòng, độ đa dạng hành động của log phục vụ chưa đủ giúp model thích nghi phân phối mới; ngoài đời cần thêm khám phá hoặc mô phỏng hiệu chỉnh. |

---

## Giai Đoạn 6: Làm Chủ 100% Mọi Thứ Hiển Thị Trên Web AWS

Khi thầy mở trình duyệt hoặc yêu cầu bạn chia sẻ màn hình AWS, có **4 giao diện web** có thể xuất hiện. Bạn phải giải thích được **từng nút bấm, từng màu sắc, từng cột số liệu, và dữ liệu đó đi từ đâu lên tới trình duyệt!**

### 6.1. Giao diện 1: IntelliLight Web App (công khai qua `WEB_PUBLIC=1` trên AWS hoặc `make ui`)
- **Cách mở trên AWS:** `make aws-up WEB_PUBLIC=1 WEB_ALLOW=<IP_nhóm>,<IP_thầy>` tạo Service `web-public` kiểu **Classic Load Balancer (cổng 80)** chỉ mở cho danh sách CIDR cho phép (D-049).
- **Xác thực:** Đọc dữ liệu công khai; mọi hành động thay đổi (Chạy thế hệ, Ghi đè, Tắt/Bật Policy Service) yêu cầu **HTTP Basic Auth** (`admin` + mật khẩu ngẫu nhiên từ Secret `backend-credentials`, lấy bằng `make ui-password`). Trình duyệt lưu vào `sessionStorage` của tab hiện tại (không lưu `localStorage`).
- **Luồng dữ liệu:** Nginx phục vụ React SPA → gọi FastAPI Backend (`/api/*` và WebSocket `/ws/live` đẩy dữ liệu mỗi **2 giây**) → Backend đọc bảng Postgres (`live_state`, `overrides`, `live_congestion`, `alerts`, `generations`, `kpi_summary`), đọc `static/dbp/net.xml` từ S3 (đổi tọa độ UTM sang kinh/vĩ độ bằng công thức Snyder trong `geo.py`), và gọi Kubernetes API (tạo Argo Workflow, đọc/scale Deployment `policy-service`).

#### A. Màn hình `Live` ([LivePage.tsx](file:///home/trinhnguyen/Project/IntelliLight/services/web/src/LivePage.tsx))
1. **Bản đồ OpenStreetMap (Leaflet):** Vẽ toàn bộ đường/làn màu xám và **56 vòng tròn đại diện 56 đèn giao thông** khu vực Điện Biên Phủ.
2. **Dòng trạng thái trên cùng:** `Vòng <run_id> · giây <sim_time>` (ví dụ `Vòng g3-live-000 · giây 1240`) — biết ngay Live đang chạy vòng thứ mấy, ở giây mô phỏng nào của chu kỳ `[0, 4500+cooldown]`.
3. **Tab 1 — `Điều khiển` (Control Layer):**
   - **4 màu sắc (phải nhớ nằm lòng):**
     - 🟢 **Xanh lá (`#16a34a`) — CLOUD:** Model RL đang điều khiển (`link = cloud`, `program = rl`, `mode = model`). Trên `dbp` bình thường có **48 đèn**.
     - 🟠 **Cam (`#ea580c`) — FALLBACK:** Mất kết nối Policy Service 3 lần liên tiếp (`link = fallback`), đèn đang chạy chế độ dự phòng/native.
     - 🟣 **Tím (`#7c3aed`) — Ghi đè về native:** Có dòng trong bảng `overrides` hoặc `mode = override`.
     - ⚪ **Xám (`#6b7280`) — Native:** Không do model điều khiển (**8 đèn 1 pha xanh** trên `dbp`, hoặc tất cả 56 đèn nếu chưa có `current.json`).
   - **Kích thước vòng tròn:** `radius = 5 + 15 * queue_ratio` $\Rightarrow$ **Vòng tròn càng to = hàng chờ ở ngã tư đó càng dài!**
   - **Hover (Tooltip):** Hiện `tls_id · link · program · mode · hàng chờ XX %`.
   - **Click vào 1 đèn:** Mở panel `Đèn <tls_id>` ở cột phải → hiện link/program/mode/model_version + Form **Ghi đè về native** (bắt buộc nhập **Lý do**, chọn **Phút** từ 1–1440 → `POST /api/overrides`).
4. **Tab 2 — `Ùn tắc (streaming)` (Congestion Layer):**
   - **Dropdown `Nguồn`:** Chọn `Live` hoặc từng vùng phát lại (`Phát lại vùng r0`, ...). Web tự gọi `splitRegion()` cắt tiền tố `r0-` để vẽ dữ liệu phát lại lên đúng vị trí đèn trên bản đồ.
   - **3 màu mức ùn tắc** (cửa sổ 1 phút mô phỏng vừa chốt từ bảng `live_congestion`):
     - 🟢 **Xanh (`< 0.3`):** Thông thoáng.
     - 🟡 **Vàng (`0.3 – 0.7`):** Đông.
     - 🔴 **Đỏ (`> 0.7`):** Kẹt (đỏ 3 phút liên tiếp sẽ sinh cảnh báo).
     - ⬜ **Xám nhạt:** Chưa có cửa sổ nào đóng.
   - **Hover:** Hiện `tls_id · nguồn · mức ùn tắc X.XX · phút Y`.
5. **Khu `Cảnh báo kẹt cứng`:** Hiện 10 cảnh báo mới nhất từ bảng `alerts` (`tls_id`, `phát lại`/`live`, `run_id`, phút mô phỏng của cửa sổ đỏ thứ 3, mức ùn tắc, trạng thái `đã ghi đè tự động` hay `chờ ghi đè`).
6. **Khu `Ghi đè đang có`:** Hiện mọi override còn hạn từ bảng `overrides`: `tls_id · lý do · tới <giờ thật hoặc giây mô phỏng>` + nút **`Gỡ`** (`DELETE /api/overrides/<tls_id>`).
7. **Khu `Demo chịu lỗi`:** Hiện số bản sao `Policy Service` hiện tại + 2 nút:
   - **`Tắt Policy Service`**: gọi `POST /api/serving {replicas: 0}` → quan sát 48 đèn xanh lá chuyển dần sang cam (`FALLBACK`) rồi chương trình về `native` trong ~7–12s!
   - **`Bật lại`**: gọi `POST /api/serving {replicas: 1}` → quan sát sau khi pod chạy lại, các đèn tự động chuyển từ cam về xanh lá (`CLOUD`) và `rl` trong ~24–37s!

#### B. Màn hình `Thế hệ` ([GenerationsPage.tsx](file:///home/trinhnguyen/Project/IntelliLight/services/web/src/GenerationsPage.tsx), tự refresh mỗi 10s)
1. **Biểu đồ `Đường cong học` (Recharts LineChart):**
   - Trục X: số thế hệ (`1, 2, 3, 4, 5`).
   - Trục Y: `% thay đổi thời gian chờ` của **model đang phục vụ sau thế hệ đó** so với `native`. Đường nét ngang ở **`0 %` gắn nhãn `native`** — **dưới 0% (âm) là tốt hơn `native`**. *Lưu ý tinh tế:* Nếu các thế hệ đầu chưa có model nào thăng cấp (`native` vẫn phục vụ), các điểm đó sẽ **trống**; từ G3 khi `v3` thăng cấp, đường nằm ở mức **−16.1%** (và đi ngang ở G4, G5 vì v4, v5 không thắng được v3).
2. **Bảng `Kỳ thi từng thế hệ` (9 cột):**
   - `Thế hệ` | `Ứng viên` (`v1..v5`) | `Thăng cấp` (`✓`/`✗`) | `Phục vụ sau đó` (`native` hoặc `v3`) | `So với native` (%) | `Cận trên CI 95 %` (`wait_ci_high`, dạng log-ratio $d$) | `Ô trễ (điều kiện 4)` (`n_bad_cells`) | `FQE log Live` (giá trị reward chiết khấu ước lượng trên log Live) | `Return kỳ thi` (`discounted_return` thực nghiệm trung bình trên 24 run thi để so trực tiếp với FQE).
   - **Tương tác ẩn dễ quên:** **Click vào bất kỳ dòng thế hệ nào** sẽ xổ ra bảng con **`KPI thế hệ <g>`** chi tiết theo từng `Vai trò` (`candidate`, `current`, `native`) $\times$ từng `Mức` (`all`, `low`, `mid`, `high`): số Run, Chờ (s), Đi (s), Đến đích (%), Teleport!
3. **Khu `Chạy thế hệ` & Theo dõi Workflow Argo:**
   - Form nhập số `Thế hệ` và `Số run thu thập` (1–100) + nút **`Chạy thế hệ`** (`POST /api/generations` → nộp WorkflowTemplate `generation` vào namespace `jobs`).
   - Ngay bên dưới là danh sách các Argo Workflows đã/đang chạy: tên workflow (`generation-xxxxx`), số thế hệ, trạng thái (`Running`/`Succeeded`/`Failed`), và **thanh các bước nối tiếp nhau** (`static 4 s`, `train 136 s`, `fqe 102 s`, `plan-exam 5 s`, `exam 114 s`, `analytics 174 s`, `promote 9 s`, `sync 10 s`, `plan-collect 49 s`, `collect 89 s`, `etl 75 s`) với dấu `…` ở bước đang chạy.

### 6.2. Giao diện 2: Grafana Dashboard `IntelliLight` (`make grafana` → `http://localhost:3000`, 7 Panel)
Nắm chính xác 7 biểu đồ trong [intellilight.json](file:///home/trinhnguyen/Project/IntelliLight/infra/helm/intellilight/dashboards/intellilight.json) (refresh 10s):
1. **`Node theo pool`**: Số node thực tế của `system` (3), `batch` (0 → 4 rồi về 0), `serving` (0–2) từ `kube_node_labels`.
2. **`Pod đang chạy theo bước của thế hệ`**: Biểu đồ xếp chồng số pod `Running` trong namespace `jobs` theo nhãn `step` (`collect`, `exam`, `etl`, `analytics`, `train`...).
3. **`Pod chờ chỗ chạy (jobs)`**: Số pod đang `Pending` trong `jobs` — lúc này vọt lên chính là tín hiệu kích hoạt Cluster Autoscaler kéo thêm node Spot!
4. **`Độ trễ Policy Service`**: 3 đường **p50, p95, p99** tính từ histogram `act_latency_seconds_bucket[1m]`.
5. **`Câu trả lời mỗi giây theo nguồn`**: Tốc độ req/s tách theo `source` (`model`, `explore`, `binding`, `override`) từ `act_responses_total`.
6. **`Request bị từ chối mỗi giây`**: Lỗi theo loại (`signature_mismatch`, `bad_state_dim`, `invalid_request`) từ `act_errors_total`.
7. **`Bản sao Policy Service (HPA)`**: Số pod `policy-service` thực tế đang chạy (1 → 8 khi chịu tải E2, về 0 khi bấm nút Demo chịu lỗi).

### 6.3. Giao diện 3: Argo Workflows UI (`port-forward svc/argo-workflows-server 2746`)
- Hiển thị cây thực thi trực quan từng bước của `generation`, `final-test`, `rollback`, `replay`; click vào từng bước để xem logs container, tham số `count` truyền từ `plan-*` sang `simulate`, và trạng thái khóa **mutex** nếu có 2 workflow gửi cùng lúc.

### 6.4. Giao diện 4: AWS Management Console (nếu thầy yêu cầu mở trực tiếp trang web AWS!)
Khi mở AWS Console ở **region `us-east-1`**, bạn phải chỉ ngay ra và giải thích được từng dịch vụ:

| Dịch vụ trên AWS Console | Tài nguyên cụ thể sẽ thấy | Giải thích "Tại sao thiết kế như vậy?" |
| :--- | :--- | :--- |
| **Amazon EKS** | Cluster `intellilight` (K8s 1.36)<br/>• Node group `system`: 3–4 × `t3.large` On-Demand<br/>• Node group `batch`: 0–4 × `c6i/c6a/c5.2xlarge` **Spot** (taint `intellilight.io/pool=batch:NoSchedule`)<br/>• Node group `serving`: 0–2 × `c6i.large` On-Demand (taint `serving`)<br/>• Add-ons: `eks-pod-identity-agent`, `aws-ebs-csi-driver`, `metrics-server`<br/>• Access / Pod Identity Associations: 8 workloads | Tách pool để dịch vụ nền (`system`) ổn định, tác vụ nặng (`batch`) dùng **Spot rẻ hơn ~60–70% và co về 0 khi rảnh**, còn `serving` không burstable dành cho benchmark E2 (D-030). |
| **Amazon EC2** | • Instances: 3 máy `t3.large` (luôn chạy) + 0–4 máy `.2xlarge` Spot (khi có job), đều mang tag `project=intellilight`<br/>• Auto Scaling Groups: mang tag mẫu `k8s.io/cluster-autoscaler/node-template/...` (D-029)<br/>• Load Balancers: 1 **Classic LB** (`web-public`, chỉ khi `WEB_PUBLIC=1`, Security Group chỉ mở CIDR `WEB_ALLOW`)<br/>• Volumes (EBS): ổ `gp3` mã hóa (Postgres 2 GiB, Prometheus 10 GiB, Kafka 10 GiB nếu bật), có tag `cluster=intellilight` | Tag mẫu trên ASG bắt buộc để Cluster Autoscaler biết taint/label khi scale từ **0 lên 1 node**. Tag `cluster` trên EBS/SG/LB để `make aws-down` kiểm soát sạch 100% không bỏ sót tài nguyên tốn tiền (`leftovers.py`). |
| **Amazon VPC** | VPC `10.40.0.0/16`, 2 Public Subnet (`use1-az1`, `use1-az2`), 1 Internet Gateway, **1 S3 Gateway VPC Endpoint**, **KHÔNG có NAT Gateway** | Bỏ NAT Gateway tiết kiệm ~$32/tháng + phí băng thông; S3 Gateway Endpoint hoàn toàn miễn phí và giữ toàn bộ lưu lượng Parquet/Spark nằm nội bộ mạng AWS. |
| **Amazon S3** | 2 Bucket (không bị xóa khi `aws-down`!):<br/>1. `intellilight-tfstate-<account>` (Terraform state + `.tflock` lockfile)<br/>2. `intellilight-lake-<account>` (`prevent_destroy`, AES256, Block Public Access, lifecycle hủy multipart dở sau 1 ngày) | Bucket data lake là **nguồn sự thật duy nhất** sống lâu hơn mọi cụm EKS. Mở vào sẽ thấy đúng cây thư mục: `static/`, `scenarios/`, `runs/`, `bronze/`, `bronze/live/`, `silver/`, `gold/`, `models/`, `checkpoints/`, `reports/`. |
| **Amazon ECR** | 6 Repository: `intellilight/{sim-worker, spark-jobs, trainer, policy-service, backend, web}` | Lifecycle policy chỉ giữ **5 image gần nhất** mỗi repo để tránh tốn tiền lưu trữ ECR; image tag theo git commit SHA. |
| **AWS IAM** | Role cho EKS Cluster, Role cho EC2 Node, và **9 Workload Roles** (`workflow`, `sim-worker`, `spark`, `trainer`, `policy-service`, `live-simulator`, `backend`, `cluster-autoscaler`, `ebs-csi`) | Nguyên tắc **quyền tối thiểu (Least Privilege)** qua EKS Pod Identity (không có Access Key): mỗi bước chỉ được ghi đúng prefix S3 của mình; riêng `policy-service` **chỉ được đọc `models/`**. |
| **AWS Billing & Budgets** | Budget `intellilight-monthly` ($200), cảnh báo email ở **$50, $100, $150** (`include_credit = false`) + Cost Explorer lọc theo tag `project=intellilight` | Phải tắt `include_credit` để tính chi phí **trước tín dụng**, nếu không AWS thấy hóa đơn = $0 và sẽ không bao giờ gửi mail cảnh báo! |

---

## Giai Đoạn 7: Bộ 25 Câu Hỏi Vấn Đáp "Sát Thủ" & Cách Trả Lời Ghi Điểm Tuyệt Đối

### Nhóm A — Kiến Trúc & Thiết Kế Hệ Thống (Cloud + Big Data)
1. **Tại sao quyết định điều khiển đèn không đi qua Kafka?**
   - Kafka là hàng đợi bất đồng bộ một chiều (pub/sub), không hợp mô hình hỏi–đáp tức thì (request-response) trong vài mili giây. Đèn gọi thẳng HTTP `POST /v1/act` tới Policy Service (p95 ~2–9 ms), còn Kafka chỉ dành cho đường giám sát streaming.
2. **Tại sao việc học RL không dùng Streaming mà dùng Spark Batch?**
   - Model chỉ đổi theo từng thế hệ sau kỳ thi ghép cặp trên cùng 24 kịch bản; học batch tái lập được 100%, rẻ hơn nhiều (pool `batch` xong việc tự về 0 node) và không làm ảnh hưởng đường điều khiển.
3. **Bỏ Spark đi thì hệ thống còn chạy được không? Tại sao không dùng Pandas hay DuckDB?**
   - Bỏ Spark thì không tạo được `gold/transitions` để train và không tính được `node_delay`/`promotion_decision` để chọn model. Tuy nhiên **phải nói thẳng kết quả E3**: với 64 run (~512 MB, ~62 triệu dòng), Spark chỉ đạt speedup tối đa **1.48×** ở 4 executor (55s vs 82s), tức quy mô 1 thế hệ hiện tại một máy mạnh vẫn xử lý được; Spark phát huy khi nhân lên hàng chục vùng / nhiều thế hệ (hàng tỷ dòng) và cho phép dùng chung kiến trúc/công thức với nhánh Structured Streaming.
4. **Nhánh Live liên quan gì đến vòng học? Model đang chạy có tự học không?**
   - Model đang chạy **KHÔNG tự học** (trọng số cố định để đảm bảo an toàn, mọi thay đổi đều phải qua kỳ thi, ngoại lệ duy nhất là `rollback` về bản cũ đã từng thắng). Nhánh Live nối với vòng học ở 2 điểm: nhận model mới qua `models/current.json` (mỗi 10s) và đẩy `bronze/live/` (có khám phá an toàn $\varepsilon_{\text{live}}=0.05$ và ghi cột `prob`) lên cho `etl` thế hệ sau.
5. **Tại sao đặt cụm AWS ở `us-east-1` (Mỹ) mà không phải Singapore? Có bị trễ không?**
   - Mọi thành phần cần đo (Live Simulator, Policy Service, k6, Spark, Worker, S3) đều chạy **bên trong cùng cụm và cùng VPC `us-east-1`**, nên độ trễ 250 ms từ Việt Nam không vào bất kỳ con số thí nghiệm nào (chỉ ảnh hưởng thao tác mở Web/kubectl từ laptop). `us-east-1` rẻ hơn Singapore ~$20 cả kỳ. Khi triển khai thật ngoài đời sẽ đặt server trong nước hoặc chạy trực tiếp `model.npz` (chỉ ~19.200 tham số, numpy) ngay trong tủ đèn tại ngã tư!
6. **Làm sao đảm bảo mất một node Spot giữa chừng không làm hỏng hay trùng dữ liệu?**
   - 4 lớp bảo vệ: (1) `podFailurePolicy` bỏ qua `DisruptionTarget` để không tính vào `backoffLimit`; (2) `podReplacementPolicy: Failed` đợi pod cũ dừng hẳn mới chạy pod thay thế; (3) Worker xóa prefix run (`reset_dir`), ghi tên file tất định `part-00000.parquet`, ghi `_SUCCESS` sau cùng, và RNG seed theo `sha256(run_id\0tls_id)`; (4) Spark bật S3A Magic Committer + Decommission chuyển shuffle block. Đã chứng minh bằng **E5b**: tắt EC2 giữa 16 worker chỉ chậm thêm **59s**, 64/64 run xong và ETag 4 bảng bronze giống hệt 100%.
7. **Tại sao dùng Postgres trong cụm thay vì Amazon RDS? Mất cụm thì mất dữ liệu không?**
   - Tiết kiệm chi phí (RDS tốn tiền theo giờ liên tục). **S3 data lake mới là nguồn sự thật duy nhất** (`prevent_destroy = true`); Postgres chỉ giữ bảng nhỏ phục vụ Web và `overrides`, mất cụm thì bước `sync` dựng lại bảng Web từ `gold/` trong S3.
8. **Nếu 2 người bấm "Chạy thế hệ" cùng lúc trên Web thì sao?**
   - WorkflowTemplate `generation` (và `rollback`) dùng chung **`synchronization.mutexes: [generation]`** của Argo Workflows → tại một thời điểm chỉ 1 workflow chạy, không bao giờ có 2 Promoter cùng ghi đè `models/current.json`.
9. **Làm sao `make aws-down` đảm bảo không rò rỉ tiền AWS sau buổi chạy?**
   - Chạy theo thứ tự nghiêm ngặt (D-028): chờ `batch`/`serving` về 0 → xuất toàn bộ metrics Prometheus lên S3 → xóa Ingress/Service LoadBalancer/PVC và chờ hết PV (vì ALB/Classic LB và EBS do K8s controller tạo, Terraform không tự xóa!) → `terraform destroy` stack `platform` trước rồi `cluster` → chạy `leftovers.py` quét lại EKS, EC2, LB, EBS, SG, VPC, ENI theo tag cụm.

### Nhóm B — Reinforcement Learning, SUMO & Số Liệu (Thầy hay xoáy sâu!)
10. **Tại sao dùng Offline RL (Discrete CQL) thay vì Online RL ngay trong SUMO?**
    - Trong SUMO hoàn toàn học online được, nhưng ngoài đường thật không thể để AI thử sai gây tắc đường. Offline RL mô phỏng đúng ràng buộc thực tế và biến Big Data (Spark) thành nguyên liệu bắt buộc. Chọn **Discrete CQL** ($\alpha=1.0$) thay vì Double DQN thường vì CQL thêm số hạng phạt $\alpha(\operatorname{logsumexp}_a Q - Q(s, a_{\text{data}}))$ để ép giá trị Q của hành động hiếm xuống, tránh overestimation ngoài phân phối dữ liệu (OOD).
11. **Giải thích tại sao chiết khấu là $\gamma^k$ thay vì $\gamma$ cố định?**
    - Vì các bước quyết định có độ dài $dt = 5k$ khác nhau (`KEEP` thì $k=1$, `NEXT` phải qua pha vàng + đỏ + `min_green` 10s nên $k \ge 3$). Nếu không cộng chiết khấu đủ $k$ mốc trong $(t, t_{\text{next}}]$ và chiết khấu target bằng $\gamma^k$, lệnh `NEXT` sẽ trông rẻ giả tạo và model đảo pha điên cuồng. Đây cũng là lý do nhóm tự viết PyTorch (~92 dòng `qlearning.py`) thay vì dùng `d3rlpy`.
12. **Tại sao kết quả `v3` giảm chờ 44.3% ở `high` nhưng lại TỆ HƠN `native` +16.7% ở `low`?**
    - `native` của `dbp` là đèn `actuated` (nhạy với xe lẻ tẻ khi đường vắng, trả pha nhanh). Trong khi đó ở mức `low`, `queue_ratio` rất nhỏ (~0.002) nên tín hiệu phạt reward yếu, model dùng chung cho cả 3 mức lưu lượng có xu hướng `KEEP` lâu hơn một chút (+5.8 giây chờ TB: 40.4s vs 34.6s). Hướng khắc phục: chỉ bật RL khung giờ cao điểm/trung bình hoặc bổ sung đặc trưng tốc độ dòng xe ở lưu lượng thấp.
13. **Tại sao `v4` (−13.2%) và `v5` (−9.8%) lại KÉM HƠN `v3` (−16.1%)? Hệ thống có lỗi không?**
    - Không lỗi! Trong Offline RL, khi đổi chính sách thu thập (sau G3 bắt đầu thu thập bằng `v3` với $\varepsilon$ nhỏ dần: 0.15, 0.10), phân bố dữ liệu thu hẹp lại quanh hành vi của `v3` (giảm độ đa dạng hành động khám phá) nên model mới có thể dao động/kém hơn. **Đây lại là minh chứng rõ nhất cho giá trị của Cổng Thăng Cấp**: nó chặn `v4`, `v5` lại và giữ `v3` tiếp tục phục vụ!
14. **Tại sao nhóm lại nới điều kiện 4 (D-048) và điều kiện 1 (D-051) giữa chừng?** *(Trả lời thẳng thắn, cực kỳ ghi điểm!)*
    - Nói thẳng: luật cũ ở ĐK4 quá nhạy (chỉ cho ≤ 1 ô vượt 1.2× `native`, mà nhiều ô `native` chỉ trễ 3s nên hơn 0.6s đã bị tính là xấu → v1 bị 51 ô). D-048 đổi thành vượt cả 1.2× lẫn >5s, tối đa 10% số ô. D-051 nới ĐK1 thành $\bar{d} < 0$ sau khi thấy v1 trên EKS trượt với CI trên `+0.019`. **Tuy nhiên**, trong buổi EKS chính thức, **`v3` đạt CI 95% [−20.4%; −11.1%] (cận trên $d = -0.118 < 0$), tức là `v3` thắng ĐẠT CẢ LUẬT CŨ LẪN LUẬT MỚI!**
15. **Tại sao phải có giai đoạn xả (cooldown) 900s và tính $W = \text{waiting\_time} + \text{depart\_delay}$?**
    - Chống "gian lận KPI": nếu không tính xe chưa vào được mạng (`depart_delay`) và xe chưa kịp đến đích khi hết giờ 4500s, một chính sách gây kẹt cứng ở rìa bản đồ sẽ giấu hết xe chờ lâu đi và trông như có thời gian chờ thấp!
16. **Tại sao phải dùng `log-ratio` $d_i = \ln(W_{\text{cand}}/W_{\text{curr}})$ và bootstrap phân tầng thay vì lấy trung bình % chênh lệch?**
    - Vì ở mức `low`, $W_{\text{curr}}$ nhỏ nên tỷ lệ thô dễ bùng lên và lấn át mức `high`; log-ratio đối xứng và ổn định. Bootstrap phân tầng giữ đúng tỷ lệ 8 `low` + 8 `mid` + 8 `high` trong mỗi 10.000 lần lấy mẫu. (Cũng ghi rõ giới hạn: 8 mẫu/tầng nên CI hơi hẹp hơn thực tế một chút).
17. **Tại sao FQE trên log Live lại không khớp hoàn toàn với kỳ thi (M11 & E8b)?**
    - Thứ nhất, FQE phải so với `discounted_return` (đơn vị reward chiết khấu), không so với giây chờ (D-024). Thứ hai, log Live chỉ có ít vòng và $\varepsilon_{\text{live}} = 0.05$ nhỏ nên không phủ đủ phân phối như 24 kịch bản thi; ở E8b cả 3 ứng viên quá sát nhau (<0.005) nên FQE chưa tách được thứ hạng. Do đó trong hệ thống này, FQE chỉ là chỉ số tham khảo cạnh kỳ thi, không thay thế kỳ thi.

### Nhóm C — Đường Điều Khiển, Streaming & Sai Lệch Thực Nghiệm
18. **Live Simulator chỉ có 48 đèn (~10–40 req/s), sao biết Policy Service chịu được quy mô thành phố?**
    - Dùng **k6 chạy ngay trong cụm** (E2) gửi state thật lấy mẫu từ `gold/transitions`: 1 pod chịu **5.000 đèn** (1.000 req/s, p95 9.0 ms), HPA lên 8 pod chịu **20.000 đèn** (4.000 req/s, p95 48.7 ms, 0% lỗi).
19. **Trong báo cáo E2, tại sao ô "100 đèn, HPA bật" lại có 39.2% lỗi? Và tại sao Policy Service lại chạy trên `system` thay vì `serving`?** *(Câu thầy hay soi bảng số liệu!)*
    - Nói thẳng: (1) Ô 100 đèn HPA bật chạy ngay sau mức quá tải nặng 20.000 đèn (1 pod, 81.1% lỗi) mà script không chờ dịch vụ hồi phục (~47s đầu trong 120s pod chưa sẵn sàng lại, bằng chứng là chuỗi Prometheus trống 06:20:45–06:23:00 UTC; mọi mức sau từ 1.000→20.000 đều 0% lỗi). (2) Do Helm chart đang gán `policy-service` vào pool `system` (`t3.large`) nên pool `serving` (`c6i.large`) ở 0 node suốt buổi — điều này đã ghi rõ trong mục giới hạn của báo cáo M13.
20. **Tại sao trong Live Simulator, đèn mất Policy Service phải chờ đến "biên pha xanh" mới về `native`? Nếu đang giữa pha xanh bị timeout thì làm gì?**
    - Đổi chương trình giữa chừng sẽ cắt ngang pha vàng hoặc làm pha xanh ngắn hơn `min_green` (gây tai nạn ngoài đời). Do đó: (1) khi quá hạn 1 bước (<3 lỗi), đèn ở `rl` tự dùng hành động mặc định so với `duration` của `native`; (2) đủ 3 lỗi mới đánh dấu `FALLBACK` và đợi tới giây cuối của pha vàng/đỏ toàn phần kế tiếp (biên pha xanh) để gọi `setProgram("native")` + `setPhaseDuration(minDur)`.
21. **Tại sao trong Streaming lại cần `stream_clock` mà không dùng thẳng `event_time = sim_time`?**
    - Watermark của Spark Structured Streaming chỉ tiến một chiều. Trong khi đó mỗi vòng Live mới (hoặc lần Replay mới) lại đếm `sim_time` từ 0 → toàn bộ vòng thứ 2 sẽ bị Spark drop vì tưởng là sự kiện đến trễ! Dùng `stream_clock = (g*1000 + NNN)*10800 + event_time` và tách 2 query `live`/`replay` giải quyết triệt để vấn đề này.
22. **Tại sao phát lại (Replay) lại không làm đèn đang chạy Live bị ghi đè nhầm?**
    - Replay Producer **luôn** gắn tiền tố vùng (`r0-`, `r1-`...) vào `tls_id`, `edge_id`, `lane_id`. Spark Streaming tạo cảnh báo cho `r0-411926212`, Backend tạo override cho đúng `r0-411926212`, nên đèn Live `411926212` không hề bị ảnh hưởng!
23. **Vì sao trong `make aws-up WEB_PUBLIC=1`, mật khẩu lại có cảnh báo về HTTP?**
    - Vì đồ án chưa mua tên miền để cấp chứng chỉ HTTPS (ACM), nên `web-public` chạy Classic LB cổng 80 (HTTP thường). Để an toàn, chart **bắt buộc** khai báo `sourceRanges` (mặc định chỉ mở đúng `/32` IP của máy chạy lệnh hoặc IP thầy), và khuyến nghị đổi mật khẩu sau buổi demo.
24. **Tại sao buổi 1 trên AWS Cost Explorer theo tag `project` chỉ hiện 24% chi phí (\$0.49/\$2.04), còn buổi 2 lên 95% (\$2.55/\$2.68)?**
    - Vì `default_tags` của Terraform trên `aws_eks_node_group` không tự truyền xuống các máy EC2 bên dưới Auto Scaling Group. Sau buổi 1, nhóm bổ sung `aws_autoscaling_group_tag` với `propagate_at_launch = true` và gắn tag cho node `system` trong `up.sh` (D-050), nâng độ phủ lên 95% (5% còn lại là ELB, IPv4 công khai và một phần EBS ngoài tag).
25. **Nếu bị mất kết nối mạng hoàn toàn giữa buổi demo trên lớp thì sao?**
    - Hệ thống có 3 phương án dự phòng: (1) Quay video dự phòng đầy đủ các bước demo trên EKS trước ngày thuyết trình; (2) Chạy trực tiếp bản local trên laptop bằng **`make ui-dev`** (Web React + Backend demo không cần cụm) hoặc cụm **`kind` (`make local-up`)**; (3) Mở sẵn toàn bộ báo cáo và 6 biểu đồ PNG trong [experiments/m13_aws/dbp/charts/](file:///home/trinhnguyen/Project/IntelliLight/experiments/m13_aws/dbp/charts/summary.md).

---

## Bài Thực Hành Kiểm Tra 100% Trước Ngày Vấn Đáp (Hoàn Toàn Miễn Phí)

Chạy lần lượt 3 lệnh sau ngay trên máy bạn để **tự bấm vào từng thứ sẽ hiện trên Web AWS** mà không tốn 1 xu AWS:

1. **Mở giao diện Web (chế độ demo không cần cụm K8s, mật khẩu `dev`):**
   ```bash
   make map-static   # nếu chưa có data/static/dbp/
   make ui-dev       # mở http://localhost:5173 -> bấm thử cả 2 tab Live & Thế hệ, đăng nhập "dev", thử ghi đè & tắt Policy Service
   ```
2. **Xem lại toàn bộ 6 biểu đồ thật của Mốc 13 trên EKS:**
   - Mở các ảnh trong `experiments/m13_aws/dbp/charts/`: `e1.png`, `e2.png`, `e3.png`, `e4.png`, `e6.png`, `e8.png` và tập nói **1 câu kết luận có số** cho mỗi biểu đồ trong 15 giây!
3. **Tự kiểm tra bằng bài test "5 phút không nhìn tài liệu":**
   - Vẽ ra giấy 3 đường + 2 điểm nối + 11 bước của 1 thế hệ trên Argo.
   - Đọc vanh vách: bản đồ `dbp` (56 đèn, 48 RL, 8 native, $P_{\max}=3$, 18 chiều state), công thức $R_t$ ($-0.68$), kết quả `final_test` (**−15.5%**, `high` **−44.3%**, `low` **+16.7%**), E1 (**13.9×**), E2 (**5.000 / 20.000 đèn**, p95 **9.0 / 48.7 ms**), E3 (**1.48×** ở 4 exec), E4 (**385s lên / 320s về 0**), E5a (**7.1s FALLBACK / 24.1s CLOUD**), E5b (**+59s**, 64/64 giống hệt), E5c (**30.1s** restart, p95 **30.6s**), E6 (**\$4.72** cho 2 buổi, **\$0.11–0.20**/thế hệ).
