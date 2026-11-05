# E8b trên `dbp`: học từ log phục vụ khi lệch phân phối

Sinh bởi `intellilight_spark_jobs.e8b` (D-032, D-046); 160 run thi. Ba ứng viên học từ cùng thế hệ, cùng siêu tham số và seed; chúng không bao giờ được thăng cấp. Thay đổi thời gian chờ là exp(trung bình d) − 1 với CI 95 % bootstrap phân tầng (D-023); âm là chờ ít hơn.

## Thời gian chờ so với v_g và native

| Chính sách | so với v_g, `shifted` | so với v_g, thường | so với native, `shifted` | so với native, thường |
| --- | --- | --- | --- | --- |
| (a) chỉ mô phỏng | -0.6 % [-2.6; +1.6] | +10.9 % [+2.9; +23.0] | -5.1 % [-8.8; -1.4] | -2.1 % [-10.6; +10.5] |
| (b) mô phỏng + thành phố | +2.6 % [+0.2; +5.6] | +9.9 % [+3.3; +16.6] | -2.0 % [-5.9; +1.5] | -3.0 % [-8.5; +2.0] |
| (c) chỉ thành phố | +0.1 % [-2.4; +2.2] | -2.6 % [-3.9; -1.2] | -4.5 % [-9.5; +0.1] | -14.0 % [-16.8; -11.4] |
| v_g = v1 | – | – | -4.5 % [-8.7; -0.4] | -11.7 % [-14.6; -9.0] |

## FQE trên log Live của thành phố so với kỳ thi

Hạng 1 là giá trị cao nhất (reward âm: chờ ít nhất). Return kỳ thi là trung bình `discounted_return` trên 8 kịch bản `shifted`.

| Ứng viên | FQE | Bài học Live | Hạng FQE | Return kỳ thi | Hạng kỳ thi |
| --- | --- | --- | --- | --- | --- |
| (a) chỉ mô phỏng | -0.120 | 184856 | 3 | -0.092 | 1 |
| (b) mô phỏng + thành phố | -0.115 | 184856 | 1 | -0.097 | 3 |
| (c) chỉ thành phố | -0.116 | 184856 | 2 | -0.092 | 2 |

FQE xếp hạng **khác** kỳ thi (1/3 ứng viên cùng hạng).
