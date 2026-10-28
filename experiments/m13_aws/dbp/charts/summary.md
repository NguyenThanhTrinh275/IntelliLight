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

## E4: co giãn tự động

Pod đầu tiên chạy sau 385 giây khi pool `batch` từ 0 node; pool về 0 node 320 giây sau lần chạy cuối.

## E5b: mất một node Spot

Thêm 59 giây so với trung vị cùng mức; 64/64 run có dữ liệu giống hệt lần chạy trước (D-027).

## E6: chi phí

Trung vị $2.28 mỗi 1000 run; phục vụ 1000 đèn một tháng khoảng $–.
