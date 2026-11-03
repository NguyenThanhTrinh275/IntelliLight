# IntelliLight – Từ điển dữ liệu và thuật ngữ

Tài liệu này giải thích **mọi tên biến, tên bảng, tên cột và thuật ngữ** xuất hiện trong `docs/architecture.md`, `docs/decisions-log.md` và code `packages/core`. Mỗi khái niệm được giải thích theo cùng một kiểu: nó là gì, đơn vị, ví dụ cụ thể, ai ghi ra và ai dùng.

**Cách đọc:**

- Lần đầu: đọc tuần tự mục 0 → 7. Bảy mục này đi theo đúng đường đi của dữ liệu, từ con đường trong SUMO tới con số reward.
- Khi gặp một tên lạ: tra ở **mục 17 (Tra nhanh A–Z)**, rồi nhảy tới mục được chỉ.
- Mục 18 liệt kê những chỗ cả nhóm hay hiểu nhầm. Nên đọc trước khi code.

Tài liệu mô tả mọi quyết định **đã chốt** (D-001..D-051 trong `docs/decisions-log.md`). Lần nâng hợp đồng (architecture: mục Bốn hợp đồng) đã đưa các cột và hằng số mới vào `intellilight_core`. Một số biến đã chốt nhưng thuộc các mốc sau (Spark, Trainer, Backend) nên **chưa có trong code**; chúng được ghi "chưa có trong code" ngay tại chỗ, và gom lại ở mục 16.

---

## Mục lục

0. Đọc tên biến trong một phút
1. Bức tranh lớn: dữ liệu đi đâu
2. Thế giới SUMO: đường, làn, đèn, detector
3. Định danh: bản đồ, kịch bản, run, thế hệ
4. Thời gian
5. Pha, hành động và ai ra quyết định
6. Từ cảm biến đến vector state
7. Reward và chiết khấu
8. Các bảng dữ liệu (bronze, silver, gold)
9. Model và các tệp đi kèm
10. API của Policy Service
11. Nơi lưu dữ liệu (data lake)
12. Đánh giá và thăng cấp
13. Hằng số cấu hình
14. Thuật ngữ RL
15. Thuật ngữ hạ tầng
16. Biến đã chốt nhưng chưa có trong code
17. Tra nhanh A–Z
18. Những chỗ hay hiểu nhầm

---

## 0. Đọc tên biến trong một phút

Tên biến trong dự án theo quy ước cố định. Nắm bảng dưới đây là đoán được nghĩa của phần lớn các tên.

### Hậu tố và tiền tố

| Mẫu | Nghĩa | Ví dụ |
| --- | --- | --- |
| `..._id` | Mã định danh, dùng để tìm và ghép dữ liệu, không phải số để tính toán | `tls_id`, `lane_id`, `run_id` |
| `..._m` | Đơn vị mét | `jam_length_m`, `detector_len_m` |
| `..._s` | Đơn vị giây | `warmup_s`, `min_green_s` |
| `..._pct` | Phần trăm (0–100) | `occupancy_pct` |
| `..._mps` | Mét mỗi giây | `mean_speed_mps` |
| `..._ratio` | Tỷ lệ, thường trong [0, 1] | `queue_ratio`, `speed_ratio` |
| `n_...` | Số lượng ("number of") | `n_green_phases`, `n_teleports` |
| `dim_...` | Bảng mô tả tĩnh ("dimension"), sinh một lần từ bản đồ | `dim_tls`, `dim_lane` |
| `..._at` | Thời điểm theo giờ thật | `started_at`, `promoted_at` |
| `sim_time` | Thời điểm theo **giây mô phỏng**, không phải giờ thật | `sim_time = 605` |
| `p_max`, `t_next` | Chữ cái toán học viết thành tên biến: P\_max, t\_next | |

### Chữ viết tắt hay gặp

| Viết tắt | Đầy đủ | Nghĩa |
| --- | --- | --- |
| `tls` | traffic light system | Một cụm đèn giao thông, thường là một ngã tư (mục 2.3) |
| `obs` | observation | Vector state mà model nhìn thấy (mục 6) |
| `dt` | delta time | Khoảng cách thời gian giữa hai quyết định |
| `vtype` | vehicle type | Loại xe: xe máy, ô tô… |
| `veh` | vehicle | Xe |
| `pos` | position | Vị trí trên làn, tính bằng mét |
| `dim` | dimension | Bảng mô tả (ở `dim_tls`) hoặc số chiều (ở `state_dim`) |
| `KPI` | key performance indicator | Chỉ số đánh giá: thời gian chờ, số teleport… |
| `ε` (epsilon) | | Xác suất chọn ngẫu nhiên khi khám phá (mục 5.6) |
| `γ` (gamma) | | Hệ số chiết khấu tương lai (mục 7.5) |

### Kiểu dữ liệu trong các bảng

| Kiểu | Nghĩa |
| --- | --- |
| `string` | Chuỗi ký tự |
| `int8`, `int16`, `int32` | Số nguyên; con số chỉ là giới hạn độ lớn (8 bit tới 127, 16 bit tới 32.767, 32 bit tới khoảng 2 tỷ) |
| `float32`, `float64` | Số thực; 64 chính xác hơn, dùng cho tọa độ và thời gian chuyến đi |
| `list<float32>` | Một danh sách số thực trong một ô (dùng cho `obs`) |
| `timestamp[ms, UTC]` | Một thời điểm giờ thật theo múi giờ UTC, chính xác tới mili giây |
| nullable | Ô được phép để trống (`null`). Cột không nullable mà trống thì `validate()` báo lỗi |

---

## 1. Bức tranh lớn: dữ liệu đi đâu

Mọi biến trong tài liệu này nằm đâu đó trên đường đi sau. Khi gặp một tên lạ, hãy tự hỏi: nó sinh ra ở bước nào?

```text
 net.xml (bản đồ)     scenarios.toml (lưu lượng)
        │                     │
        ▼                     ▼
 ┌─────────────────────────────────────┐
 │ Scenario Builder                    │──► dim_tls, dim_lane, bindings.json, detectors
 └─────────────────────────────────────┘    routes.rou.xml (xe nào đi đường nào)
        │
        ▼
 ┌─────────────────────────────────────┐   mỗi 5 giây mô phỏng, với mỗi đèn:
 │ Simulation Worker (chạy SUMO)       │   đọc detector → tính state → hỏi model
 │                                     │   → bộ điều khiển đổi/giữ đèn → ghi log
 └─────────────────────────────────────┘
        │  5 bảng bronze: signal_decision, lane_obs, probe, trip, run_meta
        ▼
 ┌─────────────────────────────────────┐
 │ Spark etl                           │──► gold.transitions  (state, action, reward, next_state)
 └─────────────────────────────────────┘
        │
        ▼
 ┌─────────────────────────────────────┐
 │ Trainer (CQL)                       │──► model.npz + metadata.json + bindings.json
 └─────────────────────────────────────┘
        │
        ▼
 ┌─────────────────────────────────────┐
 │ Kỳ thi + Spark analytics            │──► run_kpi, policy_compare, promotion_decision
 └─────────────────────────────────────┘
        │ đạt cả 4 điều kiện
        ▼
 ┌─────────────────────────────────────┐
 │ Promoter (lệnh promote)             │──► models/current.json
 └─────────────────────────────────────┘
        │ đọc lại mỗi 10 giây
        ▼
 ┌─────────────────────────────────────┐
 │ Policy Service  POST /v1/act        │◄──► Live Simulator ──► bronze/live/
 └─────────────────────────────────────┘
```

Toàn bộ vòng từ Scenario Builder tới Promoter gọi là **một thế hệ** (mục 3.5).

---

## 2. Thế giới SUMO: đường, làn, đèn, detector

SUMO là phần mềm mô phỏng giao thông. Nó đọc bản đồ (`net.xml`) và danh sách xe (`routes.rou.xml`), rồi cho từng xe chạy từng giây. Mọi dữ liệu của dự án bắt nguồn từ đây.

Ví dụ xuyên suốt tài liệu là một ngã tư thật trong bản đồ `scenarios/dbp`: **đèn `411925946`**, nơi đường Phạm Ngọc Thạch đi vào.

### 2.1. Nút (junction) và cạnh (edge)

- **Nút** là một điểm giao nhau, ví dụ một ngã tư hay một ngã ba. Mỗi nút có mã, ví dụ `411925946`.
- **Cạnh** là một đoạn đường **một chiều** nối hai nút. Đường hai chiều ngoài đời thành hai cạnh ngược nhau.

Mã cạnh lấy từ OpenStreetMap (OSM). Đọc mã `-1162554504#0` như sau:

```text
  -1162554504#0
  │└────┬───┘└┬┘
  │     │     └── "#0": đoạn thứ 0. OSM cắt một con đường thành nhiều đoạn tại các nút
  │     └──────── 1162554504: mã con đường (way) trong OpenStreetMap
  └────────────── "-": đi ngược chiều với chiều mà người vẽ OSM vẽ con đường
```

Cạnh `-1162554504#0` đi từ nút `411918451` tới nút `411925946` và mang tên "Phạm Ngọc Thạch".

### 2.2. Làn (lane) và `lane_id`

Mỗi cạnh có một hoặc nhiều làn. **`lane_id` = mã cạnh + `_` + số thứ tự làn**, với làn 0 là làn ngoài cùng bên phải.

```text
  -1162554504#0_0     ← làn 0 của cạnh -1162554504#0
                        (trong net.xml: dài 66,86 m, tốc độ cho phép 22,22 m/s)
```

Có một loại làn đặc biệt bắt đầu bằng dấu hai chấm, ví dụ `:411925946_7_0`. Đây là **làn nội bộ**: đường đi ảo bên trong lòng ngã tư mà SUMO tự vẽ để xe rẽ. Dự án không đặt detector và không ghi log trên làn nội bộ.

**Làn vào và làn ra** của một đèn:

- **Làn vào** (`role = "in"`) là làn chạy **tới** ngã tư; xe xếp hàng ở đây chờ đèn xanh. Reward chỉ đo hàng chờ ở làn vào.
- **Làn ra** (`role = "out"`) là làn chạy **khỏi** ngã tư. Nếu làn ra bị kẹt, xe đèn xanh cũng không đi được; đó là ý nghĩa của `downstream_occupancy` (mục 6.3).

Một làn nằm giữa hai ngã tư gần nhau vừa là **làn ra của đèn trước** vừa là **làn vào của đèn sau**. Vì vậy chỉ `lane_id` là chưa đủ để biết vai trò của làn, phải đi kèm `tls_id` (xem mục 8.2).

### 2.3. Đèn (tls) và `tls_id`

**tls** (traffic light system) là một bộ đèn điều khiển chung, thường là một ngã tư. `tls_id` là mã của nó.

- Thường trùng mã nút: `411925946`.
- Khi nhiều nút gần nhau được gộp chung một bộ đèn, mã dài hơn, ví dụ `joinedS_14118646220_cluster_12181641731_12920957278_12920957281`. Đó vẫn là một `tls_id` bình thường.

Bản đồ `dbp` có 56 đèn.

### 2.4. Chương trình đèn (`tlLogic`), pha và chuỗi trạng thái

Mỗi đèn có một **chương trình** (`tlLogic`) trong `net.xml`: danh sách các **pha** chạy lần lượt rồi lặp lại. Đây là chương trình thật của đèn `411925946`:

```xml
<tlLogic id="411925946" type="actuated" programID="0" offset="0">
    <phase duration="40" state="GGgrrrrGgg" minDur="10" maxDur="50"/>   <!-- pha 0 -->
    <phase duration="5"  state="yyyrrrryyy"/>                           <!-- pha 1 -->
    <phase duration="40" state="rrrGGGGrrr" minDur="7"  maxDur="50"/>   <!-- pha 2 -->
    <phase duration="5"  state="rrryyyyrrr"/>                           <!-- pha 3 -->
</tlLogic>
```

**Chuỗi `state`** có một ký tự cho mỗi **hướng đi** (link) qua ngã tư. Ký tự thứ i ứng với kết nối có `linkIndex = i` trong `net.xml`. Đèn này có 10 hướng đi nên chuỗi dài 10 ký tự.

| Ký tự | Nghĩa |
| --- | --- |
| `G` | Xanh, được ưu tiên đi |
| `g` | Xanh nhưng phải nhường (ví dụ rẽ trái nhường xe đi thẳng ngược chiều) |
| `y` | Vàng |
| `r` | Đỏ |

Các thuộc tính của một pha:

| Thuộc tính | Nghĩa |
| --- | --- |
| `duration` | Thời gian mặc định của pha, giây |
| `minDur`, `maxDur` | Thời gian ngắn nhất và dài nhất mà đèn actuated được kéo dài pha này |

Các thuộc tính của chương trình:

| Thuộc tính | Nghĩa |
| --- | --- |
| `type` | `static`: thời gian cố định. `actuated`: tự kéo dài pha xanh khi còn xe, trong khoảng `minDur`–`maxDur`. Mọi đèn của `dbp` là `actuated`, nên native là đối thủ khó thắng. Trong `static/<map>/net.xml`, `duration`, `minDur`, `maxDur` của pha xanh bị kẹp vào [15, 120] giây (D-038) |
| `programID` | Tên chương trình. Một đèn có thể có nhiều chương trình và đổi qua lại bằng `setProgram` |

### 2.5. Pha xanh, pha vàng, đỏ toàn phần

- **Pha xanh**: chuỗi `state` có ít nhất một `G` hoặc `g` và **không có** `y`. Trong ví dụ, pha 0 và pha 2 là pha xanh.
- **Pha vàng**: có `y`. Pha 1 và pha 3 là pha vàng.
- **Đỏ toàn phần**: toàn `r`, mọi hướng cùng đỏ một lúc để dọn ngã tư. Đèn `411925946` không có pha này. Đèn `12181658670` có (`state="rr"`, 5 giây).

**Chuyển tiếp** là chuỗi vàng (và đỏ toàn phần nếu có) nằm giữa hai pha xanh. Dự án **giữ nguyên** chuyển tiếp của chương trình gốc; model chỉ quyết định **khi nào** bắt đầu chuyển tiếp, không bao giờ bỏ qua đèn vàng.

### 2.6. Hai chương trình mỗi đèn: `native` và `rl`

| Tên | Là gì |
| --- | --- |
| `native` | Chương trình gốc trong `net.xml` (thường là actuated), với pha xanh kẹp vào [min green + 5, max green] = [15, 120] giây để chịu cùng luật với RL (D-038). Đây là "đối thủ" mà model phải thắng, và là chế độ an toàn khi có sự cố |
| `rl` | Chương trình do worker tự dựng: cùng các pha như native nhưng worker nắm toàn quyền, tự quyết giữ hay chuyển pha |

Chỉ đổi giữa hai chương trình **tại biên pha xanh** (lúc vừa vào một pha xanh), để không cắt ngang pha vàng.

### 2.7. Detector E2 (`laneAreaDetector`)

Detector là cảm biến ảo đặt trên làn, giống vòng từ hoặc camera đếm xe ngoài đời. Dự án dùng loại **E2**, phủ một **đoạn** làn chứ không phải một điểm.

- **Detector làn vào**: phủ từ vạch dừng ngược lên, dài bằng chiều dài làn, **tối đa 150 m**.
- **Detector làn ra**: phủ từ đầu làn (ngay sau ngã tư) xuôi xuống, tối đa 150 m.
- **Chu kỳ**: tổng hợp số liệu mỗi 5 giây.
- **Chiều dài**: khi detector nối qua nhiều làn liên tiếp (D-019), SUMO tính cả làn nội bộ của các nút nằm giữa, nên `detector_len_m` cũng tính phần đó (D-037).

Mỗi lần đọc, detector trả về:

| Đại lượng | Nghĩa | Đơn vị |
| --- | --- | --- |
| jam length | Chiều dài đoạn xe đang đứng hoặc gần như đứng (theo ngưỡng mặc định của SUMO; nhóm kiểm lại ở tuần 1) | m |
| occupancy | Phần trăm chiều dài detector bị thân xe chiếm | % (0–100) |
| mean speed | Tốc độ trung bình của các xe trên detector; SUMO trả −1 khi không có xe | m/s |
| vehicle count | Số xe detector thấy | xe |

Các con số này vào bảng `lane_obs` (mục 8.4).

### 2.8. Xe, chuyến, teleport

| Thuật ngữ | Nghĩa |
| --- | --- |
| `veh_id` | Mã một xe trong một run |
| `vtype` | Loại xe: `motorcycle`, `passenger` (ô tô con), `bus`, `truck` |
| route | Đường đi của xe: danh sách cạnh từ điểm xuất phát tới đích |
| trip | Một chuyến đi trọn vẹn của một xe. SUMO ghi khi xe tới đích |
| depart, arrival | Giây mô phỏng lúc xe vào mạng và lúc xe tới đích |
| waiting time | Tổng thời gian xe gần như đứng yên (dưới 0,1 m/s) |
| time loss | Thời gian mất đi so với nếu xe luôn chạy đúng tốc độ mong muốn |
| teleport | Xe kẹt quá 300 giây bị SUMO "nhấc" đi chỗ khác để mạng không tắc cứng. Nhiều teleport nghĩa là chính sách gây kẹt nặng |

### 2.9. Cách worker nói chuyện với SUMO

| Tên | Nghĩa |
| --- | --- |
| `libsumo` | Chạy SUMO ngay trong tiến trình Python; nhanh, dùng cho mọi run. Nạp từ `$SUMO_HOME/tools` của chính bản SUMO đã cài, không cài gói riêng (D-037) |
| TraCI | Giao thức điều khiển SUMO qua socket; chậm hơn, không dùng |
| `--fcd-output` | Output vị trí từng xe mỗi giây; thành bảng `probe` |
| `--tripinfo-output` | Output thông tin từng chuyến; thành bảng `trip` |
| `--statistic-output` | Thống kê tổng của run: số xe sinh ra, số teleport… |

---

## 3. Định danh: bản đồ, kịch bản, run, thế hệ

Code: `intellilight_core/ids.py`.

### 3.1. `map_id`

Tên ngắn của vùng bản đồ, ví dụ `dbp` (khu Điện Biên Phủ). Bản đồ nằm ở `scenarios/<map_id>/`.

### 3.2. Mức lưu lượng (`demand`) và cơ cấu xe (`mix`)

| `demand` | Hệ số nhân lưu lượng gốc |
| --- | --- |
| `low` | 0,6 |
| `mid` | 1,0 |
| `high` | 1,4 |

Mức thứ tư, `shifted`, chỉ dùng cho thí nghiệm E8b: hệ số 1,0 nhưng hồ sơ lệch (giờ cao điểm lệch 30 phút, một hướng chính tăng 50%), giả lập một "thành phố" khác với dữ liệu đã học (D-032).

`mix` là tên cơ cấu loại xe. Hiện chỉ có `hcm`: xe máy chiếm đa số, tỷ lệ cụ thể ghi trong `scenario.json`.

### 3.3. Hai loại seed

Seed là con số khởi tạo bộ sinh ngẫu nhiên. Cùng seed thì cho đúng cùng kết quả.

| Seed | Quyết định điều gì |
| --- | --- |
| `route_seed` | Xe nào xuất phát lúc nào, đi đường nào |
| `sumo_seed` | Hành vi ngẫu nhiên của tài xế khi chạy (tăng tốc, giữ khoảng cách…) |

Bốn tập seed **không bao giờ trùng nhau**, để model không được thi trên đề đã học:

| Giai đoạn | Seed | Dùng khi |
| --- | --- | --- |
| Thu thập (`collect`) | 1–999 | Sinh dữ liệu học, sinh mới mỗi thế hệ |
| Thi (`eval`) | 1001–1008 | 24 kịch bản cố định = 3 mức × 8 seed, dùng lại mỗi thế hệ |
| Kiểm tra cuối (`test`) | 2001–2008 | Chỉ chạy **một lần** sau thế hệ cuối, để lấy con số báo cáo |
| Live (`live`) | 3001–3999 | Các vòng của Live Simulator (D-022) |

### 3.4. `scenario_id`

Một **kịch bản** là một bộ nhu cầu giao thông cụ thể: bản đồ + mức lưu lượng + cơ cấu xe + `route_seed`.

```text
  dbp-high-hcm-r101
  │    │    │    └── route_seed = 101
  │    │    └─────── mix = hcm
  │    └──────────── demand = high
  └───────────────── map_id = dbp
```

Kịch bản nằm ở `scenarios/<scenario_id>/` gồm `routes.rou.xml`, `vtypes.add.xml`, `scenario.json`.

### 3.5. Thế hệ (`generation`)

Một **thế hệ** là một lần chạy trọn vòng học 7 bước: sinh kịch bản, thu thập, `etl`, huấn luyện, thi, `analytics`, thăng cấp. Đánh số 0, 1, 2… Mỗi thế hệ chạy vài giờ rồi dừng; hệ thống không huấn luyện liên tục.

- **Thế hệ 0**: chưa có model. Một nửa run chạy native, một nửa chạy ngẫu nhiên.
- **Thế hệ g ≥ 1**: thu thập bằng model hiện tại có khám phá, huấn luyện ứng viên mới, thi.

### 3.6. `stage`

Mục đích của một run:

| `stage` | Nghĩa |
| --- | --- |
| `collect` | Thu thập dữ liệu học |
| `eval` | Thi |
| `test` | Kiểm tra cuối |
| `live` | Chạy bởi Live Simulator, nối với Policy Service |

### 3.7. `run_id`

Một **run** là một lần chạy SUMO trọn vẹn với một kịch bản, một chính sách và một `sumo_seed`.

```text
  g3-collect-017
  │  │       └── chỉ số run trong thế hệ, ít nhất 3 chữ số
  │  └────────── stage
  └───────────── thế hệ 3
```

Live dùng cùng mẫu: mỗi vòng 4500 giây của Live Simulator là một run `g<g>-live-<NNN>`, với g là thế hệ của model đang phục vụ lúc bắt đầu vòng (D-022).

### 3.8. `manifest.json` và `JOB_COMPLETION_INDEX`

Đầu mỗi thế hệ, Scenario Builder ghi `runs/generation=<g>/manifest.json`, liệt kê tham số của từng run theo chỉ số:

```json
{"17": {"run_id": "g3-collect-017", "stage": "collect", "policy": "model",
        "model_version": "v2", "scenario_id": "dbp-high-hcm-r101",
        "sumo_seed": 17, "epsilon": 0.20}}
```

Trên Kubernetes, mỗi pod worker nhận một biến môi trường `JOB_COMPLETION_INDEX` (0, 1, 2…). Pod số 17 đọc dòng `"17"` và chạy đúng run đó.

Từ thế hệ 1, một manifest có hai stage: kỳ thi (khóa 0..47 hoặc 0..71) rồi thu thập (khóa tiếp theo, ví dụ 48..59). Workflow chạy mỗi stage bằng một Indexed Job riêng với `worker run --stage <s>`: pod số k chạy dòng thứ k của stage đó theo thứ tự khóa, nên mỗi Job có pod 0..n−1 (D-042). Không có `--stage` thì chỉ số vẫn là khóa của manifest.

Seed thu thập (D-042): run thứ i của bước thu thập thế hệ g dùng `route_seed` = `sumo_seed` = 100 g + i + 1 (`collect_seed_block` = 100), mức lưu lượng xoay vòng low, mid, high. Khi chưa có model current (thế hệ 0, hoặc chưa ứng viên nào được thăng cấp) không có model để khám phá quanh nó, nên thế hệ đó thu thập như thế hệ 0: cặp native và random trên cùng kịch bản, seed 100 g + i + 1 cho cặp thứ i.

### 3.9. Phiên bản model (`version`)

Dạng `v` + số: `v1`, `v2`, `v3`. Mỗi lần Trainer chạy ra một phiên bản mới. Phiên bản đang phục vụ được trỏ bởi `models/current.json` (mục 9.4).

---

## 4. Thời gian

Có **hai loại thời gian**, đừng lẫn:

| Loại | Đơn vị | Dùng ở |
| --- | --- | --- |
| **Thời gian mô phỏng** | Giây kể từ lúc run bắt đầu (0, 5, 10…) | `sim_time`, `depart`, `arrival`, `green_elapsed`, mọi tính toán RL |
| **Giờ thật** | Ngày giờ UTC | `started_at`, `finished_at`, `promoted_at` |

Một run 4500 giây mô phỏng có thể chạy xong trong vài phút giờ thật; tỷ lệ đó là `sim_speed`.

### 4.1. Lưới 5 giây

Mọi `sim_time` của `signal_decision` và `lane_obs` **chia hết cho 5**: 0, 5, 10, …, 600, 605… Đây gọi là **lưới quyết định**. Hằng số: `decision_period_s = 5`.

Dòng `lane_obs` lúc t tổng hợp số đo trong khoảng (t − 5, t].

### 4.2. Cấu trúc một run

```text
 0 ────────────── 900 ─────────────────────────────── 4500 ─────────── ≤ 5400  (giây mô phỏng)
 │   warm-up      │            đo                      │   xả            │
 │   (warmup_s)   │            (measure_s)             │   (cooldown_s)  │
 │ mạng đầy dần,  │  KPI chỉ tính xe có giờ xuất phát   │ không sinh xe   │
 │ không tính KPI │  dự kiến trong khoảng này          │ mới; dừng sớm   │
 │                │                                    │ khi mạng trống  │
```

Bronze có dòng ở cả ba đoạn (D-037). Điểm quyết định của `transitions` lấy t trong đoạn đo [900, 4500), cùng nửa khoảng với KPI; t\_next và reward được phép nằm trong giai đoạn xả (`in_measure_window`, D-038).

Giai đoạn xả (D-018) để những xe xuất phát gần giây 4500 vẫn đi hết chuyến và được tính đúng. Teleport trong giai đoạn xả vẫn được đếm. `probe` chỉ ghi từ giây 900.

### 4.3. t, t\_next, dt, k

Với một đèn:

- **t**: thời điểm của một quyết định.
- **t\_next**: thời điểm của quyết định **kế tiếp của cùng đèn đó**.
- **dt** = t\_next − t, luôn là bội số của 5.
- **k** = dt / 5, số bước 5 giây.

Sau KEEP thường dt = 5. Sau NEXT, đèn không nhận quyết định trong lúc vàng và đỏ, và pha xanh mới phải qua min green, nên luôn có dt ≥ 15 (k ≥ 3).

### 4.4. `green_elapsed`, min green, max green

- **`green_elapsed`**: pha xanh hiện tại đã sáng bao nhiêu giây (số nguyên).
- **min green = 10 giây**: một pha xanh phải sáng ít nhất 10 giây mới được chuyển.
- **max green = 120 giây**: một pha xanh sáng tới 120 giây thì bộ điều khiển tự chuyển, model không giữ được nữa.

Hai giới hạn này giống nhau cho mọi đèn, là luật an toàn, và chỉ bộ điều khiển đèn được thi hành.

### 4.5. Điểm quyết định và mốc bị ép

Mỗi mốc lưới trong pha xanh là một trong hai loại (D-016):

| Loại | Khi nào | Worker làm gì |
| --- | --- | --- |
| **Điểm quyết định** | `green_elapsed` ≥ 10 **và** `green_elapsed` + 5 ≤ 120: cả KEEP và NEXT đều hợp lệ | Hỏi chính sách, ghi `forced_reason` = null |
| **Mốc bị ép** | `green_elapsed` < 10 (chỉ KEEP hợp lệ) hoặc `green_elapsed` + 5 > 120 (chỉ NEXT hợp lệ) | Không hỏi chính sách; áp dụng hành động duy nhất; ghi `forced_reason` = `min_green` hoặc `max_green` |

Chỉ điểm quyết định mới thành bài học. Mốc bị ép vẫn được ghi log, và reward của nó được gộp vào bài học của điểm quyết định trước đó.

### 4.6. Ví dụ dòng thời gian

```text
 sim_time:  600            604   605        610        615
            │ quyết định   │     │ bị ép     │ bị ép     │ quyết định
 đèn A:     xanh pha 0 ─NEXT─► vàng 3s, đỏ 1s ► xanh pha 1 (đã sáng 1s, 6s, 11s)
            │                                            │
            t = 600                                      t_next = 615,  dt = 15,  k = 3
```

Lúc 605 và 610, pha xanh mới chưa đủ 10 giây nên đó là mốc bị ép. Lúc 615 pha mới đã sáng 11 giây nên đó là điểm quyết định kế tiếp.

---

## 5. Pha, hành động và ai ra quyết định

Code: `intellilight_core/phases.py`, `schema.py`, `ids.py`.

### 5.1. `green_phases()` và `phase_index`

`green_phases(states)` nhận danh sách chuỗi `state` của các pha và trả về **vị trí của các pha xanh** theo thứ tự gốc.

Với đèn `411925946`: các pha là `[GGgrrrrGgg, yyyrrrryyy, rrrGGGGrrr, rrryyyyrrr]`, nên `green_phases()` = `[0, 2]`.

**`phase_index` là vị trí trong danh sách pha xanh này, không phải số pha trong `tlLogic`:**

| `phase_index` | Pha trong `tlLogic` | Chuỗi |
| --- | --- | --- |
| 0 | pha 0 | `GGgrrrrGgg` |
| 1 | pha 2 | `rrrGGGGrrr` |

Vì vậy `phase_index` luôn chạy từ 0 tới n − 1, với n là số pha xanh (`n_green_phases`).

### 5.2. Hành động (`Action`)

Model chỉ có **hai** hành động:

| Tên | Giá trị số | Nghĩa |
| --- | --- | --- |
| `KEEP` | 0 | Giữ pha xanh hiện tại thêm 5 giây |
| `NEXT` | 1 | Bắt đầu chuyển sang pha xanh kế tiếp: vàng → (đỏ toàn phần) → xanh kế |

Policy Service có thêm câu trả lời thứ ba, **`NATIVE`**: "đừng hỏi model, để chương trình gốc chạy". `NATIVE` không phải hành động của model và không bao giờ có trong `transitions`.

### 5.3. `action_requested`, `action_applied`, `rejected_reason`

Model **đề nghị**, bộ điều khiển đèn **quyết định cuối cùng**:

| Cột | Nghĩa |
| --- | --- |
| `action_requested` | Hành động model (hoặc chính sách ngẫu nhiên) đề nghị. **null** khi không có ai đề nghị (native, fallback, override) |
| `action_applied` | Hành động **thật sự xảy ra**. Đây là cột dùng để học |
| `rejected_reason` | Lý do bộ điều khiển từ chối đề nghị: null (không từ chối), `min_green` hoặc `max_green` |
| `forced_reason` | Mốc bị ép (mục 4.5): null ở điểm quyết định, `min_green` hoặc `max_green` ở mốc chỉ có một hành động hợp lệ (D-016) |

Vì worker chỉ hỏi chính sách ở điểm quyết định, mà ở đó cả hai hành động đều hợp lệ, `rejected_reason` bình thường **luôn null**. Bộ điều khiển vẫn kiểm tra (bất biến 6); một giá trị khác null là dấu hiệu lỗi trong code. Lý do "chưa đủ min green" nay nằm ở `forced_reason` của mốc bị ép.

### 5.4. `mode`: ai ra quyết định cho dòng này

| `mode` | Ai quyết | `action_requested` | `prob` |
| --- | --- | --- | --- |
| `model` | Model RL (có thể có khám phá ε) | Có, trừ mốc bị ép | 1 − ε/2 hoặc ε/2; ở Live 1 − ε\_live hoặc ε\_live (`explore`); 1,0 ở mốc bị ép |
| `random` | Chính sách ngẫu nhiên của thế hệ 0 | Có, trừ mốc bị ép | 0,5 cho NEXT hoặc KEEP (`random_next_prob`, D-039); 1,0 ở mốc bị ép |
| `native` | Chương trình gốc | null | 1,0 |
| `fallback` | Không có trả lời của Policy Service: hành động mặc định ở `rl`, hoặc chương trình gốc ở FALLBACK (chỉ ở Live) | null | 1,0 |
| `override` | Chương trình gốc, do người trực ghi đè | null | 1,0 |

Khi model không quyết định, hành động vẫn được **gán nhãn** để dữ liệu dùng được: NEXT nếu `phase_index` đổi trong bước 5 giây, ngược lại KEEP (hàm `label_action`).

### 5.5. `policy` (trong `run_meta`)

Chính sách chạy cả run: `model`, `native` hoặc `random`. Khác với `mode` ở chỗ `mode` là của **từng dòng quyết định**. Ví dụ, run có `policy = model` vẫn có dòng `mode = native` cho những đèn chỉ có một pha xanh.

### 5.6. `prob` và ε (epsilon)

**`prob`** là xác suất mà chính sách **đã chọn đúng hành động này**. Nó không phải xác suất đúng hay sai. Cần cho ước lượng ngoài chính sách (mục 14).

**ε-greedy**: với xác suất 1 − ε làm theo model; với xác suất ε chọn ngẫu nhiên giữa hai hành động. Nên:

- hành động model thích có `prob` = 1 − ε/2;
- hành động còn lại có `prob` = ε/2.

Ví dụ ε = 0,2: hành động model thích có `prob` = 0,9; hành động kia có `prob` = 0,1.

Lịch ε:

| Ở đâu | ε |
| --- | --- |
| Thu thập, thế hệ 1 | 0,30 |
| Mỗi thế hệ sau | giảm 0,05, tối thiểu 0,05 (thế hệ 2: 0,25; thế hệ 3: 0,20; …) |
| Thi, kiểm tra cuối | 0 (không khám phá) |
| Live, ε\_live | 0,05, chỉ khi đèn đã qua min green và chưa tới max green. Policy Service **đổi** sang hành động còn lại, nên hành động khám phá có `prob` = ε\_live (0,05) và hành động của model có `prob` = 1 − ε\_live (0,95); `INTELLILIGHT_EPSILON_LIVE=0` tắt khám phá (D-043) |

### 5.7. `bindings.json`

Bảng `tls_id → "model" | "native"`: đèn nào để model điều khiển, đèn nào luôn chạy chương trình gốc. Đèn chỉ có **một** pha xanh luôn là `native`, vì không có gì để chọn (D-005).

```json
{"411925946": "model", "12181658670": "native"}
```

### 5.8. CLOUD và FALLBACK (chỉ ở Live)

Trạng thái của một đèn trong Live Simulator:

- **CLOUD**: đèn hỏi Policy Service mỗi bước.
- **Một bước quá hạn**: đèn đang ở chương trình `rl` không đổi được sang native giữa chừng, nên Live Simulator tự chọn: KEEP nếu pha xanh còn ngắn hơn thời gian `duration` của pha đó trong chương trình native, ngược lại NEXT; ghi `mode = fallback` (D-020).
- **FALLBACK**: sau **3 lần liên tiếp** không có phản hồi trong 200 ms, đèn về chương trình `native` tại biên pha xanh. Đèn vẫn gửi request thăm dò; **5 lần thành công liên tiếp** thì quay lại CLOUD.

Live chạy với hệ số tăng tốc k ≤ 4, để 200 ms thật không quá 0,8 giây mô phỏng; lúc hành động thật sự được áp dụng ghi vào `applied_sim_time` (D-020).

Cách làm đã chốt (D-043):

- **Một lần hỏi:** SUMO bước từng giây; request của mọi đèn tại một mốc lưới đi cùng lúc, Live chờ tối đa 200 ms thật rồi áp dụng các trả lời trước bước kế. `applied_sim_time` = mốc lưới + thời gian chờ thật × k. Trước khi vòng chạy, Live gửi vài đợt làm nóng (state toàn 0, bỏ qua trả lời).
- **Lỗi** là không có trả lời trong 200 ms, mã HTTP khác 200, trả lời sai hợp đồng hoặc không kết nối được.
- **Biên pha xanh:** giây cuối của pha vàng hoặc đỏ toàn phần đứng ngay trước một pha xanh, khi pha đó đã chạy đủ thời gian native. Chỉ đổi chương trình `rl` ↔ `native` ở đây, và pha xanh kế bắt đầu luôn trong chương trình mới. Pha xanh native đầu tiên sau khi đổi chạy đúng `minDur` của nó (15 giây trở lên, D-038).
- **Trả lời `NATIVE`** (đèn gán native hoặc đang bị ghi đè): đèn ở `rl` áp dụng hành động mặc định với `mode` là `native` hoặc `override`, rồi về native ở biên pha xanh kế; ở native, đèn vẫn hỏi tại các điểm quyết định.
- **Sự kiện:** Live in mỗi lần đổi trạng thái (`link`), đổi chương trình (`program`) và cứ 60 giây mô phỏng một dòng `status` (số đèn CLOUD, FALLBACK, đang ở `rl`) dạng JSON; `make live-fault` đọc các dòng này.

---

## 6. Từ cảm biến đến vector state

Code: `intellilight_core/features.py`. Đây là **nơi duy nhất** tính `queue_ratio` và state (bất biến 1).

### 6.1. `queue_ratio`: hàng chờ dài bao nhiêu phần detector

```text
queue_ratio = jam_length_m / detector_len_m   (kẹp trong [0, 1])
```

Ví dụ trên làn `-1162554504#0_0`: detector dài 66,86 m (làn ngắn hơn 150 m nên detector bằng cả làn), hàng chờ 20 m, nên `queue_ratio` = 20 / 66,86 ≈ 0,30.

| Giá trị | Ý nghĩa |
| --- | --- |
| 0 | Không có xe đứng chờ |
| 0,5 | Hàng chờ dài nửa detector |
| 1 | Hàng chờ phủ kín detector (có thể còn dài hơn) |

Đo bằng **mét** chứ không đếm xe, nên tự đúng với xe máy (xe máy ngắn, chiếm ít chỗ).

### 6.2. State là gì

**State** (lưu thành cột `obs`) là một danh sách số mô tả tình trạng một ngã tư tại một thời điểm. Model chỉ nhìn danh sách số này để chọn KEEP hay NEXT. Nó không biết đó là ngã tư nào.

Cấu trúc: **5 số cho mỗi pha** × P\_max pha, cộng **3 số chung**.

```text
state_dim = 5 × P_max + 3
```

### 6.3. Năm đặc trưng của mỗi pha (`FEATURE_ORDER`)

| # | Tên | Công thức | Khoảng | Ý nghĩa |
| --- | --- | --- | --- | --- |
| 1 | `phase_exists` | 1 nếu pha có thật, 0 nếu là ô điền thêm | {0, 1} | Phân biệt pha thật với chỗ trống |
| 2 | `queue_max` | max `queue_ratio` trên các làn vào của pha | [0, 1] | Hướng tệ nhất của pha kẹt tới đâu |
| 3 | `occupancy` | trung bình `occupancy / 100` các làn vào | [0, 1] | Mật độ xe trên làn vào |
| 4 | `speed_ratio` | trung bình (tốc độ trung bình / tốc độ cho phép) các làn vào; làn không có xe tính là 1 | [0, 1] | 1 là chạy thông, gần 0 là đứng yên |
| 5 | `downstream_occupancy` | trung bình `occupancy / 100` các **làn ra** mà pha cho xe đi vào; không có làn ra thì 0 | [0, 1] | Phía sau ngã tư có bị kẹt không; nếu có thì bật xanh cũng vô ích |

### 6.4. Ba đặc trưng chung (`GLOBAL_FEATURES`)

| Tên | Công thức | Ý nghĩa |
| --- | --- | --- |
| `green_elapsed_ratio` | `green_elapsed / 120`, kẹp [0, 1] | Pha xanh hiện tại đã sáng bao lâu so với max green |
| `past_min_green` | 1 nếu `green_elapsed` ≥ 10, ngược lại 0 | Đã được phép chuyển pha chưa. Vì model chỉ được hỏi ở điểm quyết định, giá trị này luôn bằng 1 khi model nhìn thấy; vẫn giữ để không đổi hợp đồng state (D-016) |
| `n_phases_ratio` | `n_green_phases / P_max` | Ngã tư này có bao nhiêu pha so với ngã tư nhiều pha nhất |

### 6.5. P\_max và xoay pha

**P\_max** là số pha xanh **lớn nhất** trong các đèn có ít nhất 2 pha xanh của bản đồ. Bản đồ `dbp` có P\_max = 3, nên state dài 5 × 3 + 3 = **18 số**.

Ngã tư có ít pha hơn P\_max thì các ô pha thừa **điền 0** (`phase_exists = 0`).

**Xoay pha (`phase_rotation = "current_first"`)**: trước khi xếp, danh sách pha được xoay để **pha đang xanh luôn đứng đầu**, pha kế đứng thứ hai. Nhờ vậy vị trí 0–4 luôn có nghĩa "pha đang xanh" và vị trí 5–9 luôn có nghĩa "pha sẽ xanh nếu NEXT", ở mọi ngã tư. Một model dùng chung cho mọi đèn học dễ hơn nhiều.

### 6.6. Ví dụ đầy đủ: state của đèn `411925946`

Đèn có 2 pha xanh, đang xanh ở `phase_index = 1` được 30 giây. Số đo:

| | Pha xanh 0 (`GGgrrrrGgg`) | Pha xanh 1 (`rrrGGGGrrr`), **đang xanh** |
| --- | --- | --- |
| `queue_ratio` các làn vào | 0,40; 0,10 | 0,05; 0,00 |
| occupancy các làn vào | 35 %; 12 % | 8 %; 4 % |
| tốc độ / tốc độ cho phép | 0,20; 0,90 | 0,95; làn trống nên 1 |
| occupancy các làn ra | 10 %; 30 % | 15 % |

Sau khi xoay, pha 1 đứng đầu, pha 0 đứng thứ hai, ô thứ ba điền 0:

```text
vị trí  tên                     giá trị   giải thích
──────  ──────────────────────  ───────   ─────────────────────────────────
 0      phase_exists              1        ┐
 1      queue_max                 0.05     │ ô 0: pha đang xanh (phase_index 1)
 2      occupancy                 0.06     │ (8 + 4) / 2 / 100
 3      speed_ratio               0.975    │ (0.95 + 1) / 2
 4      downstream_occupancy      0.15     ┘
 5      phase_exists              1        ┐
 6      queue_max                 0.40     │ ô 1: pha kế (phase_index 0)
 7      occupancy                 0.235    │ (35 + 12) / 2 / 100
 8      speed_ratio               0.55     │ (0.20 + 0.90) / 2
 9      downstream_occupancy      0.20     ┘ (10 + 30) / 2 / 100
10–14   (năm số 0)                0        ô 2: đèn này không có pha thứ ba
15      green_elapsed_ratio       0.25     30 / 120
16      past_min_green            1        30 ≥ 10
17      n_phases_ratio            0.667    2 / 3
```

Đọc bằng lời: pha đang xanh gần như không còn xe, trong khi pha kia có hàng chờ 40 % detector và xe gần như đứng yên. Một model tốt sẽ chọn NEXT.

---

## 7. Reward và chiết khấu

Code: `intellilight_core/reward.py`.

### 7.1. Reward là gì

**Reward** là con số chấm điểm một quyết định: quyết định lúc t tốt hay xấu, đo bằng hàng chờ sau đó. Model học để làm tổng reward lớn nhất. Reward tính theo hai tầng.

**Tầng 1: reward tại một mốc lưới τ**, hàm `reward()` trong code:

```text
r(τ) = − trung bình trên các pha xanh p của ( max queue_ratio trên các làn vào của p, đo lúc τ )
```

- Luôn nằm trong [−1, 0]. **Càng gần 0 càng tốt.**
- Chỉ dùng làn có `role = "in"`.
- Một làn do hai pha phục vụ được tính trong cả hai pha.

**Tầng 2: reward của một bài học** (D-015, hàm `lesson_reward()`). Bài học đi từ điểm quyết định t tới điểm quyết định kế tiếp t\_next, dài k = dt / 5 bước. Reward của nó cộng r tại **mọi** mốc trong (t, t\_next], mốc càng xa càng nhân nhỏ đi:

```text
R_t = r(t+5) + γ · r(t+10) + γ² · r(t+15) + … + γ^(k−1) · r(t_next)
```

Lý do: mỗi 5 giây có xe chờ đều phải bị tính phạt. Nếu chỉ lấy r(t\_next), một bài học NEXT dài 15 giây chỉ bị phạt một lần, nên NEXT trông rẻ hơn thật và model sẽ đổi pha quá nhiều.

### 7.2. Ví dụ từng bước: reward tại một mốc

Đây là ca `architecture_example` trong `step_cases` của `contracts/reward_vectors.json`. Đèn có 3 pha, `queue_ratio` đo lúc τ = 605:

| Pha | Làn vào và `queue_ratio` | max của pha |
| --- | --- | --- |
| 0 | a1 = 0,25; a2 = 0,10 | 0,25 |
| 1 | b1 = 0,35 | 0,35 |
| 2 | c1 = 0,20; c2 = 0,05 | 0,20 |

Trung bình = (0,25 + 0,35 + 0,20) / 3 = 0,267, nên **r(605) = −0,27**.

### 7.3. Ví dụ từng bước: reward của một bài học

Tiếp tục ví dụ dòng thời gian ở mục 4.6: NEXT lúc 600, quyết định kế lúc 615, nên k = 3.

| Mốc τ | max `queue_ratio` theo pha | r(τ) | Hệ số | Đóng góp |
| --- | --- | --- | --- | --- |
| 605 (bị ép) | 0,25; 0,35; 0,20 | −0,267 | 1 | −0,267 |
| 610 (bị ép) | 0,20; 0,30; 0,25 | −0,25 | γ = 0,9 | −0,225 |
| 615 (quyết định kế) | 0,15; 0,30; 0,24 | −0,23 | γ² = 0,81 | −0,186 |

Cộng lại: **R = −0,678, làm tròn −0,68**. Đây là ca `architecture_next_600_615` trong `lesson_cases` của `contracts/reward_vectors.json`; tệp này còn có các ca k = 1, 2 và 5 mà Spark `etl` phải tính đúng. Bài học là (state lúc 600, NEXT, −0,68, state lúc 615, dt = 15, `n_steps` = 3).

### 7.4. `REWARD_SPEC`

Năm tham số mô tả công thức, cộng γ, để Spark dựng đúng công thức mà không phải tự viết lại. `REWARD_SPEC.as_dict()` trả cả sáu khóa:

| Trường | Giá trị | Nghĩa |
| --- | --- | --- |
| `lane_role` | `in` | Chỉ dùng làn vào |
| `phase_agg` | `max` | Gộp các làn trong một pha bằng max |
| `tls_agg` | `mean` | Gộp các pha của một đèn bằng trung bình |
| `sign` | −1 | Đổi dấu: hàng chờ là điều xấu |
| `step_agg` | `discounted_sum` | Gộp các mốc của một bài học bằng tổng có chiết khấu (D-015) |
| `gamma` | lấy từ `CONFIG.gamma` | Spark đọc qua `REWARD_SPEC.as_dict()`; không khai báo hằng số thứ hai (D-015) |

### 7.5. Chiết khấu (γ, `discount`)

Model không chỉ nhìn reward ngay lập tức mà cả reward tương lai, nhưng tương lai càng xa càng ít quan trọng. **γ = 0,9 cho mỗi 5 giây**: reward 5 giây sau nặng 0,9, 10 giây sau nặng 0,81…

Sau một bài học dài k bước, giá trị tương lai Q(next\_state) được nhân γ^k = γ^(dt/5) (hàm `discount(dt_s)`). Mục tiêu học của Trainer là R + γ^k · max Q(next\_state, ·):

| dt | `discount(dt)` |
| --- | --- |
| 5 | 0,9 |
| 10 | 0,81 |
| 15 | 0,729 |

---

## 8. Các bảng dữ liệu (bronze, silver, gold)

Dữ liệu lưu dạng **bảng** (giống sheet Excel: cột có tên, mỗi dòng một bản ghi), trong tệp **Parquet** (định dạng bảng nén, đọc nhanh theo cột). Định nghĩa chính xác: `intellilight_core/schema.py` và tệp `contracts/bronze_schema.json`.

### 8.1. Ba vùng dữ liệu

| Vùng | Ý nghĩa | Ai ghi | Ai đọc |
| --- | --- | --- | --- |
| **bronze** | Log thô, đúng như worker ghi. Không sửa, không chuẩn hóa | Simulation Worker, Live Simulator | Spark |
| **silver** | Bronze đã ép kiểu, bỏ trùng, ghép thêm bảng tĩnh, chỉ giữ run hoàn tất | Spark `etl` | Spark `analytics` |
| **gold** | Thứ rút ra được: bài học cho Trainer, KPI, quyết định thăng cấp | Spark | Trainer, Promoter, Web |

Tên lấy theo huy chương: đồng → bạc → vàng, càng lên càng tinh.

Ngoài ra có **hai bảng tĩnh** (`dim_tls`, `dim_lane`): mô tả bản đồ, sinh một lần cho mỗi bản đồ, không đổi theo run.

### 8.2. `dim_tls`: mỗi dòng là một đèn

| Cột | Kiểu | Đơn vị | Ý nghĩa | Ví dụ |
| --- | --- | --- | --- | --- |
| `tls_id` | string | | Mã đèn (mục 2.3) | `411925946` |
| `x`, `y` | float64 | m | Tọa độ đèn trong hệ tọa độ của bản đồ SUMO (không phải kinh độ, vĩ độ) | `2085.6`, `878.1` |
| `n_green_phases` | int8 | | Số pha xanh, tức độ dài `green_phases()`. Phải ≥ 1 | `2` |
| `native_type` | string | | Loại chương trình gốc | `actuated` |

Spark dùng `n_green_phases ≥ 2` để chọn đèn đưa vào `transitions` (D-005).

### 8.3. `dim_lane`: mỗi dòng là một cặp (làn, đèn)

| Cột | Kiểu | Đơn vị | Ý nghĩa | Ví dụ |
| --- | --- | --- | --- | --- |
| `lane_id` | string | | Mã làn (mục 2.2) | `-1162554504#0_0` |
| `tls_id` | string | | Đèn mà dòng này nói tới | `411925946` |
| `role` | string | | `in` (làn vào của đèn này) hoặc `out` (làn ra) | `in` |
| `phases` | list<int16> | | Các pha xanh liên quan: với làn vào là pha cho xe trên làn này đi; với làn ra là pha cho xe đi vào làn này. Đánh số như `phase_index` | `[0]` |
| `length_m` | float32 | m | Chiều dài làn | `66.86` |
| `detector_len_m` | float32 | m | Tổng chiều dài detector phủ, trong (0, 150] | `66.86` |
| `detector_id` | string | | Mã detector E2 trong `detectors.add.xml` | |
| `detector_lanes` | list<string> | | Các làn mà detector nhiều làn phủ, nối ngược dòng từ vạch dừng đến đủ 150 m (D-019). Không rỗng và luôn chứa `lane_id` | `["-1162554504#0_0", "…"]` |

**Khóa của bảng là cặp (`lane_id`, `tls_id`), không phải `lane_id` một mình.** Một làn nằm giữa hai ngã tư A và B có **hai dòng**:

| `lane_id` | `tls_id` | `role` |
| --- | --- | --- |
| `L` | A | `out` |
| `L` | B | `in` |

Ghép dữ liệu chỉ theo `lane_id` thì hàng chờ của B bị tính nhầm cho A.

### 8.4. `lane_obs`: mỗi dòng là một làn có detector tại một mốc 5 giây

| Cột | Kiểu | Đơn vị | Null? | Ý nghĩa |
| --- | --- | --- | --- | --- |
| `run_id` | string | | | Run nào |
| `sim_time` | int32 | s | | Mốc lưới; số đo của khoảng (sim\_time − 5, sim\_time] |
| `lane_id` | string | | | Làn nào |
| `tls_id` | string | | | Đèn nào (ghép với `dim_lane` theo cả hai cột) |
| `jam_length_m` | float32 | m | | Hàng chờ dài nhất detector thấy trong khoảng 5 giây, ≥ 0 (D-037) |
| `detector_len_m` | float32 | m | | Chiều dài detector, > 0 |
| `queue_ratio` | float32 | | | `jam_length_m / detector_len_m`, trong [0, 1]. Worker tính sẵn bằng `features` |
| `occupancy` | float32 | % | | 0–100, **giữ đơn vị gốc của SUMO** (D-012). `features` mới chia 100 |
| `mean_speed` | float32 | m/s | **có** | Tốc độ trung bình; **null khi không có xe** (SUMO trả −1, worker đổi thành null) |
| `vehicle_count` | int32 | xe | | Số xe detector thấy, ≥ 0 |

Ví dụ một dòng:

| run\_id | sim\_time | lane\_id | tls\_id | jam\_length\_m | detector\_len\_m | queue\_ratio | occupancy | mean\_speed | vehicle\_count |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| g1-collect-017 | 605 | -1162554504#0\_0 | 411925946 | 20.0 | 66.86 | 0.299 | 35.0 | 4.4 | 6 |

Theo D-037: mỗi mốc lưới, từ giây 5 tới lúc run dừng (gồm warm-up và giai đoạn xả), có một dòng cho **mọi** dòng (`lane_id`, `tls_id`) của `dim_lane`, cả `in` lẫn `out`, kể cả của đèn một pha xanh. Reward và mức ùn tắc chỉ dùng dòng `in` khi ghép với `dim_lane`. `transitions` và KPI chỉ lấy khoảng đo bằng `in_measure_window` (D-038).

### 8.5. `signal_decision`: mỗi dòng là một đèn tại một mốc lưới trong pha xanh

Giống sổ nhật ký của tủ điều khiển đèn. Mỗi mốc 5 giây trong pha xanh có một dòng, dù là điểm quyết định hay mốc bị ép (mục 4.5). Đèn chỉ có một pha xanh không có dòng nào, vì không dựng được `obs`; mốc lưới cuối của run cũng không có dòng, vì không còn bước kế để biết hành động (D-037).

| Cột | Kiểu | Đơn vị | Null? | Ý nghĩa |
| --- | --- | --- | --- | --- |
| `run_id` | string | | | Run nào |
| `sim_time` | int32 | s | | Thời điểm quyết định, trên lưới 5 giây |
| `tls_id` | string | | | Đèn nào |
| `mode` | string | | | Ai quyết định (mục 5.4) |
| `obs` | list<float32> | | | **Vector state đúng như đã đưa vào model** (mục 6). Đúng 5 × P\_max + 3 số hữu hạn, cùng độ dài trong cả run |
| `action_requested` | int8 | | **có** | 0 = KEEP, 1 = NEXT; có giá trị **đúng khi** `mode` là `model` hoặc `random` và mốc không bị ép |
| `action_applied` | int8 | | | 0 hoặc 1: hành động thật sự xảy ra |
| `prob` | float32 | | | Xác suất chính sách chọn hành động này, trong (0, 1] |
| `rejected_reason` | string | | **có** | null, `min_green` hoặc `max_green` |
| `phase_index` | int16 | | | Pha xanh đang sáng, theo `green_phases()` (mục 5.1) |
| `green_elapsed` | int32 | s | | Pha xanh đã sáng bao nhiêu giây |
| `forced_reason` | string | | **có** | null ở điểm quyết định; `min_green` hoặc `max_green` ở mốc bị ép (D-016). Luôn khớp `phases.forced_reason(green_elapsed)` |
| `applied_sim_time` | float64 | s | **có** | Lúc hành động thật sự được áp dụng ở Live, ≥ `sim_time` và có thể lẻ giây; null ngoài run `live` (D-020, D-035) |
| `model_version` | string | | **có** | Model của run hoặc của response; có giá trị **đúng khi** `mode` là `model`, kể cả ở mốc bị ép (D-021, D-035) |

Luật kiểm thêm ở mốc bị ép (D-016, D-035): `action_requested` null và `prob` = 1,0; với `mode` là `model`, `random` hoặc `fallback`, `action_applied` phải đúng hành động bị ép (KEEP ở `min_green`, NEXT ở `max_green`). Dòng `native` và `override` không bị hợp đồng ràng buộc `action_applied`. Từ D-038, pha xanh native dài ít nhất 15 giây nên dòng native của worker luôn mang đúng hành động bị ép; test trọn vòng của worker kiểm điều này. Mọi dòng có `mode` là `native`, `fallback` hoặc `override` có `prob` = 1,0.

Ví dụ một dòng (không ghi ba cột cuối: `forced_reason` = null, `applied_sim_time` = null, `model_version` = `v0`):

| run\_id | sim\_time | tls\_id | mode | obs | action\_requested | action\_applied | prob | rejected\_reason | phase\_index | green\_elapsed |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| g1-collect-017 | 600 | 411925946 | model | [1, 0.05, …] | 1 | 1 | 0.85 | null | 1 | 30 |

`prob` = 0,85 vì run thế hệ 1 có ε = 0,3, nên hành động model thích có `prob` = 1 − 0,15.

### 8.6. `probe`: mỗi dòng là một xe tại một giây

Giống dữ liệu GPS, nhưng do SUMO ghi. **Model không dùng** bảng này để quyết định; nó chỉ dùng để chấm điểm (`node_delay`). Chỉ ghi từ giây 900. Đo ở mốc 3 trên `dbp`: 0,18–0,73 triệu dòng mỗi run tùy mức lưu lượng, cùng cỡ với `lane_obs`.

| Cột | Kiểu | Đơn vị | Ý nghĩa |
| --- | --- | --- | --- |
| `run_id` | string | | Run nào |
| `sim_time` | int32 | s | Giây mô phỏng (mỗi giây, không theo lưới 5 giây) |
| `veh_id` | string | | Mã xe |
| `vtype` | string | | Loại xe |
| `edge_id` | string | | Cạnh xe đang chạy |
| `lane_id` | string | | Làn xe đang chạy |
| `pos` | float32 | m | Vị trí tính từ đầu làn |
| `speed` | float32 | m/s | Tốc độ tức thời |
| `x`, `y` | float64 | m | Tọa độ trong bản đồ SUMO |

### 8.7. `trip`: mỗi dòng là một xe

Theo D-018, bảng có **mọi xe được sinh ra**: đã tới đích, chưa tới đích khi run dừng, hoặc chưa chen được vào mạng. Lý do: nếu chỉ giữ xe đã tới đích, một chính sách gây kẹt sẽ giữ lại đúng những xe chờ lâu nhất trong mạng, nên thời gian chờ trung bình trông lại thấp hơn.

| Cột | Kiểu | Đơn vị | Ý nghĩa |
| --- | --- | --- | --- |
| `run_id` | string | | Run nào |
| `veh_id` | string | | Mã xe |
| `vtype` | string | | Loại xe |
| `depart` | float64 | s | Lúc xe vào mạng; theo D-018 là null nếu xe chưa chen được vào mạng (SUMO ghi −1) |
| `arrival` | float64 | s | Lúc xe tới đích; theo D-018 là null nếu chưa tới đích (SUMO ghi −1) |
| `duration` | float64 | s | `arrival − depart`: thời gian đi |
| `waiting_time` | float64 | s | Tổng thời gian gần như đứng yên |
| `time_loss` | float64 | s | Thời gian mất so với chạy đúng tốc độ mong muốn |
| `route_length` | float64 | m | Quãng đường đi |
| `depart_delay` | float64 | s | Xe phải chờ bao lâu mới chen được vào mạng, ≥ 0 (D-018) |
| `finished` | bool | | Xe đã tới đích chưa khi run dừng; luôn bằng "`arrival` khác null" (D-018) |

Thời gian chờ dùng cho KPI là **W = `waiting_time` + `depart_delay`**, để xe không chen được vào mạng vẫn bị tính chờ.

### 8.8. `run_meta`: mỗi dòng là một run

Thẻ lý lịch của run: chạy gì, bằng gì, mất bao lâu.

| Cột | Kiểu | Null? | Ý nghĩa |
| --- | --- | --- | --- |
| `run_id` | string | | Mã run |
| `generation` | int32 | | Thế hệ |
| `stage` | string | | `collect`, `eval`, `test`, `live` |
| `policy` | string | | `model`, `native`, `random` |
| `model_version` | string | **có** | Model đã chạy, ví dụ `v2`; null khi chạy native hoặc ngẫu nhiên |
| `scenario_id` | string | | Kịch bản |
| `demand` | string | | `low`, `mid`, `high` |
| `mix` | string | | Cơ cấu xe |
| `route_seed`, `sumo_seed` | int32 | | Hai seed (mục 3.3) |
| `epsilon` | float32 | | ε dùng trong run, trong [0, 1] |
| `warmup_s` | int32 | | Thời gian warm-up (900) |
| `duration_s` | int32 | | Thời gian mô phỏng không tính giai đoạn xả (4500); giai đoạn xả nằm ở `cooldown_s` (D-035) |
| `n_teleports` | int32 | | Số lần teleport |
| `sim_speed` | float32 | | Giây mô phỏng mỗi giây thật: đo tốc độ worker |
| `pod` | string | **có** | Tên pod Kubernetes đã chạy run; null khi chạy trên laptop |
| `started_at`, `finished_at` | timestamp | | Giờ thật bắt đầu và kết thúc |
| `cooldown_s` | int32 | | Thời gian giai đoạn xả thật sự chạy, trong [0, 900] (D-018) |
| `n_inserted` | int32 | | Số xe đã vào mạng (D-018) |
| `n_pending_insert` | int32 | | Số xe còn chờ chèn vào mạng khi run dừng (D-018) |

### 8.9. Silver

Cùng các bảng bronze nhưng đã làm sạch: ép đúng kiểu, bỏ dòng trùng, ghép thêm thông tin từ `dim_tls` và `dim_lane`, và chỉ giữ run có trong manifest và có tệp `_SUCCESS`.

### 8.10. Gold

**`transitions`**: mỗi dòng là **một bài học** cho Trainer. Spark ghép mỗi điểm quyết định với điểm quyết định kế tiếp của cùng đèn, và với `lane_obs` tại mọi mốc nằm giữa hai điểm đó. Mốc bị ép không thành bài học riêng.

| Cột | Lấy từ | Ý nghĩa |
| --- | --- | --- |
| `run_id`, `tls_id`, `sim_time` | dòng `signal_decision` có `forced_reason` null, lúc t | Khóa |
| state (`obs`) | `obs` lúc t | Tình trạng trước khi hành động |
| action (`action_applied`) | lúc t | Hành động thật sự xảy ra |
| `reward` | `lane_obs` tại mọi mốc trong (t, t\_next] (mục 7.1) | Điểm của hành động |
| `next_state` | `obs` của điểm quyết định kế tiếp | Tình trạng sau khi hành động |
| `dt` | t\_next − t | Độ dài bài học, giây |
| `n_steps` | dt / 5 | Số bước 5 giây; Trainer nhân Q tương lai với γ^`n_steps` (D-015; cột của `transitions`, làm ở mốc 6) |
| `mode`, `prob` | lúc t | Để lọc theo nguồn và ước lượng ngoài chính sách |
| `source` | `sim` hoặc `live` | Bài học từ run mô phỏng hay từ log Live (thí nghiệm E8b chọn theo cột này) |

Dòng cuối mỗi (run, đèn) không có bước kế tiếp nên bị bỏ.

Schema của `transitions` nằm ở `intellilight_core.schema.GOLD_SCHEMAS`, tệp golden là `contracts/gold_schema.json` (D-040). Không có cột `generation`: thế hệ nằm trong đường dẫn `gold/transitions/generation=<g>/`, giống bronze. `reward` là float64, `obs` và `next_state` là list float32. Luật kiểm gồm `n_steps` = `dt` / 5 và reward nằm trong [−(1 − γ^k) / (1 − γ), 0].

Các bảng gold khác do Spark `analytics` tạo từ các run thi của thế hệ (`intellilight_spark_jobs.analytics`, D-041). Schema ở `GOLD_SCHEMAS`, tệp golden `contracts/gold_schema.json`. **Vai trò** (`role`) của một run thi: `candidate` (model `v<g>` của thế hệ), `current` (model đang phục vụ), `native`. Khi native đang là current (thế hệ 1), mốc so sánh `current` chính là các run native.

| Bảng | Mỗi dòng là | Dùng để |
| --- | --- | --- |
| `run_kpi` | Một run thi | KPI của xe KPI (mục dưới) |
| `policy_compare` | Một cặp chính sách × mức lưu lượng | So `policy` với `baseline` bằng log tỷ lệ thời gian chờ, kèm khoảng tin cậy (mục 12) |
| `node_delay` | Một ô (vai trò × đèn × hướng vào) | Độ trễ khi qua hướng vào của ngã tư, tính từ `probe` |
| `promotion_decision` | Một ứng viên (một thế hệ) | Kết quả bốn điều kiện thăng cấp |
| `generation_summary` | Một thế hệ | Model phục vụ sau quyết định so với native; vẽ đường cong học |
| `tls_hotspot` | Vai trò × đèn × khung 5 phút | Bản đồ nhiệt (mốc 11): `role`, `tls_id`, `window_start` (đầu khung, bội 300 giây trong khoảng đo), `mean_queue_ratio` (các làn vào), `n_samples` |
| `ope_compare` | Một ứng viên | FQE trên log Live cạnh kỳ thi (mốc 11, D-024): `fqe_value` (null khi chưa có bài học Live), `fqe_lessons`, `exam_discounted_return`, `exam_runs`, `gap` = FQE − kỳ thi |

**Xe KPI:** xe có giờ xuất phát dự kiến trong [900, 4500). Giờ dự kiến = `depart` − `depart_delay`; xe chưa chen được vào mạng thì dùng lúc dừng run thay cho `depart` (D-018).

**`run_kpi`**

| Cột | Ý nghĩa |
| --- | --- |
| `run_id`, `role`, `policy`, `model_version`, `scenario_id`, `demand`, `sumo_seed` | Run thi và vai trò của nó |
| `n_vehicles` | Số xe KPI |
| `mean_travel_time_s`, `p95_travel_time_s` | Thời gian đi = `duration` + `depart_delay` (xe chưa xong tính đến lúc dừng) |
| `mean_wait_s` | W = `waiting_time` + `depart_delay` (D-018), trung bình mỗi xe |
| `mean_time_loss_s` | `time_loss` + `depart_delay` |
| `arrival_rate` | Tỷ lệ xe KPI tới đích (`finished`) |
| `n_teleports` | Teleport của cả run, gồm giai đoạn xả |
| `mean_queue_ratio` | Trung bình `queue_ratio` các làn vào trong khoảng đo |
| `rejected_share` | Tỷ lệ yêu cầu bị bộ điều khiển từ chối; khác 0 là lỗi |
| `discounted_return` | Trung bình return có chiết khấu từ mỗi điểm quyết định (đèn ≥ 2 pha, trong khoảng đo, cách lúc dừng run ≥ 300 s) đến hết run (D-024) |

**`policy_compare`**: `policy` (`candidate`, `current`), `baseline` (`current`, `native`), `demand` (`all`, `low`, `mid`, `high`), `n_pairs`, `mean_d`, `ci_low`, `ci_high`, `pct_change` = exp(`mean_d`) − 1.

**`node_delay`**: `role`, `tls_id`, `in_edge_id`, `n_vehicles`, `median_delay_s`, `mean_delay_s`. **Hướng vào** của đèn = cạnh vào cùng các cạnh mà detector làn vào nối qua (`detector_lanes`). Độ trễ = số giây xe có mặt trên hướng vào − thời gian thông thoáng (phân vị 10 của chính đại lượng đó trong các run native mức `low` của kỳ thi, theo loại xe).

**`promotion_decision`**: `generation`, `candidate_version` (= `v<generation>`), `current_version` (null = native), `wait_ci_high`, `wait_ok`, `arrival_drop_pp`, `arrival_ok`, `teleports_candidate`, `teleports_current`, `teleport_limit`, `teleport_ok`, `n_bad_cells`, `node_ok`, `promoted` (đúng khi cả bốn `*_ok` đúng).

**`generation_summary`**: `generation`, `candidate_version`, `previous_version`, `promoted`, `current_version` (sau quyết định), `vs_native_mean_d`, `vs_native_ci_low`, `vs_native_ci_high`, `vs_native_pct_change` (null khi native vẫn phục vụ).

--- | --- | --- |
| `run_kpi` | Một run | KPI: thời gian đi (trung bình, p95), thời gian chờ W, time loss, tỷ lệ đến đích, số teleport, tỷ lệ hàng chờ, tỷ lệ lệnh bị từ chối, `discounted_return` (return có chiết khấu trung bình, để so với FQE; D-024) |
| `policy_compare` | Một cặp chính sách × mức lưu lượng | So ứng viên với model hiện tại và với native bằng log tỷ lệ thời gian chờ, kèm khoảng tin cậy (mục 12) |
| `node_delay` | Một ô (đèn × hướng vào × chính sách) | Độ trễ khi qua từng ngã tư, tính từ `probe` |
| `tls_hotspot` | Vai trò × đèn × khung 5 phút | Hàng chờ trung bình, cho bản đồ nhiệt |
| `ope_compare` | Một ứng viên | FQE trên log Live cạnh return có chiết khấu của kỳ thi |
| `promotion_decision` | Một ứng viên | Kết quả bốn điều kiện thăng cấp |
| `generation_summary` | Một thế hệ | Model hiện tại so với native, có thăng cấp không; vẽ đường cong học |

---

## 9. Model và các tệp đi kèm

Code: `intellilight_core/model.py`. Mỗi phiên bản model là một thư mục `models/<version>/` gồm ba tệp.

### 9.1. `model.npz`: trọng số

Model là một mạng nơ-ron nhỏ (MLP): 18 số vào → 128 → 128 → 2 số ra.

```text
 state (18 số) ──► [W0, b0] ─ReLU─► 128 ──► [W1, b1] ─ReLU─► 128 ──► [W2, b2] ──► Q(KEEP), Q(NEXT)
```

| Mảng | Kích thước (P\_max = 3) | Nghĩa |
| --- | --- | --- |
| `W0`, `b0` | 18 × 128, 128 | Lớp 1 |
| `W1`, `b1` | 128 × 128, 128 | Lớp 2 |
| `W2`, `b2` | 128 × 2, 2 | Lớp ra: hai giá trị Q |

**Q(s, a)** là ước lượng "tổng reward có chiết khấu sẽ nhận được nếu làm a ở state s rồi sau đó làm tốt nhất". Model chọn hành động có Q lớn hơn; nếu bằng nhau thì chọn KEEP (`greedy_action`).

Tính bằng numpy (ba phép nhân ma trận, hàm `q_values`), nên worker và Policy Service không cần PyTorch.

### 9.2. `metadata.json`: lý lịch và hợp đồng state

```json
{"version": "v3", "generation": 3, "algo": "discrete_cql", "p_max": 3,
 "feature_order": ["phase_exists", "queue_max", "occupancy", "speed_ratio",
                   "downstream_occupancy"],
 "global_features": ["green_elapsed_ratio", "past_min_green", "n_phases_ratio"],
 "phase_rotation": "current_first",
 "norm": {"decision_period_s": 5, "min_green_s": 10, "max_green_s": 120},
 "signature": "6af438e23b66"}
```

| Trường | Nghĩa |
| --- | --- |
| `version` | Phiên bản, `v` + số |
| `generation` | Thế hệ sinh ra model |
| `algo` | Thuật toán: `discrete_cql` hoặc `double_dqn` |
| `p_max` | P\_max mà model được huấn luyện |
| `feature_order` | Thứ tự 5 đặc trưng mỗi pha (mục 6.3) |
| `global_features` | Thứ tự 3 đặc trưng chung (mục 6.4) |
| `phase_rotation` | Cách xoay pha: `current_first` |
| `norm` | Các hằng số dùng để chuẩn hóa state |
| `signature` | Chữ ký của hợp đồng state (mục 9.3) |

Từ `p_max` đến `norm` gọi chung là **hợp đồng state** (`StateContract`): mọi thứ quyết định cách tính ra vector state.

### 9.3. `signature`: chữ ký

Chữ ký = 12 ký tự hex đầu của sha256 của hợp đồng state (viết thành JSON chuẩn tắc: khóa sắp xếp, không khoảng trắng).

Mục đích: nếu worker tính state theo cách khác với cách model được huấn luyện (ví dụ thêm một đặc trưng), chữ ký lệch và model bị **từ chối** thay vì âm thầm đưa ra quyết định sai.

Chữ ký **không** gồm `version`, `generation` hay `algo` (D-009). Vì vậy đổi model mới mà cách tính state không đổi thì chữ ký vẫn như cũ.

### 9.4. `bindings.json` và `models/current.json`

- `bindings.json`: đèn nào do model điều khiển (mục 5.7).
- `models/current.json`: con trỏ tới model đang phục vụ. Chỉ lệnh `promote` được ghi tệp này.

```json
{"version": "v3", "generation": 3, "promoted_at": "2026-11-20T08:15:00Z"}
```

Trạng thái của một model trong Postgres: `candidate` (ứng viên, đang chờ thi), `current` (đang phục vụ), `rejected` (thi trượt).

---

## 10. API của Policy Service

Code hợp đồng: `intellilight_core/api.py`; OpenAPI đầy đủ: `contracts/policy_service.openapi.json`.

Một đường duy nhất: **`POST /v1/act`**. Đèn gửi state, nhận về hành động.

### 10.1. Request

```json
{"tls_id": "411925946", "state": [1, 0.05, 0.06, "..."], "signature": "6af438e23b66", "sim_time": 600}
```

| Trường | Nghĩa |
| --- | --- |
| `tls_id` | Đèn đang hỏi |
| `state` | Vector state (mục 6), số hữu hạn |
| `signature` | Chữ ký cách bên gửi tính state; phải khớp model đang nạp |
| `sim_time` | Tùy chọn: thời gian mô phỏng của bên gửi, để so với hạn ghi đè `until_sim_time`; số nguyên ≥ 0 (D-026) |

### 10.2. Response

```json
{"action": "NEXT",   "source": "model",    "prob": 0.95, "model_version": "v3"}
{"action": "NATIVE", "source": "override", "prob": 1.0,  "model_version": null}
```

| Trường | Giá trị | Nghĩa |
| --- | --- | --- |
| `action` | `KEEP`, `NEXT`, `NATIVE` | Việc đèn nên làm |
| `source` | `model` | Model chọn |
| | `explore` | Khám phá an toàn: đổi sang hành động còn lại với xác suất ε\_live |
| | `binding` | `bindings.json` gán đèn này là native, hoặc đèn không có trong `bindings.json` |
| | `override` | Người trực đang ghi đè đèn này về native |
| `prob` | (0, 1] | Xác suất chọn; luôn 1,0 khi `action` là `NATIVE` |
| `model_version` | `v3` hoặc null | Model đã trả lời |

Quy tắc ràng buộc: `NATIVE` được trả **đúng khi** `source` là `binding` hoặc `override`.

### 10.3. Lỗi

| Mã HTTP | `error` | Khi nào |
| --- | --- | --- |
| 409 | `signature_mismatch` | Chữ ký của request khác chữ ký model đang nạp |
| 422 | `bad_state_dim` | State sai số chiều |
| 422 | `invalid_request` | Request sai dạng |

Thân lỗi: `{"error": "...", "detail": "..."}`.

---

## 11. Nơi lưu dữ liệu (data lake)

Code: `intellilight_core/storage.py`.

### 11.1. Gốc data lake và fsspec

Mọi đường dẫn bắt đầu từ biến môi trường **`INTELLILIGHT_LAKE_URL`**:

| Môi trường | Giá trị |
| --- | --- |
| Laptop | `file:///home/<bạn>/Project/IntelliLight/data` |
| AWS | `s3://<tên bucket>` |

Code đọc ghi qua **fsspec**, một thư viện cho phép cùng một đoạn code đọc được cả `file://` lẫn `s3://`. Vì vậy không bao giờ viết cứng `s3://` hay đường dẫn máy cá nhân trong code (bất biến 7).

### 11.2. Bố cục

```text
static/<map>/                       net.xml, detectors.add.xml, dim_tls.parquet, dim_lane.parquet
scenarios/<scenario_id>/            routes.rou.xml, vtypes.add.xml, scenario.json
runs/generation=<g>/manifest.json
bronze/<table>/generation=<g>/run_id=<r>/part-00000.parquet, _SUCCESS
bronze/live/<table>/date=<d>/run_id=<r>/part-00000.parquet, _SUCCESS
silver/<table>/generation=<g>/...
gold/<table>/generation=<g>/...
models/<version>/                   model.npz, metadata.json, bindings.json
models/current.json
models/history/<promoted_at>.json   bản current.json cũ, giữ lại trước mỗi lần thăng cấp
reports/results.csv
reports/sessions/<start>/metrics.json   số liệu Prometheus của một buổi trên AWS, ghi trước khi xóa cụm (D-045)
gold/live_rounds/generation=<g>/rounds.json   các vòng Live đã vào transitions của thế hệ g; mỗi vòng thuộc đúng một thế hệ (D-046)
```

| Ký hiệu | Nghĩa |
| --- | --- |
| `generation=3`, `run_id=g3-collect-017` | Kiểu đặt tên thư mục "khóa=giá trị". Spark hiểu kiểu này và chỉ đọc đúng thư mục cần (phân vùng, partition) |
| `part-00000.parquet` | Phần thứ 0 của bảng. Một bảng lớn có thể chia nhiều phần |
| `_SUCCESS` | Tệp rỗng, ghi **sau cùng** khi run đã ghi xong mọi thứ. Không có nó thì coi như run chưa xong, Spark bỏ qua |

### 11.3. Ghi đúng một lần

Mỗi run ghi vào thư mục riêng của nó (`run_id=<r>`). Nếu pod bị tắt giữa chừng rồi chạy lại, nó xóa đúng thư mục đó (`reset_dir`), ghi lại từ đầu với tên file cố định (`part-00000.parquet`…), rồi mới ghi `_SUCCESS` (`mark_success`). Nhờ vậy không bao giờ có dữ liệu trùng (bất biến 8, D-014).

Chạy lại cùng một run cho đúng cùng dữ liệu, vì cả SUMO lẫn bộ chọn hành động ngẫu nhiên đều có seed cố định: RNG của mỗi đèn được seed từ `run_id` và `tls_id` (D-027).

### 11.4. Postgres: `models` và `promotions`

Bucket là nguồn sự thật; hai bảng này theo sau nó và dựng lại được từ nó (D-042). Trainer và Promoter ghi `models/` và `models/current.json` trước, rồi mới cập nhật Postgres theo cách idempotent, nên chạy lại một bước sẽ bù dòng còn thiếu. Kết nối bằng các biến chuẩn của libpq (`PGHOST`, `PGPORT`, `PGDATABASE`, `PGUSER`, `PGPASSWORD`); không có `PGHOST` (như `make loop`) thì không ghi Postgres, và chỉ `promote --rollback` từ chối chạy. Code: `intellilight_trainer.registry`.

| Bảng | Cột | Nghĩa |
| --- | --- | --- |
| `models` | `version` (khóa), `generation`, `algo`, `status`, `created_at`, `updated_at` | Một dòng mỗi phiên bản đã huấn luyện. `status`: `candidate` (vừa học), `current` (đang được `current.json` trỏ tới), `rejected` (trượt kỳ thi), `retired` (từng là current, đã bị thay) |
| `promotions` | `id`, `kind`, `version`, `generation`, `previous_version`, `reason`, `promoted_at` | Một dòng mỗi lần ghi `current.json`. `kind` là `promote` (qua kỳ thi) hoặc `rollback` (quay lui, bắt buộc có `reason`); `previous_version` null khi trước đó native phục vụ; `generation` và `promoted_at` đúng như con trỏ đã ghi. Duy nhất theo (`version`, `promoted_at`) |

### 11.5. Postgres của web (mốc 11, D-046)

Định nghĩa ở `intellilight_core.webdb`. Bước `sync` (image `trainer`) xóa rồi ghi lại bốn bảng đầu của một thế hệ từ gold của nó; Live ghi `live_state`; Backend ghi `overrides`, Policy Service đọc.

| Bảng | Cột | Nghĩa |
| --- | --- | --- |
| `generations` | `generation` (khóa), `candidate_version`, `promoted`, `previous_version`, `current_version`, `vs_native_pct_change`, `vs_native_ci_low`, `vs_native_ci_high`, `wait_ci_high`, `n_bad_cells`, `fqe_value`, `exam_discounted_return`, `synced_at` | Một dòng mỗi thế hệ đã thi: quyết định, điểm của đường cong học, FQE cạnh kỳ thi |
| `runs` | `run_id` (khóa), `generation`, `role`, `policy`, `model_version`, `scenario_id`, `demand`, `mean_wait_s`, `arrival_rate`, `n_teleports` | Một dòng mỗi run thi |
| `kpi_summary` | `generation`, `role`, `demand` (thêm `all`), `n_runs`, `mean_wait_s`, `mean_travel_time_s`, `arrival_rate`, `n_teleports`, `mean_queue_ratio` | KPI trung bình theo vai trò và mức |
| `hotspot_summary` | `generation`, `role`, `tls_id`, `window_start`, `mean_queue_ratio` | Bản đồ nhiệt, từ gold `tls_hotspot` |
| `live_state` | `tls_id` (khóa), `run_id`, `sim_time`, `link` (`cloud`, `fallback`, `native`), `program` (`rl`, `native`), `mode`, `model_version`, `queue_ratio`, `updated_at` | Trạng thái mới nhất của mỗi đèn trong vòng Live, ghi mỗi 10 giây mô phỏng; `link` = `native` là đèn gán native, không bao giờ hỏi |
| `live_congestion` | `tls_id`, `window_start` (khóa chung), `run_id`, `sim_window_start`, `level`, `colour` (`green`, `yellow`, `red`), `replayed`, `n_points`, `updated_at` | Mốc 12 (D-047): mức ùn tắc của một đèn trong một cửa sổ 1 phút, do Spark Streaming upsert. `window_start` theo đồng hồ luồng, `sim_window_start` theo giây của run; `tls_id` có tiền tố vùng nếu là sự kiện phát lại |
| `alerts` | `tls_id`, `window_start` (khóa chung), `run_id`, `sim_window_start`, `level`, `replayed`, `created_at`, `override_at` | Một cảnh báo mỗi đợt kẹt: cửa sổ đỏ thứ ba liên tiếp. Backend đặt `override_at` khi đã ghi đè đúng `tls_id` đó về native |

### 11.6. Streaming (mốc 12, D-033, D-047)

| Tên | Nghĩa |
| --- | --- |
| sự kiện (event) | Một dòng bronze cộng `event_time` (= `sim_time`) và `replayed`, gửi vào topic Kafka cùng tên bảng (`lane_obs`, `probe`, `signal_decision`); khóa Kafka là `tls_id` hoặc `edge_id` (`intellilight_core.stream`) |
| tiền tố vùng | `r<n>-` trước `tls_id`, `edge_id`, `lane_id` của mọi sự kiện phát lại, kể cả vùng đầu `r0-` (`region_id`, `split_region` trong `intellilight_core.ids`). Web bỏ tiền tố khi vẽ |
| mức ùn tắc (`level`) | Trung bình, trên các mốc 5 giây trong cửa sổ 1 phút, của −r(τ) tính theo `REWARD_SPEC` (bất biến 1). Xanh dưới 0,3; vàng 0,3 đến 0,7; đỏ trên 0,7 |
| cảnh báo | Cửa sổ đỏ thứ ba liên tiếp của một đèn; đỏ tiếp không sinh cảnh báo mới, phải có một cửa sổ không đỏ rồi đỏ lại 3 lần (`alert_due`) |
| đồng hồ luồng | (g × 1000 + NNN của `run_id`) × 10.800 + `event_time`, giây. Mỗi vòng Live và mỗi lần phát lại bắt đầu lại từ giây 0, còn watermark chỉ tiến; trên đồng hồ này run sau luôn đến sau (`stream_clock`) |
| query `live`, `replay` | Hai query Spark Streaming đọc cùng topic `lane_obs`, lọc theo `replayed`, mỗi query một watermark và một checkpoint dưới `checkpoints/streaming/<query>/` |
| watermark | 30 giây trên đồng hồ luồng: cửa sổ chốt khi đã thấy sự kiện muộn hơn cuối cửa sổ 30 giây; sự kiện đến sau đó bị bỏ |
| ghi đè tự động | Backend biến mỗi cảnh báo mới thành một dòng `overrides` cho đúng `tls_id` của nó, `until_sim_time` = cuối cửa sổ thứ ba + 600 giây |

---

## 12. Đánh giá và thăng cấp

### 12.1. Kỳ thi

- Ba chính sách chạy cùng 24 kịch bản thi (3 mức × seed 1001–1008), ε = 0:
  - **ứng viên** (`cand`): model vừa huấn luyện;
  - **hiện tại** (`curr`): model trong `current.json`;
  - **native**: chương trình gốc.
- Cùng kịch bản, cùng `sumo_seed`, nên chênh lệch giữa hai run chỉ do chính sách. Đây là **so sánh ghép cặp**.

### 12.2. Các đại lượng

| Ký hiệu | Nghĩa |
| --- | --- |
| W\_i^cand, W\_i^curr | Thời gian chờ trung bình mỗi xe ở kịch bản i, của ứng viên và của model hiện tại; W = `waiting_time` + `depart_delay` (D-018) |
| d\_i | ln(W\_i^cand / W\_i^curr), sàn 1 giây cho cả tử và mẫu (D-023). Âm là ứng viên chờ ít hơn. d = −0,1 nghĩa là chờ ít hơn khoảng 9,5 % (exp(−0,1) − 1) |
| bootstrap phân tầng | Cách ước lượng độ không chắc chắn: trong **từng** mức lưu lượng, rút ngẫu nhiên có lặp lại 8 seed; tính trung bình 24 giá trị d\_i; làm 10.000 lần. Phân tầng để mỗi lần rút vẫn giữ đúng 3 mức × 8 seed |
| khoảng tin cậy 95 % | Khoảng chứa trung bình thật với độ tin cậy 95 %. "Cận trên" là đầu phải của khoảng. Với 8 seed mỗi mức, khoảng này hơi hẹp hơn thật |
| tỷ lệ đến đích | Số xe tới đích / số xe **được sinh ra**, gồm cả xe còn chờ chèn vào mạng (D-018) |
| free-flow time | Thời gian qua một cạnh khi đường thông; lấy phân vị 10 từ các run native mức `low` |
| độ trễ ở ngã tư | Thời gian thật qua cạnh vào ngã tư trừ free-flow time |

### 12.3. Bốn điều kiện thăng cấp

| # | Tên | Điều kiện |
| --- | --- | --- |
| 1 | Chờ ít hơn | Trung bình d\_i nhỏ hơn 0 (D-051); cận trên khoảng tin cậy 95 % vẫn báo cáo, không còn là ngưỡng |
| 2 | Không bỏ sót xe | Tỷ lệ đến đích không giảm quá 2 điểm phần trăm so với model hiện tại |
| 3 | Không gây kẹt cứng | Tổng teleport của ứng viên, tính cả giai đoạn xả, ≤ max(1,1 × của hiện tại; của hiện tại + 5) |
| 4 | Không làm tệ ngã tư nào | Trong các ô đèn × hướng vào có ít nhất 200 lượt xe, tối đa 10 % số ô (làm tròn xuống) có độ trễ trung vị vượt cả 1,2 lần native lẫn native + 5 giây (D-048) |

Đạt cả bốn thì Promoter chép `current.json` cũ vào `models/history/` rồi ghi bản mới. Không đạt thì ứng viên bị đánh dấu `rejected`, model cũ chạy tiếp. Mỗi lúc chỉ một thế hệ chạy (Argo mutex).

**Quay lui (rollback):** `promote --rollback <version>` đưa một phiên bản đã từng là current trở lại, không qua kỳ thi, có ghi lý do. Đây là ngoại lệ duy nhất của quy tắc "mọi model phải qua kỳ thi" (D-025).

---

## 13. Hằng số cấu hình

Code: `intellilight_core/config.py`, đối tượng `CONFIG`. Mọi hằng số nằm ở đây, không viết thẳng vào code nơi khác.

| Tên | Giá trị | Nghĩa |
| --- | --- | --- |
| `decision_period_s` | 5 | Chu kỳ quyết định và lưới thời gian |
| `min_green_s` | 10 | Min green |
| `max_green_s` | 120 | Max green |
| `gamma` | 0,9 | Hệ số chiết khấu mỗi 5 giây |
| `detector_max_len_m` | 150 | Chiều dài tối đa của detector |
| `warmup_s` | 900 | Thời gian warm-up |
| `measure_s` | 3600 | Thời gian đo |
| `cooldown_max_s` | 900 | Giai đoạn xả tối đa sau giây 4500 (D-018) |
| `time_to_teleport_s` | 300 | Kẹt bao lâu thì bị teleport |
| `map_max_teleport_share` | 0,01 | Ngưỡng teleport của run native mức `high` khi kiểm bản đồ (mốc 2, D-036) |
| `train_generations` | 3 | Trainer học từ `transitions` của 3 thế hệ thu thập gần nhất |
| `hidden_units` | 128 | Số nơ-ron mỗi lớp ẩn của MLP |
| `learning_rate`, `batch_size` | 1e-3, 512 | Adam và cỡ batch của Trainer |
| `target_update_steps`, `gradient_steps` | 1000, 50.000 | Chép mạng target sau mỗi 1000 bước; tổng số bước gradient |
| `cql_alpha` | 1,0 | Hệ số phạt của Discrete CQL |
| `native_min_green_s` | 15 | Tính ra: `min_green_s` + `decision_period_s`. Cận dưới của pha xanh native (D-038) |
| `measure_window` | (900, 4500) | Tính ra: [`warmup_s`, `warmup_s` + `measure_s`). Hàm `in_measure_window(sim_time)` dùng chung cho `transitions` và KPI (D-038) |
| `demand_factors` | low 0,6; mid 1,0; high 1,4; shifted 1,0 | Hệ số lưu lượng; `shifted` chỉ cho E8b (D-032) |
| `epsilon_first` | 0,30 | ε thế hệ 1 |
| `epsilon_step` | 0,05 | ε giảm mỗi thế hệ |
| `epsilon_min` | 0,05 | ε tối thiểu |
| `random_next_prob` | 0,5 | Xác suất chính sách ngẫu nhiên thế hệ 0 chọn NEXT ở điểm quyết định; chốt bằng run thử (D-039) |
| `epsilon_live` | 0,05 | ε\_live của Policy Service |
| `collect_seed_block` | 100 | Run thu thập thứ i của thế hệ g dùng seed 100 g + i + 1; tối đa 100 kịch bản mỗi thế hệ (D-042) |
| `act_timeout_s` | 0,2 | Hạn trả lời của Policy Service, giây thật (D-020) |
| `fallback_after_failures`, `recover_after_successes` | 3; 5 | Số lần lỗi liên tiếp để vào FALLBACK; số lần trả lời liên tiếp để về CLOUD |
| `live_speedup_max` | 4,0 | k tối đa của Live |
| `max_apply_delay_s` | 0,8 | Tính ra: `act_timeout_s` × `live_speedup_max`; phải dưới một giây mô phỏng (D-043) |
| `model_reload_s`, `overrides_reload_s` | 10; 2 | Chu kỳ Policy Service đọc lại `models/current.json` và bảng `overrides` |
| `wait_floor_s` | 1,0 | Sàn của W và của trung vị độ trễ ở điều kiện 4 (D-023, D-041) |
| `bootstrap_resamples`, `bootstrap_seed`, `ci_level` | 10.000; 0; 0,95 | Bootstrap phân tầng của `policy_compare` |
| `max_arrival_drop_pp` | 2,0 | Điều kiện 2: tỷ lệ đến đích giảm tối đa 2 điểm % |
| `teleport_factor`, `teleport_slack` | 1,1; 5 | Điều kiện 3: ngưỡng = max(1,1 × hiện tại; hiện tại + 5) |
| `node_min_vehicles`, `node_delay_factor`, `node_delay_min_excess_s`, `node_max_bad_share` | 200; 1,2; 5 giây; 0,10 | Điều kiện 4 (D-041, nới ở D-048) |
| `free_flow_quantile` | 0,1 | Thời gian thông thoáng = phân vị 10 trong run native mức `low` của kỳ thi |
| `return_tail_s` | 300 | `discounted_return` bỏ điểm quyết định cách lúc dừng run dưới 300 giây (D-024) |

---

## 14. Thuật ngữ RL

| Thuật ngữ | Nghĩa |
| --- | --- |
| RL (học tăng cường) | Học cách ra quyết định bằng thử và nhận điểm (reward), thay vì học từ đáp án đúng |
| Agent | Bên ra quyết định; ở đây là model điều khiển đèn |
| State (s) | Thứ agent nhìn thấy (mục 6) |
| Action (a) | Thứ agent chọn: KEEP hoặc NEXT |
| Reward (r) | Điểm của một hành động (mục 7) |
| Transition (bài học) | Bộ (s, a, r, s', dt): một dòng của `transitions` |
| Policy (chính sách) | Quy tắc chọn hành động từ state: model, native, ngẫu nhiên |
| Behaviour policy | Chính sách đã **sinh ra** dữ liệu log. Khác với chính sách đang được học |
| Q-value | Ước lượng tổng reward có chiết khấu khi làm a ở s (mục 9.1) |
| Online RL | Agent vừa thử vừa học trong môi trường. Code cũ làm vậy |
| Offline RL | Học hoàn toàn từ log có sẵn, không thử thêm. Dự án làm vậy |
| DQN | Deep Q-Network: học Q bằng mạng nơ-ron |
| Double DQN | DQN cải tiến, bớt đánh giá Q quá cao. Dự án giữ làm đường cơ sở |
| CQL (Conservative Q-Learning) | Double DQN cộng một hình phạt khiến model **không tin** vào hành động hiếm thấy trong dữ liệu. Thuật toán chính của dự án |
| Khám phá (exploration) | Cố ý chọn hành động khác model thích, để dữ liệu có đủ cả hai hành động (mục 5.6) |
| OPE (ước lượng ngoài chính sách) | Ước lượng một chính sách mới sẽ tốt cỡ nào chỉ bằng log của chính sách cũ, không chạy thử |
| FQE (Fitted Q Evaluation) | Một cách làm OPE: học Q của chính sách mới trên log cũ |
| Target network | Bản sao Q cập nhật chậm, giúp huấn luyện ổn định ("target cập nhật mỗi 1000 bước") |
| Bước gradient, lr, batch | Một lần cập nhật trọng số; tốc độ học; số bài học dùng cho mỗi lần cập nhật |
| MLP, ReLU | Mạng nơ-ron gồm các lớp nối đầy đủ; hàm kích hoạt max(0, x) |

---

## 15. Thuật ngữ hạ tầng

| Thuật ngữ | Nghĩa |
| --- | --- |
| Kubernetes (k8s) | Hệ thống chạy và quản lý container trên nhiều máy |
| Pod | Đơn vị chạy nhỏ nhất của Kubernetes; một worker chạy trong một pod |
| Job, Indexed Job | Việc chạy xong thì dừng. Indexed Job chạy N pod, mỗi pod một chỉ số (mục 3.8) |
| Deployment | Dịch vụ chạy liên tục, ví dụ Policy Service |
| HPA | Tự tăng giảm số bản sao pod theo tải CPU |
| Node, node group | Máy ảo trong cụm; nhóm máy cùng loại: `system` (dịch vụ chạy liên tục), `batch` (Spot, co về 0), `serving` (chỉ bật cho E2) |
| Spot, on-demand | Máy giá rẻ có thể bị AWS thu hồi bất cứ lúc nào; máy giá thường không bị thu hồi |
| Cluster Autoscaler | Tự thêm hoặc bớt máy theo số pod đang chờ |
| EKS | Kubernetes do AWS quản lý |
| kind, MinIO | Kubernetes chạy trên laptop (cụm `intellilight`: control plane, node `system`, node `batch` có taint như pool Spot); giả lập S3 trên laptop, bản MinIO RELEASE.2025-07-23 của kho `bitnamilegacy` (D-042) |
| Spark Operator | Bộ điều khiển chạy Spark trên Kubernetes: mỗi `SparkApplication` là một job `etl` hoặc `analytics`, driver trên `system`, executor trên `batch`. Dùng bản 2.2.1, client submit Spark 3.5 (D-042) |
| S3, bucket | Kho lưu tệp của AWS; một "thùng" chứa tệp |
| Argo Workflows | Chạy chuỗi bước theo thứ tự (một thế hệ 7 bước) |
| WorkflowTemplate `generation` | Bản mẫu của một thế hệ trong Argo: `static` → (g > 0: `train` → `plan-exam` → `exam` → `analytics` → `promote`) → `plan-collect` → `collect` → `etl`; có mutex `generation` (D-041, D-042) |
| WorkflowTemplate `rollback` | Một bước `promote --rollback`; dùng chung mutex với `generation` nên không bao giờ ghi `current.json` cùng lúc với Promoter |
| Spark, driver, executor | Xử lý dữ liệu lớn song song; driver điều phối, executor làm việc |
| Terraform, Helm | Dựng hạ tầng AWS bằng code; cài ứng dụng vào Kubernetes bằng gói |
| Prometheus, Grafana | Thu thập số đo; vẽ biểu đồ |
| Postgres | Cơ sở dữ liệu nhỏ cho web: `generations`, `runs`, `models`, `promotions`, `overrides`… |
| Namespace `serving` | Policy Service và Live Simulator (mốc 9). Secret `lake-credentials` và `postgres-credentials` được `make local-up` tạo cả ở đây |
| `POLICY_MODEL_VERSION` | Biến môi trường ghim một phiên bản cho Policy Service thay cho `current.json`; chỉ trên kind và trong test, khi chưa có model thắng kỳ thi (D-043) |
| `INTELLILIGHT_POLICY_URL`, `INTELLILIGHT_EPSILON_LIVE` | Địa chỉ Policy Service của Live; ε\_live, đặt cùng một giá trị cho Policy Service và Live (Live ghi nó vào `run_meta.epsilon`) |
| `init-db` | Lệnh của image `policy-service`, chạy trong init container để tạo bảng `overrides`; tiến trình phục vụ chỉ đọc |
| `/metrics`, `/healthz` | Số đo Prometheus (`act_latency_seconds`, `act_responses_total`, `act_errors_total`, `overrides_stale_seconds`) và probe của Policy Service; không nằm trong OpenAPI |
| `overrides` | Bảng trong Postgres: đèn nào đang bị ép về native, vì sao, tới khi nào (`tls_id`, `reason`, `until` theo giờ thật, `until_sim_time` theo thời gian mô phỏng) |
| Kafka | Hàng đợi sự kiện của nhánh streaming |
| Spark Structured Streaming | Spark xử lý dữ liệu liên tục theo từng micro-batch, gom cửa sổ 1 phút |
| `event_time`, `replayed` | Hai cột thêm vào mỗi sự kiện streaming: thời điểm theo giây mô phỏng; sự kiện có phải phát lại từ log cũ không |
| Watermark | Thời gian chờ sự kiện đến trễ trước khi chốt một cửa sổ (30 giây) |
| Checkpoint | Nơi Spark Streaming lưu tiến độ, để chết rồi chạy lại không mất và không đếm trùng |
| Tiền tố vùng | `r0-`, `r1-`… gắn trước `tls_id`, `edge_id`, `lane_id` của sự kiện phát lại, để chúng không trộn với sự kiện live (D-033) |
| Mức ùn tắc | Trung bình −r(τ) của một đèn trong cửa sổ 1 phút; xanh dưới 0,3, vàng 0,3–0,7, đỏ trên 0,7 |
| k6 | Công cụ giả lập nhiều đèn gửi request để đo Policy Service (E2) |

---

## 16. Biến đã chốt nhưng chưa có trong code

Các biến dưới đây **đã chốt** trong `docs/decisions-log.md` nhưng **chưa có trong code**, vì thuộc bảng gold hoặc Postgres mà `intellilight_core` chưa định nghĩa. Chúng sẽ có khi làm mốc tương ứng. Mọi biến khác của D-015..D-033 đã có trong `intellilight_core` sau lần nâng hợp đồng.

Hiện không còn biến nào: `until_sim_time` của bảng `overrides` có từ mốc 9 (`intellilight_policy_service.overrides`, D-043).

---

## 17. Tra nhanh A–Z

| Tên | Là gì | Mục |
| --- | --- | --- |
| `action_applied` | Hành động thật sự xảy ra, 0 = KEEP, 1 = NEXT | 5.3 |
| `action_requested` | Hành động được đề nghị; null nếu không ai đề nghị | 5.3 |
| `act_timeout_s` | Hạn 200 ms cho một trả lời của Policy Service | 5.8, 13 |
| `actuated` | Loại đèn tự kéo dài pha xanh khi còn xe | 2.4 |
| `algo` | Thuật toán của model | 9.2 |
| `applied_sim_time` | Lúc hành động thật sự được áp dụng ở Live | 5.8, 8.5 |
| `arrival` | Lúc xe tới đích | 8.7 |
| `binding`, `bindings.json` | Đèn do model hay native điều khiển | 5.7 |
| biên pha xanh | Giây cuối của pha chuyển tiếp trước một pha xanh; chỗ duy nhất đổi `rl` ↔ `native` | 5.8 |
| bronze | Vùng log thô | 8.1 |
| CLOUD, FALLBACK | Trạng thái một đèn ở Live: áp dụng trả lời của Policy Service, hoặc chạy native | 5.8 |
| `cooldown_s`, giai đoạn xả | Tối đa 900 giây sau giây 4500, không sinh xe mới | 4.2, 8.8 |
| `collect_seed_block` | Seed thu thập 100 g + i + 1 | 3.8, 13 |
| CQL | Thuật toán offline RL bảo thủ | 14 |
| `current.json` | Con trỏ tới model đang phục vụ | 9.4 |
| `demand` | Mức lưu lượng low, mid, high | 3.2 |
| `depart` | Lúc xe vào mạng | 8.7 |
| `depart_delay` | Xe chờ bao lâu mới chen được vào mạng | 8.7 |
| `detector_id` | Mã detector E2 | 8.3 |
| `detector_lanes` | Các làn mà một detector nhiều làn phủ | 8.3 |
| `detector_len_m` | Chiều dài detector | 2.7, 8.3 |
| `dim_lane` | Bảng tĩnh: mỗi cặp (làn, đèn) | 8.3 |
| `dim_tls` | Bảng tĩnh: mỗi đèn | 8.2 |
| `discount` | γ mũ dt/5 | 7.5 |
| `discounted_return` | Return có chiết khấu trung bình của một run, để so với FQE | 8.10 |
| điểm quyết định | Mốc lưới mà cả KEEP và NEXT đều hợp lệ | 4.5 |
| `downstream_occupancy` | Độ chiếm làn ra của một pha | 6.3 |
| `dt` | t\_next − t | 4.3 |
| `duration` | Thời gian đi của xe (`trip`), hoặc thời gian pha (`tlLogic`) | 8.7, 2.4 |
| `duration_s` | Tổng thời gian mô phỏng của run | 8.8 |
| E2 | Loại detector phủ một đoạn làn | 2.7 |
| `edge_id` | Mã cạnh đường | 2.1 |
| `event_time`, `replayed` | Hai cột thêm vào sự kiện streaming | 15 |
| ε, `epsilon` | Xác suất khám phá | 5.6 |
| `explore` | Nguồn trả lời khi Policy Service khám phá | 10.2 |
| `fallback` | Đèn về native do mất kết nối | 5.4, 5.8 |
| `feature_order` | Thứ tự 5 đặc trưng mỗi pha | 6.3 |
| `finished` | Xe đã tới đích chưa khi run dừng | 8.7 |
| `forced_reason`, mốc bị ép | Mốc chỉ có một hành động hợp lệ; không hỏi chính sách | 4.5, 5.3 |
| FQE | Ước lượng ngoài chính sách | 14 |
| γ, `gamma` | Hệ số chiết khấu | 7.5 |
| `generation` | Thế hệ | 3.5 |
| `global_features` | 3 đặc trưng chung | 6.4 |
| gold | Vùng dữ liệu đã rút ra | 8.1, 8.10 |
| `green_elapsed` | Pha xanh đã sáng bao nhiêu giây | 4.4 |
| `green_elapsed_ratio` | `green_elapsed / 120` | 6.4 |
| `green_phases()` | Danh sách vị trí pha xanh | 5.1 |
| `INTELLILIGHT_LAKE_URL` | Gốc data lake | 11.1 |
| `jam_length_m` | Chiều dài hàng chờ | 2.7, 8.4 |
| `JOB_COMPLETION_INDEX` | Chỉ số pod trong Indexed Job | 3.8 |
| k | dt / 5 | 4.3 |
| KEEP | Giữ pha xanh thêm 5 giây | 5.2 |
| `lane_id` | Mã làn | 2.2 |
| `lane_obs` | Bảng số đo detector mỗi 5 giây | 8.4 |
| `label_action` | Gán nhãn KEEP/NEXT khi model không quyết định | 5.4 |
| `manifest.json` | Danh sách run của thế hệ | 3.8 |
| `map_id` | Tên bản đồ | 3.1 |
| max green, min green | 120 giây, 10 giây | 4.4 |
| `mean_speed` | Tốc độ trung bình trên detector; null khi không có xe | 8.4 |
| `mix` | Cơ cấu loại xe | 3.2 |
| `mode` | Ai quyết định dòng này | 5.4 |
| `model.npz` | Trọng số model | 9.1 |
| `model_version` | Phiên bản model đã chạy (cả run, hoặc từng quyết định) | 8.5, 8.8, 10.2 |
| `models` (Postgres) | Trạng thái từng phiên bản: candidate, current, rejected, retired | 11.4 |
| `metadata.json` | Lý lịch và hợp đồng state của model | 9.2 |
| `n_green_phases` | Số pha xanh của đèn | 8.2 |
| `n_inserted`, `n_pending_insert` | Số xe đã vào mạng; số xe còn chờ chèn | 8.8 |
| `n_phases_ratio` | `n_green_phases / P_max` | 6.4 |
| `n_steps` | k = dt / 5 của một bài học | 8.10 |
| `n_teleports` | Số teleport của run | 8.8 |
| NATIVE | Câu trả lời "để chương trình gốc chạy" | 5.2, 10.2 |
| `native` | Chương trình gốc của đèn | 2.6 |
| `native_type` | Loại chương trình gốc | 8.2 |
| NEXT | Bắt đầu chuyển sang pha xanh kế | 5.2 |
| `next_state` | State ở quyết định kế tiếp | 8.10 |
| `norm` | Hằng số chuẩn hóa state | 9.2 |
| `obs` | Vector state đã đưa vào model | 6.2, 8.5 |
| `occupancy` | Phần trăm detector bị xe chiếm | 2.7, 8.4 |
| `override`, `overrides` | Người trực ép đèn về native | 5.4, 15 |
| `overrides_stale_seconds` | Tuổi của bản `overrides` Policy Service đang dùng | 15 |
| P\_max, `p_max` | Số pha xanh lớn nhất của bản đồ | 6.5 |
| `phase_exists` | Pha có thật hay là ô điền thêm | 6.3 |
| `phase_index` | Vị trí pha xanh trong `green_phases()` | 5.1 |
| `phase_rotation` | Xoay để pha đang xanh đứng đầu | 6.5 |
| `phases` | Các pha xanh liên quan tới một làn | 8.3 |
| `pod` | Pod đã chạy run | 8.8 |
| `policy` | Chính sách của cả run | 5.5 |
| `POLICY_MODEL_VERSION` | Ghim phiên bản cho Policy Service, chỉ kind và test | 15 |
| `pos` | Vị trí trên làn | 8.6 |
| `probe` | Bảng vị trí xe mỗi giây | 8.6 |
| `prob` | Xác suất chính sách chọn hành động này | 5.6 |
| `promoted_at` | Lúc model được thăng cấp | 9.4 |
| `promotions` (Postgres) | Mỗi lần ghi `current.json`: thăng cấp hoặc quay lui kèm lý do | 11.4 |
| Q, `q_values` | Giá trị ước lượng của hành động | 9.1 |
| `queue_max` | max `queue_ratio` trên các làn của pha | 6.3 |
| `queue_ratio` | Hàng chờ / chiều dài detector | 6.1 |
| `rejected_reason` | Lý do từ chối đề nghị | 5.3 |
| reward | Điểm của quyết định: r(τ) tại một mốc, R\_t của một bài học | 7 |
| `REWARD_SPEC` | Các tham số mô tả công thức reward | 7.4 |
| `rl` | Chương trình đèn do worker điều khiển | 2.6 |
| `role` | `in` hoặc `out` | 2.2, 8.3 |
| `route_length` | Quãng đường xe đi | 8.7 |
| `route_seed` | Seed quyết định tuyến xe | 3.3 |
| `run_id` | Mã run | 3.7 |
| `run_meta` | Bảng lý lịch run | 8.8 |
| `scenario_id` | Mã kịch bản | 3.4 |
| `shifted` | Mức lưu lượng có hồ sơ lệch, chỉ cho E8b | 3.2 |
| `signal_decision` | Bảng nhật ký quyết định của đèn | 8.5 |
| `signature` | Chữ ký hợp đồng state | 9.3 |
| silver | Vùng log đã làm sạch | 8.1, 8.9 |
| `sim_speed` | Giây mô phỏng mỗi giây thật | 8.8 |
| `sim_time` | Thời điểm theo giây mô phỏng | 4 |
| `source` | Nguồn câu trả lời của Policy Service; ở `transitions` là `sim` hoặc `live` | 10.2, 8.10 |
| `speed_ratio` | Tốc độ / tốc độ cho phép | 6.3 |
| `stage` | Mục đích run | 3.6 |
| `--stage` (`worker run`) | Pod số k của Indexed Job chạy dòng thứ k của stage đó | 3.8 |
| state, `state_dim` | Vector mô tả ngã tư; số chiều = 5 × P\_max + 3 | 6.2 |
| `static` | Loại đèn thời gian cố định | 2.4 |
| `step_agg` | Cách gộp các mốc của một bài học: `discounted_sum` | 7.4 |
| `_SUCCESS` | Tệp đánh dấu run ghi xong | 11.2 |
| `sumo_seed` | Seed hành vi tài xế | 3.3 |
| t, t\_next | Thời điểm quyết định và quyết định kế tiếp | 4.3 |
| teleport | Xe kẹt quá 300 giây bị nhấc đi | 2.8 |
| `time_loss` | Thời gian mất do không chạy đúng tốc độ | 8.7 |
| tiền tố vùng | `r0-`, `r1-`… trên mã của sự kiện phát lại | 15 |
| `tlLogic` | Chương trình đèn trong `net.xml` | 2.4 |
| `tls_id` | Mã đèn | 2.3 |
| `transitions` | Bảng bài học cho Trainer | 8.10 |
| `trip` | Bảng chuyến đi của từng xe | 8.7 |
| `until`, `until_sim_time` | Hạn ghi đè theo giờ thật và theo thời gian mô phỏng | 15 |
| `vehicle_count` | Số xe detector thấy | 8.4 |
| `veh_id`, `vtype` | Mã xe, loại xe | 2.8 |
| W | Thời gian chờ dùng cho KPI: `waiting_time` + `depart_delay` | 8.7, 12.2 |
| `version` | Phiên bản model | 3.9 |
| `waiting_time` | Thời gian gần như đứng yên | 8.7 |
| warm-up, `warmup_s` | 900 giây đầu, không tính KPI | 4.2 |
| khoảng đo, `in_measure_window` | [900, 4500): KPI và điểm quyết định của `transitions` (D-038) | 4.2 |
| `x`, `y` | Tọa độ trong bản đồ SUMO | 8.2, 8.6 |

---

## 18. Những chỗ hay hiểu nhầm

1. **`phase_index` không phải số pha trong `tlLogic`.** Với đèn `411925946`, `phase_index = 1` là pha thứ 2 trong `tlLogic` (`rrrGGGGrrr`). Xem mục 5.1.
2. **`sim_time` không phải giờ thật.** Nó là giây kể từ đầu run. Giờ thật nằm ở `started_at`, `finished_at`.
3. **Học từ `action_applied`, không phải `action_requested`.** Đề nghị có thể bị từ chối; chỉ hành động thật sự xảy ra mới gây ra reward (bất biến 4).
4. **`occupancy` trong `lane_obs` là phần trăm (0–100), trong state là [0, 1].** Bronze giữ đơn vị gốc; chỉ `features` mới chia 100.
5. **`mean_speed` null nghĩa là "không có xe", không phải "tốc độ 0".** Trong state, làn không có xe có `speed_ratio` = 1 (thông thoáng).
6. **Ghép `lane_obs` với `dim_lane` phải theo cả (`lane_id`, `tls_id`)**, và chỉ lấy `role = "in"` khi tính reward. Xem mục 8.3.
7. **`prob` không phải độ tự tin hay xác suất đúng.** Nó là xác suất chính sách đã chọn hành động đó, dùng cho thống kê ngoài chính sách.
8. **Reward luôn ≤ 0.** −0,1 tốt hơn −0,5. Không có reward dương.
9. **Reward của bài học cộng mọi mốc trong (t, t\_next], không phải chỉ lúc t\_next, và không bao giờ lúc t.** Đo lúc t là đo tình trạng trước khi hành động, vô nghĩa; chỉ lấy t\_next thì bài học dài bị phạt thiếu (bất biến 5, D-015).
10. **`obs` chính là state**, đúng như đã đưa vào model. Spark không tính lại state (bất biến 2).
11. **`signature` không phải `version`.** Hai model khác phiên bản nhưng cùng cách tính state có cùng chữ ký.
12. **`mode` khác `policy`.** `policy` là của cả run; `mode` là của từng dòng. Run `policy = model` vẫn có dòng `mode = native`.
13. **Một thế hệ chạy rồi dừng.** Hệ thống không huấn luyện liên tục; model đang phục vụ đứng yên giữa hai thế hệ.
14. **Lệch một bước thời gian khi ghép `transitions`.** Code vẫn chạy nhưng reward sai. Luôn kiểm bằng hai ví dụ: r(605) = −0,27 ở mục 7.2 và R = −0,68 ở mục 7.3.
15. **Mốc bị ép không phải bài học.** Nó vẫn có dòng trong `signal_decision`, nhưng chỉ dòng `forced_reason` null mới vào `transitions`; reward của mốc bị ép được gộp vào bài học trước nó (D-016).
16. **`rejected_reason` khác null là lỗi.** Worker chỉ hỏi chính sách khi cả hai hành động đều hợp lệ, nên bộ điều khiển không có gì để từ chối.
17. **Sự kiện phát lại phải mang tiền tố vùng.** Nếu không, chúng rơi chung cửa sổ với sự kiện live, và ghi đè tự động sẽ rút một đèn đang chạy live về native (D-033).
