# Tập kiểm tra cuối trên `dbp`: v3 so với native

Sinh bởi `intellilight_spark_jobs.final_test` (D-050); 48 run, thế hệ 5, seed 2001–2008 × 3 mức, chạy đúng một lần sau thế hệ cuối. Thay đổi thời gian chờ là exp(trung bình d) − 1 với CI 95 % bootstrap phân tầng (D-023); âm là chờ ít hơn native.

## Thời gian chờ so với native

| Mức | Cặp | Thay đổi [CI 95 %] |
| --- | --- | --- |
| all | 24 | -15.5 % [-17.9; -13.2] |
| low | 8 | +16.7 % [+13.6; +20.2] |
| mid | 8 | -7.3 % [-10.8; -4.3] |
| high | 8 | -44.3 % [-48.1; -40.5] |

## KPI trung bình

| Chính sách | Mức | Run | Chờ (giây) | Thời gian đi (giây) | Đến đích | Teleport |
| --- | --- | --- | --- | --- | --- | --- |
| v3 | all | 24 | 51.0 | 177.1 | 100.0 % | 2 |
| v3 | low | 8 | 40.4 | 158.5 | 100.0 % | 0 |
| v3 | mid | 8 | 43.0 | 165.2 | 100.0 % | 0 |
| v3 | high | 8 | 69.6 | 207.5 | 100.0 % | 2 |
| native | all | 24 | 68.4 | 200.1 | 100.0 % | 15 |
| native | low | 8 | 34.6 | 150.0 | 100.0 % | 0 |
| native | mid | 8 | 46.5 | 169.9 | 100.0 % | 0 |
| native | high | 8 | 124.0 | 280.6 | 100.0 % | 15 |
