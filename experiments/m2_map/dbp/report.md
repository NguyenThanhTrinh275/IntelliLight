# Kiểm tra bản đồ `dbp` (mốc 2)

Sinh bằng `make map-check`; không sửa tay.

## Kết luận

- Run native mức `high`: **đạt**. 8/8 run có teleport dưới 1% số xe được sinh ra (tính cả giai đoạn xả).
- Detector làn vào dưới 50 m: **7** trên 245 làn, mỗi làn có lý do ở bảng dưới.

## Bản đồ

- 56 đèn; số pha xanh: 1 pha: 8 đèn, 2 pha: 46 đèn, 3 pha: 2 đèn. 48 đèn do model điều khiển.
- 245 làn vào, 248 làn ra; 427 detector (dùng chung khi trùng đoạn phủ).

## Phân bố chiều dài detector

| Khoảng | Làn vào | Làn ra |
| --- | --- | --- |
| [0, 15) m | 1 | 4 |
| [15, 50) m | 6 | 5 |
| [50, 100) m | 6 | 8 |
| [100, 150) m | 79 | 90 |
| = 150 m | 153 | 141 |

Lý do chuỗi làn vào dừng: `max_length` 161, `light` 70, `no_straight` 4, `network_edge` 8, `loop` 2.

## Làn vào có detector dưới 50 m

| Đèn | Làn | Dài làn (m) | Detector (m) | Lý do |
| --- | --- | --- | --- | --- |
| `joinedS_14118646220_cluster_12181641731_12920957278_12920957281` | `1157160322#0_0` | 0.1 | 48.9 | vòng xoay: chuỗi làn quay về chính nó |
| `12181658672` | `1225422630#0_0` | 0.2 | 25.6 | gặp nút có đèn khác ngay phía trước; đèn một pha xanh, luôn chạy native, không vào state và reward (D-005) |
| `12181658672` | `1225422630#0_1` | 0.2 | 25.6 | gặp nút có đèn khác ngay phía trước; đèn một pha xanh, luôn chạy native, không vào state và reward (D-005) |
| `12181658672` | `1225422630#0_2` | 0.2 | 25.6 | gặp nút có đèn khác ngay phía trước; đèn một pha xanh, luôn chạy native, không vào state và reward (D-005) |
| `12181658674` | `193092895#0_0` | 1.0 | 1.0 | chỗ nhập làn không có kết nối đi thẳng (D-019); đèn một pha xanh, luôn chạy native, không vào state và reward (D-005) |
| `12181658670` | `302854713#0_0` | 0.8 | 25.1 | gặp nút có đèn khác ngay phía trước; đèn một pha xanh, luôn chạy native, không vào state và reward (D-005) |
| `12181658670` | `302854713#0_1` | 0.8 | 25.1 | gặp nút có đèn khác ngay phía trước; đèn một pha xanh, luôn chạy native, không vào state và reward (D-005) |

## Run native mức `high`

| Kịch bản | Xe sinh ra | Đến đích | Teleport | Tỷ lệ | jam / yield / wrongLane | Chờ TB W (s) | Mạng trống lúc (s) | Thời gian thật (s) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `dbp-high-hcm-r1001` | 3481 | 3481 | 0 | 0.00% | 0 / 0 / 0 | 86 | 4796 | 6 |
| `dbp-high-hcm-r1002` | 3481 | 3481 | 1 | 0.03% | 0 / 1 / 0 | 119 | 4983 | 7 |
| `dbp-high-hcm-r1003` | 3481 | 3481 | 5 | 0.14% | 1 / 3 / 1 | 147 | 5171 | 8 |
| `dbp-high-hcm-r1004` | 3481 | 3481 | 0 | 0.00% | 0 / 0 / 0 | 90 | 4908 | 6 |
| `dbp-high-hcm-r1005` | 3481 | 3481 | 2 | 0.06% | 2 / 0 / 0 | 101 | 4897 | 6 |
| `dbp-high-hcm-r1006` | 3481 | 3481 | 3 | 0.09% | 0 / 3 / 0 | 88 | 4860 | 6 |
| `dbp-high-hcm-r1007` | 3481 | 3481 | 1 | 0.03% | 1 / 0 / 0 | 130 | 5134 | 8 |
| `dbp-high-hcm-r1008` | 3481 | 3481 | 4 | 0.11% | 3 / 1 / 0 | 130 | 5156 | 7 |

Nút có nhiều teleport nhất (cộng mọi run): `411918581` 6, `5778360123` 2, `5778300406` 2, `411926212` 2, `10727644824` 1, `411926415` 1, `411924053` 1.

W = `waitingTime` + `departDelay` của mọi xe được sinh ra, kể cả xe chưa đến đích (D-018). Run kéo dài tối đa 5400 giây; xe chỉ xuất phát trong [0, 4500).
