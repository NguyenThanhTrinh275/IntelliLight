# Mốc 13: kết quả đo

Sinh bởi `experiments/plots.py` từ `results.csv`; trung vị qua các lần lặp (quy tắc 3).

## E1: mở rộng mô phỏng

S(32) = 13.9, hiệu suất 44 %: 2114 run mỗi giờ so với 152 với 1 worker.

| Worker | Trung vị (s) | Min–max | Lặp | S(n) | Hiệu suất |
| --- | --- | --- | --- | --- | --- |
| 1 | 1519 | 1519–1519 | 1 | 1.00 | 100 % |
| 2 | 749 | 749–749 | 1 | 2.03 | 101 % |
| 4 | 396 | 393–400 | 3 | 3.84 | 96 % |
| 8 | 223 | 217–228 | 3 | 6.81 | 85 % |
| 16 | 137 | 137–588 | 3 | 11.09 | 69 % |
| 32 | 109 | 99–113 | 3 | 13.94 | 44 % |

## E2: hiệu năng phục vụ

Một bản sao: tới 5000 đèn (p95 9.0 ms); HPA bật: tới 20000 đèn với 8 bản sao (p95 48.7 ms), p95 dưới 50 ms và không lỗi.

| HPA | Đèn | p50 (ms) | p95 (ms) | p99 (ms) | Lỗi | Bản sao |
| --- | --- | --- | --- | --- | --- | --- |
| off | 100 | 1.6 | 2.0 | 2.8 | 0.00 % | 1 |
| off | 1000 | 1.5 | 2.0 | 3.3 | 0.00 % | 1 |
| off | 5000 | 1.3 | 9.0 | 27.4 | 0.00 % | 1 |
| off | 10000 | 1260.2 | 1804.1 | 2000.4 | 23.38 % | 1 |
| off | 20000 | 0.0 | 2000.1 | 2000.8 | 81.10 % | 1 |
| on | 100 | 1.6 | 2.3 | 4.6 | 39.25 % | 6 |
| on | 1000 | 1.5 | 2.3 | 3.9 | 0.00 % | 6 |
| on | 5000 | 1.4 | 2.6 | 6.0 | 0.00 % | 6 |
| on | 10000 | 1.5 | 12.7 | 38.2 | 0.00 % | 8 |
| on | 20000 | 4.5 | 48.7 | 87.7 | 0.00 % | 8 |

## E3: mở rộng Spark

Với 100 % số run, nhanh nhất ở 4 executor, speedup 1.48 so với 1 executor.

| Dữ liệu | Executor | Trung vị (s) | Speedup |
| --- | --- | --- | --- |
| 10 % | 1 | 36 | 1.00 |
| 10 % | 2 | 34 | 1.04 |
| 10 % | 4 | 41 | 0.88 |
| 10 % | 8 | 38 | 0.93 |
| 50 % | 1 | 57 | 1.00 |
| 50 % | 2 | 48 | 1.18 |
| 50 % | 4 | 50 | 1.12 |
| 50 % | 8 | 52 | 1.10 |
| 100 % | 1 | 82 | 1.00 |
| 100 % | 2 | 62 | 1.32 |
| 100 % | 4 | 55 | 1.48 |
| 100 % | 8 | 59 | 1.39 |

## E4: co giãn tự động

Pod đầu tiên chạy sau 385 giây khi pool `batch` từ 0 node; pool về 0 node 320 giây sau lần chạy cuối.

## E5b: mất một node Spot

Thêm 59 giây so với trung vị cùng mức; 64/64 run có dữ liệu giống hệt lần chạy trước (D-027).

## E6: chi phí

Trung vị $2.51 mỗi 1000 run; phục vụ 1000 đèn một tháng khoảng $135.

Hóa đơn Cost Explorer theo tag `project` từ 2026-11-04 đến trước 2026-11-05: $2.55.

## E8: đường cong học

| Thế hệ | Ứng viên | Thăng cấp | Ứng viên so với native | Ứng viên so với model hiện tại | Model hiện tại so với native |
| --- | --- | --- | --- | --- | --- |
| 1 | v1 | không | -2.4 % | – | – |
| 2 | v2 | không | +0.5 % | – | – |
| 3 | v3 | có | -16.1 % | – | -16.1 % |
| 4 | v4 | không | -13.2 % | +3.4 % | -16.1 % |
| 5 | v5 | không | -9.8 % | +7.5 % | -16.1 % |

## E8: tập kiểm tra cuối

v3 chờ -15.5 % so với native trên 24 kịch bản chưa từng dùng để chọn model.
