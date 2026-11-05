# Kỳ thi thế hệ 1: v1 thăng cấp

Ứng viên `v1`, model hiện tại `native`, 48 run thi. Sinh bởi `intellilight_spark_jobs.analytics` (D-041).

## Bốn điều kiện

| # | Điều kiện | Giá trị | Ngưỡng | Kết quả |
| --- | --- | --- | --- | --- |
| 1 | Chờ ít hơn: cận trên CI 95 % của trung bình d | -0.094 | < 0 | đạt |
| 2 | Tỷ lệ đến đích giảm (điểm %) | 0.000 | ≤ 2.0 | đạt |
| 3 | Teleport ứng viên / hiện tại | 3 / 17 | ≤ 22.0 | đạt |
| 4 | Ô (đèn × hướng vào, ≥ 200 xe) trễ trung vị > 1.2 × native và hơn native quá 5 giây (D-048) | 9 | ≤ 10 % số ô được chấm | đạt |

## So sánh ghép cặp (log tỷ lệ thời gian chờ, D-023)

| Chính sách | So với | Mức | Cặp | Trung bình d | CI 95 % | Thay đổi |
| --- | --- | --- | --- | --- | --- | --- |
| candidate | current | all | 24 | -0.125 | [-0.158, -0.094] | -11.7 % |
| candidate | current | low | 8 | 0.162 | [0.128, 0.198] | +17.6 % |
| candidate | current | mid | 8 | -0.035 | [-0.086, 0.008] | -3.4 % |
| candidate | current | high | 8 | -0.502 | [-0.583, -0.429] | -39.5 % |
| candidate | native | all | 24 | -0.125 | [-0.158, -0.094] | -11.7 % |
| candidate | native | low | 8 | 0.162 | [0.128, 0.198] | +17.6 % |
| candidate | native | mid | 8 | -0.035 | [-0.086, 0.008] | -3.4 % |
| candidate | native | high | 8 | -0.502 | [-0.583, -0.429] | -39.5 % |

## KPI trung bình theo vai trò và mức lưu lượng

| Vai trò | Mức | Run | W (s) | đi (s) | đi p95 (s) | đến đích | teleport | queue_ratio | return |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| candidate | low | 8 | 40.920 | 159.311 | 289.964 | 1.000 | 0.000 | 0.002 | -0.045 |
| candidate | mid | 8 | 45.851 | 169.729 | 321.626 | 1.000 | 0.000 | 0.005 | -0.098 |
| candidate | high | 8 | 74.257 | 214.805 | 511.566 | 1.000 | 0.375 | 0.011 | -0.316 |
| native | low | 8 | 34.803 | 149.929 | 272.792 | 1.000 | 0.125 | 0.002 | -0.040 |
| native | mid | 8 | 47.649 | 171.359 | 343.633 | 1.000 | 0.000 | 0.005 | -0.121 |
| native | high | 8 | 123.613 | 278.495 | 891.855 | 1.000 | 2.000 | 0.016 | -0.541 |

## FQE trên log Live so với kỳ thi (D-024)

Chưa có bài học Live trước thế hệ 1: không có FQE. Return có chiết khấu của v1 trong kỳ thi: -0.153 (24 run).

## Mười ô trễ nhất so với native

| Đèn | Hướng vào | Xe (ứng viên) | Trễ trung vị ứng viên (s) | Trễ trung vị native (s) |
| --- | --- | --- | --- | --- |
| GS_3257259160 | 1179966753#5 | 1544 | 17.000 | 3.000 |
| 411925946 | 326849845 | 3908 | 16.000 | 3.000 |
| cluster_12715785163_2664205599 | 749986989 | 7981 | 14.000 | 3.000 |
| 411926419 | 747226804#9 | 391 | 17.000 | 3.900 |
| 411926052 | 654858167#1 | 4727 | 4.000 | 1.000 |
| 411926496 | 1184372243 | 211 | 16.000 | 4.000 |
| 411925946 | -1162554504#0 | 469 | 11.000 | 3.000 |
| 411925926 | 694973742#5 | 1080 | 10.000 | 4.000 |
| 411926137 | -319309752#0 | 1280 | 7.000 | 3.000 |
| 411926496 | -658328100#0 | 563 | 7.000 | 3.000 |
