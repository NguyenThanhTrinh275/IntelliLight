# IntelliLight – Kiến trúc triển khai (bản hoàn chỉnh)

Oct 13, 2026 · @Trinh

## Tổng quan

IntelliLight là một pipeline học và triển khai model RL điều khiển đèn giao thông, chạy trên Kubernetes (AWS EKS) và kiểm chứng trên mô phỏng SUMO của một vùng TP.HCM. Model học hoàn toàn từ log đã qua Spark, và chỉ được dùng khi phép so sánh ghép cặp chứng minh nó tốt hơn model đang chạy.

**Định vị:** đây không phải hệ thống sẵn sàng ra đường thật. Đây là pipeline được thiết kế theo các ràng buộc của triển khai thật (đèn không phụ thuộc cloud, học từ log thay vì thử sai trên đường, kiểm chứng trước khi thay model), và được kiểm chứng trên dữ liệu mô phỏng. Slide phải gọi đúng tên như vậy.

### Ba ý cốt lõi

1. **Ba đường tách biệt, đèn không bao giờ chờ dữ liệu.** Đường điều khiển trả KEEP hoặc NEXT trong mili giây; mất kết nối thì đèn chạy chương trình gốc (native). Đường học chạy theo lô, hàng giờ. Đường giám sát (tùy chọn) tính ùn tắc mỗi phút. Học và điều khiển nối nhau ở hai điểm: tệp model đi xuống, log live đi lên.
2. **Big data là nguyên liệu của RL, không phải phần phụ.** Model học từ bảng `transitions` do Spark tạo ra. Model chỉ được triển khai khi Spark chứng minh nó tốt hơn. Bỏ Spark thì hệ thống không học được và không chọn được model.
3. **Mọi thứ chạy theo thế hệ và mọi thứ đo được.** Một thế hệ là một workflow 7 bước. Mỗi bước là một Job Kubernetes co giãn được, ghi lại thời gian, tài nguyên và chi phí.

### Thay đổi so với bản thiết kế cũ

- Chốt các chỗ còn mơ hồ: ngữ nghĩa pha và hành động, công thức hàng chờ và reward, quy ước thời gian, thống kê thăng cấp, cách Policy Service nạp model.
- Nối nhánh Live vào vòng học: khám phá an toàn, ghi xác suất chọn hành động, thuật toán offline bảo thủ (CQL), ước lượng ngoài chính sách.
- Thêm bước chuẩn bị bản đồ, tập kiểm tra cuối, và sửa các sai sót của bản cũ (số bước, quyền của Promoter, dấu vết GCP).

## Phạm vi, nhóm và lịch

Nhóm 6 người, hạn nộp 12/12/2026, tức khoảng 8,5 tuần tính từ 13/10. Phạm vi giữ đủ lõi, cắt phần phụ, và chừa 1,5 tuần cuối cho chạy thật, slide và dự phòng.

### Phạm vi ba tầng

| Tầng | Gồm | Ghi chú |
| --- | --- | --- |
| Bắt buộc | Vòng học 7 bước trên Argo; Policy Service, Live Simulator, fallback; EKS, Terraform, Helm, Prometheus + Grafana; thí nghiệm E1, E2, E3, E4, E5, E6, E8 | Phải chạy trọn trước khi làm tầng sau |
| Nên có | Web 2 màn hình (Thế hệ, Live), màn Kết quả và Chi phí dùng Grafana; ghi đè tay; CI/CD; nối Live với vòng học; thí nghiệm E7 | Làm nếu cột mốc 2 đúng hạn |
| Cắt hoặc chờ | Streaming (Kafka, Spark Streaming, Replay Producer, E9); mô hình làn con cho xe máy; Web 4 màn hình đầy đủ | Streaming chỉ làm nếu thầy yêu cầu, hỏi trong tuần 1 |

### Chia việc

| Người | Phụ trách | Thí nghiệm |
| --- | --- | --- |
| 1 | Chuẩn bị bản đồ, Scenario Builder, bộ điều khiển đèn | không |
| 2 | Simulation Worker, thư viện `features`, `PolicyClient`, schema log; kiêm trưởng nhóm kỹ thuật | không |
| 3 | Spark `etl` và `analytics` | E3, E7 |
| 4 | Trainer, thống kê kỳ thi, điều kiện thăng cấp | E8 |
| 5 | Terraform, EKS, Helm, Argo, CI/CD, ngân sách | E1, E4, E6 |
| 6 | Policy Service, Live Simulator, Backend, Web, metric Prometheus | E2, E5 |

Trưởng nhóm kỹ thuật giữ các hợp đồng chung (schema log, `metadata.json`, OpenAPI của Policy Service) và lo tích hợp. Người 1 và 2 bận nhất ở 3 tuần đầu; người 5 và 6 bận nhất ở giữa. Nếu thầy yêu cầu streaming, người 3 và 6 nhận từ tuần 6.

### Lịch

&#91;embedded content: lịch 13/10–12/12 · hai cột mốc, đóng băng, nộp\]

Bốn tuần đầu chỉ dùng laptop; cụm AWS bật từ tuần 5. Sau 1/12 không thêm tính năng, chỉ đo, sửa lỗi, làm slide và video.

### Ba nguyên tắc chống trễ

1. **Cột mốc 1 (2/11) là cổng sống còn.** Nếu vòng lặp trên laptop chưa chạy trọn, cắt toàn bộ tầng nên có và dồn người vào lõi.
2. **Vòng nhỏ trước, mở rộng sau.** Bản đồ 5–10 đèn, ít run, chạy trọn vòng rồi mới tăng quy mô.
3. **Giữ ngân sách $200.** Phát triển trên laptop đến hết tuần 4. Chỉ người 5 bật và tắt cụm AWS, gom các buổi dùng cụm, destroy sau mỗi buổi.

## Luồng hoạt động tổng thể

Hệ thống là một vòng lặp tự cải thiện có kiểm soát: model hiện tại điều khiển đèn và tạo log, Spark biến log thành bài học, Trainer học ra model ứng viên, và kỳ thi quyết định có thay model hay không. Phần phục vụ đèn được tách riêng và có fallback, nên một model tệ hay một dịch vụ chết cũng không làm đèn dừng.

&#91;embedded content: kiến trúc · ba đường, S3 ở giữa\]

Đường học ghi model mới vào S3 và Policy Service đọc lên; Live Simulator ghi log live xuống để thế hệ sau học thêm. Nhánh giám sát chỉ đọc sự kiện, không chạm vào quyết định của đèn.

### Ba đường

|  | Điều khiển (online) | Giám sát (streaming, tùy chọn) | Học (batch) |
| --- | --- | --- | --- |
| Câu hỏi trả lời | Đèn này giữ pha hay chuyển pha ngay bây giờ? | Ngã tư nào đang kẹt phút này? | Model nào tốt hơn, tốt hơn ở đâu? |
| Độ trễ cần đạt | Mili giây | Vài giây đến một phút | Một thế hệ (hàng giờ) |
| Dữ liệu mỗi lần | Một vector state của một đèn | Sự kiện trong cửa sổ 1 phút | Hàng trăm triệu dòng của cả thế hệ |
| Thành phần | Policy Service, Live Simulator | Kafka, Spark Structured Streaming | Simulation Worker, Spark, Trainer, Argo |
| Co giãn theo | Số đèn gửi request (HPA) | Số partition, số executor | Số pod Job, số executor |
| Khi hỏng | Đèn về native, tự quay lại | Kafka giữ sự kiện, Spark chạy tiếp từ checkpoint | Argo chạy lại bước hỏng, model cũ vẫn dùng |

Quyết định của đèn không đi qua Kafka, vì Kafka là hàng đợi một chiều, không hợp với hỏi và đáp tức thì. Việc học không dùng streaming, vì model chỉ đổi mỗi thế hệ và phải so trên cùng bộ kịch bản; xử lý lô rẻ hơn và tái lập được.

### Hai điểm nối giữa học và điều khiển

1. **Đi xuống, model:** Promoter ghi `models/current.json`. Policy Service đọc lại tệp này mỗi 10 giây và nạp model mới khi phiên bản đổi, không cần khởi động lại pod.
2. **Đi lên, log live:** Live Simulator ghi `bronze/live/`, kèm xác suất chọn từng hành động. Job `etl` của thế hệ sau đọc thêm log này, nên model đang phục vụ góp dữ liệu cho model kế tiếp.

Ngoài hai điểm này, Policy Service không bao giờ đọc Kafka hay data lake, và Spark lẫn Kafka không nằm trên đường request của đèn.

### Một dòng dữ liệu đi hết vòng

1. Worker, giây 600: ghi `signal_decision` của đèn A gồm state, hành động NEXT, nguồn `model`, xác suất 0,95.
2. Worker, giây 605: ghi `lane_obs` với tỷ lệ hàng chờ từng làn của A.
3. Spark `etl`: ghép hai dòng thành một bài học (state, NEXT, reward −0,27, next\_state) trong `gold.transitions`.
4. Trainer: học từ hàng triệu bài học, ra `model.npz` ứng viên.
5. Kỳ thi: ứng viên, model hiện tại và native chạy 24 kịch bản chưa từng thấy.
6. Spark `analytics`: tính KPI, so sánh ghép cặp, ra `promotion_decision`.
7. Promoter: đạt cả bốn điều kiện thì ghi `models/current.json`; thế hệ sau và Policy Service dùng model mới.

## Bản đồ và kịch bản

Bản đồ phải chạy ổn trước mọi thứ khác, vì nó quyết định số đèn, P\_max và khối lượng dữ liệu. Nhu cầu giao thông được sinh bởi Scenario Builder và phiên bản hóa như code.

### Chuẩn bị bản đồ (mốc mới, tuần 1)

1. Cắt vùng từ OpenStreetMap bằng `netconvert`, bắt đầu với 5–10 đèn.
2. Sửa đèn bị đoán sai và ngã tư gộp lỗi bằng `netedit`, kiểm tra mọi làn vào có đường ra.
3. Đọc thuộc tính `type` của `tlLogic`: `actuated` (khó thắng) hay `static`. Gọi đúng tên trên slide.
4. Chạy một run native ở mức `high`. Nếu cả mạng kẹt cứng hoặc teleport nhiều, hạ hồ sơ nhu cầu.

Xong khi: run native mức `high` chạy hết 4500 giây mô phỏng với số teleport dưới ngưỡng nhóm tự đặt (đề xuất dưới 1% số xe).

### Scenario Builder

- **Input:** `net.xml` (đường, làn, nút, chương trình đèn) và `scenarios.yaml` (bản đồ, ba mức lưu lượng, cơ cấu xe).
- **Output một lần cho mỗi bản đồ:** `dim_tls`, `dim_lane`, `bindings.json` mặc định, `detectors.add.xml`.
- **Output mỗi kịch bản:** `scenarios/<scenario_id>/` gồm `routes.rou.xml`, `vtypes.add.xml`, `scenario.json`. Kịch bản đã có thì bỏ qua.

Các bước:

1. **Phân tích bản đồ** bằng `sumolib`: đèn, các pha xanh, làn nào được pha nào phục vụ.
2. **Detector:** một detector vùng làn (E2) trên mỗi làn vào có đèn, phủ cả chiều dài làn, tối đa 150 m, chu kỳ 5 giây. Detector dài để hàng chờ dài không bị kẹp ở 1 đúng lúc kẹt nặng. Ngưỡng tính kẹt dùng mặc định của SUMO, kiểm tra lại ở tuần 1. Thêm một detector E2 trên mỗi làn ra của đèn được điều khiển, phủ từ đầu làn (ngay sau ngã tư), tối đa 150 m, chu kỳ 5 giây, để đo `downstream_occupancy`; nếu làn ra cũng là làn vào của đèn kế và hai detector phủ cùng đoạn thì dùng chung một detector.
3. **Loại xe:** `motorcycle`, `passenger`, `bus`, `truck` theo cơ cấu `hcm`, xe máy chiếm đa số. Tỷ lệ là giả định, ghi trong `scenario.json`.
4. **Lượng xe:** hồ sơ tăng lên giờ cao điểm rồi giảm; ba mức `low`, `mid`, `high` = 0,6; 1,0; 1,4 lần hồ sơ gốc. Có số đếm xe thật thì dùng để hiệu chỉnh.
5. **Tuyến xe:** `randomTrips.py --seed <route_seed>` sinh chuyến, `duarouter` tính tuyến và loại chuyến không đi được. Có số đếm theo cạnh thì dùng `routeSampler.py`.

Mã kịch bản: `{bản đồ}-{mức lưu lượng}-{cơ cấu xe}-r{route_seed}`, ví dụ `dbp-high-hcm-r101`.

### Manifest của run

Bước 0 còn ghi `runs/generation=<g>/manifest.json`, liệt kê tham số của từng run theo chỉ số. Mỗi pod của Indexed Job đọc dòng có chỉ số bằng biến `JOB_COMPLETION_INDEX`.

```json
{"17": {"run_id": "g3-collect-017", "stage": "collect", "policy": "model",
        "model_version": "v2", "scenario_id": "dbp-high-hcm-r101",
        "sumo_seed": 17, "epsilon": 0.20}}
```

### Ba quy tắc giữ so sánh công bằng

- **Hai loại seed.** `route_seed` quyết định xe nào đi đường nào; `sumo_seed` quyết định hành vi ngẫu nhiên của tài xế. So sánh theo cặp chỉ hợp lệ khi cả hai giống nhau.
- **Ba tập seed tách biệt.** Thu thập dùng seed 1–999, sinh mới mỗi thế hệ. Đánh giá dùng 24 kịch bản cố định: 3 mức × seed 1001–1008. Tập kiểm tra cuối dùng seed 2001–2008, chỉ chạy một lần sau thế hệ cuối để báo cáo kết quả không bị chọn lệch.
- **Warm-up và teleport.** Mỗi run gồm 900 giây warm-up và 3600 giây đo; KPI chỉ tính xe xuất phát sau warm-up. Xe kẹt quá 300 giây bị SUMO teleport đi, nên số teleport là KPI và là điều kiện thăng cấp.

### Xe máy

Mặc định xe máy đi theo làn như ô tô. Mô hình làn con (`--lateral-resolution`) gần thực tế hơn nhưng chậm hơn đáng kể; quyết định bằng thời gian chạy đo ở tuần 1.

## Simulation Worker và điều khiển đèn

Worker chạy một lần SUMO; cứ 5 giây mô phỏng, nó hỏi chính sách KEEP hay NEXT cho từng đèn, để bộ điều khiển áp dụng, rồi ghi log. Cùng một code dùng cho thu thập (bước 1), thi (bước 4) và Live Simulator.

- **Input:** một dòng manifest, kịch bản, `static/`, và `model.npz` + `metadata.json` + `bindings.json` của model cần chạy.
- **Output:** 5 bảng bronze (`signal_decision`, `lane_obs`, `probe`, `trip`, `run_meta`), rồi tệp `_SUCCESS` sau cùng.

### Ngữ nghĩa pha và hành động (đã chốt)

- **Pha xanh** là pha trong `tlLogic` có ít nhất một ký tự `G` hoặc `g` và không có `y`. Hàm `green_phases(tlLogic)` trả danh sách pha xanh theo thứ tự gốc; pha vàng và đỏ toàn phần giữa hai pha xanh lấy từ native.
- **Hai chương trình mỗi đèn.** `native` là chương trình gốc. `rl` là chương trình static do worker nắm toàn quyền bằng `setPhase` và `setPhaseDuration`. Chuyển giữa hai chương trình bằng `setProgram`, chỉ tại biên pha xanh, để không cắt ngang pha vàng.
- **KEEP** gia hạn pha xanh hiện tại thêm 5 giây. **NEXT** bắt đầu chuỗi chuyển tiếp: vàng, đỏ toàn phần, rồi pha xanh kế. Trong lúc chuyển tiếp, đèn không nhận quyết định và không sinh dòng `signal_decision`.
- **Lưới 5 giây:** quyết định và `lane_obs` cùng nằm trên lưới `sim_time` chia hết cho 5. Sau NEXT, quyết định kế tiếp là mốc lưới đầu tiên mà đèn đã ở pha xanh mới, nên `dt` luôn là bội số của 5 (chuyển tiếp 4 giây cho dt = 5, chuyển tiếp 6 giây cho dt = 10).
- **Đèn chỉ có một pha xanh:** luôn gán `native` trong `bindings.json`, vẫn ghi log với `mode = native`, nhưng không vào `transitions` và không tính vào P\_max.
- **Ràng buộc an toàn:** min green 10 giây, max green 120 giây, giống nhau cho mọi đèn. Chạm max green thì bộ điều khiển tự chuyển pha.
- **Nhãn hành động khi model không quyết định** (native, fallback, override): NEXT nếu chỉ số pha xanh đổi trong bước 5 giây, ngược lại KEEP. Nhờ vậy dữ liệu native cũng thành bài học.
- **Kiểm thử bắt buộc** trên đèn 2, 3 và 4 pha trước khi chạy hàng loạt.

### Ba bộ phận bên trong worker

1. **Thư viện `features`** là nơi duy nhất tính vector state và tỷ lệ hàng chờ. Worker ghi đúng vector đã dùng vào log; Spark không tính lại state.
2. **`PolicyClient`** nhận state, trả hành động kèm xác suất đã chọn nó. Chế độ `local` nạp `model.npz` vào tiến trình (thu thập, thi); chế độ `remote` gọi Policy Service (Live). Với xác suất ε nó chọn ngẫu nhiên.
3. **Bộ điều khiển đèn** là nơi duy nhất đổi đèn. Nó kiểm tra min green, max green, chuyển tiếp vàng và đỏ, rồi chấp nhận hoặc từ chối. Lệnh bị từ chối hiện qua `action_applied` khác `action_requested`.

### Chu trình mỗi 5 giây, với mỗi đèn

1. Đọc detector qua `libsumo` (chạy SUMO ngay trong tiến trình Python, nhanh hơn TraCI qua socket).
2. `features` tính `queue_ratio` từng làn và vector state.
3. `PolicyClient` trả hành động đề nghị và xác suất `prob`.
4. Bộ điều khiển chấp nhận hoặc từ chối.
5. Ghi một dòng `signal_decision` và các dòng `lane_obs` của đèn đó.

### Dữ liệu từng xe

Dữ liệu xe (`probe`, `trip`) lấy từ output có sẵn của SUMO (`--fcd-output`, `--tripinfo-output`, `--statistic-output`), không hỏi từng xe qua API. Nếu bản SUMO dùng hỗ trợ ghi thẳng CSV hoặc Parquet thì dùng; nếu không, worker đọc XML theo luồng rồi ghi Parquet theo lô sau khi run xong. Chu kỳ ghi `probe` (1 giây) là núm chính điều chỉnh khối lượng.

### Chính sách theo thế hệ

- **Thế hệ 0:** một nửa run chạy native, một nửa chạy ngẫu nhiên. Chính sách ngẫu nhiên chọn NEXT với xác suất 0,3 khi đã qua min green; con số này chốt bằng một run thử.
- **Thu thập từ thế hệ 1:** model hiện tại với ε-greedy, ε = 0,3 ở thế hệ 1, giảm 0,05 mỗi thế hệ, tối thiểu 0,05.
- **Thi và tập kiểm tra cuối:** ε = 0.

### Ghi đúng một lần

Worker ghi vào thư mục của chính run và ghi `_SUCCESS` sau cùng. Pod bị Spot thu hồi rồi chạy lại sẽ ghi đè đúng thư mục đó, nên không bao giờ có dữ liệu trùng.

## Dữ liệu

Dữ liệu nằm trong S3 thành ba vùng theo mức đã xử lý: bronze là chuyện gì đã xảy ra, silver là chuyện đó nhưng sạch, gold là điều rút ra được. Giữ bronze nguyên bản để đổi cách tính reward mà không phải chạy lại mô phỏng.

| Vùng | Nội dung | Ai ghi | Ai đọc |
| --- | --- | --- | --- |
| bronze | Log thô đúng như worker ghi | Simulation Worker, Live Simulator | Spark `etl`, `analytics` |
| silver | Log đã ép kiểu, bỏ trùng, nối bảng tĩnh, chỉ run hoàn tất | Spark `etl` | Spark `analytics` |
| gold | Bài học cho Trainer, KPI, so sánh, quyết định thăng cấp | Spark | Trainer, Promoter, Web |

### Bronze: ba nguồn giống một thành phố thật

Worker ghi ba nguồn mà một thành phố thật có: cảm biến dưới mặt đường (`lane_obs`), log tủ điều khiển đèn (`signal_decision`), và vị trí xe giống GPS (`probe`). `probe` không phải GPS thật mà là vị trí từng xe SUMO ghi mỗi giây; model không dùng nó để quyết định, chỉ dùng để chấm điểm.

| Bảng | Một dòng là | Cột chính |
| --- | --- | --- |
| `signal_decision` | Một đèn tại một bước quyết định | run\_id, sim\_time, tls\_id, mode (model, random, native, fallback, override), obs, action\_requested, action\_applied, prob, rejected\_reason, phase\_index, green\_elapsed |
| `lane_obs` | Một làn có đèn tại mỗi 5 giây | run\_id, sim\_time, lane\_id, tls\_id, jam\_length\_m, detector\_len\_m, queue\_ratio, occupancy, mean\_speed, vehicle\_count |
| `probe` | Một xe tại mỗi giây | run\_id, sim\_time, veh\_id, vtype, edge\_id, lane\_id, pos, speed, x, y |
| `trip` | Một xe đã xong chuyến | run\_id, veh\_id, vtype, depart, arrival, duration, waiting\_time, time\_loss, route\_length |
| `run_meta` | Một run | run\_id, generation, stage (collect, eval, test, live), policy, model\_version, scenario\_id, demand, mix, route\_seed, sumo\_seed, epsilon, warmup\_s, duration\_s, n\_teleports, sim\_speed, pod, thời gian bắt đầu và kết thúc |

Hai cột mới so với bản cũ: `prob` là xác suất chính sách đã chọn hành động đó (1,0 với native; 1 − ε/2 hoặc ε/2 với ε-greedy), cần cho ước lượng ngoài chính sách. `queue_ratio` do worker tính sẵn để state, reward và streaming dùng chung một định nghĩa.

Kiểu và đơn vị chính xác nằm trong `intellilight_core.schema` và tệp `contracts/bronze_schema.json`. Bronze giữ đơn vị của SUMO (D-012): `occupancy` theo %, `mean_speed` theo m/s và là null khi detector không có xe. Trong `signal_decision` (D-013): `sim_time` nằm trên lưới 5 giây; `phase_index` là vị trí trong danh sách `green_phases()`, không phải chỉ số pha của `tlLogic`; `action_requested` chỉ có giá trị khi `mode` là `model` hoặc `random`; `rejected_reason` là null, `min_green` hoặc `max_green`; `green_elapsed` tính bằng giây nguyên; `obs` có đúng 5 × P\_max + 3 phần tử hữu hạn.

Hai bảng tĩnh sinh một lần từ `net.xml`: `dim_tls` (mã đèn, tọa độ, số pha xanh `n_green_phases`, loại chương trình native `native_type`) và `dim_lane` (mã làn, đèn, vai trò `role` là `in` hoặc `out`, các pha phục vụ, chiều dài, chiều dài detector, mã detector `detector_id`). Một làn có thể có hai dòng: `out` của đèn này và `in` của đèn kế. Reward chỉ dùng các dòng `in`; `downstream_occupancy` dùng các dòng `out`.

### Silver và gold

- **silver:** các bảng bronze đã ép kiểu, bỏ trùng, nối với `dim_tls` và `dim_lane`. Job chỉ đọc run có trong manifest và có `_SUCCESS`; danh sách này được liệt kê trước, vì Spark không tự lọc theo tệp đánh dấu.
- **gold:** `transitions`, `run_kpi`, `policy_compare`, `node_delay`, `tls_hotspot`, `promotion_decision`, `generation_summary`. Mục Từ log đến bài học và mục Đánh giá nói rõ từng bảng.

### Ước tính khối lượng

```latex
rows_{run} \approx T \cdot \bar{V} + \frac{T}{5}(L + N) + trips
```

T là số giây mô phỏng, V̄ là số xe đồng thời trung bình, L là số làn có đèn, N là số đèn. Với giả định T = 3600, V̄ = 800, L = 300, N = 30: khoảng 3,1 triệu dòng mỗi run, khoảng 420 triệu dòng mỗi thế hệ 136 run, phần lớn là `probe`. `transitions` chỉ khoảng vài triệu dòng mỗi thế hệ. Đây là giả định; tuần 1 phải đếm lại từ một run thật.

### Bố cục bucket

```text
static/<map>/net.xml, detectors.add.xml, dim_tls.parquet, dim_lane.parquet
scenarios/<scenario_id>/routes.rou.xml, vtypes.add.xml, scenario.json
runs/generation=<g>/manifest.json
bronze/<table>/generation=<g>/run_id=<r>/part-*.parquet  (+ _SUCCESS)
bronze/live/<table>/date=<d>/part-*.parquet
silver/<table>/generation=<g>/...
gold/<table>/generation=<g>/...
models/<version>/model.npz, metadata.json, bindings.json
models/current.json
checkpoints/streaming/
reports/results.csv
```

### Postgres

Postgres chỉ giữ siêu dữ liệu và bảng nhỏ cho web: `generations`, `runs`, `models` (trạng thái candidate, current, rejected), `promotions`, `kpi_summary`, `hotspot_summary`, `overrides`, và `live_congestion`, `alerts` nếu có streaming. Bucket là nguồn sự thật duy nhất; mất Postgres thì một job sync dựng lại từ bucket.

## Từ log đến bài học

Trainer chỉ đọc một bảng, `gold.transitions`, mỗi dòng gồm state, action, reward và next\_state. Job Spark `etl` tạo bảng này bằng cách ghép mỗi quyết định với quyết định kế tiếp của cùng đèn và với hàng chờ đo được ở thời điểm đó.

### Mỗi cột lấy từ đâu

| Cột của bài học | Lấy từ | Ghi chú |
| --- | --- | --- |
| Khóa | `run_id`, `tls_id`, `sim_time` của `signal_decision` | Dùng để ghép mọi bảng |
| state | `obs` của dòng quyết định lúc t | Vector đúng như đã đưa vào model |
| action | `action_applied` của dòng lúc t | Hành động thật sự xảy ra, không phải hành động đề nghị |
| next\_state | `obs` của dòng quyết định kế tiếp cùng đèn, lúc t\_next | t\_next = t + 5k với k ≥ 1; k > 1 khi đèn vừa qua chuyển tiếp dài hơn 4 giây |
| reward | `queue_ratio` các làn của đèn lúc t\_next, gộp theo pha qua `dim_lane` | Công thức bên dưới |
| dt | t\_next − t | Bội số của 5; để chiết khấu theo thời gian thật |
| mode, prob | Dòng lúc t | Lọc theo nguồn, ước lượng ngoài chính sách |

### Quy ước thời gian (đã chốt)

Mọi `sim_time` của `signal_decision` và `lane_obs` chia hết cho 5. Dòng `lane_obs` lúc t tổng hợp khoảng (t − 5, t\]. Quyết định lúc t dùng `lane_obs` lúc t để tính state. Reward của quyết định đó lấy `lane_obs` ở thời điểm của quyết định kế tiếp, tức là hậu quả ngay sau hành động. Dòng cuối mỗi run không có bước kế tiếp nên bị bỏ.

### Công thức reward

```latex
r_t = -\frac{1}{|P|}\sum_{p \in P} \max_{l \in lanes(p)} queue\_ratio_l(t_{next})
```

P là các pha xanh của đèn; một làn được nhiều pha phục vụ thì có mặt trong mỗi pha đó. Hàng chờ càng ngắn, reward càng gần 0. Đo theo chiều dài nên tự đúng với xe máy, không cần hệ số quy đổi.

### Ví dụ số

- Giây 600, `signal_decision`: đèn A, state = \[1; 0,45; 0,30; ...\], action\_applied = NEXT, mode = model, prob = 0,95.
- Giây 600–604: vàng 3 giây, đỏ toàn phần 1 giây; pha xanh mới bắt đầu lúc 604.
- Giây 605, `signal_decision`: đèn A, state = \[1; 0,25; ...\] (dòng kế tiếp, mốc lưới đầu tiên ở pha xanh mới; sau khi xoay, pha mới đứng đầu nên `phase_exists` = 1).
- Giây 605, `lane_obs`: hàng chờ lớn nhất theo pha là 0,25; 0,35; 0,20. Trung bình 0,267, nên reward = −0,27.
- Bài học: (A, 600, state lúc 600, NEXT, −0,27, state lúc 605, dt = 5).
- Nếu chuyển tiếp dài 6 giây, pha xanh mới bắt đầu lúc 606, quyết định kế tiếp lúc 610, reward lấy `lane_obs` lúc 610 và dt = 10.

### PySpark

```python
from pyspark.sql import Window, functions as F

w = Window.partitionBy("run_id", "tls_id").orderBy("sim_time")
dec = (decisions
       .withColumn("next_state", F.lead("obs").over(w))
       .withColumn("t_next", F.lead("sim_time").over(w))
       .filter(F.col("next_state").isNotNull())
       .withColumn("dt", F.col("t_next") - F.col("sim_time")))

reward = (lane_obs
          .join(F.broadcast(lane_phase), ["lane_id", "tls_id"])  # dim_lane, role = "in", trải thành (lane_id, tls_id, phase)
          .groupBy("run_id", "tls_id", "sim_time", "phase")
          .agg(F.max("queue_ratio").alias("q_phase"))
          .groupBy("run_id", "tls_id", "sim_time")
          .agg((-F.avg("q_phase")).alias("reward"))
          .withColumnRenamed("sim_time", "t_next"))

transitions = (dec.join(reward, ["run_id", "tls_id", "t_next"])
                  .select("run_id", "tls_id", "sim_time", "obs", "action_applied",
                          "reward", "next_state", "dt", "mode", "prob"))
```

Repartition theo (`run_id`, `tls_id`) trước phép window, broadcast bảng tĩnh, đọc theo phân vùng `generation`, gom tệp đầu ra khoảng 128 MB.

Bản tham chiếu của reward là `intellilight_core.reward.reward()` (D-011). Spark dựng biểu thức từ `REWARD_SPEC` (`lane_role = in`, `phase_agg = max`, `tls_agg = mean`, `sign = −1`) chứ không tự đặt công thức, và test của job `etl` phải cho đúng mọi trường hợp trong `contracts/reward_vectors.json`.

### Nguồn dữ liệu cho mỗi thế hệ

- `transitions` của 3 thế hệ thu thập gần nhất, chỉ các đèn có `n_green_phases` ≥ 2 trong `dim_tls` (lọc theo đèn, không lọc theo `mode`, vì dữ liệu native của đèn nhiều pha vẫn là bài học).
- Log live trong `bronze/live/` từ lần thăng cấp trước, bỏ mọi sự kiện có `replayed = true`.
- Không dùng log của kỳ thi và tập kiểm tra cuối, để model không học trên đề thi.

### Còn hành động không được chọn thì sao

Mỗi bài học chỉ cho biết kết quả của hành động đã xảy ra; kết quả của hành động kia ở đúng khoảnh khắc đó là không biết. Model học so sánh hai hành động qua thống kê trên rất nhiều tình huống tương tự, mỗi tình huống có lúc chọn KEEP, có lúc chọn NEXT. Vì vậy dữ liệu bắt buộc phải có đủ cả hai hành động trong cùng kiểu tình huống; đó là việc của khám phá (ε) và lý do dùng thuật toán bảo thủ ở mục Thiết kế RL.

## Thiết kế RL

Một model dùng chung cho mọi đèn, học offline từ `transitions` bằng Discrete CQL, tức Double DQN cộng thêm một số hạng phạt khiến model không tin vào hành động ít xuất hiện trong dữ liệu. Double DQN thường được giữ làm đường cơ sở để so sánh.

| Phần | Thiết kế |
| --- | --- |
| Bước quyết định | 5 giây mô phỏng, mỗi đèn một quyết định khi đang ở pha xanh |
| Action | 0 = KEEP, 1 = NEXT (ngữ nghĩa ở mục Simulation Worker) |
| Nguồn đo | Detector E2 phủ cả làn vào, tối đa 150 m; `queue_ratio` = jam\_length\_m / detector\_len\_m, kẹp trong \[0, 1\]. Detector E2 trên làn ra, phủ từ đầu làn, tối đa 150 m, cho `downstream_occupancy` |
| State | Với mỗi pha p ≤ P\_max: pha có tồn tại không (`phase_exists`); `queue_ratio` lớn nhất trong các làn pha p phục vụ; occupancy trung bình / 100; trung bình của tốc độ / tốc độ cho phép theo làn (làn không có xe tính là 1); `downstream_occupancy` = trung bình occupancy / 100 (kẹp \[0, 1\]) của các làn ra mà pha p cho xe đi vào. Thêm 3 giá trị: thời gian xanh đã qua / 120, đã qua min green chưa, số pha / P\_max. Chiều = 5 × P\_max + 3 |
| Thứ tự pha trong state | Xoay vòng để pha đang xanh luôn đứng đầu, pha kế đứng thứ hai. Cùng một vị trí luôn mang cùng ý nghĩa ở mọi ngã tư, model dùng chung học dễ hơn. Pha thiếu điền 0 |
| P\_max | Số pha xanh lớn nhất trong các đèn có ít nhất 2 pha xanh của vùng bản đồ (3 pha → 18 chiều, 4 pha → 23 chiều) |
| Reward | Công thức ở mục Từ log đến bài học; Spark tính, đổi công thức không cần chạy lại mô phỏng |
| Chiết khấu | γ = 0,9 cho mỗi 5 giây; một bài học có dt giây dùng γ mũ dt/5 |
| Model | MLP (5 × P\_max + 3) → 128 → 128 → 2, ReLU |
| Huấn luyện | Khởi tạo lại từ đầu mỗi thế hệ để tái lập được. Ưu tiên thư viện d3rlpy (có sẵn Discrete CQL và Double DQN cho dữ liệu offline); không ổn thì tự viết khoảng 250 dòng PyTorch. Mốc khởi đầu: lr 1e-3, batch 512, target cập nhật mỗi 1000 bước, 50.000 bước gradient, hệ số phạt CQL α = 1,0 |
| Khám phá | ε-greedy lúc thu thập: 0,3 ở thế hệ 1, giảm 0,05 mỗi thế hệ, tối thiểu 0,05; thi luôn ε = 0. Live dùng khám phá an toàn ở mục Nối nhánh Live |
| Suy luận | Trọng số xuất ra `model.npz`; worker và Policy Service tính bằng numpy (ba phép nhân ma trận), không cần PyTorch |

### Hợp đồng model

Mỗi model đi kèm `metadata.json`: phiên bản, thế hệ, thuật toán, và hợp đồng state gồm P\_max, thứ tự đặc trưng theo pha, đặc trưng chung, quy tắc xoay pha, hằng số chuẩn hóa. Chữ ký chỉ là hash của hợp đồng state (sha256 của JSON chuẩn tắc, 12 ký tự hex), không gồm phiên bản, thế hệ hay thuật toán, để client tính được chữ ký mà không cần biết model nào đang chạy (D-009). Worker và Policy Service từ chối model có chữ ký khác cách chúng tính state. Định nghĩa đầy đủ: `intellilight_core.model`, tệp `contracts/model_metadata.schema.json`.

```json
{"version": "v3", "generation": 3, "algo": "discrete_cql", "p_max": 3,
 "feature_order": ["phase_exists", "queue_max", "occupancy", "speed_ratio",
                   "downstream_occupancy"],
 "global_features": ["green_elapsed_ratio", "past_min_green", "n_phases_ratio"],
 "phase_rotation": "current_first",
 "norm": {"decision_period_s": 5, "min_green_s": 10, "max_green_s": 120},
 "signature": "6af438e23b66"}
```

Đi kèm còn có `model.npz` (mảng `W0, b0, W1, b1, W2, b2` dạng float32), `bindings.json` (mã đèn → `model` hoặc `native`) và con trỏ `models/current.json` (`version`, `generation`, `promoted_at`).

### Model lúc phục vụ không tự học

Khi inference, model nhận state và trả KEEP hoặc NEXT với trọng số cố định. Nó không biết quyết định vừa rồi tốt hay xấu và không tự cập nhật. Việc đánh giá và học diễn ra sau, trong vòng học, để mọi thay đổi model đều phải qua kỳ thi.

### Vì sao học offline

Ngoài đời không thể cho agent thử sai thoải mái trên đường thật, nên học từ log là cách thực tế; nó cũng tách huấn luyện khỏi mô phỏng để mỗi phần co giãn và đo riêng. Nói thẳng khi bị hỏi: trong SUMO hoàn toàn có thể học online; offline được chọn để mô phỏng đúng ràng buộc ngoài đời và để dữ liệu qua Spark trở thành nguyên liệu của model.

**Giới hạn chấp nhận:** model không biết đèn nào là đèn nào, nên hai đèn có cùng vector state nhận cùng hành động. Offline RL có thể ước lượng sai cho hành động hiếm; CQL, thu thập lại mỗi thế hệ và kỳ thi giảm rủi ro này, không loại bỏ hoàn toàn.

## Đánh giá và thăng cấp

Ứng viên chỉ thay model hiện tại khi thắng trong một kỳ thi ghép cặp trên 24 kịch bản chưa từng thấy và đạt cả bốn điều kiện. Không đạt thì model cũ tiếp tục chạy; một thế hệ không thăng cấp vẫn là kết quả hợp lệ.

### Kỳ thi

- Ba chính sách: ứng viên, model hiện tại, native. 24 kịch bản cố định × 3 = 72 run, ε = 0. Ở thế hệ 1, hiện tại chính là native nên chỉ 48 run.
- Cùng `route_seed` và `sumo_seed` cho cả ba, nên chênh lệch giữa hai run cùng kịch bản chỉ do chính sách.
- **Tập kiểm tra cuối:** 24 kịch bản seed 2001–2008, chạy đúng một lần sau thế hệ cuối với model hiện tại và native. Bộ thi được dùng lại mỗi thế hệ nên dễ chọn lệch theo nó; tập kiểm tra cuối cho con số báo cáo sạch.

### Các bảng do Spark analytics tạo

| Bảng gold | Đầu vào | Phép tính | Ai dùng |
| --- | --- | --- | --- |
| `run_kpi` | `trip`, `lane_obs`, `run_meta`, `signal_decision` | Chỉ xe xuất phát sau warm-up: thời gian đi trung bình và p95, thời gian chờ, time loss, tỷ lệ đến đích, số teleport, tỷ lệ hàng chờ, tỷ lệ lệnh bị từ chối | `policy_compare`, web |
| `policy_compare` | `run_kpi` | Ghép cặp theo kịch bản; chênh lệch tương đối ứng viên so với hiện tại và với native; trung bình, khoảng tin cậy 95%, cả tổng và từng mức lưu lượng | `promotion_decision`, web |
| `node_delay` | `probe`, `dim_lane`, `trip` | Tách quỹ đạo từng xe theo cạnh vào ngã tư; độ trễ = thời gian qua cạnh − thời gian thông thoáng của cạnh đó cho loại xe đó; gộp theo đèn, hướng vào, chính sách | `promotion_decision`, web |
| `promotion_decision` | `policy_compare`, `node_delay`, `run_kpi` | Bốn điều kiện bên dưới | Promoter, web |
| `tls_hotspot` | `lane_obs`, `signal_decision` | Hàng chờ trung bình theo đèn × khung 5 phút × chính sách | Bản đồ nhiệt |
| `generation_summary` | `run_kpi`, `promotion_decision` | Mỗi thế hệ một dòng: model hiện tại so với native, có thăng cấp không | Đường cong học |

`node_delay` là phép tính nặng nhất vì chạy trên `probe`: shuffle theo (`run_id`, `veh_id`), sắp theo thời gian, cắt theo cạnh. Thời gian thông thoáng của mỗi cạnh và loại xe lấy từ các run native mức `low` (phân vị 10), thay cho chiều dài chia tốc độ cho phép vốn sai với xe máy và xe tải. Bỏ xe bị teleport, cạnh đầu và cạnh cuối của chuyến.

### Thống kê (đã chốt)

Với mỗi kịch bản i, chênh lệch tương đối thời gian chờ trung bình:

```latex
d_i = \frac{W_i^{cand} - W_i^{curr}}{W_i^{curr}}
```

Lấy trung bình 24 giá trị d\_i và khoảng tin cậy 95% bằng bootstrap 10.000 lần lấy mẫu lại theo kịch bản. Dùng chênh lệch tương đối để mức `high` không lấn át hai mức còn lại; báo thêm kết quả riêng từng mức.

### Bốn điều kiện thăng cấp

1. **Chờ ít hơn rõ rệt:** cận trên khoảng tin cậy 95% của trung bình d\_i nhỏ hơn 0.
2. **Không bỏ sót xe:** tỷ lệ đến đích trung bình không giảm quá 2 điểm phần trăm so với model hiện tại.
3. **Không gây kẹt cứng:** tổng teleport trên 24 run của ứng viên không vượt quá giá trị lớn hơn giữa 1,1 lần của model hiện tại và của model hiện tại cộng 5. Sàn cộng 5 tránh việc ngưỡng 10% vô nghĩa khi gốc bằng 0.
4. **Không làm tệ ngã tư nào:** xét từng ô đèn × hướng vào có ít nhất 200 lượt xe; độ trễ trung vị của ứng viên không vượt quá 1,2 lần của native ở quá một ô. Ngưỡng số lượt xe và số ô cho phép là đề xuất, chỉnh sau thế hệ 1.

Đạt cả bốn thì Promoter ghi `models/current.json`; không đạt thì ứng viên được đánh dấu `rejected`.

## Đường điều khiển

Mỗi đèn ở chế độ live gửi state lên Policy Service qua mạng và nhận KEEP, NEXT hoặc native trong vài mili giây; quá 200 ms ba lần liên tiếp thì đèn tự chạy chương trình gốc. Giao thông không bao giờ đứng chờ cloud.

### Policy Service

- **Input:** `POST /v1/act` với mã đèn, vector state, chữ ký.
- **Output:** hành động, nguồn, xác suất, phiên bản model.

```json
request:  {"tls_id": "A", "state": [1, 0.45, 0.30, 0.15, "..."], "signature": "6af438e23b66"}
response: {"action": "NEXT", "source": "model", "prob": 0.95, "model_version": "v3"}
response: {"action": "NATIVE", "source": "override", "prob": 1.0, "model_version": null}
```

Hợp đồng (D-010): `action` ∈ {`KEEP`, `NEXT`, `NATIVE`}; `source` ∈ {`model`, `explore`, `binding`, `override`}. `NATIVE` được trả đúng khi nguồn là `binding` hoặc `override`, luôn với `prob` = 1,0. Mã đèn không có trong `bindings.json` cũng trả `NATIVE` với nguồn `binding`. Lệch chữ ký trả 409; sai chiều state hoặc request sai dạng trả 422; thân lỗi là `{"error", "detail"}`. OpenAPI đầy đủ: `contracts/policy_service.openapi.json` trong `intellilight_core`.

Mỗi request: kiểm tra chữ ký; tra `bindings.json` (đèn gán native thì trả native); tra bảng `overrides` (đang bị ghi đè thì trả native); chạy model bằng numpy; nếu bật khám phá an toàn thì đổi hành động với xác suất ε\_live và ghi lại xác suất đó.

- Không lưu trạng thái, chạy dạng Deployment + Service + HPA (1 đến 8 bản sao theo CPU) trên pool `system`.
- Đọc lại `models/current.json` mỗi 10 giây; phiên bản đổi thì nạp model mới vào bộ nhớ, không cần rollout pod.
- Đọc lại bảng `overrides` mỗi 2 giây.
- Xuất histogram `act_latency_seconds` cho Prometheus.
- Không bao giờ đọc Kafka hay data lake; chỉ đọc `models/` trong S3.

### Live Simulator (đã chốt cách chạy)

Live Simulator chạy một vùng bản đồ theo đồng hồ thật: mỗi giây mô phỏng ứng với một giây thật (hoặc k lần nhanh hơn khi demo). Khi một đèn đến bước quyết định, request được gửi bất đồng bộ; mô phỏng không đứng chờ.

- **Không có phản hồi trong 200 ms:** bước đó đèn làm theo chương trình native.
- **3 lần lỗi liên tiếp:** đèn chuyển sang FALLBACK, đổi sang chương trình `native` tại biên pha xanh.
- **Trong FALLBACK:** vẫn gửi request để thăm dò nhưng không áp dụng; 5 lần thành công liên tiếp thì quay về CLOUD.
- Bộ điều khiển đèn trong Live Simulator vẫn kiểm tra min green, max green, vàng và đỏ.

Output: log vào `bronze/live/` cùng schema bronze (Live Simulator là bên duy nhất ghi vùng này); ảnh chụp trạng thái gửi Backend; sự kiện vào Kafka nếu có streaming.

Với khoảng 30 đèn, Live Simulator chỉ tạo khoảng 6 request mỗi giây, nên không bao giờ làm HPA tăng bản sao. Quy mô thành phố được giả lập bằng k6 ở thí nghiệm E2.

### Ghi đè về native

Bảng `overrides` trong Postgres gồm `tls_id`, `reason`, `until`. Người trực tạo ghi đè bằng tay trên màn hình Live; nếu có streaming, Backend tự tạo ghi đè 10 phút mô phỏng khi có cảnh báo kẹt cứng. Ghi đè chỉ có một chiều: rút ngã tư về chương trình gốc, không ai được gửi lệnh đèn tùy ý.

## Nối nhánh Live với vòng học

Model đang phục vụ góp được dữ liệu để học model tốt hơn, nhưng chỉ khi log có đủ đa dạng hành động, có ghi xác suất chọn, và được học bằng thuật toán bảo thủ. Phần này thuộc tầng nên có; nó biến câu chuyện “model đang chạy tạo dữ liệu cho model sau” thành thật.

### Vì sao log của model tất định là chưa đủ

Nếu model cũ luôn chọn cùng một hành động cho cùng tình huống, log không có dòng nào cho hành động còn lại. Khi đó model mới chỉ có thể bắt chước model cũ hoặc đoán mò về hành động chưa ai thử. Không thuật toán nào tạo ra thông tin không có trong dữ liệu.

### Bốn thay đổi

1. **Khám phá an toàn ở Policy Service.** Với xác suất ε\_live = 0,05, đổi sang hành động còn lại, chỉ khi đèn đã qua min green và chưa tới max green, không bao giờ trên đèn đang bị ghi đè. Tắt được bằng cấu hình.
2. **Ghi xác suất chọn.** Mỗi dòng `signal_decision` của live có `prob`, để sau này hiệu chỉnh thống kê cho phần dữ liệu do khám phá tạo ra.
3. **Đưa log live vào ETL.** Job `etl` đọc `bronze/live/` từ lần thăng cấp trước và gộp vào `transitions`, gắn cột nguồn `live`.
4. **Ước lượng ngoài chính sách.** Trước kỳ thi, ước tính giá trị của ứng viên trên log live bằng Fitted Q Evaluation (có trong d3rlpy). Con số này đặt cạnh kết quả kỳ thi để so độ khớp, không thay kỳ thi.

### Ánh xạ ra triển khai thật

| Trong đồ án | Ngoài đời |
| --- | --- |
| Kỳ thi ghép cặp cùng kịch bản, cùng seed | Không làm được; thay bằng chạy bóng (model đề nghị, không điều khiển) và thử trên vài ngã tư rồi so với ngã tư tương tự |
| ε-greedy 0,3 lúc thu thập | Không được phép; chỉ khám phá nhỏ, trong giới hạn an toàn, như ε\_live |
| Log live chiếm phần nhỏ dữ liệu | Log live là toàn bộ dữ liệu |
| Ước lượng ngoài chính sách là số tham khảo | Là công cụ chính để quyết định trước khi thử thật |

Xong khi: một thế hệ có `transitions` từ live, và báo cáo cho thấy ước lượng ngoài chính sách so với kết quả kỳ thi.

## Đường giám sát streaming (tùy chọn)

Nhánh này cho người vận hành thấy ngã tư nào đang kẹt trong phút vừa qua và báo kẹt cứng; nó không điều khiển đèn. Chỉ làm nếu thầy yêu cầu, ước chừng một người trong 2–3 tuần.

### Luồng

1. **Nguồn:** Live Simulator gửi sự kiện JSON vào Kafka (khoảng 860 sự kiện mỗi giây). Replay Producer phát lại bronze của một thế hệ cũ nhanh gấp k lần, gắn `replayed = true`, để có tải lớn.
2. **Kafka** giữ sự kiện 24 giờ, nên bên đọc chậm hay chết không làm mất dữ liệu.
3. **Spark Structured Streaming** lấy một micro-batch mỗi 10 giây, gom cửa sổ 1 phút theo từng đèn, gán màu: xanh dưới 0,3; vàng 0,3 đến 0,7; đỏ trên 0,7. Đèn đỏ 3 cửa sổ liên tiếp sinh một cảnh báo.
4. **Postgres:** upsert vào `live_congestion` theo khóa (`tls_id`, `window_start`), ghi `alerts`. Chạy lại không tạo trùng.
5. **Backend** đọc hai bảng này vài giây một lần và đẩy qua WebSocket; **Web** tô lại bản đồ và hiện cảnh báo. Có cảnh báo thì Backend tạo ghi đè 10 phút mô phỏng.

Một sự kiện đi hết đường mất khoảng 10–20 giây, nhưng màu chỉ chốt khi hết cửa sổ, nên bản đồ đổi màu mỗi phút.

### Topic

| Topic | Khóa | Partition | Một sự kiện |
| --- | --- | --- | --- |
| `lane_obs` | tls\_id | 12 | Một làn mỗi 5 giây |
| `probe` | edge\_id | 12 | Một xe mỗi giây |
| `signal_decision` | tls\_id | 6 | Một quyết định của một đèn |

Sự kiện dùng chung schema với bảng bronze trong `packages/core`, cộng `event_time` và `replayed`. Số partition là mức khởi điểm, E9 đo để chỉnh.

### Quy ước đã chốt

- **`event_time` là thời gian mô phỏng.** Phát lại ×10 thì một phút mô phỏng trôi qua trong 6 giây thật; cửa sổ, cảnh báo và ghi đè đều tính theo thời gian mô phỏng.
- **Watermark 30 giây** trên `event_time` để chấp nhận sự kiện đến trễ.
- **Checkpoint trong S3:** driver hoặc executor chết thì job đọc tiếp từ offset đã lưu, không mất và không đếm trùng cửa sổ.
- **Spark Streaming không ghi `bronze/live/`.** Live Simulator là bên duy nhất ghi vùng đó, để dữ liệu live không bị ghi hai lần.

### Tải

Với giả định V̄ = 800 xe và L = 300 làn, một vùng phát lại ×10 cho khoảng 8.000 sự kiện `probe` và 600 sự kiện `lane_obs` mỗi giây. Nhân bản 10 vùng (đổi tiền tố `tls_id` và `edge_id` khi phát lại) cho khoảng 86.000 sự kiện mỗi giây, tương đương một thành phố khoảng 300 đèn. Kafka chạy 1 broker bằng Strimzi.

## Thành phần

Hệ thống có 16 thành phần: 11 là code nhóm tự viết, 5 là phần mềm có sẵn chỉ cài và cấu hình. Ba thành phần streaming là tùy chọn.

| Thành phần | Tầng | Chạy dưới dạng | Input | Output | Co giãn |
| --- | --- | --- | --- | --- | --- |
| Scenario Builder | Bắt buộc | Bước 0 của workflow, pool `batch` | `net.xml`, `scenarios.yaml` | `static/`, `scenarios/`, `manifest.json` | Không cần |
| Simulation Worker | Bắt buộc | Indexed Job, pool `batch` | Dòng manifest, kịch bản, model | 5 bảng bronze + `_SUCCESS` | Số pod song song |
| Spark `etl` | Bắt buộc | SparkApplication qua Spark Operator | `bronze/`, `bronze/live/`, bảng tĩnh | `silver/`, `gold.transitions` | Số executor |
| Spark `analytics` | Bắt buộc | SparkApplication qua Spark Operator | bronze của kỳ thi, `silver/` | Các bảng gold, tóm tắt vào Postgres | Số executor |
| Trainer | Bắt buộc | Job một pod CPU, pool `batch` | `gold.transitions` | `model.npz`, `metadata.json`, `bindings.json`, dòng `models` | Số vCPU |
| Promoter | Bắt buộc | Lệnh `promote` của image `trainer`, chạy như một bước container trong Argo | `gold.promotion_decision` | `models/current.json`, trạng thái trong `models` | Không cần |
| Policy Service | Bắt buộc | Deployment + HPA, pool `system` | `POST /v1/act`, `models/`, `overrides` | Hành động, xác suất, phiên bản | 1 đến 8 bản sao |
| Live Simulator | Bắt buộc | Deployment một pod | Một kịch bản, phản hồi của Policy Service | `bronze/live/`, ảnh chụp cho Backend, sự kiện Kafka | Không |
| Backend API | Nên có | Deployment FastAPI | Thao tác web, Postgres, ảnh chụp live | Workflow trên Argo, WebSocket, `overrides` | 1 đến 2 bản sao |
| Web | Nên có | nginx phục vụ bản build React | Người dùng, Backend | 2 màn hình (Thế hệ, Live) | Không cần |
| Replay Producer | Tùy chọn | Job, pool `batch` | bronze của một thế hệ cũ | Sự kiện Kafka, `replayed = true` | Số pod, hệ số k |
| Spark Streaming | Tùy chọn | SparkApplication chạy liên tục, pool `system` | 3 topic Kafka | `live_congestion`, `alerts`, checkpoint | Số executor, partition |
| Argo Workflows | Bắt buộc | Controller cài bằng Helm | WorkflowTemplate `generation` | Job và SparkApplication theo thứ tự, thời gian từng bước | Không cần |
| Kafka | Tùy chọn | Strimzi, 1 broker | Sự kiện từ Live và Replay | 3 topic | Số partition |
| PostgreSQL | Bắt buộc | StatefulSet + ổ đĩa | Ghi từ Spark, Trainer, Backend, Promoter | Siêu dữ liệu, tóm tắt, `overrides` | Không cần |
| Prometheus + Grafana | Bắt buộc | kube-prometheus-stack | Metric node, pod, ứng dụng | Biểu đồ cho mọi thí nghiệm | Không cần |
| S3 | Bắt buộc | Bucket ngoài cụm | Parquet, kịch bản, model | Data lake, kho model, nguồn sự thật | Tự co giãn |

Spark batch được tính là một thành phần với hai job, nên bảng có 17 dòng cho 16 thành phần.

## Hạ tầng AWS

Chạy trên AWS region `us-east-1` với EKS, S3, ECR, trong ngân sách $200 tín dụng. Mọi lựa chọn ưu tiên không để tiền chảy khi không ai dùng: phát triển trên laptop, destroy cụm sau mỗi buổi, pool batch co về 0.

### Ngân sách

| Hạng mục | Đơn giá tham khảo | Ghi chú |
| --- | --- | --- |
| EKS control plane | [$0,10 mỗi giờ](https://aws.amazon.com/eks/pricing/) | Tính tiền cả khi cụm không chạy gì |
| Pool `system`: 4 × t3.large on-demand | [$0,083 mỗi giờ mỗi node](https://instances.vantage.sh/aws/ec2/t3.large?region=us-east-1) | Khoảng $0,33 mỗi giờ cho cả pool; bật chế độ unlimited để không bị throttle CPU |
| Pool `batch`: máy 8 vCPU Spot | [khoảng $0,16 mỗi giờ](https://instances.vantage.sh/aws/ec2/c6i.2xlarge?region=us-east-1) cho c6i.2xlarge | Giá Spot thay đổi theo thời điểm |
| IPv4 công khai, S3, ECR | Vài đô mỗi tháng | Kiểm lại bằng AWS Pricing Calculator |

Cụm nền tốn khoảng $0,43 mỗi giờ khi bật. Ước tính cả kỳ: 200 giờ cụm bật (khoảng $86), 150 node-giờ Spot (khoảng $24), lưu trữ và linh tinh khoảng $15; tổng khoảng $125, dự phòng khoảng $75. Số giờ thật của mỗi run đo ở tuần 1 rồi tính lại.

Ba quy tắc: phát triển trên kind + MinIO đến hết tuần 4; `terraform destroy` stack `cluster` sau mỗi buổi; cảnh báo AWS Budgets ở $50, $100, $150.

### Rủi ro của tài khoản Free Tier (kiểm tra tuần 1)

- **Hết tín dụng hoặc quá 6 tháng là mất tài khoản và dữ liệu** ([AWS](https://docs.aws.amazon.com/awsaccountbilling/latest/aboutv2/free-tier-plans.html)). Giữ code trên GitHub, kết quả thí nghiệm trên máy nhóm.
- **Gói free có thể chặn EKS hoặc một số loại máy** như t3.large, c6i.2xlarge. Tạo thử một cụm nhỏ bằng Terraform rồi xóa. Bị chặn thì nâng lên gói trả phí (tín dụng vẫn dùng được, phần vượt bị tính tiền) hoặc chạy k3s trên EC2.
- **Hạn mức vCPU thấp** cho on-demand và Spot. Kiểm tra Service Quotas; E1 với 32 worker cần khoảng 32 vCPU, không được nâng thì dừng ở 16.

### Terraform: bốn stack

| Stack | Tạo gì | Bao lâu chạy một lần |
| --- | --- | --- |
| `bootstrap` | Bucket chứa Terraform state, khóa bằng `use_lockfile` | Một lần |
| `data` | Bucket data lake, ECR cho 6 image, AWS Budgets | Một lần, không destroy trong kỳ |
| `cluster` | VPC subnet công khai ở 2 AZ (không NAT Gateway), EKS, hai node group, IAM role qua EKS Pod Identity, add-on EBS CSI | Apply khi làm, destroy khi nghỉ |
| `platform` | Namespace, Cluster Autoscaler, AWS Load Balancer Controller, Argo Workflows, Spark Operator, kube-prometheus-stack, Strimzi nếu có streaming | Ngay sau `cluster` |

### Node group

| Node group | Loại | Số node | Chạy gì |
| --- | --- | --- | --- |
| `system` | t3.large on-demand, unlimited | 3 đến 4 | Backend, Web, Postgres, Policy Service, Live Simulator, Argo, Spark Operator, Spark driver, giám sát, Kafka nếu có |
| `batch` | Spot, nhiều loại 8 vCPU (c6i, c6a, c5 .2xlarge); taint chỉ cho Job | Từ 0, Cluster Autoscaler tự tăng giảm | Simulation Worker, Spark executor, Trainer, Replay Producer |

Spark driver chạy trên `system` vì driver mất là mất cả job; chỉ executor chạy trên Spot. Executor dùng 2 vCPU để thí nghiệm 8 executor vẫn nằm trong hạn mức vCPU. Node Spot bị thu hồi thì Job chạy lại pod hỏng, cơ chế `_SUCCESS` giữ dữ liệu không trùng.

### Namespace và quyền

| Namespace | Chứa |
| --- | --- |
| `platform` | Backend, Web, Postgres, Argo Workflows |
| `serving` | Policy Service, Live Simulator |
| `streaming` | Kafka, Spark Streaming |
| `jobs` | Simulation Worker, Replay Producer, Spark batch, Trainer, Promoter |
| `observability` | Prometheus, Grafana |

Mỗi workload có service account riêng gắn IAM role qua EKS Pod Identity; không có access key trong image. Quyền S3 theo tiền tố:

- Scenario Builder ghi `static/`, `scenarios/`, `runs/`.
- Worker đọc `static/`, `scenarios/`, `runs/`, `models/`; ghi `bronze/`. Live Simulator ghi `bronze/live/`.
- Spark batch đọc `bronze/`, `static/`; ghi `silver/`, `gold/`. Spark Streaming ghi `checkpoints/`.
- Trainer đọc `gold/`, ghi `models/<version>/`. Promoter đọc `gold/`, ghi `models/current.json`.
- Policy Service chỉ đọc `models/`.

Backend có Role Kubernetes để tạo Workflow trong `jobs` và đổi số bản sao Policy Service trong `serving` (cho nút demo chịu lỗi), không gì khác. Spark đọc và ghi S3 qua connector `s3a` của Hadoop.

### Ứng dụng và CI/CD

- Một Helm chart `intellilight` cài Backend, Web, Policy Service, Live Simulator, Postgres, WorkflowTemplate `generation`, và Kafka cùng Spark Streaming nếu có. Cùng chart chạy trên kind và EKS, khác tệp values.
- Web chỉ mở ra ngoài qua ALB khi demo; lúc phát triển dùng `kubectl port-forward`.
- GitHub Actions khi mở PR: lint, test, `terraform fmt`, `validate`, `plan`. Khi merge vào `main`: build 6 image (`sim-worker`, `spark-jobs`, `trainer`, `policy-service`, `backend`, `web`), gắn tag theo commit, đẩy lên ECR.
- GitHub xác thực với AWS bằng OIDC; `terraform apply` chạy tay.

## Thí nghiệm và cách đo

Chín thí nghiệm, mỗi cái trả lời một yêu cầu của hai môn; bảy cái bắt buộc. Mỗi bước của thế hệ là một Job riêng, nên phần lớn số liệu có sẵn khi chạy thế hệ.

| Mã | Tầng | Yêu cầu | Thay đổi | Kết quả trình bày |
| --- | --- | --- | --- | --- |
| E1 | Bắt buộc | Mở rộng (cloud) | Số worker song song 1, 2, 4, 8, 16, 32; 64 run, node bật sẵn | Run mỗi giờ, speedup S(n) = T(1) / T(n), hiệu suất S(n) / n |
| E2 | Bắt buộc | Hiệu năng phục vụ | k6 giả lập 100 đến 5000 đèn, mỗi đèn 1 request mỗi 5 giây, state thật lấy từ `transitions`; có và không có HPA | p50, p95, p99, tỷ lệ lỗi; số đèn một bản sao phục vụ khi p95 dưới 50 ms; số bản sao cho 1000 đèn |
| E3 | Bắt buộc | Mở rộng (big data) | Spark 1, 2, 4, 8 executor × dữ liệu 10%, 50%, 100% (cắt theo run); DuckDB trên một pod 8 vCPU | Thời gian job, speedup, ngưỡng cỡ dữ liệu mà Spark thắng |
| E4 | Bắt buộc | Co giãn tự động | Pool `batch` từ 0 node, submit bước thu thập 64 run | Thời gian đến khi mọi pod chạy; thời gian về lại 0 node |
| E5 | Bắt buộc | Chịu lỗi | (a) Tắt Policy Service 2 phút khi live; (b) xóa một node Spot giữa bước thu thập; (c) xóa executor streaming nếu có | (a) số đèn FALLBACK, thời gian hồi phục; (b) thời gian tăng thêm, đúng 64 run có `_SUCCESS`; (c) không mất, không trùng cửa sổ |
| E6 | Bắt buộc | Chi phí | Spot hoặc on-demand; số worker | Chi phí từng bước và cả thế hệ, mỗi 1000 run, một tháng phục vụ 1000 đèn; đối chiếu hóa đơn |
| E7 | Nên có | Lưu trữ | Parquet hoặc CSV; chu kỳ `probe` 1 hoặc 5 giây | Dung lượng, thời gian Spark |
| E8 | Bắt buộc | RL thật sự điều khiển đèn | Số thế hệ | Đường cong học model hiện tại so với native; kết quả tập kiểm tra cuối; ước lượng ngoài chính sách so với kỳ thi nếu có |
| E9 | Tùy chọn | Mở rộng (streaming) | Phát lại 1×, 10×, 50×; 1, 5, 10 vùng; partition 3, 6, 12; executor 1, 2, 4 | Sự kiện mỗi giây tối đa khi consumer lag không tăng; độ trễ p95 từ sự kiện đến Postgres |

### Sáu quy tắc đo

1. Mỗi lần chỉ đổi một biến; bản đồ, số run, image tag, loại máy giữ nguyên.
2. Bật sẵn node trước khi đo mở rộng; thời gian chờ máy đo riêng ở E4.
3. Lặp 3 lần, báo trung vị kèm min và max.
4. Bỏ lần chạy đầu (kéo image, khởi động JVM).
5. Chạy k6 trong cụm, trên node `batch`, để mạng từ Việt Nam không che độ trễ thật.
6. Ghi mọi kết quả vào `reports/results.csv`: mã thí nghiệm, tham số, lần lặp, kết quả, image tag, thời điểm.

### Nguồn số liệu

- **Thời gian từng bước:** Argo; thời gian mỗi run do worker tự ghi vào `run_meta` vì pod Job sống ngắn.
- **Tài nguyên và node:** Prometheus và kube-state-metrics; node-giờ = tích phân số node theo thời gian.
- **Ứng dụng:** histogram `act_latency_seconds` của Policy Service; tốc độ mô phỏng của worker.
- **Chi phí:** node-giờ theo pool × đơn giá; đối chiếu Cost Explorer lọc theo tag `project`; nhãn `generation` và `step` trên mọi pod để chia chi phí theo bước.

```text
# Độ trễ p95 của Policy Service
histogram_quantile(0.95, sum(rate(act_latency_seconds_bucket[1m])) by (le))

# Số node của node group batch
count(kube_node_labels{label_eks_amazonaws_com_nodegroup="batch"})
```

### Ba buổi đo (tuần 7 và 8)

Mỗi buổi khoảng 4 giờ, kịch bản viết sẵn trong Makefile. Buổi 1: E1, E4, E6. Buổi 2: E2, E5. Buổi 3: E3, E7, E9 nếu có (cần dữ liệu của vài thế hệ). Ba buổi ước tốn $15–25, đã nằm trong ngân sách. Trên slide, mỗi thí nghiệm là một biểu đồ và một câu kết luận có con số.

## Kịch bản demo

Demo cho thấy cả ba ý cốt lõi chạy thật và không phụ thuộc việc RL có thắng native hay không. Các thế hệ trước đã chạy sẵn; trên sân khấu chỉ khởi động một thế hệ mới.

1. **Hạ tầng từ code.** Video quay sẵn `terraform apply` các stack `cluster` và `platform`; trên màn hình thật, `kubectl get nodes` cho thấy pool `batch` đang 0 node.
2. **Đường học chạy.** Bấm Chạy thế hệ trên web (hoặc gửi workflow trên Argo UI). Argo hiện 7 bước; Grafana cho thấy pool `batch` tăng node và hàng chục pod worker chạy song song.
3. **Big data quyết định.** Trong lúc chờ, mở kết quả thế hệ trước: đường cong học, so sánh ghép cặp với khoảng tin cậy, quyết định thăng cấp, độ trễ theo ngã tư.
4. **Điều khiển và chịu lỗi.** Màn hình Live: các đèn ở CLOUD. Tắt Policy Service: đèn chuyển FALLBACK, giao thông vẫn chạy. Bật lại: đèn tự về CLOUD. Nếu có streaming, bật Replay ×10 để bản đồ ùn tắc đổi màu và cảnh báo hiện ra.
5. **Số liệu.** Biểu đồ E1, E2, E3, E6, E8: speedup, độ trễ theo số đèn, ngưỡng Spark thắng DuckDB, chi phí mỗi thế hệ, đường cong học.
6. **Kết thúc.** Thế hệ mới xong (hoặc video nếu chưa xong), pool `batch` về 0 node; destroy stack `cluster`, dữ liệu trong bucket vẫn còn.

Quay video dự phòng toàn bộ demo trước ngày thuyết trình, phòng khi mạng hoặc Spot làm hỏng.

## Cấu trúc repo và thứ tự implement

Xây theo lát cắt dọc: chạy trọn vòng lặp nhỏ trên laptop trước, rồi mới lên cloud và mở rộng. Mọi đường dẫn lưu trữ đi qua `fsspec`, nên cùng code chạy với `file://` trên máy và `s3://` trên cloud. Gốc data lake đọc từ biến môi trường `INTELLILIGHT_LAKE_URL` (ví dụ `file://$PWD/data` trên máy); `intellilight_core.storage.LakeLayout` dựng mọi đường dẫn theo Bố cục bucket.

```text
intellilight/
  packages/core/              # schema, ID, features.encode(), queue_ratio, reward, đọc ghi model, API act, lưu trữ fsspec, contracts/
  services/
    sim-worker/               # Scenario Builder, bộ điều khiển đèn, worker, Live Simulator, Replay
    spark-jobs/               # etl.py, analytics.py, streaming.py (tùy chọn)
    trainer/                  # Discrete CQL và Double DQN offline; lệnh promote (bước thăng cấp trong Argo)
    policy-service/           # FastAPI, POST /v1/act
    backend/                  # FastAPI: API cho web, tạo workflow, WebSocket
    web/                      # Vite React
  scenarios/<map>/            # net.xml, scenarios.yaml
  infra/terraform/            # bootstrap/, data/, cluster/, platform/
  infra/helm/intellilight/    # chart + WorkflowTemplate generation
  infra/local/                # kind + MinIO
  loadtest/k6/
  docs/
  .github/workflows/
```

### Bốn hợp đồng viết trước mọi code

1. Schema các bảng bronze trong `packages/core`.
2. Định dạng `metadata.json` và chữ ký model.
3. OpenAPI của Policy Service.
4. Ngữ nghĩa pha và hành động, công thức `queue_ratio` và reward, quy ước thời gian (mục Simulation Worker và Từ log đến bài học).

Cả bốn đã được viết thành code trong `intellilight_core` ở mốc 1:

| Hợp đồng | Module | Tệp golden trong `intellilight_core/contracts/` |
| --- | --- | --- |
| Schema bronze và bảng tĩnh | `schema.py` (kiểu, đơn vị, luật miền giá trị), `storage.py` | `bronze_schema.json` |
| `metadata.json` và chữ ký | `model.py` | `model_metadata.schema.json` |
| OpenAPI của Policy Service | `api.py` | `policy_service.openapi.json` |
| Pha, hành động, state, reward, thời gian | `phases.py`, `features.py`, `reward.py`, `config.py` | `reward_vectors.json` |

Đổi hợp đồng thì chạy `make contracts`, commit các tệp golden và ghi rõ trong mô tả PR; `make test` báo đỏ nếu tệp golden cũ hơn code.

### Các mốc

| # | Mốc | Tuần | Người | Xong khi |
| --- | --- | --- | --- | --- |
| 1 | Repo, Makefile, khung test, bốn hợp đồng | 1 | 2 | `make test` chạy; hợp đồng được cả nhóm duyệt. **Trạng thái 13/10:** code và 184 test xong trên `dev`, chờ nhóm duyệt |
| 2 | Bản đồ chạy được | 1 | 1 | Run native mức `high` hết 4500 giây, teleport dưới ngưỡng |
| 3 | Một run native ghi đủ 5 bảng | 1 | 1, 2 | Có số dòng và thời gian thật; cập nhật ước tính dữ liệu và chi phí |
| 4 | Kiểm tra AWS | 1 | 5 | Biết chắc tài khoản dùng được EKS và loại máy; biết hạn mức vCPU |
| 5 | Bộ điều khiển đèn và `PolicyClient` | 2 | 1, 2 | Run ngẫu nhiên chạy hết, không vi phạm min green; test đèn 2, 3, 4 pha xanh |
| 6 | Spark và Trainer trên dữ liệu thật | 2 | 3, 4 | `transitions` từ run tuần 1; Trainer ra `model.npz` đọc được bằng numpy |
| 7 | Cột mốc 1: vòng lặp trên laptop | 3 | Cả nhóm | `make loop` chạy thế hệ 0 và 1 cỡ nhỏ, ra quyết định thăng cấp |
| 8 | Kubernetes trên laptop | 4 | 5 | `make gen G=1` chạy cùng vòng lặp trên kind + Argo |
| 9 | Policy Service và Live Simulator | 4 | 6 | Tắt Policy Service thì đèn về FALLBACK rồi tự hồi phục |
| 10 | Cột mốc 2: lên AWS | 5 | 5 | Một thế hệ 16 run chạy trên EKS, pool `batch` tự tăng rồi về 0, `make aws-down` xóa sạch |
| 11 | Web, ghi đè, nối Live với vòng học | 6 | 6, 4 | Màn Thế hệ và Live chạy; một thế hệ có `transitions` từ live |
| 12 | Streaming nếu thầy yêu cầu | 6 | 3, 6 | Phát lại một run kẹt sinh cảnh báo và ghi đè tự động |
| 13 | Chạy thật và đo | 7–8 | Cả nhóm | 5–8 thế hệ, tập kiểm tra cuối, ba buổi đo, mỗi thí nghiệm một biểu đồ |
| 14 | Đóng băng, slide, video | 8–9 | Cả nhóm | Đóng băng tính năng 1/12; slide và video xong trước 10/12; nộp 12/12 |

Khi dùng Claude Code: mỗi phiên làm đúng một mốc, dán mục liên quan của tài liệu này vào, yêu cầu viết test trước và tự chạy dòng Xong khi trước khi sang mốc tiếp.

## Quyết định thiết kế, giới hạn và câu hỏi dễ bị hỏi

Mỗi lựa chọn dưới đây quay về một trong ba ý cốt lõi; khi bị hỏi “sao không dùng X”, đây là câu trả lời.

| Chỗ cần quyết | Chọn | Không chọn | Lý do |
| --- | --- | --- | --- |
| Quyết định của đèn | Gọi thẳng Policy Service | Đi qua Kafka | Đèn cần câu trả lời cho chính request của nó trong mili giây |
| Học và chọn model | Spark batch theo thế hệ | Streaming cho cả việc học | Model chỉ đổi mỗi thế hệ, phải so trên cùng bộ kịch bản; lô rẻ và tái lập được |
| Cách RL học | Discrete CQL offline từ `transitions` | Học online trong SUMO; Double DQN thường | Học từ log giống ngoài đời; CQL không tin hành động ít dữ liệu |
| Giám sát thời gian thực | Kafka + Spark Structured Streaming | Ghi thẳng Postgres; Flink | Giữ sự kiện khi bên xử lý chậm hay chết; dùng chung Spark và định nghĩa với nhánh lô |
| Điều phối | Argo Workflows | Tự viết trong Backend; Airflow | Pipeline là chuỗi container; Argo có sẵn thứ tự, chạy lại, thời gian từng bước |
| Suy luận | numpy đọc `model.npz` | PyTorch trong mọi image | Image nhỏ, pod khởi động và co giãn nhanh |
| Lưu trữ | S3 + Parquet | HDFS, Delta Lake, Iceberg | Không phải vận hành; mỗi run ghi một lần có `_SUCCESS`, chưa cần giao dịch |
| Siêu dữ liệu | Postgres trong cụm, dựng lại từ bucket | Amazon RDS | Rẻ; bucket mới là nguồn sự thật |
| Thu thập và thi | Model nạp trong worker, ghi thẳng Parquet | Gọi Policy Service; đẩy qua Kafka | Job không phụ thuộc dịch vụ phục vụ; ghi lô vào bucket rẻ và nhanh hơn |

### Bỏ từng thành phần thì hỏng gì

| Thành phần | Bỏ đi thì | Mức cần thiết |
| --- | --- | --- |
| Scenario Builder, Simulation Worker | Không có xe, không có dữ liệu, không so sánh công bằng được | Bắt buộc |
| Spark `etl` | Không có `transitions`, không học được | Bắt buộc; Spark hay một máy là đủ do E3 trả lời |
| Trainer | Không có model mới | Bắt buộc |
| Spark `analytics` | Model tệ hơn vẫn được dùng; không biết ngã tư nào bị làm tệ | Bắt buộc |
| Argo | Phải tự viết điều phối, chạy lại, đo thời gian | Thay được nhưng tốn công |
| Policy Service, Live Simulator | Không có đường phục vụ và không demo được chịu lỗi | Bắt buộc với môn Cloud |
| Kafka, Spark Streaming, Replay | Mất bản đồ ùn tắc thời gian thực | Tùy chọn |
| Postgres | Web phải đọc thẳng Parquet; không có chỗ cho `overrides` | Nhỏ nhưng tiện |
| Prometheus + Grafana | Không đo được thí nghiệm nào | Bắt buộc với môn Cloud |

### Giới hạn nói thẳng trên slide

- Dữ liệu là mô phỏng; ba nguồn được thiết kế giống dữ liệu thành phố thật nhưng không phải dữ liệu thật. `probe` là vị trí xe do SUMO ghi, không phải GPS thật.
- Kết quả RL đo trong mô phỏng, chưa chứng minh ngoài đời. Muốn ra đường cần hiệu chỉnh mô phỏng bằng số đếm xe thật, chạy bóng và thử dần trên vài ngã tư.
- RL không được hứa là tốt hơn native, nhất là khi native là actuated; E8 báo cáo đúng kết quả, kể cả khi thua.
- Offline RL có thể ước lượng sai cho hành động hiếm; CQL, thu thập lại mỗi thế hệ và kỳ thi giảm rủi ro, không loại bỏ.
- Model không phân biệt đèn; hai đèn cùng state nhận cùng hành động.
- Khả năng phục vụ 1000 đèn đo bằng k6 giả lập; tốc độ streaming có được nhờ phát lại nhanh.
- Nếu E3 cho thấy dữ liệu chưa vượt sức một máy, nói rõ và chỉ ra quy mô nào thì cần Spark.

### Câu hỏi dễ bị hỏi nhất

- **Dữ liệu có thật sự lớn không?** Lớn nhất là `probe`, khoảng 2,9 triệu dòng mỗi run, hàng tỷ dòng sau vài thế hệ. E3 cho ngưỡng mà từ đó Spark thắng một máy; dưới ngưỡng thì nói thẳng.
- **Sao không dùng Pandas?** Trả lời bằng E3.
- **Nhánh Live liên quan gì đến vòng học?** Hai điểm nối: model đi xuống qua `models/current.json`, log live có khám phá an toàn và xác suất đi lên vào `transitions`.
- **Model đang chạy có biết quyết định tốt hay xấu không?** Không; nó đứng yên khi phục vụ. Đánh giá diễn ra trong vòng học để mọi thay đổi đều qua kỳ thi.
- **Policy Service có tải thật không?** 30 đèn chỉ tạo khoảng 6 request mỗi giây; quy mô thành phố được giả lập bằng k6 ở E2.
- **Streaming để làm gì nếu không điều khiển đèn?** Giám sát là chức năng thật của trung tâm điều hành, và quyết định của đèn cố ý không phụ thuộc vào nó.

## Quyết định còn mở

Sáu quyết định phải chốt trong tuần 1–2; mọi quyết định khác trong tài liệu đã chốt. Nhật ký quyết định đầy đủ ở `docs/decisions-log.md`.

| Quyết định | Quyết bằng gì | Ai | Khi nào |
| --- | --- | --- | --- |
| Có làm streaming không | Hỏi thầy | Trưởng nhóm | Tuần 1 |
| native là actuated hay static | Thuộc tính `type` của `tlLogic` | Người 1 | Tuần 1 |
| Bật mô hình làn con cho xe máy không | Thời gian một run ở mốc 3 và ngân sách | Người 1, 5 | Tuần 1 |
| Tài khoản dùng được EKS và loại máy đã chọn không | Mốc 4 | Người 5 | Tuần 1 |
| Hồ sơ nhu cầu từ số đếm thật hay tự dựng | Có tìm được số đếm xe dùng được không | Người 1 | Tuần 1–2 |
| Huấn luyện bằng d3rlpy hay tự viết | Thử ở mốc 6 | Người 4 | Tuần 2 |