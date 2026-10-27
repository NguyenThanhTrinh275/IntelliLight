# Mốc 11 trên kind: log Live vào vòng học, Web và ghi đè

Bản đồ `dbp`, 27/10/2026, image `d4e10bf` (Web `d4e10bf-web1`, Backend `d4e10bf-be1` sau hai bản sửa). Quyết định: D-046. Tệp số liệu: `g0.json`…`g3.json` (thời gian từng bước), `live_lessons.json`, báo cáo kỳ thi thế hệ 3 `report.md`.

## Xong khi: một thế hệ có `transitions` từ live, và báo cáo đặt FQE cạnh kỳ thi

**Đạt.**

| Thế hệ | Workflow | Ghi chú |
| --- | --- | --- |
| 0 | 194 giây | thu thập 12 run, `etl` |
| 1 | 553 giây | v1 (không thăng cấp, 51 ô trễ); Live ghim v1 từ đây |
| 2 | 502 giây | `etl` lấy 2 vòng Live của v1 (`g0-live-000`, `g0-live-001`) |
| 3 | 528 giây | `fqe` của v3 chạy 92 giây trên log Live của thế hệ 2 |

`gold/transitions/generation=2`: **24.686 bài học `live`** cộng 160.031 bài học `sim`; `gold/live_rounds/generation=2/rounds.json` ghi đúng hai vòng đó, thế hệ 3 không lấy lại vòng nào.

| Ứng viên | FQE trên log Live | Bài học Live | Return có chiết khấu trong kỳ thi | Run thi | Chênh lệch |
| --- | --- | --- | --- | --- | --- |
| v3 | −0,076 | 24.686 | −0,155 | 24 | +0,079 |

FQE lạc quan hơn kỳ thi khoảng 0,08 đơn vị reward. Hai vòng Live chỉ là một phần nhỏ của các mức lưu lượng mà kỳ thi phủ (24 kịch bản), nên con số này là tham khảo, không thay kỳ thi (D-024). v3 chờ ít hơn native 12,4 % (CI 95 % [−17,3 %; −8,4 %]; mức `high` −37,2 %, mức `low` +15,1 %) nhưng không thăng cấp, như v1 ở mốc 7.

## Web trên cụm

- Màn Live (`live-zoomed.jpg`): bản đồ `dbp` trên nền OpenStreetMap, 48 đèn CLOUD do v1 điều khiển và 8 đèn một pha native. Trước khi có v1, cả 56 đèn hiện native (đã sửa: lúc đầu đèn nối được Policy Service nhưng nhận `NATIVE` vẫn bị tô CLOUD).
- Màn Thế hệ (`generations.jpg`): bảng kỳ thi do bước `sync` đưa vào Postgres, các bước của từng workflow.

Ghi đè qua Backend trên đèn `3474054214` (`live-override.jpg`):

| Giờ UTC | Sự kiện |
| --- | --- |
| 02:26:36 | Tạo ghi đè 10 phút; không có mật khẩu thì 401 |
| 02:26:41 | Policy Service trả `NATIVE` nguồn `override` |
| 02:26:52 | Đèn chuyển sang chương trình native tại biên pha xanh |
| 02:27:30 | Gỡ ghi đè; đèn về `rl` do model điều khiển |

Demo chịu lỗi qua `POST /api/serving`: tắt Policy Service lúc 03:10:20, mọi đèn của model vào FALLBACK sau 9 giây; bật lại lúc 03:10:44, cả 48 đèn về CLOUD và `rl` sau 37 giây (gồm khởi động pod). Lệnh tắt lúc đầu trả 500 vì API server bỏ `replicas: 0` khỏi JSON; đã sửa và kiểm lại trên cụm.

## E8b (`make e8b`, trên máy, lake `data-e8b/`)

Báo cáo đầy đủ: [`experiments/e8b/dbp/report.md`](../../e8b/dbp/report.md). Thành phố gồm 16 vòng Live `shifted` (8 native, 8 của v1 ở k = 4), 184.856 bài học `live`; kỳ thi 160 run.

- Trên `shifted`, không ứng viên nào chờ ít hơn v1: (a) −0,6 % [−2,6; +1,6], (b) +2,6 % [+0,2; +5,6], (c) +0,1 % [−2,4; +2,2].
- Trên 24 kịch bản thường, (c) chỉ học log thành phố chờ ít hơn v1 2,6 % [−3,9; −1,2] và ít hơn native 14,0 %; (a) và (b) tệ hơn v1 khoảng 10 %.
- FQE và kỳ thi xếp ba ứng viên khác nhau, nhưng cả ba cách nhau dưới 0,005 ở cả hai thang trên 8 run `shifted`: thứ hạng không phân biệt được ứng viên.
