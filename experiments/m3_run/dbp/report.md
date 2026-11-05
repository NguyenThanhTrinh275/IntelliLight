# Một run native ghi đủ 5 bảng bronze trên `dbp` (mốc 3)

Sinh bằng `make run-measure`; không sửa tay.

- Eclipse SUMO sumo 1.27.1, `libsumo` nạp từ `SUMO_HOME`; máy có 20 CPU logic, mỗi run dùng một tiến trình (một lõi).
- Mỗi run: warm-up 900 s, đo 3600 s, xả tối đa 900 s, dừng sớm khi mạng trống (D-018). Thời gian thật gồm cả đọc đầu vào, đọc output của SUMO và ghi Parquet vào lake.

## Từng run

| Run | Kịch bản | Làn con | Xe | Hết lúc (s) | Xả (s) | Teleport | SUMO + vòng 5 s (s) | Tổng (s) | Tốc độ (s mô phỏng / s thật) | MB |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `g0-collect-000` | `dbp-low-hcm-r1` | không | 1491 | 4755 | 255 | 0 | 7.0 | 7.6 | 678 | 4.5 |
| `g0-collect-001` | `dbp-mid-hcm-r1` | không | 2486 | 4735 | 235 | 0 | 9.0 | 9.8 | 524 | 7.0 |
| `g0-collect-002` | `dbp-high-hcm-r1` | không | 3481 | 4945 | 445 | 0 | 13.5 | 14.5 | 366 | 11.2 |
| `g0-collect-003` | `dbp-high-hcm-r2` | không | 3481 | 5025 | 525 | 2 | 15.1 | 16.2 | 332 | 12.4 |
| `g0-collect-004` | `dbp-high-hcm-r3` | không | 3481 | 5100 | 600 | 4 | 15.6 | 16.6 | 328 | 12.7 |
| `g0-collect-005` | `dbp-high-hcm-r1` | 0.8 | 3481 | 5050 | 550 | 2 | 22.0 | 23.0 | 229 | 11.7 |

## Số dòng và dung lượng mỗi bảng

| Run | `signal_decision` | `lane_obs` | `probe` | `trip` | `run_meta` |
| --- | --- | --- | --- | --- | --- |
| `g0-collect-000` | 33,966 (0.56 MB) | 468,843 (1.07 MB) | 188,979 (2.82 MB) | 1,491 (0.05 MB) | 1 (0.01 MB) |
| `g0-collect-001` | 33,924 (0.70 MB) | 466,871 (1.45 MB) | 350,132 (4.78 MB) | 2,486 (0.08 MB) | 1 (0.01 MB) |
| `g0-collect-002` | 35,710 (0.86 MB) | 487,577 (1.86 MB) | 688,962 (8.35 MB) | 3,481 (0.11 MB) | 1 (0.01 MB) |
| `g0-collect-003` | 36,327 (0.85 MB) | 495,465 (1.87 MB) | 833,665 (9.55 MB) | 3,481 (0.11 MB) | 1 (0.01 MB) |
| `g0-collect-004` | 36,936 (0.87 MB) | 502,860 (1.90 MB) | 860,007 (9.78 MB) | 3,481 (0.11 MB) | 1 (0.01 MB) |
| `g0-collect-005` | 36,472 (0.87 MB) | 497,930 (1.88 MB) | 748,651 (8.85 MB) | 3,481 (0.11 MB) | 1 (0.01 MB) |

## Ước tính một thế hệ 136 run

Trung bình của trung vị từng mức lưu lượng (không tính run làn con):

| Đại lượng | Một run | Một thế hệ |
| --- | --- | --- |
| Dòng `signal_decision` | 34,739 | 4,724,504 |
| Dòng `lane_obs` | 477,060 | 64,880,115 |
| Dòng `probe` | 457,592 | 62,232,512 |
| Dòng `trip` | 2,486 | 338,096 |
| Dòng `run_meta` | 1 | 136 |
| Tổng số dòng | 971,878 | 132,175,363 |
| Dung lượng Parquet | 8.0 MB | 1.06 GB |
| Thời gian thật trên một lõi | 11.2 s | 0.42 giờ-lõi |

## Mô hình làn con cho xe máy

- `dbp-high-hcm-r1` với `--lateral-resolution 0.8`: SUMO và vòng 5 s mất 22.0 s, gấp 1.6 lần run cùng kịch bản không bật; 2 teleport.
