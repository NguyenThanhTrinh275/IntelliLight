# Mốc 10: lên AWS (cột mốc 2)

Sinh bằng `infra/aws/report.py`; không sửa tay. Bản đồ `dbp`, 26/10/2026, image `8344753`, region `us-east-1`. Quyết định: D-045.

## Xong khi: một thế hệ 16 run trên EKS, pool `batch` tự tăng rồi về 0, `make aws-down` xuất số liệu và xóa sạch

**Đạt.**

## Thế hệ 0 trên EKS: 16 run thu thập rồi `etl`

Workflow `generation-hgs4b` Succeeded trong 358 giây.

| Bước | Giây |
| --- | --- |
| static | 70 |
| plan-collect | 27 |
| collect | 93 |
| etl | 123 |

## Node theo pool (Prometheus, `kube_node_labels`)

| Pool | Nhiều nhất | Node đầu tiên lên | Về 0 | Node-giờ |
| --- | --- | --- | --- | --- |
| `system` | 3 node | 15:17:56 | – | 1,28 |
| `batch` | 3 node | 15:33:26 | 15:43:26 | 0,33 |
| `serving` | 0 node | – | – | 0,00 |

Số liệu của buổi (15:00:26–15:43:36 UTC) nằm ở `reports/sessions/` và cùng đường dẫn trong lake.

## Dựng và gỡ cụm

| Lệnh | Giây |
| --- | --- |
| `make aws-up` | 1944 |
| `make aws-down` | 1096 |

## Tài nguyên sót sau `make aws-down`

Không còn EKS, EC2, load balancer, volume EBS, security group, VPC hay ENI nào mang tag của cụm.
