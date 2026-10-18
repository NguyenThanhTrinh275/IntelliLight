# Kiểm tra bản đồ `dbp` (mốc 2)

Sinh bằng `make map-check`; không sửa tay.

## Kết luận

- Run native mức `high`: **đạt**. 8/8 run có teleport dưới 1% số xe được sinh ra (tính cả giai đoạn xả).
- Detector làn vào dưới 50 m: **8** trên 245 làn, mỗi làn có lý do ở bảng dưới.

## Bản đồ

- 56 đèn; số pha xanh: 1 pha: 8 đèn, 2 pha: 46 đèn, 3 pha: 2 đèn. 48 đèn do model điều khiển.
- 245 làn vào, 248 làn ra; 404 detector (dùng chung khi trùng đoạn phủ).

## Phân bố chiều dài detector

| Khoảng | Làn vào | Làn ra |
| --- | --- | --- |
| [0, 15) m | 7 | 7 |
| [15, 50) m | 1 | 3 |
| [50, 100) m | 5 | 7 |
| [100, 150) m | 100 | 99 |
| = 150 m | 132 | 132 |

Lý do chuỗi làn vào dừng: `max_length` 132, `light` 93, `no_straight` 7, `network_edge` 11, `loop` 2.

## Làn vào có detector dưới 50 m

| Đèn | Làn | Dài làn (m) | Detector (m) | Lý do |
| --- | --- | --- | --- | --- |
| `joinedS_14118646220_cluster_12181641731_12920957278_12920957281` | `-1391882256_0` | 20.6 | 35.4 | vòng xoay: chuỗi làn quay về chính nó |
| `joinedS_14118646220_cluster_12181641731_12920957278_12920957281` | `1157160322#0_0` | 0.1 | 14.9 | vòng xoay: chuỗi làn quay về chính nó |
| `12181658672` | `1225422630#0_0` | 0.2 | 2.2 | gặp nút có đèn khác ngay phía trước; đèn một pha xanh, luôn chạy native, không vào state và reward (D-005) |
| `12181658672` | `1225422630#0_1` | 0.2 | 2.2 | gặp nút có đèn khác ngay phía trước; đèn một pha xanh, luôn chạy native, không vào state và reward (D-005) |
| `12181658672` | `1225422630#0_2` | 0.2 | 2.2 | gặp nút có đèn khác ngay phía trước; đèn một pha xanh, luôn chạy native, không vào state và reward (D-005) |
| `12181658674` | `193092895#0_0` | 1.0 | 1.0 | chỗ nhập làn không có kết nối đi thẳng (D-019); đèn một pha xanh, luôn chạy native, không vào state và reward (D-005) |
| `12181658670` | `302854713#0_0` | 0.8 | 1.0 | gặp nút có đèn khác ngay phía trước; đèn một pha xanh, luôn chạy native, không vào state và reward (D-005) |
| `12181658670` | `302854713#0_1` | 0.8 | 1.0 | gặp nút có đèn khác ngay phía trước; đèn một pha xanh, luôn chạy native, không vào state và reward (D-005) |

## Run native mức `high`

| Kịch bản | Xe sinh ra | Đến đích | Teleport | Tỷ lệ | jam / yield / wrongLane | Chờ TB W (s) | Mạng trống lúc (s) | Thời gian thật (s) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `dbp-high-hcm-r1001` | 3481 | 3481 | 0 | 0.00% | 0 / 0 / 0 | 65 | 4838 | 3 |
| `dbp-high-hcm-r1002` | 3481 | 3481 | 0 | 0.00% | 0 / 0 / 0 | 81 | 4802 | 3 |
| `dbp-high-hcm-r1003` | 3481 | 3481 | 2 | 0.06% | 1 / 1 / 0 | 122 | 5076 | 4 |
| `dbp-high-hcm-r1004` | 3481 | 3481 | 2 | 0.06% | 0 / 1 / 0 | 68 | 4784 | 3 |
| `dbp-high-hcm-r1005` | 3481 | 3481 | 0 | 0.00% | 0 / 0 / 0 | 85 | 4788 | 3 |
| `dbp-high-hcm-r1006` | 3481 | 3481 | 2 | 0.06% | 0 / 2 / 0 | 84 | 4850 | 3 |
| `dbp-high-hcm-r1007` | 3481 | 3481 | 0 | 0.00% | 0 / 0 / 0 | 102 | 5138 | 4 |
| `dbp-high-hcm-r1008` | 3481 | 3481 | 2 | 0.06% | 1 / 1 / 0 | 115 | 5067 | 4 |

Nút có nhiều teleport nhất (cộng mọi run): `5778300406` 3, `411918581` 2, `411925926` 1, `411926415` 1.

W = `waitingTime` + `departDelay` của mọi xe được sinh ra, kể cả xe chưa đến đích (D-018). Run kéo dài tối đa 5400 giây; xe chỉ xuất phát trong [0, 4500).
