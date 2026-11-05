# Kỳ thi thế hệ 3: v3 không thăng cấp

Ứng viên `v3`, model hiện tại `native`, 48 run thi. Sinh bởi `intellilight_spark_jobs.analytics` (D-041).

## Bốn điều kiện

| # | Điều kiện | Giá trị | Ngưỡng | Kết quả |
| --- | --- | --- | --- | --- |
| 1 | Chờ ít hơn: cận trên CI 95 % của trung bình d | -0.084 | < 0 | đạt |
| 2 | Tỷ lệ đến đích giảm (điểm %) | 0.000 | ≤ 2.0 | đạt |
| 3 | Teleport ứng viên / hiện tại | 5 / 17 | ≤ 22.0 | đạt |
| 4 | Ô (đèn × hướng vào, ≥ 200 xe) trễ trung vị > 1.2 × native | 53 | ≤ 1 | **trượt** |

## So sánh ghép cặp (log tỷ lệ thời gian chờ, D-023)

| Chính sách | So với | Mức | Cặp | Trung bình d | CI 95 % | Thay đổi |
| --- | --- | --- | --- | --- | --- | --- |
| candidate | current | all | 24 | -0.132 | [-0.173, -0.084] | -12.4 % |
| candidate | current | low | 8 | 0.140 | [0.111, 0.163] | +15.1 % |
| candidate | current | mid | 8 | -0.072 | [-0.140, -0.017] | -7.0 % |
| candidate | current | high | 8 | -0.465 | [-0.563, -0.335] | -37.2 % |
| candidate | native | all | 24 | -0.132 | [-0.173, -0.084] | -12.4 % |
| candidate | native | low | 8 | 0.140 | [0.111, 0.163] | +15.1 % |
| candidate | native | mid | 8 | -0.072 | [-0.140, -0.017] | -7.0 % |
| candidate | native | high | 8 | -0.465 | [-0.563, -0.335] | -37.2 % |

## KPI trung bình theo vai trò và mức lưu lượng

| Vai trò | Mức | Run | W (s) | đi (s) | đi p95 (s) | đến đích | teleport | queue_ratio | return |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| candidate | low | 8 | 40.066 | 157.870 | 285.501 | 1.000 | 0.000 | 0.002 | -0.043 |
| candidate | mid | 8 | 44.157 | 167.199 | 311.831 | 1.000 | 0.000 | 0.004 | -0.092 |
| candidate | high | 8 | 76.867 | 217.881 | 534.116 | 1.000 | 0.625 | 0.011 | -0.329 |
| native | low | 8 | 34.803 | 149.929 | 272.792 | 1.000 | 0.125 | 0.002 | -0.040 |
| native | mid | 8 | 47.649 | 171.359 | 343.633 | 1.000 | 0.000 | 0.005 | -0.121 |
| native | high | 8 | 123.613 | 278.495 | 891.855 | 1.000 | 2.000 | 0.016 | -0.541 |

## FQE trên log Live so với kỳ thi (D-024)

| Ứng viên | FQE (log Live) | Bài học Live | Return kỳ thi | Run thi | Chênh lệch |
| --- | --- | --- | --- | --- | --- |
| v3 | -0.076 | 24686 | -0.155 | 24 | 0.079 |

## Mười ô trễ nhất so với native

| Đèn | Hướng vào | Xe (ứng viên) | Trễ trung vị ứng viên (s) | Trễ trung vị native (s) |
| --- | --- | --- | --- | --- |
| 411926052 | 654858167#1 | 4729 | 8.000 | 1.000 |
| GS_3257259160 | 1179966753#5 | 1544 | 17.000 | 3.000 |
| cluster_12715785163_2664205599 | 749986989 | 7981 | 16.000 | 3.000 |
| 411925946 | 326849845 | 3908 | 15.000 | 3.000 |
| 411926419 | 747226804#9 | 391 | 19.000 | 3.900 |
| 411925946 | -1162554504#0 | 469 | 12.000 | 3.000 |
| 411926496 | 1184372243 | 211 | 12.000 | 4.000 |
| 3474054214 | 1218900523 | 202 | 7.800 | 3.000 |
| 411925926 | 694973742#5 | 1080 | 10.000 | 4.000 |
| 411926554 | 326849846#1 | 568 | 5.000 | 2.000 |
