# Mốc 13: chạy thử công cụ đo trên kind (28/10/2026)

Chạy thử trọn vòng trước buổi EKS, image `1a7ed59`, bản đồ `dbp`, Live tạm dừng để đỡ RAM. Số ở đây chỉ để kiểm công cụ, không phải kết quả thí nghiệm: kind có 2 worker cố định trên một laptop.

| Bước | Kết quả |
| --- | --- |
| Thế hệ 0 (12 run) | 168 giây (`g0.json`) |
| E1, E4, E5b (`make e1`, 12 run, 4/2/1 worker) | 1 worker 179 giây, 2 worker 99 giây, 4 worker 61 giây (S(4) = 2,9). E5b: 12/12 run xong, 12/12 run có dữ liệu giống hệt từng byte. Số E4 không có nghĩa trên kind (node không bật từ 0) |
| Thế hệ 1 | 581 giây; v1 qua cổng D-048 và được thăng cấp trên cụm, bước thu thập của thế hệ 1 chạy bằng v1 + ε (`g1.json`) |
| Tập kiểm tra cuối (`make final-test G=1`) | 204 giây; v1 chờ ít hơn native 10,9 % [−13,8; −7,9] trên 24 kịch bản seed 2001–2008; mức `high` −38,8 %, mức `low` +19,6 % (`final_test/`) |
| E3 (`make e3`, 1 và 2 executor, 50 % và 100 %) | 12–15 giây mỗi lần: 12 run quá ít để thấy lợi của executor |
| E2 (`make e2`, HPA tắt, 100–5.000 đèn) | Một bản sao, 0 lỗi, p95 2,2–3,4 ms tới 1.000 request mỗi giây |
| Biểu đồ (`make plots`) | `charts/` |

Hai lỗi tìm thấy và đã sửa: xóa node `batch` duy nhất của kind làm lần E5b chờ mãi vì kind không có autoscaler (giờ script khởi động lại container của node); câu E4 trong `summary.md` in "–" khi thiếu số đo.

Hai điều chỉnh cho buổi EKS: E2 mặc định lên 20.000 đèn vì một bản sao chưa bão hòa ở 5.000 đèn; E3 trên 64 run của thế hệ 0 có thể vẫn nhỏ, nên xem thời gian thật ở buổi 1 trước khi chọn thế hệ cho E3.
