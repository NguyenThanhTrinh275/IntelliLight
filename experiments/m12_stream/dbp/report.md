# Mốc 12 trên kind: phát lại `g0-collect-011` qua đường streaming

Sinh bởi `infra/local/m12_stream.py` (D-033, D-047). Phát lại ×10 từ giây 900 thành vùng `r0`, cùng lúc Live chạy; Spark Streaming cửa sổ 60 giây, watermark 30 giây.

## Xong khi

- Cảnh báo của luồng: **2**; tính lô từ bronze bằng core: **2**; trùng khớp.
- Ghi đè tự động cho đèn phát lại: 2, đúng từng đèn có cảnh báo; ghi đè của đèn live không có cảnh báo live: 0; đèn live đang ở chế độ override: 0.

| Đèn (vùng r0) | Phút mô phỏng của cửa sổ thứ ba | Ghi đè đến giây |
| --- | --- | --- |
| `r0-411925942` | 61 | 4320 |
| `r0-411926212` | 44 | 3300 |

## Cửa sổ và độ trễ

- Cửa sổ của luồng 4144, của tính lô 4144, chung 4144; chênh lệch mức ùn tắc lớn nhất 2.8e-17.
- Màu: xanh 3737, vàng 372, đỏ 35.
- Từ lúc sự kiện chốt cửa sổ được gửi đến lúc dòng vào Postgres: p50 21.2 giây, p95 30.6 giây (micro-batch 10 giây).
- Kafka sẵn sàng sau 1.8 giây, Spark Streaming chạy sau 6.9 giây, cửa sổ live đầu tiên sau 0.1 giây.
- Giết driver Spark lúc 2026-10-27T10:52:31+00:00 giữa lần phát lại: chạy lại sau 30.1 giây, đọc tiếp từ checkpoint; cảnh báo vẫn khớp tính lô, không mất, không trùng.
