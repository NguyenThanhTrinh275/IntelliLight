# Mốc 13: kết quả đo

Sinh bởi `experiments/plots.py` từ `results.csv`; trung vị qua các lần lặp (quy tắc 3).

## E1: mở rộng mô phỏng

S(4) = 2.9, hiệu suất 72 %: 697 run mỗi giờ so với 241 với 1 worker.

| Worker | Trung vị (s) | Min–max | Lặp | S(n) | Hiệu suất |
| --- | --- | --- | --- | --- | --- |
| 1 | 179 | 179–179 | 1 | 1.00 | 100 % |
| 2 | 99 | 99–99 | 3 | 1.81 | 90 % |
| 4 | 62 | 60–62 | 3 | 2.89 | 72 % |

## E2: hiệu năng phục vụ

| HPA | Đèn | p50 (ms) | p95 (ms) | p99 (ms) | Lỗi | Bản sao |
| --- | --- | --- | --- | --- | --- | --- |
| off | 100 | 2.6 | 3.3 | 3.6 | 0.00 % | 1 |
| off | 500 | 2.1 | 2.8 | 3.2 | 0.00 % | 1 |
| off | 2000 | 1.3 | 2.2 | 2.7 | 0.00 % | 1 |
| off | 5000 | 0.9 | 3.4 | 5.5 | 0.00 % | 1 |

## E3: mở rộng Spark

| Dữ liệu | Executor | Trung vị (s) | Speedup |
| --- | --- | --- | --- |
| 50 % | 1 | 12 | 1.00 |
| 50 % | 2 | 13 | 0.94 |
| 100 % | 1 | 15 | 1.00 |
| 100 % | 2 | 14 | 1.03 |

## E4: co giãn tự động

Pod đầu tiên chạy sau 2 giây khi pool `batch` từ 0 node.

## E5b: mất một node Spot

Thêm 362 giây so với trung vị cùng mức; 12/12 run có dữ liệu giống hệt lần chạy trước (D-027).

## E8: đường cong học

| Thế hệ | Ứng viên | Thăng cấp | So với native |
| --- | --- | --- | --- |
| 1 | v1 | có | -11.7 % |

## E8: tập kiểm tra cuối

v1 chờ -10.9 % so với native trên 24 kịch bản chưa từng dùng để chọn model.
