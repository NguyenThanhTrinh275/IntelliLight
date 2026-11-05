# Tập kiểm tra cuối trên `dbp`: v1 so với native

Sinh bởi `intellilight_spark_jobs.final_test` (D-050); 48 run, thế hệ 1, seed 2001–2008 × 3 mức, chạy đúng một lần sau thế hệ cuối. Thay đổi thời gian chờ là exp(trung bình d) − 1 với CI 95 % bootstrap phân tầng (D-023); âm là chờ ít hơn native.

## Thời gian chờ so với native

| Mức | Cặp | Thay đổi [CI 95 %] |
| --- | --- | --- |
| all | 24 | -10.9 % [-13.8; -7.9] |
| low | 8 | +19.6 % [+15.9; +23.2] |
| mid | 8 | -3.3 % [-6.7; +0.1] |
| high | 8 | -38.8 % [-43.9; -33.2] |

## KPI trung bình

| Chính sách | Mức | Run | Chờ (giây) | Thời gian đi (giây) | Đến đích | Teleport |
| --- | --- | --- | --- | --- | --- | --- |
| v1 | all | 24 | 54.3 | 182.0 | 100.0 % | 7 |
| v1 | low | 8 | 41.4 | 160.2 | 100.0 % | 0 |
| v1 | mid | 8 | 44.9 | 168.1 | 100.0 % | 0 |
| v1 | high | 8 | 76.8 | 217.6 | 100.0 % | 7 |
| native | all | 24 | 68.4 | 200.1 | 100.0 % | 15 |
| native | low | 8 | 34.6 | 150.0 | 100.0 % | 0 |
| native | mid | 8 | 46.5 | 169.9 | 100.0 % | 0 |
| native | high | 8 | 124.0 | 280.6 | 100.0 % | 15 |
