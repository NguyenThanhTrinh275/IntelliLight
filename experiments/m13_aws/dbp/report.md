# Mốc 13: chạy thật và đo trên EKS

Bản đồ `dbp`, region `us-east-1`. Hai buổi trên EKS: 28/10/2026 (E1, E4, E5b, thế hệ 0 và 1) và 04/11/2026 (thế hệ 2–5, tập kiểm tra cuối, E2, E3). Quyết định: D-050, D-051. Số liệu gốc: `results.csv`, `g0.json`–`g5.json`, `final_test/`, `policy_compare/`, `generation_summary/`, `reports/sessions/`. Biểu đồ và bảng đầy đủ: `charts/`, `charts/summary.md`.

## Kết luận

| Thí nghiệm | Kết luận | Biểu đồ |
| --- | --- | --- |
| E1 Mở rộng mô phỏng | 32 worker nhanh gấp 13,9 lần 1 worker, hiệu suất 44 %: 2.114 run mỗi giờ so với 152 | `e1.png` |
| E2 Hiệu năng phục vụ | Một bản sao đạt p95 9,0 ms, không lỗi ở 5.000 đèn và quá tải ở 10.000 đèn; HPA đưa lên 8 bản sao và phục vụ 20.000 đèn với p95 48,7 ms, không lỗi | `e2.png` |
| E3 Mở rộng Spark | Với 100 % số run, nhanh nhất ở 4 executor, chỉ nhanh gấp 1,48 lần 1 executor; dữ liệu 64 run còn quá nhỏ để Spark phát huy | `e3.png` |
| E4 Co giãn tự động | Pool `batch` từ 0 node, pod đầu tiên chạy sau 385 giây; về 0 node 320 giây sau lần chạy cuối | `e4.png` |
| E5 Chịu lỗi | (a) 48/48 đèn vào FALLBACK trong 7,1 giây và tự về CLOUD trong 24,1 giây; (b) mất một node Spot thêm 59 giây, 64/64 run có dữ liệu giống hệt; (c) giết driver Spark, chạy lại sau 30,1 giây, không mất, không trùng cửa sổ | không có, vài con số |
| E6 Chi phí | Mỗi thế hệ $0,11–0,20, trung vị $2,51 mỗi 1000 run; hóa đơn hai buổi $4,72, trong khi kế hoạch dự kiến $15–25 cho ba buổi | `e6.png` |
| E8 RL điều khiển đèn | v3 được thăng cấp và phục vụ Live; trên tập kiểm tra cuối chờ ít hơn native 15,5 % [−17,9; −13,2] | `e8.png` |

## Dòng "Xong khi"

| Yêu cầu | Kết quả |
| --- | --- |
| Mỗi thí nghiệm bắt buộc có biểu đồ và câu kết luận có số | Đạt, trừ E5 chỉ có câu kết luận: E5 là ba phép thử riêng, mỗi phép vài con số. E5a và E5c đo trên kind (mốc 9, mốc 12), chỉ E5b đo trên EKS |
| Có model được thăng cấp trên EKS và Live phục vụ bằng nó | Đạt: `models/current.json` là v3; vòng Live `g0-live-008` có 21.341 quyết định bằng v3 |
| Có kết quả tập kiểm tra cuối | Đạt: `final_test/report.md` |
| `make aws-leftovers` sạch sau buổi cuối | Đạt: `leftovers.json`, kiểm lại ngày 05/11 |

## E8: model qua các thế hệ

| Thế hệ | Ứng viên | So với native [CI 95 %] | So với v3 | Thăng cấp | Lý do |
| --- | --- | --- | --- | --- | --- |
| 1 | v1 | −2,4 % [−7,3; +1,9] | | không | Điều kiện 1 theo luật cũ: cận trên CI +0,019 |
| 2 | v2 | +0,5 % [−3,8; +5,1] | | không | Điều kiện 1 và 4: chờ nhiều hơn native, 13 ô nút kém |
| 3 | v3 | −16,1 % [−20,4; −11,1] | | **có** | Đạt cả bốn điều kiện |
| 4 | v4 | −13,2 % [−17,0; −9,2] | +3,4 % | không | Điều kiện 1: chờ nhiều hơn v3 |
| 5 | v5 | −9,8 % [−14,1; −4,1] | +7,5 % | không | Điều kiện 1: chờ nhiều hơn v3 |

- **Model không tốt lên đều theo thế hệ.** v4 và v5 kém v3 và khoảng tin cậy của mức kém nằm hẳn trên 0. Tác dụng của cổng thăng cấp thấy rõ ở đây: nó giữ v3 lại. Báo cáo này không tìm nguyên nhân v4 và v5 kém đi.
- **Luật D-051 không quyết định kết quả nào của buổi 2.** v3 có cận trên CI −0,118, nên cũng đạt luật cũ. Luật được nới sau khi đã thấy kết quả v1, nên cần nói rõ khi trình bày. Kết quả v1 không được chấm lại theo luật mới.
- **Tập kiểm tra cuối khớp kỳ thi:** −15,5 % so với −16,1 % trên seed 2001–2008, chưa dùng để chọn model.

| Mức lưu lượng | v3 so với native [CI 95 %] | Chờ của v3 / native (giây) | Teleport v3 / native |
| --- | --- | --- | --- |
| Tất cả | −15,5 % [−17,9; −13,2] | 51,0 / 68,4 | 2 / 15 |
| Thấp | **+16,7 %** [+13,6; +20,2] | 40,4 / 34,6 | 0 / 0 |
| Trung bình | −7,3 % [−10,8; −4,3] | 43,0 / 46,5 | 0 / 0 |
| Cao | −44,3 % [−48,1; −40,5] | 69,6 / 124,0 | 2 / 15 |

Lợi ích đến từ lưu lượng cao. Ở lưu lượng thấp, v3 chờ lâu hơn native 16,7 %, nên chưa thể thay native ở mọi khung giờ. Mọi mức đều có 100 % xe đến đích.

## E2: tải Policy Service

| HPA | Đèn (request/s) | p95 (ms) | Lỗi | Bản sao nhiều nhất |
| --- | --- | --- | --- | --- |
| tắt | 100 (20) | 2,0 | 0 % | 1 |
| tắt | 1.000 (200) | 2,0 | 0 % | 1 |
| tắt | 5.000 (1.000) | 9,0 | 0 % | 1 |
| tắt | 10.000 (2.000) | 1.804 | 23,4 % | 1 |
| tắt | 20.000 (4.000) | 2.000 | 81,1 % | 1 |
| bật | 100 (20) | 2,3 | **39,2 %** | 6 |
| bật | 1.000 (200) | 2,3 | 0 % | 6 |
| bật | 5.000 (1.000) | 2,6 | 0 % | 6 |
| bật | 10.000 (2.000) | 12,7 | 0 % | 8 |
| bật | 20.000 (4.000) | 48,7 | 0 % | 8 |

**Ô 100 đèn, HPA bật, 39,2 % lỗi: không phản ánh khả năng chịu 100 đèn.** Mức ngay trước là 20.000 đèn với 1 bản sao, và script chuyển mức ngay, không chờ dịch vụ hồi phục. Bằng chứng gián tiếp:

- Ở mức 20.000 đèn, p50 bằng 0 ms: hơn một nửa request không nhận được phản hồi.
- Chuỗi độ trễ Prometheus của Policy Service mất từ 06:20:45 đến 06:23:00 UTC, trùng cuối mức 20.000 đèn và đầu ô này.
- 39,2 % của 120 giây là khoảng 47 giây lỗi, khớp với việc dịch vụ quay lại trong khoảng trống đó. Các ô sau đều 0 %.

Nguyên nhân là suy luận, không có log pod để xác nhận; pod có bị liveness probe khởi động lại hay không cũng chưa rõ. Không đo lại vì phải dựng lại cụm.

Điểm yếu thật lộ ra từ đây: khi quá tải nặng và không có HPA, dịch vụ ngừng trả lời hẳn thay vì chỉ chậm đi. Live có FALLBACK cho tình huống này (E5a).

Giới hạn của E2:

- **Policy Service chạy trên pool `system` (t3.large), không phải `serving` (c6i.large) như thiết kế:** chart gắn cứng pool này và pool `serving` có 0 node suốt buổi. Con số 5.000 đèn mỗi bản sao là của t3.large dùng chung với dịch vụ khác.
- **Các ô HPA bật từ 100 đến 5.000 đèn có 6 bản sao** không phải vì tải đó cần 6, mà nhiều khả năng do ảnh hưởng từ mức quá tải trước. Thí nghiệm không cho thấy HPA tăng dần từ 1 bản sao và không đo thời gian tăng.
- **20.000 đèn đã chạm trần:** 8 là số bản sao tối đa của HPA, p95 sát ngưỡng 50 ms, 130 request bị k6 bỏ. Chưa đo trên 20.000 đèn.
- Mỗi ô đo một lần (quy tắc 3 yêu cầu 3 lần).

## E3: Spark `etl`

Thời gian thân job, không tính lần đầu làm nóng; speedup so với 1 executor cùng cỡ dữ liệu.

| Dữ liệu | 1 executor | 2 | 4 | 8 |
| --- | --- | --- | --- | --- |
| 10 % (7 run) | 36 giây | 34 (1,04) | 41 (0,88) | 38 (0,93) |
| 50 % (32 run) | 57 giây | 48 (1,18) | 50 (1,12) | 52 (1,10) |
| 100 % (64 run) | 82 giây | 62 (1,32) | 55 (1,48) | 59 (1,39) |

- Một thế hệ còn quá nhỏ để Spark phát huy: thêm executor giúp ít, và 8 executor không hơn 4. Đúng như dự đoán trong tài liệu kiến trúc. Lợi ích tăng theo cỡ dữ liệu, nhưng chưa đo cỡ lớn hơn 64 run.
- Thời gian tính cả phần cố định của Spark. Thí nghiệm không tách phần này, nên chưa khẳng định được phần nào giới hạn tốc độ.
- Mỗi ô đo một lần (quy tắc 3 yêu cầu 3 lần), nên chênh lệch vài giây không có ý nghĩa, ví dụ 55 so với 59 giây.
- Không so với DuckDB (D-050), nên không kết luận được ngưỡng Spark thắng một máy.

## E1, E4, E5b: buổi 1

- **E1:** bảng trong `charts/summary.md`. Mức 1 và 2 worker đo một lần, các mức khác ba lần. Lần đầu ở mức 16 worker tốn 588 giây vì pool `batch` vừa về 0 node; trung vị 137 giây không bị ảnh hưởng.
- **E4:** `e4.png` là pool `batch` suốt buổi 1. Tăng lên tối đa 4 node, đạt 28 pod chạy cùng lúc.
- **E5b:** tắt máy EC2 của một node giữa lúc chạy 16 worker: 196 giây so với trung vị 137 giây, 64/64 run xong.

## E6: chi phí

| Buổi | Ước tính từ node-giờ | Hóa đơn cả tài khoản | Hóa đơn có tag `project` |
| --- | --- | --- | --- |
| 28/10 | $1,68 | $2,04 | $0,49 (24 %) |
| 04/11 | $2,36 | $2,68 | $2,55 (95 %) |

- Hóa đơn là chi phí sử dụng trước khi trừ tín dụng AWS, theo ngày UTC của Cost Explorer. Tín dụng trả hết phần này. Hóa đơn tính cả ngày, kể cả phần bị tính khi dựng và gỡ cụm.
- Ước tính chỉ gồm node và control plane, khớp với EC2 và EKS trên hóa đơn ngày 04/11: $2,36 so với $2,35. Phần chênh còn lại là S3 ($0,12), EC2 - Other ($0,11), VPC ($0,09), ECR ($0,01).
- Tỷ lệ gắn tag tăng từ 24 % lên 95 % sau khi sửa tag cho node (D-050).
- Giá Spot $0,16 mỗi giờ trong `infra/measure/prices.json` là ước lượng: giá thật ngày 04/11 của c6i, c6a, c5.2xlarge dao động $0,13–0,18.
- **Phục vụ 1000 đèn khoảng $135 một tháng** là phép tính, không phải đo: 1 bản sao trên 1 node c6i.large cộng control plane. E2 đo trên t3.large, chưa đo trên c6i.large. Con số chưa gồm lake, Postgres, Live và pool `system`.

| Thế hệ | Giây | Chi phí ước tính | Mỗi 1000 run |
| --- | --- | --- | --- |
| 0 | 571 | $0,11 | $1,78 |
| 1 | 963 | $0,18 | $2,78 |
| 2 | 1.000 | $0,20 | $3,10 |
| 3 | 865 | $0,18 | $2,76 |
| 4 | 917 | $0,19 | $2,17 |
| 5 | 921 | $0,20 | $2,26 |

`make aws-up` 1.160 và 1.355 giây, `make aws-down` 1.321 và 1.295 giây (buổi 1, buổi 2).

## Sự cố và sai lệch so với kế hoạch

| Việc | Ảnh hưởng | Xử lý |
| --- | --- | --- |
| Tập kiểm tra cuối: bước ghi báo cáo bị `AccessDenied` trên `reports/final_test/` | Phải chạy lại workflow với cùng model và seed; không có quyết định nào đổi theo kết quả | Thêm quyền ghi cho role Spark |
| E3: 403 trên `bench/e3/.../__magic` vì s3a magic committer phải đọc lại thứ nó ghi | Chạy lại E3 | Thêm quyền đọc `bench/` |
| Cost Explorer chỉ thấy 24 % chi phí buổi 1 | Không tách được chi phí buổi 1 theo tag | Gắn tag `project` cho node |
| Lượt E2 không chờ hồi phục giữa các mức | Ô 39,2 % lỗi không dùng được | Giữ nguyên số, ghi chú ở trên |
| Không có ảnh Grafana | Thiếu minh họa cho slide | Dùng `e4.png`; kind không có Grafana |
