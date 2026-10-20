# Một run native ghi đủ 5 bảng bronze trên `dbp` (mốc 3)

Sinh bằng `make run-measure`; không sửa tay.

- Eclipse SUMO sumo 1.27.1, `libsumo` nạp từ `SUMO_HOME`; máy có 20 CPU logic, mỗi run dùng một tiến trình (một lõi).
- Mỗi run: warm-up 900 s, đo 3600 s, xả tối đa 900 s, dừng sớm khi mạng trống (D-018). Thời gian thật gồm cả đọc đầu vào, đọc output của SUMO và ghi Parquet vào lake.

## Từng run

| Run | Kịch bản | Làn con | Xe | Hết lúc (s) | Xả (s) | Teleport | SUMO + vòng 5 s (s) | Tổng (s) | Tốc độ (s mô phỏng / s thật) | MB |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `g0-collect-000` | `dbp-low-hcm-r1` | không | 1491 | 4745 | 245 | 0 | 6.7 | 7.3 | 708 | 4.4 |
| `g0-collect-001` | `dbp-mid-hcm-r1` | không | 2486 | 4725 | 225 | 0 | 8.6 | 9.3 | 552 | 6.8 |
| `g0-collect-002` | `dbp-high-hcm-r1` | không | 3481 | 4845 | 345 | 0 | 12.2 | 13.1 | 398 | 10.4 |
| `g0-collect-003` | `dbp-high-hcm-r2` | không | 3481 | 4805 | 305 | 1 | 13.2 | 14.2 | 363 | 11.3 |
| `g0-collect-004` | `dbp-high-hcm-r3` | không | 3481 | 4855 | 355 | 0 | 14.4 | 15.3 | 338 | 11.5 |
| `g0-collect-005` | `dbp-high-hcm-r1` | 0.8 | 3481 | 4910 | 410 | 2 | 19.6 | 20.5 | 250 | 10.6 |

## Số dòng và dung lượng mỗi bảng

| Run | `signal_decision` | `lane_obs` | `probe` | `trip` | `run_meta` |
| --- | --- | --- | --- | --- | --- |
| `g0-collect-000` | 28,911 (0.50 MB) | 467,857 (1.07 MB) | 183,339 (2.77 MB) | 1,491 (0.05 MB) | 1 (0.01 MB) |
| `g0-collect-001` | 29,224 (0.62 MB) | 465,885 (1.45 MB) | 339,477 (4.68 MB) | 2,486 (0.08 MB) | 1 (0.01 MB) |
| `g0-collect-002` | 30,097 (0.73 MB) | 477,717 (1.82 MB) | 610,667 (7.69 MB) | 3,481 (0.11 MB) | 1 (0.01 MB) |
| `g0-collect-003` | 30,046 (0.73 MB) | 473,773 (1.82 MB) | 713,655 (8.60 MB) | 3,481 (0.11 MB) | 1 (0.01 MB) |
| `g0-collect-004` | 30,396 (0.74 MB) | 478,703 (1.83 MB) | 727,584 (8.78 MB) | 3,481 (0.11 MB) | 1 (0.01 MB) |
| `g0-collect-005` | 30,278 (0.74 MB) | 484,126 (1.85 MB) | 631,052 (7.93 MB) | 3,481 (0.11 MB) | 1 (0.01 MB) |

## Ước tính một thế hệ 136 run

Trung bình của trung vị từng mức lưu lượng (không tính run làn con):

| Đại lượng | Một run | Một thế hệ |
| --- | --- | --- |
| Dòng `signal_decision` | 29,411 | 3,999,851 |
| Dòng `lane_obs` | 470,486 | 63,986,141 |
| Dòng `probe` | 412,157 | 56,053,352 |
| Dòng `trip` | 2,486 | 338,096 |
| Dòng `run_meta` | 1 | 136 |
| Tổng số dòng | 914,541 | 124,377,576 |
| Dung lượng Parquet | 7.5 MB | 1.00 GB |
| Thời gian thật trên một lõi | 10.3 s | 0.39 giờ-lõi |

## Mô hình làn con cho xe máy

- `dbp-high-hcm-r1` với `--lateral-resolution 0.8`: SUMO và vòng 5 s mất 19.6 s, gấp 1.6 lần run cùng kịch bản không bật; 2 teleport.
