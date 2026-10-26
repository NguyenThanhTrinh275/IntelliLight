# Mốc 8: cùng vòng lặp trên kind + Argo

Bản đồ `dbp`, 26/10/2026 (giờ máy UTC 25/10 17:26–17:38). Cụm kind `intellilight` trên một laptop 20 CPU logic, 15 GB RAM: control plane, node `system`, node `batch` có taint như pool Spot; Kubernetes 1.36.4, Argo Workflows 4.1.6, Spark Operator 2.2.1, MinIO RELEASE.2025-07-23, Postgres 17.6. Image `87aed75-dirty`: `sim-worker` 1,37 GB, `trainer` 1,8 GB, `spark-jobs` 2,11 GB. Quyết định: D-042.

```bash
make local-up        # build 3 image, dựng cụm, nạp image
make gen G=0         # thế hệ 0
make gen G=1         # thế hệ 1
```

## Xong khi: `make gen G=1` chạy cùng vòng lặp trên kind + Argo

**Đạt.** Workflow `generation-x65cc` (thế hệ 1) chạy trọn 9 bước trong 378 giây, sau `generation-58j9p` (thế hệ 0) 105 giây. Kết quả trùng với `make loop` của mốc 7 trên cùng 12 run thu thập và 48 run thi:

| Đại lượng | kind + Argo | `make loop` (mốc 7) |
| --- | --- | --- |
| Bài học thế hệ 0 (`gold.transitions`) | 159.170, giống từng dòng ở mọi cột | 159.170 |
| `models/v1/model.npz` | giống từng bit; `metadata.json` giống hệt | |
| `promotion_decision` thế hệ 1 | giống hệt: **v1 không thăng cấp** (CI trên −0,094; teleport 3 / 17; 51 ô xấu) | như cột trái |
| `policy_compare`, `generation_summary` | giống hệt | |
| `run_kpi` (48 dòng), `node_delay` (262 dòng) | giống hệt, trừ `discounted_return` và `mean_delay_s` lệch tương đối ≤ 2,5·10⁻¹⁵ | |

Hai cột lệch là trung bình số thực do Spark cộng theo thứ tự phân vùng khác (2 executor thay vì `local[*]`); không quyết định nào đổi.

## Thời gian từng bước (Argo)

| Thế hệ | Bước | Giây | Ghi chú |
| --- | --- | --- | --- |
| 0 | `static` | 4 | Scenario Builder: `static/dbp/` |
| 0 | `plan-collect` | 5 | 12 run, ra `count` = 12 |
| 0 | `collect` | 37 | Indexed Job 12 pod song song |
| 0 | `etl` | 28 | `SparkApplication`, driver trên `system`, 2 executor trên `batch` |
| 1 | `static` | 4 | |
| 1 | `train` | 5 | giữ v1 đã học (`--keep-existing`); lần học thật: 125,7 giây Discrete CQL 50.000 bước, bước Argo 131 giây (mốc 7 trên laptop: 167 giây) |
| 1 | `plan-exam` | 50 | 48 run, dựng 24 kịch bản thi |
| 1 | `exam` | 88 | Indexed Job 48 pod, 12 song song |
| 1 | `analytics` | 73 | `run_kpi`, `node_delay`, `policy_compare`, `promotion_decision`, `generation_summary` |
| 1 | `promote` | 5 | v1 bị từ chối; `current.json` không đổi |
| 1 | `plan-collect` | 15 | chưa có model current nên 6 cặp native/random, seed 101–106 (D-042) |
| 1 | `collect` | 38 | 12 pod |
| 1 | `etl` | 33 | 159.508 bài học của 12 run thu thập thế hệ 1 |

## Kiểm thêm

- **SUMO trong image giống bản apt:** chạy cùng 2 run (`dbp-low-hcm-r1`, native và random) bằng image và trên laptop: `static/`, `scenarios/` giống từng byte, cả 5 bảng bronze giống từng dòng trừ các cột thời gian thật (`sim_speed`, `pod`, `started_at`, `finished_at`).
- **Chạy lại an toàn:** thế hệ 0 đã chạy `collect` hai lần trên cùng lake (lần đầu dừng ở `etl`); lần sau ghi đè đúng thư mục run, bài học vẫn giống hệt `make loop`. Thế hệ 1 chạy lại sau khi `train` lỗi giữ nguyên v1 đã học.
- **Test e2e** (`tests/e2e`, qua `infra/local/with-lake.sh`): thế hệ 0 và 1 đều đạt (mọi run có `_SUCCESS` ở 5 bảng, bài học chỉ từ run thu thập, lượt thu thập khớp model current).
- **Postgres:** `models` có v1 trạng thái `rejected`; `promotions` rỗng. Test SQL của registry đạt trên Postgres của cụm.
- **Quay lui:** `make rollback V=v1` bị từ chối đúng ("v1 was never current"), không đổi bucket. Quay lui thành công cần ít nhất hai lần thăng cấp; đã kiểm bằng unit test và test SQL trên Postgres thật.

## Lỗi gặp khi chạy và cách sửa

| Lần chạy | Lỗi | Nguyên nhân | Sửa |
| --- | --- | --- | --- |
| Thế hệ 0, lần 1 | `etl`: `Class org.apache.hadoop.fs.s3a.S3AFileSystem not found` | `ADD` từ URL tạo jar quyền 600 của root; Spark chạy bằng uid 185 | chép jar bằng `install -m 0644` |
| Thế hệ 1, lần 1 | `train` xong (mã thoát 0) nhưng node `Error` | executor Argo báo kết quả bằng service account của bước (`trainer`), account này không được tạo `workflowtaskresults` | Role `argo-executor` cho `workflow` và `trainer`; test chart kiểm mọi account mà template dùng |

## Giới hạn

- Một laptop: node `system` và `batch` chung CPU và RAM, nên thời gian từng bước không phải số đo mở rộng; E1, E3, E4 đo trên EKS.
- MinIO lấy từ kho `bitnamilegacy` đã đóng băng, chỉ dùng trên laptop; nếu kho bị xóa thì build MinIO từ mã nguồn.
- Trên EKS, s3a cần lấy quyền từ EKS Pod Identity; `aws-java-sdk-bundle` 1.12.262 đi kèm Hadoop 3.3.4 cần kiểm ở mốc 10 (Quyết định còn mở).
