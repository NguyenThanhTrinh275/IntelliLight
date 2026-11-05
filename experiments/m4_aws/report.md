# Kiểm tra tài khoản AWS (mốc 4)

Sinh bằng `make aws-check`; không sửa tay. Chỉ đọc, không tạo tài nguyên (dry-run).

- Thời điểm: 2026-10-20 14:00 UTC; region `us-east-1`.
- Kết luận: **đạt**. Chạy thử một cụm EKS thật bằng `infra/terraform/smoke` mới chắc chắn hoàn toàn.

| Kiểm tra | Kết quả | Chi tiết |
| --- | --- | --- |
| Đăng nhập AWS | đạt | tài khoản ********6176 |
| Gói tài khoản | đạt | PAID (ACTIVE), tín dụng còn 169.35 USD |
| Hạn mức vCPU on-demand | đạt | 16 vCPU, cần 12 |
| Hạn mức vCPU Spot | đạt | 32 vCPU, cần 32 |
| Có loại máy t3.large | đạt | use1-az1, use1-az2, use1-az4, use1-az5, use1-az6 |
| Có loại máy c6i.large | đạt | use1-az1, use1-az2, use1-az4, use1-az5, use1-az6 |
| Có loại máy c6i.2xlarge | đạt | use1-az1, use1-az2, use1-az4, use1-az5, use1-az6 |
| Có loại máy c6a.2xlarge | đạt | use1-az1, use1-az2, use1-az4, use1-az5, use1-az6 |
| Có loại máy c5.2xlarge | đạt | use1-az1, use1-az2, use1-az4, use1-az5, use1-az6 |
| Chạy thử t3.large on-demand | đạt | AWS chấp nhận yêu cầu (dry-run) |
| Chạy thử c6i.large on-demand | đạt | AWS chấp nhận yêu cầu (dry-run) |
| Chạy thử c6i.2xlarge Spot | đạt | AWS chấp nhận yêu cầu (dry-run) |
| Chạy thử c6a.2xlarge Spot | đạt | AWS chấp nhận yêu cầu (dry-run) |
| Chạy thử c5.2xlarge Spot | đạt | AWS chấp nhận yêu cầu (dry-run) |
| Quyền EKS | đạt | gọi được eks:ListClusters |
| AWS Budgets | đạt | My Monthly Cost Budget |

## Giá Spot thấp nhất lúc kiểm

| Loại máy | USD mỗi giờ |
| --- | --- |
| `c5.2xlarge` | 0.1355 |
| `c6a.2xlarge` | 0.1488 |
| `c6i.2xlarge` | 0.1534 |
