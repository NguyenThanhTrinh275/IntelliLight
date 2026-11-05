# IntelliLight – Kiến trúc triển khai (bản hoàn chỉnh)

Oct 13, 2026 · @Trinh · cập nhật 26/10/2026 theo D-014..D-042

## Tổng quan

IntelliLight là một pipeline học và triển khai model RL điều khiển đèn giao thông, chạy trên Kubernetes (AWS EKS) và kiểm chứng trên mô phỏng SUMO của một vùng TP.HCM. Model học hoàn toàn từ log đã qua Spark, và chỉ được dùng khi phép so sánh ghép cặp chứng minh nó tốt hơn model đang chạy.

**Định vị:** đây không phải hệ thống sẵn sàng ra đường thật. Đây là pipeline được thiết kế theo các ràng buộc của triển khai thật (đèn không phụ thuộc cloud, học từ log thay vì thử sai trên đường, kiểm chứng trước khi thay model), và được kiểm chứng trên dữ liệu mô phỏng. Slide phải gọi đúng tên như vậy.

### Ba ý cốt lõi

1. **Ba đường tách biệt, đèn không bao giờ chờ dữ liệu.** Đường điều khiển trả KEEP hoặc NEXT trong mili giây; mất kết nối thì đèn chạy chương trình gốc (native). Đường học chạy theo lô, hàng giờ, mỗi thế hệ chạy xong thì dừng. Đường giám sát (tầng nên có) tính ùn tắc mỗi phút. Học và điều khiển nối nhau ở hai điểm: tệp model đi xuống, log live đi lên.
2. **Big data là nguyên liệu của RL, không phải phần phụ.** Model học từ bảng `transitions` do Spark tạo ra. Model chỉ được triển khai khi Spark chứng minh nó tốt hơn. Bỏ Spark thì hệ thống không học được và không chọn được model.
3. **Mọi thứ chạy theo thế hệ và mọi thứ đo được.** Một thế hệ là một workflow 7 bước. Mỗi bước là một Job Kubernetes co giãn được, ghi lại thời gian, tài nguyên và chi phí.

### Thay đổi so với bản thiết kế cũ

- Chốt các chỗ còn mơ hồ: ngữ nghĩa pha và hành động, công thức hàng chờ và reward, quy ước thời gian, thống kê thăng cấp, cách Policy Service nạp model.
- Nối nhánh Live vào vòng học: khám phá an toàn, ghi xác suất chọn hành động, thuật toán offline bảo thủ (CQL), ước lượng ngoài chính sách.
- Thêm bước chuẩn bị bản đồ, tập kiểm tra cuối, và sửa các sai sót của bản cũ (số bước, quyền của Promoter, dấu vết GCP).

## Phạm vi, nhóm và lịch

Nhóm 6 người, hạn nộp 12/12/2026, tức khoảng 8,5 tuần tính từ 13/10. Đồ án dùng chung cho hai môn Cloud Computing và Big Data, do cùng một thầy chấm. Phạm vi giữ đủ lõi, cắt phần phụ, và chừa 1,5 tuần cuối cho chạy thật, slide và dự phòng.

### Phạm vi ba tầng

| Tầng | Gồm | Ghi chú |
| --- | --- | --- |
| Bắt buộc | Vòng học 7 bước trên Argo; Policy Service, Live Simulator, fallback; EKS, Terraform, Helm, Prometheus + Grafana; thí nghiệm E1, E2, E3, E4, E5, E6, E8 | Phải chạy trọn trước khi làm tầng sau |
| Nên có | Web 2 màn hình (Thế hệ, Live), màn Kết quả và Chi phí dùng Grafana; ghi đè tay; CI/CD; nối Live với vòng học; streaming (Kafka, Spark Streaming, Replay Producer); thí nghiệm E7, E8b, E9 | Làm nếu cột mốc 2 đúng hạn. Streaming bắt đầu sau cột mốc 1 (D-033) |
| Cắt hoặc chờ | Mô hình làn con cho xe máy; Web 4 màn hình đầy đủ | |

### Chia việc

| Người | Phụ trách | Thí nghiệm |
| --- | --- | --- |
| 1 | Chuẩn bị bản đồ, Scenario Builder, bộ điều khiển đèn; từ tuần 4: Kafka (Strimzi), Replay Producer, phần phát sự kiện của Live Simulator | không |
| 2 | Simulation Worker, thư viện `features`, `PolicyClient`, schema log và schema sự kiện; kiêm trưởng nhóm kỹ thuật | không |
| 3 | Spark `etl` và `analytics`; từ tuần 5: Spark Streaming (`streaming.py`) | E3, E7, E9 |
| 4 | Trainer, FQE, thống kê kỳ thi, điều kiện thăng cấp | E8, E8b |
| 5 | Terraform, EKS, Helm, Argo, CI/CD, ngân sách | E1, E4, E6 |
| 6 | Policy Service, Live Simulator, Backend, Web (cả phần hiển thị streaming), metric Prometheus | E2, E5, E8b |

Trưởng nhóm kỹ thuật giữ các hợp đồng chung (schema log, schema sự kiện, `metadata.json`, OpenAPI của Policy Service) và lo tích hợp. Người 1 và 2 bận nhất ở 3 tuần đầu; người 5 và 6 bận nhất ở giữa. Vì vậy streaming được giao cho người 1, 2 và 3, người 6 chỉ làm phần hiển thị (D-033).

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

|  | Điều khiển (online) | Giám sát (streaming, tầng nên có) | Học (batch) |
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
2. Worker, giây 605, 610, 615: ghi `lane_obs` với tỷ lệ hàng chờ từng làn của A. Lúc 605 và 610 pha xanh mới chưa đủ min green nên đó là mốc bị ép, không hỏi model; lúc 615 là quyết định kế tiếp.
3. Spark `etl`: ghép thành một bài học (state lúc 600, NEXT, reward −0,68, state lúc 615, dt = 15) trong `gold.transitions`. Reward là tổng có chiết khấu của hàng chờ tại 605, 610 và 615.
4. Trainer: học từ hàng triệu bài học, ra `model.npz` ứng viên.
5. Kỳ thi: ứng viên, model hiện tại và native chạy 24 kịch bản chưa từng thấy.
6. Spark `analytics`: tính KPI, so sánh ghép cặp, ra `promotion_decision`.
7. Promoter: đạt cả bốn điều kiện thì ghi `models/current.json`; thế hệ sau và Policy Service dùng model mới.

## Bản đồ và kịch bản

Bản đồ phải chạy ổn trước mọi thứ khác, vì nó quyết định số đèn, P\_max và khối lượng dữ liệu. Nhu cầu giao thông được sinh bởi Scenario Builder và phiên bản hóa như code.

### Chuẩn bị bản đồ (mốc mới, tuần 1)

1. Cắt vùng từ OpenStreetMap bằng `netconvert` với `--geometry.remove --junctions.join` (D-019), bắt đầu với 5–10 đèn.
2. Sửa đèn bị đoán sai và ngã tư gộp lỗi bằng `netedit`, kiểm tra mọi làn vào có đường ra. Bước này chạy sau `netconvert`, vì `--junctions.join` có thể đổi mã đèn.
3. Đọc thuộc tính `type` của `tlLogic`: `actuated` (khó thắng) hay `static`. Gọi đúng tên trên slide. Đọc luôn `minDur` của các pha xanh native: ở `dbp`, 48 trong 106 pha xanh có `minDur` 5 hoặc 7 giây, ngắn hơn min green 10 giây của dự án. Khi ghi `static/<map>/net.xml`, Scenario Builder kẹp `duration`, `minDur`, `maxDur` của mọi pha xanh native vào [15, 120] giây; pha vàng, đỏ toàn phần và mã đèn giữ nguyên (D-038).
4. Chạy một run native ở mức `high`. Nếu cả mạng kẹt cứng hoặc teleport nhiều, hạ hồ sơ nhu cầu.

Hiện trạng 18/10 (mốc 2 xong, D-036): dùng thẳng bản đồ `dbp` 56 đèn, tất cả `actuated`; 48 đèn có từ 2 pha xanh trở lên. `scenarios/dbp/net.xml.gz` là bản đã chỉnh trong `netedit` sau `netconvert` (tắt quay đầu, bỏ phần lớn cạnh chỉ cho người đi bộ); dựng lại từ OSM bằng `osm.netccfg` cho cùng 56 đèn và cùng chương trình nhưng nhiều cạnh hơn, còn lọc cạnh bằng `--keep-edges.by-vclass` làm đổi mã đèn, nên bản đã chỉnh là bản gốc và mọi sửa sau này phải giữ mã đèn.

- Chạy thử với xe ngẫu nhiên đều khắp mạng (1 xe mỗi giây, kể cả xuất phát trong hẻm) kẹt cứng: 372–534 teleport, khoảng 8–12% số xe, gần một nửa là `yield` và `wrongLane`. Với nhu cầu xuất phát chủ yếu ở rìa bản đồ (D-036), mức `high` của hồ sơ gốc 2400 xe mỗi giờ không kẹt, nên không cần sửa nút để đạt mốc 2. Mạng nằm sát ngưỡng gãy: hồ sơ gốc 2700 (cao hơn 12%) đã vượt 1% teleport ở 2 trong 8 kịch bản thi, từ 3000 trở lên thì kẹt cứng. Mạng vẫn có lỗi dữ liệu OSM (ví dụ cạnh dài 0 m, Hai Bà Trưng chỉ 1 làn mỗi chiều); nút có teleport nhiều nhất nằm trong báo cáo.
- Detector theo D-019: số làn vào dưới 50 m giảm từ 65 xuống 7; cả 7 có lý do (6 làn của đèn một pha xanh trên Nam Kỳ Khởi Nghĩa, cách nhau 8–11 m, luôn chạy native; 1 làn trên vòng xoay Lê Duẩn – Phạm Ngọc Thạch). Chiều dài detector tính cả làn nội bộ của các nút mà detector nối qua, đúng như SUMO đo; bản đầu của mốc 2 bỏ sót phần này và được sửa ở mốc 3 (D-037).
- Run native mức `high` trên 8 kịch bản thi (seed 1001–1008): teleport tối đa 0,06%, mọi xe đến đích, W trung bình 65–122 giây, mỗi run khoảng 4 giây thật bằng binary `sumo`. Báo cáo đầy đủ: `experiments/m2_map/dbp/report.md`, sinh bằng `make map-check`.

Xong khi: run native mức `high` chạy hết 4500 giây mô phỏng với số teleport dưới ngưỡng nhóm tự đặt (đề xuất dưới 1% số xe); có báo cáo phân bố chiều dài detector, và không làn vào nào có detector dưới 50 m trừ khi ghi rõ lý do (D-019).

### Scenario Builder

- **Input:** `net.xml` (đường, làn, nút, chương trình đèn) và `scenarios.toml` (bản đồ, hồ sơ nhu cầu gốc, cơ cấu xe; đọc bằng `tomllib` có sẵn, D-036).
- **Output một lần cho mỗi bản đồ:** `dim_tls`, `dim_lane`, `bindings.json` mặc định, `detectors.add.xml`.
- **Output mỗi kịch bản:** `scenarios/<scenario_id>/` gồm `routes.rou.xml`, `vtypes.add.xml`, `scenario.json`. Kịch bản đã có thì bỏ qua.

Các bước:

1. **Phân tích bản đồ** bằng `sumolib`: đèn, các pha xanh, làn nào được pha nào phục vụ.
2. **Detector:** một detector vùng làn (E2) trên mỗi làn vào có đèn, chu kỳ 5 giây. Detector là `laneAreaDetector` nhiều làn (thuộc tính `lanes`): bắt đầu từ vạch dừng, nối ngược dòng qua các làn liên tiếp đến đủ 150 m hoặc đến đèn phía trước. Khi gặp làn có nhiều làn phía trước nhập vào, chọn làn có kết nối đi thẳng (`dir = s`); không có thì dừng nối ở đó (D-019). Detector dài để hàng chờ dài không bị kẹp ở 1 đúng lúc kẹt nặng, và để làn OSM ngắn (ở `dbp`, 65 trong 245 làn vào ngắn hơn 50 m) không làm `queue_ratio` chạm 1 với vài xe. Ngưỡng tính kẹt dùng mặc định của SUMO, kiểm tra lại ở tuần 1. Thêm một detector E2 trên mỗi làn ra của đèn được điều khiển, nối xuôi dòng từ đầu làn (ngay sau ngã tư) theo cùng quy tắc, tối đa 150 m, chu kỳ 5 giây, để đo `downstream_occupancy`; nếu làn ra cũng là làn vào của đèn kế và hai detector phủ cùng đoạn thì dùng chung một detector.
3. **Loại xe:** `motorcycle`, `passenger`, `bus`, `truck` theo cơ cấu `hcm`, xe máy chiếm đa số. Tỷ lệ là giả định, ghi trong `scenario.json`.
4. **Lượng xe:** hồ sơ tăng lên giờ cao điểm rồi giảm; ba mức `low`, `mid`, `high` = 0,6; 1,0; 1,4 lần hồ sơ gốc. Hồ sơ gốc của `dbp` (D-036): 2400 xe mỗi giờ nhân 9 hệ số theo từng khoảng 500 giây (0,6 lên 1,0 ở giữa rồi xuống 0,65), chuyến đi xuất phát và kết thúc chủ yếu ở rìa bản đồ (`--fringe-factor 10`), dài tối thiểu 300 m. Có số đếm xe thật thì dùng để hiệu chỉnh. Thêm mức `shifted` chỉ dùng cho thí nghiệm E8b: hệ số 1,0, giờ cao điểm lệch 30 phút và một hướng chính tăng 50% (D-032).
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
- **Năm tập seed tách biệt.** Thu thập dùng seed 1–999, sinh mới mỗi thế hệ. Đánh giá dùng 24 kịch bản cố định: 3 mức × seed 1001–1008. Vòng loại chọn ứng viên dùng seed 4001–4999 (D-038). Tập kiểm tra cuối dùng seed 2001–2008, chỉ chạy một lần sau thế hệ cuối để báo cáo kết quả không bị chọn lệch. Live dùng seed 3001–3999, để log live không đưa đề thi vào dữ liệu học (D-022).
- **Warm-up, giai đoạn xả và teleport.** Mỗi run gồm 900 giây warm-up, 3600 giây đo, rồi giai đoạn xả tối đa 900 giây: không sinh xe mới, dừng sớm khi mạng trống. KPI chỉ tính xe có giờ xuất phát dự kiến (`depart` − `depart_delay`) trong [900, 4500), và `transitions` chỉ lấy điểm quyết định có t trong cùng khoảng đo; định nghĩa duy nhất là `intellilight_core.config.in_measure_window` (D-038). Bronze vẫn có cả warm-up và giai đoạn xả (D-037); xe chưa xong khi dừng được tính thời gian đến lúc dừng, xe chưa chen được vào mạng vẫn bị tính thời gian chờ chèn (D-018). Xe kẹt quá 300 giây bị SUMO teleport đi, nên số teleport, tính cả giai đoạn xả, là KPI và là điều kiện thăng cấp.

### Xe máy

Xe máy đi theo làn như ô tô. Mô hình làn con (`--lateral-resolution`) gần thực tế hơn nhưng chậm hơn 1,6 lần mỗi run và buộc dựng lại dữ liệu của mốc 2–9; không bật (D-044).

## Simulation Worker và điều khiển đèn

Worker chạy một lần SUMO; cứ 5 giây mô phỏng, nó hỏi chính sách KEEP hay NEXT cho từng đèn, để bộ điều khiển áp dụng, rồi ghi log. Cùng một code dùng cho thu thập, thi và Live Simulator. Thứ tự một thế hệ g ≥ 1 (D-041): Trainer học ứng viên `v<g>` từ `transitions` của các thế hệ trước, ứng viên đi thi, Spark `analytics` ra quyết định, Promoter thăng cấp hoặc không, rồi model current mới thu thập với ε của thế hệ g và `etl` ra `transitions` của g. Thế hệ 0 chỉ thu thập và `etl`.

- **Input:** một dòng manifest, kịch bản, `static/`, và `model.npz` + `metadata.json` + `bindings.json` của model cần chạy.
- **Output:** 5 bảng bronze (`signal_decision`, `lane_obs`, `probe`, `trip`, `run_meta`), rồi tệp `_SUCCESS` sau cùng.

### Ngữ nghĩa pha và hành động (đã chốt)

- **Pha xanh** là pha trong `tlLogic` có ít nhất một ký tự `G` hoặc `g` và không có `y`. Hàm `green_phases(tlLogic)` trả danh sách pha xanh theo thứ tự gốc; pha vàng và đỏ toàn phần giữa hai pha xanh lấy từ native.
- **Hai chương trình mỗi đèn.** `native` là chương trình gốc. `rl` là chương trình static do worker nắm toàn quyền bằng `setPhase` và `setPhaseDuration`. Chuyển giữa hai chương trình bằng `setProgram`, chỉ tại biên pha xanh, để không cắt ngang pha vàng.
- **KEEP** gia hạn pha xanh hiện tại thêm 5 giây. **NEXT** bắt đầu chuỗi chuyển tiếp: vàng, đỏ toàn phần, rồi pha xanh kế. Trong lúc chuyển tiếp, đèn không nhận quyết định và không sinh dòng `signal_decision`.
- **Lưới 5 giây:** quyết định và `lane_obs` cùng nằm trên lưới `sim_time` chia hết cho 5, nên `dt` luôn là bội số của 5.
- **Điểm quyết định và mốc bị ép (D-016):** một mốc lưới trong pha xanh chỉ là **điểm quyết định** khi cả hai hành động đều hợp lệ: `green_elapsed` ≥ min green (NEXT hợp lệ) và `green_elapsed` + 5 ≤ max green (KEEP hợp lệ). Mốc còn lại là **mốc bị ép**: worker không hỏi chính sách, bộ điều khiển áp dụng hành động duy nhất hợp lệ (KEEP trước min green, NEXT khi chạm max green), và vẫn ghi một dòng `signal_decision` với `forced_reason` = `min_green` hoặc `max_green`, `action_requested` = null, `prob` = 1,0. Sau NEXT, quyết định kế là mốc lưới đầu tiên đã qua min green ở pha mới: NEXT lúc 600, pha mới xanh lúc 604, các mốc 605 và 610 bị ép, quyết định kế lúc 615 (dt = 15).
- **Đèn chỉ có một pha xanh:** luôn gán `native` trong `bindings.json`, chỉ ghi `lane_obs` (không có dòng `signal_decision`, vì không dựng được `obs` với một pha; D-037), không vào `transitions` và không tính vào P\_max.
- **Ràng buộc an toàn:** min green 10 giây, max green 120 giây, giống nhau cho mọi đèn. Chạm max green thì bộ điều khiển tự chuyển pha.
- **Native cùng luật (D-038):** pha xanh native dài từ 15 giây (min green + 5) tới 120 giây. Native đổi pha ở giây xanh e nằm trong (t, t + 5] của mốc lưới t có `green_elapsed` ≥ e − 5 ≥ 10, nên mọi lần native đổi pha rơi vào một điểm quyết định và mốc bị ép luôn mang đúng hành động bị ép.
- **Nhãn hành động khi model không quyết định** (native, fallback, override): NEXT nếu chỉ số pha xanh đổi trong bước 5 giây, ngược lại KEEP. Nhờ vậy dữ liệu native cũng thành bài học. `forced_reason` của các dòng này tính theo cùng quy tắc từ `green_elapsed`; từ D-038, native luôn đổi pha ở điểm quyết định.
- **Kiểm thử bắt buộc** trên đèn 2, 3 và 4 pha trước khi chạy hàng loạt.

### Ba bộ phận bên trong worker

1. **Thư viện `features`** là nơi duy nhất tính vector state và tỷ lệ hàng chờ. Worker ghi đúng vector đã dùng vào log; Spark không tính lại state.
2. **`PolicyClient`** nhận state, trả hành động kèm xác suất đã chọn nó. Chế độ `local` nạp `model.npz` vào tiến trình (thu thập, thi); chế độ `remote` gọi Policy Service (Live). Với xác suất ε nó chọn ngẫu nhiên. RNG của ε-greedy và của chính sách ngẫu nhiên thế hệ 0 được seed bằng 8 byte đầu của sha256 của chuỗi `run_id`, ký tự `\0`, `tls_id`, mỗi đèn một `numpy.random.Generator`, để chạy lại cùng run cho đúng cùng dữ liệu (D-027).
3. **Bộ điều khiển đèn** là nơi duy nhất đổi đèn. Nó kiểm tra min green, max green, chuyển tiếp vàng và đỏ, rồi chấp nhận hoặc từ chối. Đèn gán `model` chạy chương trình `rl` từ giây 0, nơi mọi pha đều bắt đầu (`offset` = 0). `rl` là bản static của native, trong đó pha xanh không tự hết (dài max green + 5 giây, chỉ là lưới an toàn); NEXT chuyển sang pha sau pha xanh và SUMO tự chạy vàng, đỏ toàn phần của native (D-039). Vì worker chỉ hỏi chính sách ở điểm quyết định, `rejected_reason` bình thường luôn null; một giá trị khác null là dấu hiệu lỗi (D-016).

### Chu trình mỗi 5 giây, với mỗi đèn

1. Đọc detector qua `libsumo` (chạy SUMO ngay trong tiến trình Python, nhanh hơn TraCI qua socket).
2. `features` tính `queue_ratio` từng làn và vector state.
3. Nếu là điểm quyết định, `PolicyClient` trả hành động đề nghị và xác suất `prob`. Nếu là mốc bị ép, bỏ qua bước này.
4. Bộ điều khiển chấp nhận hoặc từ chối đề nghị, hoặc áp dụng hành động bị ép.
5. Ghi một dòng `signal_decision` (có `forced_reason`) và các dòng `lane_obs` của đèn đó.

### Dữ liệu từng xe

Dữ liệu xe (`probe`, `trip`) lấy từ output có sẵn của SUMO (`--fcd-output`, `--tripinfo-output`, `--statistic-output`), không hỏi từng xe qua API. SUMO 1.27.1 ghi được CSV nhưng crash khi ghi Parquet, nên `probe` đọc từ fcd dạng CSV (`--fcd-output.skip-empty`), còn `trip` đọc từ tripinfo XML theo luồng, vì dòng của xe chưa xong có thêm thuộc tính mà tệp theo cột không giữ được; worker ghi Parquet sau khi run xong (D-037). Chu kỳ ghi `probe` (1 giây) là núm chính điều chỉnh khối lượng.

Theo D-018: bật `--tripinfo-output.write-unfinished` và `--tripinfo-output.write-undeparted` (cả hai có trong SUMO 1.27.1), để `trip` có cả xe chưa đến đích và xe chưa chen được vào mạng khi run dừng. `probe` chỉ ghi từ giây 900, vì warm-up không dùng cho KPI. Số xe được sinh ra, đã vào mạng và còn chờ chèn lấy từ `--statistic-output`.

SUMO ghi xe chưa chen được vào mạng với `depart` = −1, `arrival` = −1, `duration` = 0 và `departDelay` là thời gian đã chờ; xe chưa tới đích có `arrival` = −1 và `duration` tính đến lúc dừng. Worker đổi −1 thành null (như `mean_speed`, D-012), nên `trip.depart` và `trip.arrival` đều cho phép null; `finished` = có `arrival`. Giờ xuất phát dự kiến là `depart` − `depart_delay`, hoặc lúc dừng − `depart_delay` với xe chưa vào mạng.

### Chính sách theo thế hệ

- **Thế hệ 0:** một nửa run chạy native, một nửa chạy ngẫu nhiên. Chính sách ngẫu nhiên chọn NEXT với xác suất 0,5 ở điểm quyết định; con số này được chốt bằng run thử trên `dbp` (D-039). Với 0,3, mức `high` kẹt tới 3,4% teleport.
- **Thu thập từ thế hệ 1:** model hiện tại với ε-greedy, ε = 0,3 ở thế hệ 1, giảm 0,05 mỗi thế hệ, tối thiểu 0,05. "Hiện tại" là model current sau bước thăng cấp của chính thế hệ đó (D-041). Khi chưa có model current vì chưa ứng viên nào được thăng cấp, native không nhận được ε, nên thế hệ đó thu thập như thế hệ 0: từng cặp native và random trên cùng kịch bản (D-042).
- **Seed thu thập (D-042):** run thứ i của thế hệ g dùng `route_seed` = `sumo_seed` = 100 g + i + 1 (cặp thứ i khi native và random đi cặp), mức lưu lượng xoay vòng low, mid, high; mỗi thế hệ tối đa 100 kịch bản, nên seed không bao giờ trùng giữa các thế hệ và vẫn nằm trong 1–999 tới thế hệ 8.
- **Thi và tập kiểm tra cuối:** ε = 0.

### Ghi đúng một lần

Worker ghi vào thư mục của chính run và ghi `_SUCCESS` sau cùng. Pod bị Spot thu hồi rồi chạy lại sẽ ghi đè đúng thư mục đó, nên không bao giờ có dữ liệu trùng. Cụ thể (D-014):

- S3 không có thư mục để ghi đè, nên khi bắt đầu, worker xóa toàn bộ prefix `run_id=<r>/` của mọi bảng (`reset_dir`).
- Mỗi bảng ghi tên file tất định: `part-00000.parquet`, `part-00001.parquet`, … Với tên ngẫu nhiên, file của lần chạy bị thu hồi sẽ còn sót cạnh file của lần chạy lại.
- `_SUCCESS` ghi sau cùng (`mark_success`).
- Indexed Job đặt `podReplacementPolicy: Failed`, để pod thay thế chỉ khởi động khi pod cũ đã dừng hẳn và không còn ghi vào thư mục vừa bị xóa.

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
| `signal_decision` | Một đèn có từ 2 pha xanh, tại một mốc lưới trong pha xanh (điểm quyết định hoặc mốc bị ép) | run\_id, sim\_time, tls\_id, mode (model, random, native, fallback, override), obs, action\_requested, action\_applied, prob, rejected\_reason, phase\_index, green\_elapsed, forced\_reason, applied\_sim\_time, model\_version |
| `lane_obs` | Một dòng (`lane_id`, `tls_id`) của `dim_lane`, cả `in` lẫn `out`, tại mỗi mốc 5 giây (D-037) | run\_id, sim\_time, lane\_id, tls\_id, jam\_length\_m, detector\_len\_m, queue\_ratio, occupancy, mean\_speed, vehicle\_count |
| `probe` | Một xe tại mỗi giây | run\_id, sim\_time, veh\_id, vtype, edge\_id, lane\_id, pos, speed, x, y |
| `trip` | Một xe được sinh ra: đã đến đích, chưa đến đích, hoặc chưa chen được vào mạng khi run dừng | run\_id, veh\_id, vtype, depart (null nếu chưa vào mạng), arrival (null nếu chưa đến đích), duration, waiting\_time, time\_loss, route\_length, depart\_delay, finished |
| `run_meta` | Một run | run\_id, generation, stage (collect, eval, test, live), policy, model\_version, scenario\_id, demand, mix, route\_seed, sumo\_seed, epsilon, warmup\_s, duration\_s, cooldown\_s, n\_teleports, n\_inserted, n\_pending\_insert, sim\_speed, pod, thời gian bắt đầu và kết thúc |

Hai cột mới so với bản cũ: `prob` là xác suất chính sách đã chọn hành động đó (1,0 với native; 1 − ε/2 hoặc ε/2 với ε-greedy), cần cho ước lượng ngoài chính sách. `queue_ratio` do worker tính sẵn để state, reward và streaming dùng chung một định nghĩa.

Kiểu và đơn vị chính xác nằm trong `intellilight_core.schema` và tệp `contracts/bronze_schema.json`. Bronze giữ đơn vị của SUMO (D-012): `occupancy` theo %, `mean_speed` theo m/s và là null khi detector không có xe. Trong `signal_decision` (D-013): `sim_time` nằm trên lưới 5 giây; `phase_index` là vị trí trong danh sách `green_phases()`, không phải chỉ số pha của `tlLogic`; `action_requested` chỉ có giá trị khi `mode` là `model` hoặc `random` và mốc không bị ép; `rejected_reason` là null, `min_green` hoặc `max_green`; `green_elapsed` tính bằng giây nguyên; `obs` có đúng 5 × P\_max + 3 phần tử hữu hạn.

Các cột thêm theo D-016, D-018, D-020, D-021, gom vào một lần nâng `bronze_schema.json`:

- `forced_reason` ∈ {null, `min_green`, `max_green`}: mốc bị ép, không hỏi chính sách (D-016).
- `applied_sim_time`: lúc hành động thật sự được áp dụng ở Live, có thể trễ so với `sim_time`; null ngoài Live (D-020).
- `model_version` của `signal_decision`: model đưa ra quyết định; null khi `mode` là `native`, `random`, `fallback` hoặc `override`. Worker lấy từ `metadata.json`, Live Simulator lấy từ response của Policy Service (D-021).
- `trip.depart_delay`, `trip.finished`; `run_meta.n_inserted`, `n_pending_insert`, `cooldown_s` (D-018).

Hai bảng tĩnh sinh một lần từ `net.xml`: `dim_tls` (mã đèn, tọa độ, số pha xanh `n_green_phases`, loại chương trình native `native_type`) và `dim_lane` (mã làn, đèn, vai trò `role` là `in` hoặc `out`, các pha phục vụ, chiều dài, chiều dài detector, mã detector `detector_id`, danh sách làn detector phủ `detector_lanes` theo D-019). Một làn có thể có hai dòng: `out` của đèn này và `in` của đèn kế. Reward chỉ dùng các dòng `in`; `downstream_occupancy` dùng các dòng `out`.

### Silver và gold

- **silver:** các bảng bronze đã ép kiểu, bỏ trùng, nối với `dim_tls` và `dim_lane`. Job chỉ đọc run có trong manifest và có `_SUCCESS`; danh sách này được liệt kê trước, vì Spark không tự lọc theo tệp đánh dấu.
- **gold:** `transitions`, `run_kpi`, `policy_compare`, `node_delay`, `tls_hotspot`, `promotion_decision`, `generation_summary`. Mục Từ log đến bài học và mục Đánh giá nói rõ từng bảng.

### Ước tính khối lượng

$$
\text{rows}_{\text{run}} \approx T \cdot \bar{V} + \frac{T}{5}\,(L + N) + \text{trips}
$$

T là số giây mô phỏng thật sự ghi log (với `probe` là từ giây 900 tới lúc dừng, gồm cả giai đoạn xả), V̄ là số xe đồng thời trung bình, L là số làn có đèn, N là số đèn. Giả định ban đầu (T = 3600, V̄ = 800, L = 300, N = 30) cho khoảng 3,1 triệu dòng mỗi run, phần lớn là `probe`.

**Số đo ở mốc 3** (`experiments/m3_run/dbp/report.md`, run native trên `dbp`): một run có khoảng 1 triệu dòng và 8 MB Parquet (đo lại sau D-038). `lane_obs` lớn nhất với khoảng 480 nghìn dòng (493 dòng `dim_lane` × khoảng 970 mốc lưới); `probe` có 0,19–0,86 triệu dòng tùy mức lưu lượng, vì V̄ chỉ khoảng 40–170 xe; `signal_decision` khoảng 35 nghìn dòng. Một thế hệ 136 run có khoảng 132 triệu dòng và 1,06 GB; `transitions` chỉ vài trăm nghìn tới khoảng một triệu dòng mỗi thế hệ, vì chỉ run thu thập vào bài học và mỗi run native có khoảng 14.000 điểm quyết định, khoảng 10.500 trong khoảng đo. Sau 8 thế hệ khoảng 1 tỷ dòng và 8 GB, nên E3 nhiều khả năng cho thấy một máy (DuckDB) còn đủ; báo cáo phải nói thẳng điều này.

### Bố cục bucket

```text
static/<map>/net.xml, detectors.add.xml, dim_tls.parquet, dim_lane.parquet, bindings.json  (+ _SUCCESS)
scenarios/<scenario_id>/routes.rou.xml, vtypes.add.xml, scenario.json
runs/generation=<g>/manifest.json
bronze/<table>/generation=<g>/run_id=<r>/part-00000.parquet  (+ _SUCCESS)
bronze/live/<table>/date=<d>/run_id=<r>/part-00000.parquet  (+ _SUCCESS)
silver/<table>/generation=<g>/...
gold/<table>/generation=<g>/...
models/<version>/model.npz, metadata.json, bindings.json
models/current.json
models/history/<promoted_at>.json
checkpoints/streaming/
reports/results.csv
reports/sessions/<start>/metrics.json  (số liệu Prometheus của một buổi trên AWS, D-028, D-045)
gold/live_rounds/generation=<g>/rounds.json  (vòng Live đã vào transitions của thế hệ g, D-046)
```

### Postgres

Postgres chỉ giữ siêu dữ liệu và bảng nhỏ cho web: `generations`, `runs`, `models` (trạng thái candidate, current, rejected, retired), `promotions` (gồm cả các lần rollback kèm lý do; cột ở glossary 11.4), `kpi_summary`, `hotspot_summary`, `overrides` (`tls_id`, `reason`, `until`, `until_sim_time`), và `live_congestion`, `alerts` của streaming. Bucket là nguồn sự thật duy nhất; mất Postgres thì một job sync dựng lại từ bucket. Từ mốc 8 có `models` và `promotions`: Trainer và Promoter ghi bucket trước rồi cập nhật hai bảng theo cách idempotent, nên chạy lại một bước sẽ bù dòng còn thiếu (D-042). Mốc 11 thêm `generations`, `runs`, `kpi_summary`, `hotspot_summary` (bước `sync` cuối workflow dựng lại từ gold của thế hệ) và `live_state` (Live ghi mỗi đèn một dòng); mọi bảng định nghĩa ở `intellilight_core.webdb` (D-046). `live_congestion`, `alerts` làm ở mốc 12.

## Từ log đến bài học

Trainer chỉ đọc một bảng, `gold.transitions`, mỗi dòng gồm state, action, reward và next\_state. Job Spark `etl` tạo bảng này bằng cách ghép mỗi điểm quyết định với điểm quyết định kế tiếp của cùng đèn và với hàng chờ đo được ở mọi mốc lưới giữa hai điểm đó.

### Mỗi cột lấy từ đâu

| Cột của bài học | Lấy từ | Ghi chú |
| --- | --- | --- |
| Khóa | `run_id`, `tls_id`, `sim_time` của dòng `signal_decision` có `forced_reason` null và t trong khoảng đo [900, 4500) | Dùng để ghép mọi bảng; mốc bị ép không thành bài học (D-016). t\_next và các mốc reward được phép nằm sau 4500, trong giai đoạn xả (D-038) |
| state | `obs` của dòng quyết định lúc t | Vector đúng như đã đưa vào model |
| action | `action_applied` của dòng lúc t | Hành động thật sự xảy ra, không phải hành động đề nghị |
| next\_state | `obs` của điểm quyết định kế tiếp cùng đèn, lúc t\_next | t\_next = t + 5k với k ≥ 1; các mốc bị ép ở giữa được gộp vào bước. Sau NEXT luôn có k ≥ 3, vì pha mới phải qua min green |
| reward | `queue_ratio` các làn vào của đèn tại mọi mốc trong (t, t\_next], gộp theo pha qua `dim_lane`, cộng có chiết khấu | Công thức bên dưới (D-015) |
| dt | t\_next − t | Bội số của 5 |
| n\_steps | k = dt / 5 | Trainer chiết khấu bằng γ^k (D-017) |
| mode, prob | Dòng lúc t | Lọc theo nguồn, ước lượng ngoài chính sách |
| source | `sim` hoặc `live` | Nguồn của bài học (thay đổi 3 ở mục Nối nhánh Live); E8b chọn nguồn theo cột này |

### Quy ước thời gian (đã chốt)

Mọi `sim_time` của `signal_decision` và `lane_obs` chia hết cho 5. Dòng `lane_obs` lúc t tổng hợp khoảng (t − 5, t\]. Quyết định lúc t dùng `lane_obs` lúc t để tính state. Chỉ dòng có `forced_reason` null là điểm quyết định (D-016). Reward của quyết định lúc t gộp `lane_obs` tại mọi mốc lưới trong (t, t\_next\], với t\_next là điểm quyết định kế tiếp của cùng đèn. Như vậy mỗi 5 giây đều bị tính đúng một lần, kể cả lúc chuyển tiếp (D-015). Dòng cuối mỗi run không có bước kế tiếp nên bị bỏ.

### Công thức reward

Reward tại một mốc lưới τ:

$$
r(\tau) = -\frac{1}{|P|} \sum_{p \in P} \; \max_{l \in \text{lanes}(p)} \text{queue\_ratio}_l(\tau)
$$

Reward của một bài học dài k = dt / 5 bước (D-015):

$$
R_t = \sum_{j=1}^{k} \gamma^{\,j-1}\, r(t + 5j)
$$

Target của Trainer là R\_t + γ^k · max\_a Q(s\_next, a).

P là các pha xanh của đèn; một làn được nhiều pha phục vụ thì có mặt trong mỗi pha đó. Hàng chờ càng ngắn, reward càng gần 0. Đo theo chiều dài nên tự đúng với xe máy, không cần hệ số quy đổi. Bài học dài k bước bị phạt đủ k mốc; nếu chỉ lấy r(t\_next) thì NEXT và chuyển tiếp dài trông rẻ hơn thật, và model sẽ đổi pha quá nhiều.

### Ví dụ số

- Giây 600, `signal_decision`: đèn A, state = \[1; 0,45; 0,30; ...\], action\_applied = NEXT, mode = model, prob = 0,95.
- Giây 600–604: vàng 3 giây, đỏ toàn phần 1 giây; pha xanh mới bắt đầu lúc 604.
- Giây 605, `signal_decision`: mốc bị ép (`green_elapsed` = 1 < 10), `forced_reason` = `min_green`, action\_applied = KEEP, action\_requested = null, prob = 1,0. State = \[1; 0,25; ...\] vẫn được ghi; sau khi xoay, pha mới đứng đầu nên `phase_exists` = 1.
- Giây 605, `lane_obs`: hàng chờ lớn nhất theo pha là 0,25; 0,35; 0,20. Trung bình 0,267, nên r(605) = −0,27.
- Giây 610: mốc bị ép (`green_elapsed` = 6). Hàng chờ lớn nhất theo pha 0,20; 0,30; 0,25, nên r(610) = −0,25.
- Giây 615: điểm quyết định (`green_elapsed` = 11). Hàng chờ lớn nhất theo pha 0,15; 0,30; 0,24, nên r(615) = −0,23.
- Reward của bài học: R = −0,267 + 0,9 × (−0,25) + 0,81 × (−0,23) = −0,678, làm tròn −0,68.
- Bài học: (A, 600, state lúc 600, NEXT, −0,68, state lúc 615, dt = 15, n\_steps = 3). Target = −0,68 + 0,729 × max\_a Q(state lúc 615, a).
- Nếu lúc 615 model chọn KEEP, quyết định kế lúc 620, k = 1 và reward chỉ là r(620).
- Nếu chuyển tiếp dài 11 giây, pha xanh mới bắt đầu lúc 611; mốc 615 và 620 bị ép, quyết định kế lúc 625, dt = 25, k = 5.

### PySpark

```python
from pyspark.sql import Window, functions as F

from intellilight_core.config import CONFIG
from intellilight_core.reward import REWARD_SPEC

spec = REWARD_SPEC.as_dict()   # lane_role, phase_agg, tls_agg, sign, step_agg, gamma (D-011, D-015)
gamma = spec["gamma"]          # = CONFIG.gamma
start, end = CONFIG.measure_window  # [900, 4500), cùng quy tắc với in_measure_window (D-038)

# Điểm quyết định: bỏ mốc bị ép (D-016)
points = decisions.filter(F.col("forced_reason").isNull())
w = Window.partitionBy("run_id", "tls_id").orderBy("sim_time")
dec = (points
       .withColumn("next_state", F.lead("obs").over(w))
       .withColumn("t_next", F.lead("sim_time").over(w))
       .filter(F.col("next_state").isNotNull())
       .withColumn("dt", F.col("t_next") - F.col("sim_time"))
       .withColumn("n_steps", (F.col("dt") / 5).cast("int"))
       # Khoảng đo (D-038): lọc sau lead để quyết định cuối khoảng vẫn có t_next trong giai đoạn xả
       .filter((F.col("sim_time") >= start) & (F.col("sim_time") < end)))

# r(τ) tại mọi mốc lưới
step_reward = (lane_obs
               .join(F.broadcast(lane_phase), ["lane_id", "tls_id"])  # dim_lane, role = "in", trải thành (lane_id, tls_id, phase)
               .groupBy("run_id", "tls_id", "sim_time", "phase")
               .agg(F.max("queue_ratio").alias("q_phase"))
               .groupBy("run_id", "tls_id", "sim_time")
               .agg((-F.avg("q_phase")).alias("r"))
               .withColumnRenamed("sim_time", "step_time"))

# Mỗi mốc τ thuộc về điểm quyết định gần nhất trước nó, tức τ nằm trong (t, t_next]
w_owner = (Window.partitionBy("run_id", "tls_id").orderBy("step_time")
           .rowsBetween(Window.unboundedPreceding, -1))
marks = points.select("run_id", "tls_id", F.col("sim_time").alias("step_time"),
                      F.col("sim_time").alias("t_mark"))
owned = (step_reward
         .join(marks, ["run_id", "tls_id", "step_time"], "left")
         .withColumn("t", F.last("t_mark", ignorenulls=True).over(w_owner))
         .filter(F.col("t").isNotNull()))

reward = (owned
          .withColumn("j", ((F.col("step_time") - F.col("t")) / 5).cast("int"))
          .groupBy("run_id", "tls_id", F.col("t").alias("sim_time"))
          .agg(F.sum(F.pow(F.lit(gamma), F.col("j") - 1) * F.col("r")).alias("reward")))

transitions = (dec.join(reward, ["run_id", "tls_id", "sim_time"])
                  .select("run_id", "tls_id", "sim_time", "obs", "action_applied",
                          "reward", "next_state", "dt", "n_steps", "mode", "prob"))
```

Repartition theo (`run_id`, `tls_id`) trước phép window, broadcast bảng tĩnh, đọc theo phân vùng `generation`, gom tệp đầu ra khoảng 128 MB. Cách gán mốc cho điểm quyết định bằng một window có thứ tự tránh phép join "mọi mốc × mọi quyết định" của cùng đèn.

Bản tham chiếu của reward là `intellilight_core.reward` (D-011, D-015): `reward()` cho r(τ) tại một mốc, và một hàm tổng có chiết khấu cho R\_t. Spark dựng biểu thức từ `REWARD_SPEC` (`lane_role = in`, `phase_agg = max`, `tls_agg = mean`, `sign = −1`, `step_agg = discounted_sum`; γ lấy từ `CONFIG.gamma`, không khai báo lại) chứ không tự đặt công thức. Test của job `etl` phải cho đúng mọi trường hợp trong `contracts/reward_vectors.json`, gồm cả các ca k = 2 và k = 3.

Spark batch ghi lên S3 qua S3A magic committer: `spark.hadoop.fs.s3a.committer.name=magic`, `spark.sql.sources.commitProtocolClass=org.apache.spark.internal.io.cloud.PathOutputCommitProtocol`, `spark.sql.parquet.output.committer.class=org.apache.spark.internal.io.cloud.BindingParquetOutputCommitter`, cần jar `spark-hadoop-cloud` trong image `spark-jobs`. Mỗi job ghi đè đúng thư mục `<vùng>/<table>/generation=<g>/`, không dùng ghi đè phân vùng động, vì committer S3A không hỗ trợ (D-014). Các cấu hình này do `intellilight_spark_jobs.session.lake_conf` đặt khi lake là `s3://`; endpoint của kho tương thích S3 (MinIO trên kind) lấy từ `FSSPEC_S3_ENDPOINT_URL`, đúng biến s3fs đọc, nên Python và Spark luôn trỏ cùng một lake. Trên cụm, Spark Operator chạy `launch.py <etl|analytics> --generation <g> --cluster` (D-042).

### Nguồn dữ liệu cho mỗi thế hệ

- `transitions` của 3 thế hệ thu thập gần nhất trước thế hệ của model (`CONFIG.train_generations`; thế hệ nào chưa có `_SUCCESS` thì bỏ qua), chỉ các đèn có `n_green_phases` ≥ 2 trong `dim_tls` (lọc theo đèn, không lọc theo `mode`, vì dữ liệu native của đèn nhiều pha vẫn là bài học).
- Log live trong `bronze/live/` từ lần thăng cấp trước. Vùng này chỉ do Live Simulator ghi, nên không có dữ liệu phát lại; `replayed` chỉ là cột của sự kiện Kafka, không có trong bronze (D-035).
- Không dùng log của kỳ thi và tập kiểm tra cuối, để model không học trên đề thi.

### Còn hành động không được chọn thì sao

Mỗi bài học chỉ cho biết kết quả của hành động đã xảy ra; kết quả của hành động kia ở đúng khoảnh khắc đó là không biết. Model học so sánh hai hành động qua thống kê trên rất nhiều tình huống tương tự, mỗi tình huống có lúc chọn KEEP, có lúc chọn NEXT. Vì vậy dữ liệu bắt buộc phải có đủ cả hai hành động trong cùng kiểu tình huống; đó là việc của khám phá (ε) và lý do dùng thuật toán bảo thủ ở mục Thiết kế RL.

## Thiết kế RL

Một model dùng chung cho mọi đèn, học offline từ `transitions` bằng Discrete CQL, tức Double DQN cộng thêm một số hạng phạt khiến model không tin vào hành động ít xuất hiện trong dữ liệu. Double DQN thường được giữ làm đường cơ sở để so sánh.

| Phần | Thiết kế |
| --- | --- |
| Bước quyết định | 5 giây mô phỏng, mỗi đèn một quyết định khi đang ở pha xanh và cả KEEP lẫn NEXT đều hợp lệ (D-016); mốc chỉ có một hành động hợp lệ là mốc bị ép |
| Action | 0 = KEEP, 1 = NEXT (ngữ nghĩa ở mục Simulation Worker) |
| Nguồn đo | Detector E2 phủ cả làn vào, tối đa 150 m; `queue_ratio` = jam\_length\_m / detector\_len\_m, kẹp trong \[0, 1\]. Detector E2 trên làn ra, phủ từ đầu làn, tối đa 150 m, cho `downstream_occupancy` |
| State | Với mỗi pha p ≤ P\_max: pha có tồn tại không (`phase_exists`); `queue_ratio` lớn nhất trong các làn pha p phục vụ; occupancy trung bình / 100; trung bình của tốc độ / tốc độ cho phép theo làn (làn không có xe tính là 1); `downstream_occupancy` = trung bình occupancy / 100 (kẹp \[0, 1\]) của các làn ra mà pha p cho xe đi vào. Thêm 3 giá trị: thời gian xanh đã qua / 120, đã qua min green chưa, số pha / P\_max. Chiều = 5 × P\_max + 3. Theo D-016, "đã qua min green chưa" luôn bằng 1 ở điểm quyết định; vẫn giữ để không đổi hợp đồng state |
| Thứ tự pha trong state | Xoay vòng để pha đang xanh luôn đứng đầu, pha kế đứng thứ hai. Cùng một vị trí luôn mang cùng ý nghĩa ở mọi ngã tư, model dùng chung học dễ hơn. Pha thiếu điền 0 |
| P\_max | Số pha xanh lớn nhất trong các đèn có ít nhất 2 pha xanh của vùng bản đồ (3 pha → 18 chiều, 4 pha → 23 chiều) |
| Reward | Công thức ở mục Từ log đến bài học; Spark tính, đổi công thức không cần chạy lại mô phỏng |
| Chiết khấu | γ = 0,9 cho mỗi 5 giây. Một bài học k = dt/5 bước có reward là tổng có chiết khấu của k mốc (D-015) và target R + γ^k · max Q(s\_next, ·) |
| Model | MLP (5 × P\_max + 3) → 128 → 128 → 2, ReLU |
| Huấn luyện | Khởi tạo lại từ đầu mỗi thế hệ từ seed (mặc định là số thế hệ) để tái lập được. Chiết khấu theo từng dòng bằng γ^k từ `n_steps` (D-017). Tự viết Discrete CQL và Double DQN bằng PyTorch (`intellilight_trainer.qlearning`), không dùng d3rlpy (D-040). Loss Huber, Adam, mạng target chép cứng. `torch` (bản CPU) chỉ có trong `trainer`. Test bắt buộc: bộ dữ liệu nhỏ có k khác nhau cho Q khớp nghiệm tính tay. Mốc khởi đầu, nằm trong `CONFIG`: lr 1e-3, batch 512, target cập nhật mỗi 1000 bước, 50.000 bước gradient, hệ số phạt CQL α = 1,0 |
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

Khi inference, model nhận state và trả KEEP hoặc NEXT với trọng số cố định. Nó không biết quyết định vừa rồi tốt hay xấu và không tự cập nhật. Việc đánh giá và học diễn ra sau, trong vòng học, để mọi thay đổi model đều phải qua kỳ thi. Ngoại lệ duy nhất là quay lui về một phiên bản đã từng thắng kỳ thi (D-025).

### Vì sao học offline

Ngoài đời không thể cho agent thử sai thoải mái trên đường thật, nên học từ log là cách thực tế; nó cũng tách huấn luyện khỏi mô phỏng để mỗi phần co giãn và đo riêng. Nói thẳng khi bị hỏi: trong SUMO hoàn toàn có thể học online; offline được chọn để mô phỏng đúng ràng buộc ngoài đời và để dữ liệu qua Spark trở thành nguyên liệu của model.

**Giới hạn chấp nhận:** model không biết đèn nào là đèn nào, nên hai đèn có cùng vector state nhận cùng hành động. Offline RL có thể ước lượng sai cho hành động hiếm; CQL, thu thập lại mỗi thế hệ và kỳ thi giảm rủi ro này, không loại bỏ hoàn toàn.

## Đánh giá và thăng cấp

Ứng viên chỉ thay model hiện tại khi thắng trong một kỳ thi ghép cặp trên 24 kịch bản chưa từng thấy và đạt cả bốn điều kiện. Không đạt thì model cũ tiếp tục chạy; một thế hệ không thăng cấp vẫn là kết quả hợp lệ.

### Kỳ thi

- **Một ứng viên mỗi thế hệ (D-050):** Trainer học đúng một ứng viên, Discrete CQL α = 1, rồi vào thẳng kỳ thi. Vòng loại K = 4 ứng viên của D-038 (seed 4001–4999) chưa từng được code và bị bỏ để kịp lịch; Double DQN chỉ chạy làm đường cơ sở nếu còn thời gian. Thống kê D-023 không đổi.
- Ba chính sách: ứng viên, model hiện tại, native. 24 kịch bản cố định × 3 = 72 run, ε = 0. Ở thế hệ 1, hiện tại chính là native nên chỉ 48 run.
- Cùng `route_seed` và `sumo_seed` cho cả ba, nên chênh lệch giữa hai run cùng kịch bản chỉ do chính sách.
- **Tập kiểm tra cuối:** 24 kịch bản seed 2001–2008, chạy đúng một lần sau thế hệ cuối với model hiện tại và native. Bộ thi được dùng lại mỗi thế hệ nên dễ chọn lệch theo nó; tập kiểm tra cuối cho con số báo cáo sạch.

### Các bảng do Spark analytics tạo

| Bảng gold | Đầu vào | Phép tính | Ai dùng |
| --- | --- | --- | --- |
| `run_kpi` | `trip`, `lane_obs`, `run_meta`, `signal_decision` | Chỉ xe có giờ xuất phát dự kiến trong [900, 4500) (D-018): thời gian đi trung bình và p95, thời gian chờ W = `waiting_time` + `depart_delay`, time loss, tỷ lệ đến đích (xe đến đích / xe được sinh ra, gồm xe còn chờ chèn), số teleport (cả giai đoạn xả), tỷ lệ hàng chờ, tỷ lệ lệnh bị từ chối (bình thường bằng 0, khác 0 là lỗi), `discounted_return` (D-024) | `policy_compare`, web, E8 |
| `policy_compare` | `run_kpi` | Ghép cặp theo kịch bản; log tỷ lệ thời gian chờ của ứng viên so với hiện tại và với native (D-023); trung bình, khoảng tin cậy 95% bằng bootstrap phân tầng, cả tổng và từng mức lưu lượng | `promotion_decision`, web |
| `node_delay` | `probe`, `dim_lane`, `trip` | Tách quỹ đạo từng xe theo hướng vào ngã tư (cạnh vào cùng các cạnh detector làn vào nối qua, D-041); độ trễ = thời gian qua hướng vào − thời gian thông thoáng của hướng vào đó cho loại xe đó; gộp theo đèn, hướng vào, chính sách | `promotion_decision`, web |
| `promotion_decision` | `policy_compare`, `node_delay`, `run_kpi` | Bốn điều kiện bên dưới | Promoter, web |
| `tls_hotspot` | `lane_obs`, `signal_decision` | Hàng chờ trung bình theo đèn × khung 5 phút × chính sách; làm cùng màn Live ở mốc 11 (D-041) | Bản đồ nhiệt |
| `generation_summary` | `run_kpi`, `promotion_decision` | Mỗi thế hệ một dòng: model hiện tại so với native, có thăng cấp không | Đường cong học |

`node_delay` là phép tính nặng nhất vì chạy trên `probe`: shuffle theo (`run_id`, `veh_id`), sắp theo thời gian, cắt theo cạnh. Thời gian thông thoáng của mỗi hướng vào và loại xe lấy từ các run native mức `low` của chính kỳ thi (phân vị 10), thay cho chiều dài chia tốc độ cho phép vốn sai với xe máy và xe tải. Bỏ xe bị teleport (có lỗ hổng trong `probe`), hướng vào chứa cạnh đầu hoặc cạnh cuối của chuyến, và xe không tới cạnh vào. Hướng vào gồm cả các cạnh detector nối qua vì ở `dbp` có cạnh sát ngã tư dài dưới 1 m (D-041). Code: `intellilight_spark_jobs.analytics`; thống kê và bốn điều kiện chạy bằng numpy trên driver (`stats.py`).

### Thống kê (đã chốt)

Với mỗi kịch bản i, log tỷ lệ thời gian chờ trung bình (D-023), với W tính theo D-018 và sàn 1 giây cho cả tử và mẫu:

$$
d_i = \ln \frac{\max(W_i^{\text{cand}},\,1)}{\max(W_i^{\text{curr}},\,1)}
$$

Lấy trung bình 24 giá trị d\_i. Khoảng tin cậy 95% bằng bootstrap phân tầng: 10.000 lần, mỗi lần lấy lại 8 seed trong từng mức lưu lượng, để mỗi mẫu giữ đúng cơ cấu 3 mức × 8 seed. Phần trăm thay đổi báo cáo là exp(trung bình d) − 1. Dùng log tỷ lệ thay cho chênh lệch tương đối vì tỷ lệ bùng lên khi W\_curr nhỏ ở mức `low` và chi phối khoảng tin cậy; log tỷ lệ đối xứng và ổn định hơn, và vẫn giữ để mức `high` không lấn át hai mức còn lại. Báo thêm kết quả riêng từng mức.

Giới hạn: bootstrap phần trăm với 8 mẫu mỗi tầng cho khoảng tin cậy hơi hẹp hơn thật; ghi rõ trong báo cáo.

### Bốn điều kiện thăng cấp

1. **Chờ ít hơn (nới ở D-051):** trung bình d\_i nhỏ hơn 0. Khoảng tin cậy 95% vẫn được tính và báo cáo (`wait_ci_high`), nhưng cận trên không còn phải nhỏ hơn 0.
2. **Không bỏ sót xe:** tỷ lệ đến đích trung bình (xe đến đích / xe được sinh ra, D-018) không giảm quá 2 điểm phần trăm so với model hiện tại.
3. **Không gây kẹt cứng:** tổng teleport trên 24 run của ứng viên, tính cả giai đoạn xả, không vượt quá giá trị lớn hơn giữa 1,1 lần của model hiện tại và của model hiện tại cộng 5. Sàn cộng 5 tránh việc ngưỡng 10% vô nghĩa khi gốc bằng 0.
4. **Không làm tệ ngã tư nào (nới ở D-048):** xét từng ô đèn × hướng vào có ít nhất 200 lượt xe ở cả ứng viên lẫn native. Một ô là **xấu** khi độ trễ trung vị của ứng viên vượt cả 1,2 lần của native lẫn native cộng 5 giây (cả hai trung vị có sàn 1 giây như D-023). Cho phép tối đa 10 % số ô được chấm là xấu, làm tròn xuống.

Đạt cả bốn thì Promoter chép `models/current.json` cũ vào `models/history/<promoted_at>.json` rồi ghi bản mới qua fsspec; không đạt thì ứng viên được đánh dấu `rejected`. WorkflowTemplate `generation` có `synchronization.mutexes` (WorkflowTemplate `rollback` dùng chung), nên mỗi lúc chỉ một thế hệ chạy và không bao giờ có hai Promoter cùng ghi `current.json` (D-025).

**Quay lui (mốc 8, D-041, D-042):** `promote --rollback <version> --reason <lý do>` (WorkflowTemplate `rollback`, `make rollback`) trỏ `current.json` về một phiên bản đã từng là current (có trong `current.json` hoặc `models/history/`), chép con trỏ cũ vào `models/history/`, ghi lý do vào bảng `promotions`, không qua kỳ thi. Lệnh từ chối chạy khi không có Postgres, và kiểm kết nối trước khi đổi bucket, để lý do không bao giờ bị mất. Đây là ngoại lệ duy nhất của quy tắc mọi thay đổi model phải qua kỳ thi, và chỉ áp dụng cho phiên bản đã từng thắng kỳ thi.

## Đường điều khiển

Mỗi đèn ở chế độ live gửi state lên Policy Service qua mạng và nhận KEEP, NEXT hoặc native trong vài mili giây; quá 200 ms ba lần liên tiếp thì đèn tự chạy chương trình gốc. Giao thông không bao giờ đứng chờ cloud.

### Policy Service

- **Input:** `POST /v1/act` với mã đèn, vector state, chữ ký, và tùy chọn thời gian mô phỏng `sim_time` (D-026).
- **Output:** hành động, nguồn, xác suất, phiên bản model.

```json
request:  {"tls_id": "A", "state": [1, 0.45, 0.30, 0.15, "..."], "signature": "6af438e23b66", "sim_time": 600}
response: {"action": "NEXT", "source": "model", "prob": 0.95, "model_version": "v3"}
response: {"action": "NATIVE", "source": "override", "prob": 1.0, "model_version": null}
```

Hợp đồng (D-010): `action` ∈ {`KEEP`, `NEXT`, `NATIVE`}; `source` ∈ {`model`, `explore`, `binding`, `override`}. `NATIVE` được trả đúng khi nguồn là `binding` hoặc `override`, luôn với `prob` = 1,0. Mã đèn không có trong `bindings.json` cũng trả `NATIVE` với nguồn `binding`. Lệch chữ ký trả 409; sai chiều state hoặc request sai dạng trả 422; thân lỗi là `{"error", "detail"}`. Trường `sim_time` là tùy chọn, dùng để so với `until_sim_time` của ghi đè (D-026). OpenAPI đầy đủ: `contracts/policy_service.openapi.json` trong `intellilight_core`.

Mỗi request: kiểm tra chữ ký; tra `bindings.json` (đèn gán native thì trả native); tra bảng `overrides` (đang bị ghi đè thì trả native); chạy model bằng numpy; nếu bật khám phá an toàn thì đổi hành động với xác suất ε\_live và ghi lại xác suất đó.

- Không lưu trạng thái, chạy dạng Deployment + Service + HPA (1 đến 8 bản sao theo CPU) trên pool `system`.
- Đọc lại `models/current.json` mỗi 10 giây; phiên bản đổi thì nạp model mới vào bộ nhớ, không cần rollout pod.
- Đọc lại bảng `overrides` mỗi 2 giây và giữ bản gần nhất trong bộ nhớ. Đọc Postgres lỗi thì dùng tiếp bản cũ, không chặn request, và xuất metric `overrides_stale_seconds` (D-026).
- Xuất histogram `act_latency_seconds` cho Prometheus, cùng `act_responses_total` theo `source`, `act_errors_total` theo `error` và `overrides_stale_seconds` ở `/metrics`; `/healthz` cho probe. `/openapi.json` trả đúng tệp golden của hợp đồng (D-043).
- Chưa có `models/current.json` (native đang phục vụ) thì mọi đèn nhận `NATIVE` với nguồn `binding`. Biến `POLICY_MODEL_VERSION` ghim một phiên bản thay cho `current.json`, chỉ dùng trên kind và trong test để thử đường điều khiển khi chưa có model thắng kỳ thi; không bao giờ có trong values của EKS và không đổi `current.json` (D-043).
- Bảng `overrides` do init container `init-db` tạo; tiến trình phục vụ chỉ đọc (D-043).
- Không bao giờ đọc Kafka hay data lake; chỉ đọc `models/` trong S3 và bảng `overrides` trong Postgres.

### Live Simulator (đã chốt cách chạy)

Live Simulator chạy trong cụm, cùng namespace `serving` với Policy Service, nên request đi trong mạng nội bộ. Nó chạy cả bản đồ `dbp` (48 đèn gán `model`, D-043) theo đồng hồ thật: mỗi giây mô phỏng ứng với một giây thật, hoặc k lần nhanh hơn với k ≤ 4 (D-020). Khi một đèn đến điểm quyết định, request được gửi bất đồng bộ; mô phỏng không đứng chờ. Hạn phản hồi là 200 ms thời gian thật; với k ≤ 4, quyết định được áp dụng trễ không quá 0,8 giây mô phỏng, và lúc áp dụng thật được ghi vào `applied_sim_time`.

- **Một bước không có phản hồi kịp hạn:** đèn đang ở chương trình `rl` không thể "chạy native một bước", vì chỉ đổi chương trình được ở biên pha. Live Simulator áp dụng hành động mặc định: KEEP nếu `green_elapsed` nhỏ hơn thuộc tính `duration` của pha đó trong chương trình native, ngược lại NEXT; ghi `mode = fallback`, `prob` = 1,0, vẫn qua bộ điều khiển (D-020).
- **3 lần lỗi liên tiếp:** đèn chuyển sang FALLBACK, đổi sang chương trình `native` tại biên pha xanh.
- **Trong FALLBACK:** vẫn gửi request để thăm dò nhưng không áp dụng; 5 lần thành công liên tiếp thì quay về CLOUD.
- Bộ điều khiển đèn trong Live Simulator vẫn kiểm tra min green, max green, vàng và đỏ, và không hỏi Policy Service ở mốc bị ép.
- **Cách chờ (D-043):** SUMO bước từng giây. Request của mọi đèn tại một mốc lưới đi cùng lúc; Live chờ tối đa 200 ms thật rồi áp dụng các trả lời trước bước kế. Với k ≤ 4, một giây mô phỏng dài ít nhất 250 ms thật, nên mô phỏng vẫn theo kịp đồng hồ; `applied_sim_time` = mốc lưới + thời gian chờ thật × k. `CoreConfig` từ chối cấu hình làm 200 ms × k vượt một giây mô phỏng. Trước khi đồng hồ của mỗi vòng chạy, Live gửi vài đợt request làm nóng (state toàn 0, bỏ qua trả lời) để mở kết nối, tránh để đợt đầu quá hạn đẩy đèn vào FALLBACK oan.
- **Biên pha xanh (D-043):** giây cuối của pha vàng hoặc đỏ toàn phần đứng ngay trước một pha xanh, khi pha đó đã chạy đủ thời gian native. Đổi chương trình tại đó và bắt đầu luôn pha xanh kế trong chương trình mới, nên không cắt pha chuyển tiếp nào và không kéo dài pha xanh nào. Về native: `setProgram`, `setPhase`, rồi `setPhaseDuration` bằng `minDur` của pha đó, vì chương trình actuated tính hạn pha từ lần đổi pha cuối của chính nó và sẽ cắt pha xanh đầu tiên chỉ còn 1–10 giây. Về `rl`: `setProgram("rl")` rồi `setPhase`.
- **Trả lời `NATIVE`** (đèn gán native trong `bindings.json` của model, hoặc đang bị ghi đè): đèn đang ở `rl` áp dụng hành động mặc định như một bước quá hạn, ghi `mode` là `native` hoặc `override`, rồi về native ở biên pha xanh kế. Ở native, đèn vẫn hỏi tại các điểm quyết định để biết lúc nào được quay lại `rl`.
- **Mốc bị ép ở `rl`** ghi `mode` của đèn lúc đó; trước trả lời đầu tiên của đèn, các dòng này chờ trả lời ấy để biết `model_version`, và giữ `fallback` nếu không có.
- **Ghi `mode` từ `source` của response (D-021):** `model` và `explore` thành `model` (phân biệt bằng `prob`), `binding` thành `native`, `override` thành `override`; không có phản hồi kịp thành `fallback`. `model_version` lấy từ response.
- **Chạy theo vòng (D-022):** `routes.rou.xml` chỉ có xe cho 4500 giây, nên Live chạy từng vòng 4500 giây với một kịch bản mới, seed trong khoảng 3001–3999 do Scenario Builder sinh trước. Mỗi vòng là một `run_id` riêng `g<g>-live-<NNN>`, với g là thế hệ của model đang là current lúc bắt đầu vòng và NNN tăng dần trong thế hệ đó; `run_meta` có `stage = live`. Tách `run_id` để phép window của `etl` không nối qua hai vòng. Chưa có `current.json` thì g = 0, kể cả khi kind ghim v1. Vòng thứ n (đếm mọi vòng đã có trong `bronze/live/`) dùng seed 3001 + n và mức lưu lượng xoay vòng low, mid, high; `date` là ngày UTC lúc vòng bắt đầu; vòng bị dừng giữa chừng không ghi gì (D-043).

Output: log vào `bronze/live/<table>/date=<d>/run_id=<r>/` cùng schema bronze, có `_SUCCESS` khi xong vòng (Live Simulator là bên duy nhất ghi vùng này); ảnh chụp trạng thái gửi Backend; sự kiện vào Kafka cho streaming.

Với 48 đèn, Live Simulator tạo tối đa khoảng 10 request mỗi giây ở k = 1 (khoảng 40 ở k = 4), nên không bao giờ làm HPA tăng bản sao. Quy mô thành phố được giả lập bằng k6 ở thí nghiệm E2.

### Ghi đè về native

Bảng `overrides` trong Postgres gồm `tls_id`, `reason`, `until` (giờ thật) và `until_sim_time` (thời gian mô phỏng). Người trực tạo ghi đè bằng tay trên màn hình Live, đặt `until`. Khi có cảnh báo kẹt cứng từ streaming, Backend tự tạo ghi đè 10 phút mô phỏng, đặt `until_sim_time`; nếu so với giờ thật thì ở hệ số tăng tốc k, ghi đè sẽ kéo dài gấp k lần. Một dòng hết hiệu lực khi cột đã đặt của nó hết hạn (D-026). Ghi đè chỉ có một chiều: rút ngã tư về chương trình gốc, không ai được gửi lệnh đèn tùy ý.

## Nối nhánh Live với vòng học

Model đang phục vụ góp được dữ liệu để học model tốt hơn, nhưng chỉ khi log có đủ đa dạng hành động, có ghi xác suất chọn, và được học bằng thuật toán bảo thủ. Phần này thuộc tầng nên có; nó biến câu chuyện “model đang chạy tạo dữ liệu cho model sau” thành thật.

### Vì sao log của model tất định là chưa đủ

Nếu model cũ luôn chọn cùng một hành động cho cùng tình huống, log không có dòng nào cho hành động còn lại. Khi đó model mới chỉ có thể bắt chước model cũ hoặc đoán mò về hành động chưa ai thử. Không thuật toán nào tạo ra thông tin không có trong dữ liệu.

### Bốn thay đổi

1. **Khám phá an toàn ở Policy Service.** Với xác suất ε\_live = 0,05, đổi sang hành động còn lại, chỉ khi đèn đã qua min green và chưa tới max green, không bao giờ trên đèn đang bị ghi đè. Tắt được bằng cấu hình.
2. **Ghi xác suất chọn.** Mỗi dòng `signal_decision` của live có `prob`, để sau này hiệu chỉnh thống kê cho phần dữ liệu do khám phá tạo ra.
3. **Đưa log live vào ETL.** Job `etl` đọc mọi vòng Live đã xong trong `bronze/live/` mà chưa thế hệ nào lấy và gộp vào `transitions`, gắn cột nguồn `live`; mỗi vòng thuộc đúng một thế hệ, ghi ở `gold/live_rounds/generation=<g>/rounds.json`, để Trainer không học một vòng hai lần (D-046).
4. **Ước lượng ngoài chính sách.** Trước kỳ thi, ước tính giá trị của ứng viên trên log live bằng Fitted Q Evaluation, cùng mã với Trainer (D-017). Con số này đặt cạnh kết quả kỳ thi để so độ khớp, không thay kỳ thi. FQE cho giá trị theo đơn vị reward, nên nó được so với **return có chiết khấu thực nghiệm** của ứng viên trong kỳ thi, không so với thời gian chờ (D-024). `run_kpi.discounted_return` là trung bình, trên mọi điểm quyết định trong khoảng đo của run, của return có chiết khấu còn lại tính từ điểm đó theo D-015; bỏ các điểm cách cuối run dưới 300 giây vì return bị cắt (γ^60 ≈ 0,002). FQE báo giá trị trung bình theo cùng định nghĩa. Trainer không đọc log kỳ thi (kiểm bằng test).

### Ánh xạ ra triển khai thật

| Trong đồ án | Ngoài đời |
| --- | --- |
| Kỳ thi ghép cặp cùng kịch bản, cùng seed | Không làm được; thay bằng chạy bóng (model đề nghị, không điều khiển) và thử trên vài ngã tư rồi so với ngã tư tương tự |
| ε-greedy 0,3 lúc thu thập | Không được phép; chỉ khám phá nhỏ, trong giới hạn an toàn, như ε\_live |
| Log live chiếm phần nhỏ dữ liệu | Log live là toàn bộ dữ liệu |
| Ước lượng ngoài chính sách là số tham khảo | Là công cụ chính để quyết định trước khi thử thật |
| Bộ điều khiển đèn trong worker và Live Simulator | Tủ điều khiển cạnh ngã tư: giữ chương trình cục bộ và luật an toàn, là bộ phận duy nhất bật tắt đèn |
| Policy Service trong cụm EKS ở `us-east-1` | Máy chủ của vùng hoặc trung tâm dữ liệu trong nước, nối với tủ đèn qua cáp quang hoặc 4G; hoặc model chạy ngay trong tủ bằng `PolicyClient` chế độ `local` (model khoảng 19.200 tham số, ba phép nhân ma trận). Khi đó đám mây chỉ đưa model xuống và gom log lên (D-034) |
| FALLBACK sau 3 lần quá 200 ms | Tủ đèn tự chạy chương trình cục bộ khi mất kết nối với trung tâm, như các hệ thống điều khiển tập trung SCOOT và SCATS |
| Log live cùng phân phối với run thu thập | Log phục vụ lệch phân phối so với mọi thứ đã học; E8b giả lập điều này bằng hồ sơ `shifted` (D-032) |

Xong khi: một thế hệ có `transitions` từ live, và báo cáo cho thấy ước lượng ngoài chính sách so với kết quả kỳ thi.

### Thí nghiệm E8b: học từ log phục vụ khi lệch phân phối (D-032)

Trong đồ án, log live là dữ liệu SUMO cùng phân phối với run thu thập nhưng ít khám phá và ít hơn, nên gộp vào `transitions` gần như không đổi gì. Ngoài đời không có run thu thập, log phục vụ là nguồn học chính. E8b tạo độ lệch giữa phân phối thu thập và "thành phố" của Live để đo giá trị thật của log phục vụ.

1. **"Thành phố":** hồ sơ nhu cầu `shifted` (mục Scenario Builder), không run thu thập nào của vòng chính dùng. Gồm 8 run native trên `shifted` (log của thành phố trước khi có model), rồi Live chạy model hiện tại v\_g trên `shifted` 8 vòng 4500 giây với ε\_live = 0,05; seed trong khoảng của Live.
2. **Ba ứng viên** từ cùng thế hệ g, cùng siêu tham số và seed huấn luyện: (a) chỉ `transitions` mô phỏng như vòng chính; (b) (a) cộng log của "thành phố"; (c) chỉ log của "thành phố", tức chế độ ngoài đời. `etl` chọn nguồn bằng cờ `sim`, `live` hoặc `sim+live`.
3. **Thi** (a), (b), (c), v\_g và native trên 8 kịch bản `shifted` seed 1001–1008, cộng 24 kịch bản thi thường để kiểm (b) và (c) không tệ đi ở phân phối cũ; so sánh theo mục Thống kê.
4. **FQE** cho cả ba ứng viên trên log live, so thứ hạng với thứ hạng của kỳ thi. Ngoài đời không kiểm được điều này.
5. Ứng viên của E8b không bao giờ được thăng cấp.

Chạy được trên kind với k ≤ 4: 8 vòng mất khoảng 2,5 giờ thật, không tốn tín dụng AWS. Kết quả âm ((c) thua (a)) vẫn có giá trị: nó cho thấy ngoài đời cần khám phá nhiều hơn mức ε\_live hoặc cần mô phỏng đã hiệu chỉnh bằng số đếm thật.

## Đường giám sát streaming (tầng nên có)

Nhánh này cho người vận hành thấy ngã tư nào đang kẹt trong phút vừa qua và báo kẹt cứng; nó không điều khiển đèn. Nhóm làm nhánh này (D-033) vì nó là phần xử lý dữ liệu thời gian thực mà phần lô không có: cửa sổ theo thời gian sự kiện, watermark, checkpoint, ghi không trùng. Nó bổ sung trực tiếp cho phần Big Data (E9) và cho đường phục vụ một tác dụng thật: cảnh báo dẫn tới ghi đè tự động. Bắt đầu sau cột mốc 1 và vẫn bị cắt nếu lõi trễ; ước chừng 2–3 tuần cho người 1, 2 và 3.

### Luồng

1. **Nguồn:** Live Simulator gửi sự kiện JSON của `lane_obs` và `signal_decision` vào Kafka; `probe` chỉ đến từ phát lại (D-047). Replay Producer phát lại bronze của một thế hệ cũ nhanh gấp k lần, gắn `replayed = true`, để có tải lớn. Replay Producer **luôn** thêm tiền tố vùng vào `tls_id`, `edge_id` và `lane_id`, kể cả vùng đầu tiên (ví dụ `r0-411925946`), để sự kiện phát lại không bao giờ trùng khóa với sự kiện live.
2. **Kafka** giữ sự kiện 24 giờ, nên bên đọc chậm hay chết không làm mất dữ liệu.
3. **Spark Structured Streaming** lấy một micro-batch mỗi 10 giây, gom cửa sổ 1 phút theo từng đèn và tính **mức ùn tắc**: trung bình, trên các mốc 5 giây trong cửa sổ, của −r(τ) tính theo `REWARD_SPEC` (ghép `dim_lane` theo `lane_id` và `tls_id`, chỉ `role = in`, max theo pha, trung bình theo pha). Dùng lại công thức reward để không đặt định nghĩa thứ hai ngoài core (bất biến 1). Gán màu: xanh dưới 0,3; vàng 0,3 đến 0,7; đỏ trên 0,7. Đèn đỏ 3 cửa sổ liên tiếp sinh một cảnh báo; đỏ tiếp không sinh thêm cho tới khi có một cửa sổ không đỏ (D-047). Hai query `live` và `replay` chạy riêng, mỗi query một watermark và một checkpoint, vì đồng hồ của Live và của phát lại không liên quan.
4. **Postgres:** upsert vào `live_congestion` theo khóa (`tls_id`, `window_start`), ghi `alerts`. Chạy lại không tạo trùng.
5. **Backend** đọc hai bảng này vài giây một lần và đẩy qua WebSocket; **Web** bỏ tiền tố vùng khi vẽ, tô lại bản đồ và hiện cảnh báo. Có cảnh báo thì Backend tạo ghi đè 10 phút mô phỏng (`until_sim_time`) cho đúng `tls_id` của cảnh báo. Vì sự kiện phát lại mang tiền tố, cảnh báo từ dữ liệu cũ không bao giờ rút một đèn đang chạy live về native.

Một sự kiện đi hết đường mất khoảng 10–20 giây, nhưng màu chỉ chốt khi hết cửa sổ, nên bản đồ đổi màu mỗi phút.

### Topic

| Topic | Khóa | Partition | Một sự kiện |
| --- | --- | --- | --- |
| `lane_obs` | tls\_id | 12 | Một làn mỗi 5 giây |
| `probe` | edge\_id | 12 | Một xe mỗi giây |
| `signal_decision` | tls\_id | 6 | Một quyết định của một đèn |

Sự kiện dùng chung schema với bảng bronze trong `packages/core`, cộng `event_time` (bằng `sim_time`) và `replayed`. Schema sự kiện là hợp đồng trong `intellilight_core.schema`, có tệp golden `event_schema.json` sinh bằng `make contracts` (D-033). Số partition là mức khởi điểm, E9 đo để chỉnh.

### Quy ước đã chốt

- **`event_time` là thời gian mô phỏng.** Phát lại ×10 thì một phút mô phỏng trôi qua trong 6 giây thật; cửa sổ, cảnh báo và ghi đè đều tính theo thời gian mô phỏng.
- **Đồng hồ luồng (D-047).** Mỗi vòng Live và mỗi lần phát lại bắt đầu lại từ giây 0, còn watermark chỉ tiến. Cửa sổ và watermark chạy trên (g × 1000 + NNN của `run_id`) × 10.800 + `event_time`, nên run sau luôn đến sau; `event_time` trong sự kiện vẫn bằng `sim_time`.
- **Watermark 30 giây** trên `event_time` để chấp nhận sự kiện đến trễ.
- **Checkpoint trong S3:** driver hoặc executor chết thì job đọc tiếp từ offset đã lưu, không mất và không đếm trùng cửa sổ.
- **Spark Streaming không ghi `bronze/live/`.** Live Simulator là bên duy nhất ghi vùng đó, để dữ liệu live không bị ghi hai lần.
- **Phát lại luôn mang tiền tố vùng.** Sự kiện phát lại và sự kiện live không bao giờ chung khóa cửa sổ, và ghi đè tự động từ dữ liệu phát lại không chạm vào đèn live.
- **Thư viện:** `spark-sql-kafka-0-10` cho Spark và `confluent-kafka` cho Live Simulator và Replay Producer (D-033).
- **Chỉ bật khi cần:** Kafka và Spark Streaming chỉ chạy trong buổi đo 3 và buổi demo.

### Tải

Với giả định V̄ = 800 xe và L = 300 làn, một vùng phát lại ×10 cho khoảng 8.000 sự kiện `probe` và 600 sự kiện `lane_obs` mỗi giây. Nhân bản 10 vùng (tiền tố `r0-` đến `r9-` trên `tls_id`, `edge_id` và `lane_id`) cho khoảng 86.000 sự kiện mỗi giây, tương đương một thành phố khoảng 300 đèn. Kafka chạy 1 broker bằng Strimzi.

## Thành phần

Hệ thống có 16 thành phần: 11 là code nhóm tự viết, 5 là phần mềm có sẵn chỉ cài và cấu hình. Ba thành phần streaming thuộc tầng nên có (D-033).

| Thành phần | Tầng | Chạy dưới dạng | Input | Output | Co giãn |
| --- | --- | --- | --- | --- | --- |
| Scenario Builder | Bắt buộc | Bước 0 của workflow, pool `batch` | `net.xml`, `scenarios.toml` | `static/`, `scenarios/`, `manifest.json` | Không cần |
| Simulation Worker | Bắt buộc | Indexed Job, pool `batch` | Dòng manifest, kịch bản, model | 5 bảng bronze + `_SUCCESS` | Số pod song song |
| Spark `etl` | Bắt buộc | SparkApplication qua Spark Operator | `bronze/`, `bronze/live/`, bảng tĩnh | `silver/`, `gold.transitions` | Số executor |
| Spark `analytics` | Bắt buộc | SparkApplication qua Spark Operator | bronze của kỳ thi, `silver/` | Các bảng gold, tóm tắt vào Postgres | Số executor |
| Trainer | Bắt buộc | Job một pod CPU, pool `batch` | `gold.transitions` | `model.npz`, `metadata.json`, `bindings.json`, dòng `models` | Số vCPU |
| Promoter | Bắt buộc | Lệnh `promote` của image `trainer`, chạy như một bước container trong Argo; thêm `promote --rollback` | `gold.promotion_decision` | `models/current.json`, `models/history/`, trạng thái trong `models` | Không cần |
| Policy Service | Bắt buộc | Deployment + HPA, pool `system` (pool `serving` trong E2) | `POST /v1/act`, `models/`, `overrides` | Hành động, xác suất, phiên bản | 1 đến 8 bản sao |
| Live Simulator | Bắt buộc | Deployment một pod, namespace `serving` | Kịch bản live theo vòng, phản hồi của Policy Service | `bronze/live/`, ảnh chụp cho Backend, sự kiện Kafka | Không |
| Backend API | Nên có | Deployment FastAPI | Thao tác web, Postgres, ảnh chụp live | Workflow trên Argo, WebSocket, `overrides` | 1 đến 2 bản sao |
| Web | Nên có | nginx phục vụ bản build React | Người dùng, Backend | 2 màn hình (Thế hệ, Live) | Không cần |
| Replay Producer | Nên có | Job, pool `batch` | bronze của một thế hệ cũ | Sự kiện Kafka, `replayed = true`, mã có tiền tố vùng | Số pod, hệ số k |
| Spark Streaming | Nên có | SparkApplication chạy liên tục, pool `system` | 3 topic Kafka | `live_congestion`, `alerts`, checkpoint | Số executor, partition |
| Argo Workflows | Bắt buộc | Controller cài bằng Helm | WorkflowTemplate `generation` | Job và SparkApplication theo thứ tự, thời gian từng bước | Không cần |
| Kafka | Nên có | Strimzi, 1 broker | Sự kiện từ Live và Replay | 3 topic | Số partition |
| PostgreSQL | Bắt buộc | StatefulSet + ổ đĩa | Ghi từ Spark, Trainer, Backend, Promoter | Siêu dữ liệu, tóm tắt, `overrides` | Không cần |
| Prometheus + Grafana | Bắt buộc | kube-prometheus-stack | Metric node, pod, ứng dụng | Biểu đồ cho mọi thí nghiệm | Không cần |
| S3 | Bắt buộc | Bucket ngoài cụm | Parquet, kịch bản, model | Data lake, kho model, nguồn sự thật | Tự co giãn |

Spark batch được tính là một thành phần với hai job, nên bảng có 17 dòng cho 16 thành phần.

## Hạ tầng AWS

Chạy trên AWS region `us-east-1` với EKS, S3, ECR, trong ngân sách $200 tín dụng. Mọi lựa chọn ưu tiên không để tiền chảy khi không ai dùng: phát triển trên laptop, destroy cụm sau mỗi buổi, pool batch co về 0.

Vì sao `us-east-1` dù xa Việt Nam (D-034): mọi thành phần cần đo (Live Simulator, Policy Service, k6, Spark, worker, S3) chạy trong cùng cụm và cùng vùng, nên khoảng 250 ms qua đường truyền quốc tế không vào số đo nào; nó chỉ ảnh hưởng thao tác từ laptop (web, `kubectl`, Grafana). Singapore đắt hơn khoảng $20 cả kỳ, làm phần dự phòng giảm từ khoảng $75 xuống khoảng $50. Triển khai thật đặt máy chủ ở vùng gần hoặc chạy model ngay trong tủ đèn (mục Ánh xạ ra triển khai thật).

### Ngân sách

| Hạng mục | Đơn giá tham khảo | Ghi chú |
| --- | --- | --- |
| EKS control plane | [$0,10 mỗi giờ](https://aws.amazon.com/eks/pricing/) | Tính tiền cả khi cụm không chạy gì |
| Pool `system`: 4 × t3.large on-demand | [$0,083 mỗi giờ mỗi node](https://instances.vantage.sh/aws/ec2/t3.large?region=us-east-1) | Khoảng $0,33 mỗi giờ cho cả pool; bật chế độ unlimited để không bị throttle CPU |
| Pool `batch`: máy 8 vCPU Spot | [khoảng $0,16 mỗi giờ](https://instances.vantage.sh/aws/ec2/c6i.2xlarge?region=us-east-1) cho c6i.2xlarge | Giá Spot thay đổi theo thời điểm |
| Pool `serving`: 0–2 × c6i.large on-demand | khoảng $0,085 mỗi giờ mỗi node | Chỉ bật trong buổi đo 2 (D-030) |
| IPv4 công khai, S3, ECR | Vài đô mỗi tháng | Kiểm lại bằng AWS Pricing Calculator |

Cụm nền tốn khoảng $0,43 mỗi giờ khi bật. Ước tính cả kỳ: 200 giờ cụm bật (khoảng $86), 150 node-giờ Spot (khoảng $24), lưu trữ và linh tinh khoảng $15; tổng khoảng $125, dự phòng khoảng $75. Mốc 3 đo được một run native mất khoảng 11 giây thật trên một lõi (8–17 giây tùy mức lưu lượng, đã gồm giai đoạn xả 235–600 giây mô phỏng), tức khoảng 0,4 giờ-lõi cho một thế hệ 136 run. Worker trên Spot vì vậy chỉ tốn vài xu mỗi thế hệ; 150 node-giờ Spot là cận trên, chủ yếu dành cho Spark, K = 4 ứng viên Trainer chạy song song (D-038) và thời gian node chờ co về 0. Chi phí cả kỳ vẫn do số giờ cụm bật quyết định. Kafka và Spark Streaming có thể cần thêm một node `system` khi bật (D-033); kiểm ở mốc 4.

Ba quy tắc: phát triển trên kind + MinIO đến hết tuần 4; chạy `make aws-down` sau mỗi buổi; cảnh báo AWS Budgets ở $50, $100, $150.

`make aws-down` chạy theo thứ tự (D-028):

1. `make export-metrics` truy vấn Prometheus cho khoảng thời gian của buổi, ghi vào `reports/` và S3, vì Prometheus nằm trên EBS và mất theo cụm. Dashboard Grafana lưu thành JSON trong repo.
2. Xóa Ingress, Service kiểu LoadBalancer và mọi PVC, chờ controller dọn ALB, security group và volume. Chúng do controller tạo, Terraform không quản lý: ALB còn thì không xóa được VPC, volume mồ côi vẫn tính tiền.
3. `terraform destroy` stack `platform` rồi stack `cluster`. Destroy `cluster` khi `platform` còn state thì state của `platform` mồ côi và lần apply sau lỗi.
4. Script kiểm tra ALB, ENI, volume EBS còn sót theo tag cụm; còn thì báo lỗi.

### Rủi ro của tài khoản Free Tier (kiểm tra tuần 1)

- **Hết tín dụng hoặc quá 6 tháng là mất tài khoản và dữ liệu** ([AWS](https://docs.aws.amazon.com/awsaccountbilling/latest/aboutv2/free-tier-plans.html)). Giữ code trên GitHub, kết quả thí nghiệm trên máy nhóm.
- **Gói free có thể chặn EKS hoặc một số loại máy** như t3.large, c6i.2xlarge. Tạo thử một cụm nhỏ bằng Terraform rồi xóa. Bị chặn thì nâng lên gói trả phí (tín dụng vẫn dùng được, phần vượt bị tính tiền) hoặc chạy k3s trên EC2.
- **Hạn mức vCPU thấp** cho on-demand và Spot. Kiểm tra Service Quotas ở `us-east-1`; E1 với 32 worker cần khoảng 32 vCPU Spot, không được nâng thì dừng ở 16. On-demand cần thêm 4 vCPU cho pool `serving` (D-030), ngoài 8 vCPU của pool `system`.

### Terraform: bốn stack

| Stack | Tạo gì | Bao lâu chạy một lần |
| --- | --- | --- |
| `bootstrap` | Bucket chứa Terraform state, khóa bằng `use_lockfile` | Một lần |
| `data` | Bucket data lake, ECR cho 6 image, AWS Budgets | Một lần, không destroy trong kỳ |
| `cluster` | VPC subnet công khai ở 2 AZ (không NAT Gateway), EKS, ba node group (`system`, `batch`, `serving`), IAM role qua EKS Pod Identity, add-on EBS CSI | Apply khi làm, destroy khi nghỉ (sau `platform`) |
| `platform` | Namespace, Cluster Autoscaler, AWS Load Balancer Controller, Argo Workflows, Spark Operator, kube-prometheus-stack, Strimzi | Ngay sau `cluster`; destroy trước `cluster` |

### Node group

| Node group | Loại | Số node | Chạy gì |
| --- | --- | --- | --- |
| `system` | t3.large on-demand, unlimited | 3 đến 4 | Backend, Web, Postgres, Policy Service, Live Simulator, Argo, Spark Operator, Spark driver, giám sát, Kafka (khi bật) |
| `batch` | Spot, nhiều loại 8 vCPU (c6i, c6a, c5 .2xlarge); taint chỉ cho Job | Từ 0, Cluster Autoscaler tự tăng giảm | Simulation Worker, Spark executor, Trainer, Replay Producer |
| `serving` | c6i.large on-demand, không burstable; taint riêng | 0 đến 2, chỉ bật trong buổi đo 2 | Policy Service trong E2 (D-030) |

Spark driver chạy trên `system` vì driver mất là mất cả job; chỉ executor chạy trên Spot. Executor dùng 2 vCPU để thí nghiệm 8 executor vẫn nằm trong hạn mức vCPU. Node Spot bị thu hồi thì Job chạy lại pod hỏng, cơ chế `_SUCCESS` giữ dữ liệu không trùng.

Ba điều để co giãn và Spot chạy đúng (D-029):

- Node group `batch` và `serving` gắn tag mẫu cho Cluster Autoscaler (`k8s.io/cluster-autoscaler/node-template/taint/...`, `.../label/...`), và CA có quyền `eks:DescribeNodegroup`. Khi nhóm có 0 node, CA phải biết trước taint và label mới tăng node cho pod có toleration, nếu không E4 sẽ treo.
- Mọi Job trên `batch` có `podFailurePolicy` bỏ qua lỗi mang điều kiện `DisruptionTarget` (Spot thu hồi), để `backoffLimit` chỉ đếm lỗi thật.
- Spark bật `spark.decommission.enabled` và các cờ `spark.storage.decommission.*` để chuyển dữ liệu shuffle khi executor bị thu hồi.

Trên t3.large dùng chung với Postgres, Spark driver và Prometheus, độ trễ p95 của Policy Service dao động theo tải khác và theo CPU credit, nên E2 chạy Policy Service trên `serving` qua nodeSelector và toleration. Request CPU của Policy Service đặt sao cho 8 bản sao vừa 2 node; không vừa thì hạ số bản sao tối đa của HPA trong E2 và ghi rõ trong kết quả.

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
- Trainer đọc `gold/`, ghi `models/<version>/`. Promoter đọc `gold/`, ghi `models/current.json` và `models/history/`.
- Policy Service chỉ đọc `models/` trong S3; ngoài S3 nó chỉ đọc bảng `overrides` trong Postgres.

Backend có Role Kubernetes để tạo Workflow trong `jobs` và đổi số bản sao Policy Service trong `serving` (cho nút demo chịu lỗi), không gì khác. Spark đọc và ghi S3 qua connector `s3a` của Hadoop.

### Ứng dụng và CI/CD

- Một Helm chart `intellilight` cài Backend, Web, Policy Service, Live Simulator, Postgres, WorkflowTemplate `generation` (có `synchronization.mutexes`), Kafka và Spark Streaming. Cùng chart chạy trên kind và EKS, khác tệp values. Ở mốc 8 chart có Postgres, WorkflowTemplate `generation` và `rollback` (cùng mutex), service account và quyền của từng bước (`infra/helm/intellilight`, D-042). Mốc 9 thêm namespace `serving`: Deployment và Service `policy-service` (init container `init-db`; HPA 1–8 bản sao theo CPU chỉ trên EKS, vì kind không có metrics-server) và Deployment `live-simulator` một pod, `Recreate`, k = 4 (D-043). Mốc 12 thêm `streaming.enabled` (mặc định tắt): Kafka một node KRaft của Strimzi, ba `KafkaTopic`, SparkApplication `streaming` và WorkflowTemplate `replay` (D-047).
- Trên laptop (mốc 8, D-042): `make local-up` dựng cụm kind `intellilight` (Kubernetes 1.36 như EKS; control plane, node `system`, node `batch` có taint như pool Spot), MinIO, Argo Workflows 4.1 (chart 2.0.14), Spark Operator 2.2.1 và chart `intellilight`, rồi nạp các image bằng `kind load`. Khóa MinIO và mật khẩu Postgres sinh ngẫu nhiên một lần, chỉ nằm trong Secret của cụm. `make gen G=<g>` nộp một Workflow từ WorkflowTemplate `generation` bằng `kubectl` và ghi thời gian từng bước; `make rollback` nộp WorkflowTemplate `rollback`.
- Ba image của vòng học (D-042): `sim-worker` cài SUMO 1.27.1 từ wheel chính thức `eclipse-sumo` và `libsumo` (kiểm sha256), giải nén vào `SUMO_HOME` theo bố cục của bản apt, vì PPA đã lên 1.28.0 và không còn tệp 1.27.1; `spark-jobs` dùng chính pyspark 3.5.9 của `uv.lock` làm `SPARK_HOME` trên Java 17, cộng `hadoop-aws` 3.3.4, `aws-java-sdk-bundle` 1.12.262 và `spark-hadoop-cloud` cho s3a và magic committer, với `entrypoint.sh` Kubernetes của Spark 3.5.9; `trainer` có torch bản CPU và psycopg.
- Image thứ tư `policy-service` (mốc 9, D-043): numpy, FastAPI, uvicorn, prometheus-client và psycopg, không PyTorch. Live Simulator dùng lại image `sim-worker` với lệnh `worker live`.
- Trên AWS (mốc 10, D-045): `make aws-bootstrap` và `make aws-data` chạy một lần; mỗi buổi `make images-push` (đẩy 4 image tag theo commit lên ECR từ laptop), `make aws-up` (stack `cluster`, `platform`, Secret Postgres ngẫu nhiên và chart với `--set-string images.tag`), `make aws-gen`, rồi `make aws-down`. Chart trên EKS không có Secret khóa S3: mỗi service account lấy role qua EKS Pod Identity.
- Web chỉ mở ra ngoài qua ALB khi demo; lúc phát triển dùng `kubectl port-forward`. Khi mở qua ALB (D-031): giới hạn nguồn bằng annotation `alb.ingress.kubernetes.io/inbound-cidrs` (IP của nhóm và phòng demo); Backend yêu cầu basic auth cho các thao tác thay đổi (chạy thế hệ, tạo ghi đè, đổi số bản sao Policy Service), mật khẩu lấy từ Secret Kubernetes; ALB có listener HTTPS với chứng chỉ ACM. Không có tên miền để cấp chứng chỉ thì Web chỉ mở qua `kubectl port-forward`, vì basic auth qua HTTP gửi mật khẩu dạng rõ.
- GitHub Actions khi mở PR: lint, test, `terraform fmt`, `validate`, `plan`. Khi merge vào `main`: build 6 image (`sim-worker`, `spark-jobs`, `trainer`, `policy-service`, `backend`, `web`), gắn tag theo commit, đẩy lên ECR.
- GitHub xác thực với AWS bằng OIDC; `terraform apply` chạy tay.

## Thí nghiệm và cách đo

Mười thí nghiệm, mỗi cái trả lời một yêu cầu của hai môn; bảy cái bắt buộc, ba cái thuộc tầng nên có (E7, E8b, E9). Mỗi bước của thế hệ là một Job riêng, nên phần lớn số liệu có sẵn khi chạy thế hệ. Phạm vi thu gọn trước mốc 13 (D-050): bỏ E7; E9 dùng một cấu hình đã đo ở mốc 12; E8b đã xong ở mốc 11.

| Mã | Tầng | Yêu cầu | Thay đổi | Kết quả trình bày |
| --- | --- | --- | --- | --- |
| E1 | Bắt buộc | Mở rộng (cloud) | Số worker song song 1, 2, 4, 8, 16, 32; 64 run, node bật sẵn | Run mỗi giờ, speedup S(n) = T(1) / T(n), hiệu suất S(n) / n |
| E2 | Bắt buộc | Hiệu năng phục vụ | k6 giả lập 100 đến 5000 đèn, mỗi đèn 1 request mỗi 5 giây, state thật lấy từ `transitions`; có và không có HPA; Policy Service trên pool `serving` | p50, p95, p99, tỷ lệ lỗi; số đèn một bản sao phục vụ khi p95 dưới 50 ms; số bản sao cho 1000 đèn |
| E3 | Bắt buộc | Mở rộng (big data) | Spark 1, 2, 4, 8 executor × dữ liệu 10%, 50%, 100% (cắt theo run); bỏ so sánh DuckDB (D-050) | Thời gian job, speedup theo số executor ở từng cỡ dữ liệu |
| E4 | Bắt buộc | Co giãn tự động | Pool `batch` từ 0 node, submit bước thu thập 64 run | Thời gian đến khi mọi pod chạy; thời gian về lại 0 node |
| E5 | Bắt buộc | Chịu lỗi | (a) Tắt Policy Service 2 phút khi live, k ≤ 4; (b) xóa một node Spot giữa bước thu thập; (c) xóa executor streaming | (a) số đèn FALLBACK, thời gian hồi phục; (b) thời gian tăng thêm, đúng 64 run có `_SUCCESS`, dữ liệu chạy lại giống hệt lần đầu (D-027); (c) không mất, không trùng cửa sổ |
| E6 | Bắt buộc | Chi phí | Spot hoặc on-demand; số worker | Chi phí từng bước và cả thế hệ, mỗi 1000 run, một tháng phục vụ 1000 đèn; đối chiếu hóa đơn |
| E7 | Bỏ (D-050) | Lưu trữ | Parquet hoặc CSV; chu kỳ `probe` 1 hoặc 5 giây | Không làm |
| E8 | Bắt buộc | RL thật sự điều khiển đèn | Số thế hệ | Đường cong học model hiện tại so với native; kết quả tập kiểm tra cuối; FQE so với return có chiết khấu của kỳ thi nếu có (D-024) |
| E8b | Nên có | Log phục vụ có giúp model con không | Nguồn dữ liệu học: mô phỏng, mô phỏng + log "thành phố", chỉ log "thành phố"; hồ sơ `shifted` | Chênh lệch thời gian chờ trên kịch bản `shifted` và kịch bản thường; FQE có xếp hạng ứng viên giống kỳ thi không (D-032) |
| E9 | Nên có, thu gọn (D-050) | Mở rộng (streaming) | Một cấu hình: phát lại ×10, 1 vùng, partition 12, Spark 1 executor, trên kind (mốc 12) | Độ trễ p50 và p95 từ sự kiện đến Postgres, khớp với tính lô (`experiments/m12_stream/dbp/report.md`) |

### Sáu quy tắc đo

1. Mỗi lần chỉ đổi một biến; bản đồ, số run, image tag, loại máy giữ nguyên.
2. Bật sẵn node trước khi đo mở rộng; thời gian chờ máy đo riêng ở E4.
3. Lặp 3 lần, báo trung vị kèm min và max.
4. Bỏ lần chạy đầu (kéo image, khởi động JVM).
5. Chạy k6 trong cụm, trên node `batch`, để mạng từ Việt Nam không che độ trễ thật.
6. Ghi mọi kết quả vào một CSV: mã thí nghiệm, tham số, lần lặp, kết quả, image tag, thời điểm. Từ mốc 13 các lệnh đo chạy từ máy và ghi thẳng vào `experiments/m13_aws/<map>/results.csv` trong repo (D-050).

### Nguồn số liệu

- **Thời gian từng bước:** Argo; thời gian mỗi run do worker tự ghi vào `run_meta` vì pod Job sống ngắn.
- **Tài nguyên và node:** Prometheus và kube-state-metrics; node-giờ = tích phân số node theo thời gian.
- **Ứng dụng:** histogram `act_latency_seconds` của Policy Service; tốc độ mô phỏng của worker.
- **Chi phí:** node-giờ theo pool × đơn giá; đối chiếu Cost Explorer lọc theo tag `project`; nhãn `generation` và `step` trên mọi pod để chia chi phí theo bước.
- **Giữ số liệu sau khi destroy:** `make export-metrics` (bước 1 của `make aws-down`) ghi số liệu Prometheus của buổi vào `reports/` và S3 (D-028).

```text
# Độ trễ p95 của Policy Service
histogram_quantile(0.95, sum(rate(act_latency_seconds_bucket[1m])) by (le))

# Số node của node group batch
count(kube_node_labels{label_eks_amazonaws_com_nodegroup="batch"})
```

### Ba buổi đo (tuần 7 và 8)

Kế hoạch sau D-050. Mỗi buổi khoảng 3–4 giờ, kịch bản viết sẵn trong Makefile và chạy thử trên kind trước. Hỏi người phụ trách trước mỗi lần `make aws-up`; `make aws-down` ngay khi đo xong. Ba buổi ước tốn $15–25, đã nằm trong ngân sách. Trên slide, mỗi thí nghiệm là một biểu đồ và một câu kết luận có con số.

- **Buổi 1 (cloud):** E1 (1, 2, 4, 8, 16, 32 worker), E4 (pool `batch` từ 0 node lên rồi về 0), E5b (xóa một node Spot giữa bước thu thập), số liệu cho E6; thử `WEB_PUBLIC=1` (D-049).
- **Buổi 2 (vòng học):** 4–5 thế hệ liên tiếp với cổng D-048 và D-051, có thăng cấp và Live phục vụ bằng `current.json` (E8), tập kiểm tra cuối một lần sau thế hệ cuối, E3 trên dữ liệu đã có.
- **Buổi 3 (phục vụ, nếu cần):** E2 bằng k6 trong cụm, có và không có HPA trên pool `serving`; đo bù phần còn thiếu của hai buổi trước.
- E5a, E5c, E8b và E9 đã có kết quả trên kind (mốc 9, 11, 12), không cần buổi AWS.
## Kịch bản demo

Demo cho thấy cả ba ý cốt lõi chạy thật và không phụ thuộc việc RL có thắng native hay không. Các thế hệ trước đã chạy sẵn; trên sân khấu chỉ khởi động một thế hệ mới.

1. **Hạ tầng từ code.** Video quay sẵn `terraform apply` các stack `cluster` và `platform`; trên màn hình thật, `kubectl get nodes` cho thấy pool `batch` đang 0 node.
2. **Đường học chạy.** Bấm Chạy thế hệ trên web (hoặc gửi workflow trên Argo UI). Argo hiện 7 bước; Grafana cho thấy pool `batch` tăng node và hàng chục pod worker chạy song song.
3. **Big data quyết định.** Trong lúc chờ, mở kết quả thế hệ trước: đường cong học, so sánh ghép cặp với khoảng tin cậy, quyết định thăng cấp, độ trễ theo ngã tư.
4. **Điều khiển và chịu lỗi.** Màn hình Live, chạy với k ≤ 4: các đèn ở CLOUD. Tắt Policy Service: đèn chuyển FALLBACK, giao thông vẫn chạy. Bật lại: đèn tự về CLOUD. Bật Replay ×10 để bản đồ ùn tắc đổi màu, cảnh báo hiện ra và ghi đè tự động được tạo cho các đèn phát lại (có tiền tố vùng), không chạm vào đèn đang chạy live.
5. **Số liệu.** Biểu đồ E1, E2, E3, E4, E6, E8: speedup, độ trễ theo số đèn, Spark theo số executor, pool `batch` co giãn, chi phí mỗi thế hệ, đường cong học.
6. **Kết thúc.** Thế hệ mới xong (hoặc video nếu chưa xong), pool `batch` về 0 node; `make aws-down` xuất số liệu rồi destroy cụm, dữ liệu trong bucket vẫn còn.

Quay video dự phòng toàn bộ demo trước ngày thuyết trình, phòng khi mạng hoặc Spot làm hỏng.

## Cấu trúc repo và thứ tự implement

Xây theo lát cắt dọc: chạy trọn vòng lặp nhỏ trên laptop trước, rồi mới lên cloud và mở rộng. Mọi đường dẫn lưu trữ đi qua `fsspec`, nên cùng code chạy với `file://` trên máy và `s3://` trên cloud. Gốc data lake đọc từ biến môi trường `INTELLILIGHT_LAKE_URL` (ví dụ `file://$PWD/data` trên máy); `intellilight_core.storage.LakeLayout` dựng mọi đường dẫn theo Bố cục bucket.

```text
intellilight/
  packages/core/              # schema, ID, features.encode(), queue_ratio, reward, đọc ghi model, API act, lưu trữ fsspec, contracts/
  services/
    sim-worker/               # Scenario Builder, bộ điều khiển đèn, worker, Live Simulator, Replay
    spark-jobs/               # etl.py, analytics.py, streaming.py
    trainer/                  # Discrete CQL và Double DQN offline; lệnh promote (bước thăng cấp trong Argo)
    policy-service/           # FastAPI, POST /v1/act
    backend/                  # FastAPI: API cho web, tạo workflow, WebSocket
    web/                      # Vite React
  scenarios/<map>/            # net.xml.gz, scenarios.toml, source/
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
| Schema sự kiện streaming (D-033) | `schema.py` (`EVENT_SCHEMAS`, `validate_event`) | `event_schema.json` |

Đổi hợp đồng thì chạy `make contracts`, commit các tệp golden và ghi rõ trong mô tả PR; `make test` báo đỏ nếu tệp golden cũ hơn code.

**Lần nâng hợp đồng (đã làm 18/10, một PR `make contracts`).** Các quyết định D-015, D-016, D-018, D-019, D-020, D-021, D-022, D-025, D-026, D-032 và D-033 đổi các hợp đồng trên; chi tiết kiểu và luật kiểm ở D-035:

- `signal_decision` thêm `forced_reason`, `applied_sim_time`, `model_version`; `trip` thêm `depart_delay`, `finished` và cho `depart`, `arrival` null; `run_meta` thêm `cooldown_s`, `n_inserted`, `n_pending_insert`; `dim_lane` thêm `detector_lanes`. Cột mới nằm cuối bảng.
- `phases.py` thêm `forced_reason()` và `FORCED_ACTION`; `first_decision_time()` trả mốc lưới đầu tiên đã qua min green.
- `REWARD_SPEC` thêm `step_agg`, `as_dict()` xuất thêm `gamma`; `reward.py` thêm `lesson_reward()`; `reward_vectors.json` tách thành `step_cases` và `lesson_cases` (k = 1, 2, 3, 5).
- Request `POST /v1/act` thêm `sim_time` tùy chọn.
- `ids.py` thêm seed Live 3001–3999 và mức `shifted`; `LakeLayout` thêm `run_id` vào `bronze_live_dir` và thêm `history_pointer`.
- Thêm schema sự kiện và tệp `event_schema.json`.

Worker ghi bronze theo schema này ngay từ mốc 3. Schema của các bảng gold (`transitions` với `n_steps`, `source`; `run_kpi.discounted_return`) làm ở mốc 6.

### Các mốc

| # | Mốc | Tuần | Người | Xong khi |
| --- | --- | --- | --- | --- |
| 1 | Repo, Makefile, khung test, bốn hợp đồng | 1 | 2 | `make test` chạy; hợp đồng được cả nhóm duyệt. **Trạng thái 13/10:** code và 184 test xong trên `dev`. **18/10: xong.** D-001..D-035 đã chốt; lần nâng hợp đồng merge vào `dev` (PR #3), 253 test; nhóm đã duyệt hợp đồng |
| 2 | Bản đồ chạy được | 1 | 1 | Run native mức `high` hết 4500 giây, teleport dưới ngưỡng; báo cáo phân bố chiều dài detector, không làn vào nào dưới 50 m trừ khi ghi rõ lý do. **18/10: xong** (D-036): 8/8 kịch bản thi mức `high` dưới 0,06% teleport; 7 làn vào dưới 50 m đều có lý do (sau khi sửa chiều dài detector ở mốc 3, D-037); `experiments/m2_map/dbp/report.md`. Chạy lại sau D-038 (native min green 15 s): vẫn 8/8, teleport tối đa 0,14% |
| 3 | Một run native ghi đủ 5 bảng | 1 | 1, 2 | Có số dòng và thời gian thật của một run (gồm giai đoạn xả); cập nhật ước tính dữ liệu và chi phí; quyết định lý do cần cloud cho phần tính toán (mục Quyết định còn mở). **20/10: xong** (D-037, D-038): một run khoảng 11 giây, 1 triệu dòng, 8 MB, khoảng 14.000 điểm quyết định; native giữ min green 15 s; lý do cần cloud là K ứng viên Trainer song song; `experiments/m3_run/dbp/report.md` |
| 4 | Kiểm tra AWS | 1 | 5 | Biết chắc tài khoản dùng được EKS và loại máy; biết hạn mức vCPU. **20/10: xong.** `make aws-check` đạt mọi dòng (`experiments/m4_aws/report.md`): gói Paid còn $169 tín dụng, hạn mức on-demand 16 vCPU và Spot 32 vCPU, đủ 5 loại máy ở 5 AZ. Cụm thử `infra/terraform/smoke` lên ACTIVE (Kubernetes 1.36) với node group `system` (`t3.large`) và `batch` (Spot) đều ACTIVE, rồi được xóa sạch: không còn cụm, EC2, volume, ENI, load balancer hay IAM role |
| 5 | Bộ điều khiển đèn và `PolicyClient` | 2 | 1, 2 | Run ngẫu nhiên chạy hết, không vi phạm min green; test đèn 2, 3, 4 pha xanh. **20/10: xong** (D-039): `make run-random MAP=dbp` mức `high` chạy hết, 48 đèn, 23.612 điểm quyết định, không vi phạm luật nào, 0,98% teleport; test SUMO thật cho đèn 2, 3, 4 pha xanh và cả 48 đèn của `dbp` |
| 6 | Spark và Trainer trên dữ liệu thật | 2 | 3, 4 | `transitions` từ run tuần 1; Trainer ra `model.npz` đọc được bằng numpy. **21/10: xong** (D-040): `make gen0` chạy 12 run (6 native, 6 random) trên `dbp`; `make etl G=0` ra 159.170 bài học, khớp tuyệt đối với bản tính lại bằng `intellilight_core.reward` (27.331 bài học của 2 run, sai số tối đa 4·10⁻¹⁶); `make train G=1 V=v1` ra `models/v1/` nạp được bằng numpy và điều khiển được 48 đèn |
| 7 | Cột mốc 1: vòng lặp trên laptop | 3 | Cả nhóm | `make loop` chạy thế hệ 0 và 1 cỡ nhỏ, ra quyết định thăng cấp. **23/10: xong** (D-041): `make loop` chạy trọn trong khoảng 6 phút trên laptop (thế hệ 0: 12 run, 159.170 bài học, giống hệt mốc 6; Trainer 167 giây; kỳ thi 48 run; `analytics` khoảng 30 giây). Quyết định: **v1 không thăng cấp**. v1 chờ ít hơn native 11,7 % (CI 95 % của d là [−0,158; −0,094]; mức `high` −39,5 %, nhưng mức `low` +17,6 %), không giảm tỷ lệ đến đích, teleport 3 so với 17, nhưng trượt điều kiện 4 với 51 ô trễ hơn 1,2 lần native; `experiments/m7_loop/dbp/report.md` |
| 8 | Kubernetes trên laptop | 4 | 5 | `make gen G=1` chạy cùng vòng lặp trên kind + Argo. **26/10: xong** (D-042): `make local-up` dựng cụm kind (MinIO, Argo 4.1, Spark Operator 2.2.1, Postgres); `make gen G=0` chạy trong 105 giây, `make gen G=1` trong 378 giây (train, kỳ thi 48 run, `analytics`, `promote`, thu thập 12 run, `etl`). Bài học thế hệ 0 (159.170), trọng số v1 và quyết định thăng cấp giống hệt `make loop`: **v1 không thăng cấp**. Postgres có `models` và `promotions`; `promote --rollback` từ chối phiên bản chưa từng là current; `experiments/m8_kind/dbp/report.md` |
| 9 | Policy Service và Live Simulator | 4 | 6 | Tắt Policy Service thì đèn về FALLBACK rồi tự hồi phục. **26/10: xong** (D-043): Policy Service (FastAPI, `POST /v1/act`, ε\_live = 0,05, bảng `overrides`, `/metrics`) và Live Simulator chạy cả `dbp` (48 đèn, k = 4) trong namespace `serving` của kind, ghim v1 qua `POLICY_MODEL_VERSION` vì chưa có model current. `make live-fault` tắt dịch vụ 120 giây: 48/48 đèn vào FALLBACK sau 7,1 giây, chạy native sau 12,2 giây; bật lại thì mọi đèn về CLOUD sau 24,1 giây và về `rl` sau 26,3 giây; 0 request quá hạn khi mọi đèn ở CLOUD; `experiments/m9_live/dbp/report.md` |
| 10 | Cột mốc 2: lên AWS | 5 | 5 | Một thế hệ 16 run chạy trên EKS, pool `batch` tự tăng rồi về 0, `make aws-down` xuất số liệu và xóa sạch, script kiểm không còn ALB, ENI, volume sót. **26/10: xong** (D-045): bốn stack Terraform, quyền S3 qua EKS Pod Identity (s3a cần `aws-java-sdk-bundle` 1.12.797). Thế hệ 0 (16 run, `etl`) chạy trên EKS trong 358 giây, 211.602 bài học; pool `batch` từ 0 lên 3 node Spot rồi về 0 khoảng 5 phút sau khi thế hệ xong; `make aws-up` 1.944 giây, `make aws-down` 1.096 giây, không còn tài nguyên sót; buổi tốn khoảng $0,5; `experiments/m10_aws/dbp/report.md` |
| 11 | Web, ghi đè, nối Live với vòng học | 6 | 6, 4 | Màn Thế hệ và Live chạy; một thế hệ có `transitions` từ live; E8b có kết quả. **27/10: xong** (D-046): Backend và Web (bản đồ OpenStreetMap, ghi đè, demo chịu lỗi) trên kind; thế hệ 2 có 24.686 bài học `live`, báo cáo thế hệ 3 đặt FQE của v3 (−0,076) cạnh kỳ thi (−0,155); E8b 160 run: không ứng viên nào hơn v1 trên `shifted`, (c) chỉ thành phố chờ ít hơn v1 2,6 % trên kịch bản thường, FQE không phân biệt được ba ứng viên; `experiments/m11_live/dbp/`, `experiments/e8b/dbp/report.md` |
| 12 | Streaming | 5–6 | 1, 2, 3, 6 | Phát lại một run kẹt sinh cảnh báo và ghi đè tự động cho đèn có tiền tố vùng; đèn live không bị ghi đè. **27/10: xong** (D-047): trên kind, phát lại `g0-collect-011` ×10 thành vùng `r0` khi Live chạy, giết driver Spark giữa chừng; 2 cảnh báo và 2 ghi đè tự động cho `r0-411926212`, `r0-411925942`, đúng như tính lô từ bronze (4.144 cửa sổ trùng nhau); không đèn live nào bị ghi đè; độ trễ đến Postgres p95 31 giây; `experiments/m12_stream/dbp/report.md` |
| 13 | Chạy thật và đo | 7–8 | Cả nhóm | 4–5 thế hệ có thăng cấp, tập kiểm tra cuối, các buổi đo, mỗi thí nghiệm bắt buộc một biểu đồ. **27/10:** cổng thăng cấp nới (D-048, v1 qua kỳ thi trên lake của `make loop`), web công khai tùy chọn (D-049), phạm vi thu gọn (D-050). **3/11:** điều kiện 1 nới thành trung bình d < 0 sau khi v1 của buổi EKS 1 trượt với cận trên +0,019 (D-051). **5/11: xong:** 6 thế hệ trên EKS, v3 được thăng cấp và phục vụ Live; tập kiểm tra cuối −15,5 % [−17,9; −13,2]; E1 S(32) = 13,9; một bản sao 5.000 đèn, HPA 20.000 đèn; E3 speedup tối đa 1,48; hóa đơn hai buổi $4,72; `experiments/m13_aws/dbp/report.md` |
| 14 | Đóng băng, slide, video | 8–9 | Cả nhóm | Đóng băng tính năng 1/12; slide và video xong trước 10/12; nộp 12/12 |

Khi dùng Claude Code: mỗi phiên làm đúng một mốc, dán mục liên quan của tài liệu này vào, yêu cầu viết test trước và tự chạy dòng Xong khi trước khi sang mốc tiếp.

### Việc của mốc 13 (D-050)

Đã xong trước mốc 13 (27/10): cổng thăng cấp D-048, web công khai D-049, các lệnh `aws-up`, `aws-gen`, `aws-down` (xuất số liệu Prometheus, kiểm tài nguyên sót) từ mốc 10.

**Phần 1, công cụ đo: xong 28/10** (code trong `infra/measure/`, `experiments/plots.py`, có test):

| Lệnh | Thí nghiệm | Cách đo |
| --- | --- | --- |
| `make e1` / `make aws-e1` | E1, E4, E5b | Lấy Job thu thập của WorkflowTemplate `generation` trong cụm, chỉ đổi `parallelism`, chạy lại 64 run đã lập lịch của thế hệ 0 với 32 → 1 worker (mức 1 và 2 chạy một lần, còn lại 3 lần). Chạy lại ghi đúng thư mục cũ với dữ liệu giống hệt (bất biến 8, D-027), nên lake không đổi. Lần đầu từ pool `batch` 0 node là E4; một lần thêm ở mức 16 tắt máy EC2 của một node đang chạy worker (E5b) và so ETag của 4 bảng bronze trước và sau (`run_meta` khác vì giờ chạy) |
| `make e2` | E2 | k6 (`grafana/k6:1.3.0`, ghim digest) là Job trên pool `batch`: N đèn (mặc định 100 → 20.000, vì trên kind một bản sao chưa bão hòa ở 5.000), mỗi đèn 1 request mỗi 5 giây (tốc độ đến cố định N / 5 mỗi giây), state thật lấy mẫu từ `gold/transitions` kèm chữ ký của model đang phục vụ; HPA ghim 1 bản sao (`off`) rồi trả lại 1–8 (`on`) |
| `make e3` | E3 | SparkApplication `etl` của WorkflowTemplate với 8 → 1 executor và `--bench-share` 0,1 / 0,5 / 1: phần đầu các run thu thập, ghi vào `bench/e3/` nên `gold/` không đổi; lần đầu để làm nóng, không tính |
| `make final-test G=<g>` | E8 | WorkflowTemplate `final-test` (dùng lại template `plan`, `simulate`, `spark` của `generation`, chung mutex): model hiện tại và native trên seed 2001–2008 × 3 mức, rồi job Spark `final-test` so như kỳ thi, ghi `reports/final_test/generation=<g>/` và tải về |
| `make e6` | E6 | Node-giờ mỗi pool từ chuỗi Prometheus đã xuất × `infra/measure/prices.json`, cộng control plane: theo buổi, theo thế hệ (trong khoảng của workflow, và mỗi 1000 run), và phục vụ 1000 đèn một tháng từ số bản sao E2 cần; `COST_FROM`/`COST_TO` đọc Cost Explorer theo tag `project` (phải bật tag này một lần trong Billing) |
| `make plots` | Tất cả | Một PNG mỗi thí nghiệm có dữ liệu (E5 chỉ có câu kết luận) và `summary.md` có câu kết luận kèm con số |
| `make grafana` | Demo | Dashboard "IntelliLight" (ConfigMap trong chart; Grafana tìm ở mọi namespace): node theo pool, pod theo bước, pod chờ, p50/p95/p99 và nguồn câu trả lời của Policy Service, bản sao |

**Phần 1b, chạy thử trên kind (miễn phí, trước buổi 1):** `make local-up`, `make gen G=0` với `COLLECT_RUNS=12`, `make gen G=1`; rồi `make e1 E1_RUNS=12 E1_LEVELS='4 2 1' E1_KILL=2 LAKE_WRAP=infra/local/with-lake.sh M13_REPORT=experiments/m13_kind/dbp`, `make e3 E3_EXECUTORS='1 2' M13_REPORT=...`, `make e2 E2_HPA=off E2_LEVELS='100 500' E2_VERSION=v1 LAKE_WRAP=infra/local/with-lake.sh M13_REPORT=...`, `make final-test G=1 LAKE_WRAP=infra/local/with-lake.sh M13_REPORT=...` (cần một model đã thăng cấp), `make plots M13_REPORT=...`. Tạm dừng Live (`kubectl -n serving scale deployment/live-simulator --replicas=0`) để đỡ RAM. **Đã chạy 28/10:** mọi lệnh chạy trọn vòng (`experiments/m13_kind/dbp/README.md`).

**Phần 2, trên EKS (tốn tiền, hỏi trước từng buổi), với `AWS_REPORT=experiments/m13_aws/dbp`:**

- Buổi 1: `make images-push`, `make aws-up WEB_PUBLIC=1`, `make aws-gen G=0 AWS_COLLECT_RUNS=64`, `make aws-e1` (khoảng 1,5 giờ), `make aws-gen G=1`, `make aws-down`.
- Buổi 2: `make aws-up`, `make aws-gen G=2` … `G=5`, `make final-test G=5 KUBE_CONTEXT=intellilight-eks`, `make e3 KUBE_CONTEXT=intellilight-eks`, `make e2 KUBE_CONTEXT=intellilight-eks E2_G=4` nếu còn giờ, chụp `make grafana`, tải `gold/generation_summary` bằng `infra/aws/with-lake.sh uv run python infra/measure/fetch.py gold/generation_summary experiments/m13_aws/dbp/generation_summary`, `make aws-down`.
- Buổi 3 (nếu cần): E2 và đo bù.

**Phần 3: xong 5/11.** `make e6` (sau một ngày, thêm `COST_FROM`/`COST_TO`), `make plots E4_METRICS=reports/sessions/<buổi E4>/metrics.json` (tải thêm `gold/policy_compare` về `$(M13_REPORT)/policy_compare` để vẽ mọi ứng viên), báo cáo `experiments/m13_aws/dbp/report.md`, cập nhật D-050.

**Xong khi:** mỗi thí nghiệm bắt buộc (E1–E6, E8) có một biểu đồ và một câu kết luận có con số; có ít nhất một model được thăng cấp trên EKS và Live phục vụ bằng nó; có kết quả tập kiểm tra cuối; `make aws-leftovers` sạch sau buổi cuối.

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
| Kafka, Spark Streaming, Replay | Mất bản đồ ùn tắc thời gian thực, cảnh báo và ghi đè tự động; mất E9 | Nên có |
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
- Khoảng tin cậy bootstrap với 8 seed mỗi mức hơi hẹp hơn thật (D-023).
- Log phục vụ trong đồ án là dữ liệu mô phỏng cùng phân phối; giá trị thật của nó chỉ đo được qua E8b.

### Câu hỏi dễ bị hỏi nhất

- **Dữ liệu có thật sự lớn không?** Đo ở mốc 3: khoảng 1 triệu dòng mỗi run (`lane_obs` và `probe` lớn nhất), 132 triệu dòng và 1,06 GB mỗi thế hệ, khoảng 1 tỷ dòng sau 8 thế hệ. E3 cho ngưỡng mà từ đó Spark thắng một máy; dưới ngưỡng thì nói thẳng.
- **Sao không dùng Pandas?** Trả lời bằng E3.
- **Nhánh Live liên quan gì đến vòng học?** Hai điểm nối: model đi xuống qua `models/current.json`, log live có khám phá an toàn và xác suất đi lên vào `transitions`.
- **Model đang chạy có biết quyết định tốt hay xấu không?** Không; nó đứng yên khi phục vụ. Đánh giá diễn ra trong vòng học để mọi thay đổi đều qua kỳ thi.
- **Policy Service có tải thật không?** 48 đèn của `dbp` chỉ tạo khoảng 10 request mỗi giây (k = 1); quy mô thành phố được giả lập bằng k6 ở E2.
- **Streaming để làm gì nếu không điều khiển đèn?** Giám sát là chức năng thật của trung tâm điều hành, và quyết định của đèn cố ý không phụ thuộc vào nó.
- **Sao đặt máy chủ ở Mỹ?** Mọi thành phần chạy trong cùng một cụm, nên khoảng cách không vào số đo nào; `us-east-1` rẻ hơn. Triển khai thật đặt ở vùng gần hoặc chạy model ngay trong tủ đèn (D-034).
- **Ngoài đời đèn nói chuyện với máy chủ thế nào?** Cảm biến nối vào tủ điều khiển cạnh ngã tư; tủ nối với trung tâm qua cáp quang hoặc 4G và tự chạy chương trình cục bộ khi mất kết nối, đúng như FALLBACK.
- **Hệ thống có huấn luyện liên tục không?** Không. Mỗi thế hệ chạy vài giờ rồi dừng; model đang phục vụ đứng yên giữa hai thế hệ.
- **Model đang phục vụ giúp gì cho model sau?** Nó điều khiển các run thu thập (có khám phá ε), nên dữ liệu học xoay quanh hành vi của nó; và nó là mốc mà ứng viên phải thắng.

## Quyết định còn mở

Không còn quyết định mở; mọi quyết định trong tài liệu đã chốt. Nhật ký quyết định đầy đủ ở `docs/decisions-log.md` (D-001..D-051); từ điển biến và thuật ngữ ở `docs/glossary.md`.

Đóng sau mốc 13: giữ `h11`, không thêm `uvicorn[standard]`; E2 cho thấy một bản sao phục vụ 5.000 đèn với p95 9,0 ms.

Đóng giữa mốc 13: điều kiện 1 chỉ cần trung bình d < 0, khoảng tin cậy vẫn báo cáo (D-051). Đóng trước mốc 13: không làm vòng loại, mỗi thế hệ một ứng viên; duyệt k6 và matplotlib, bỏ DuckDB (D-050). Đóng trước mốc 13: ngưỡng điều kiện 4 nới thành ô xấu khi vượt cả 1,2 lần lẫn 5 giây so với native, tối đa 10 % số ô được chấm (D-048). Đóng ở mốc 11: log Live của phiên bản ghim vào `transitions` như mọi log Live, có `source` và `model_version` để lọc (D-046). Đóng ở mốc 10: s3a lấy quyền từ EKS Pod Identity với `aws-java-sdk-bundle` 1.12.797 (D-045). Đóng trước mốc 10: không bật mô hình làn con cho xe máy và giữ hồ sơ nhu cầu tự dựng (D-044). Đã đóng từ bản trước: làm streaming (D-033); native là actuated, cả 56 đèn của `dbp` đều `actuated`; cài `libsumo` bằng cách nạp từ `SUMO_HOME`, không thêm thư viện (D-037). Đóng ở mốc 3: nhãn native trước min green (native giữ min green 15 s) và lý do cần cloud (K ứng viên Trainer song song) (D-038). Đóng ở mốc 4: tài khoản dùng được EKS và mọi loại máy đã chọn ở `us-east-1`, hạn mức Spot 32 vCPU đủ cho E1. Đóng ở mốc 6: d3rlpy 2.8.1 có tính `gamma ** intervals` theo từng dòng, nhưng Trainer tự viết bằng PyTorch (D-040).