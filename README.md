# IntelliLight

IntelliLight là monorepo cho điều khiển giao thông, với module RL mô phỏng bằng **Shared DQN của Stable-Baselines3** và các phần dành cho API, frontend, pipeline dữ liệu, deploy/monitoring. Runner hiện tại dùng `TrafficWorld` tự triển khai trên SUMO qua `libsumo`/TraCI; SUMO-RL là extra cho thử nghiệm cũ.

Một phiên SUMO chạy cả bản đồ. Một mạng DQN dùng chung trọng số và replay buffer, nhận observation riêng từng đèn, rồi chọn `KEEP` hoặc `NEXT`. Trên scenario Điện Biên Phủ hiện có 56 đèn: 48 đèn được DQN điều khiển, 8 đèn có dưới hai pha xanh giữ chương trình gốc.

## Trạng thái và hướng mở rộng

| Phần | Trạng thái ngày 06/10/2026 |
|---|---|
| Catalog từ network, route cache, train/evaluate/view/audit/benchmark/plot | Đã có CLI và code trong repository |
| Package RL riêng, uv workspace và thư mục API/web/data/infra | Đã sắp xếp; các ứng dụng ngoài RL mới có README định hướng |
| Observation `4 × P_max + 3`, hai action KEEP/NEXT, checkpoint, báo cáo | Đã có; model lưu hiện tại nhận 15 giá trị |
| Contract dữ liệu theo danh sách pha/làn, schema và ví dụ | Đã đặc tả trong `docs/`; chưa được runner phát ra |
| Adapter theo model, model registry/router, nhiều model khác shape trong một run | Thiết kế cần triển khai |
| API, Web UI, Kafka/Spark, container và thiết bị đèn thực tế | Chưa triển khai |

**Số nhánh đường không quyết định số pha xanh.** Ngã tư có thể có 2, 3 hoặc 4 pha xanh tùy chương trình đèn. Với encoder hiện tại, map có tối đa 3 pha xanh tạo input 15; tối đa 4 pha tạo input 19; tối đa 6 pha tạo input 27. Mỗi model MLP đã train có kích thước input cố định.

Thiết kế mở rộng dùng hai lớp:

1. **Dữ liệu chuẩn cho hạ tầng:** catalog và snapshot có danh sách pha/làn/movement dài tùy số lượng; giữ đủ dữ liệu của mọi nút giao.
2. **Input riêng của model:** observation adapter đọc model profile để tạo vector/tensor đúng shape, thứ tự và cách chuẩn hóa mà model đã học.

Thêm một model mới sẽ bổ sung profile và adapter khi cần, thay vì đổi định dạng dữ liệu của Kafka/API/UI. Nút giao chưa có model tương thích tiếp tục chạy chương trình gốc và báo lý do. Chuẩn dữ liệu nhận được mọi số pha không đồng nghĩa model 15 giá trị có thể điều khiển mọi số pha. Xem [kiến trúc](docs/ArchitectDoc.md) và [contract model](docs/DQN_MODEL_CONTRACT.md).

## Chạy hiện tại

Cần Python 3.12, [uv](https://docs.astral.sh/uv/getting-started/installation/), binary SUMO có `sumo`, `sumo-gui` và `duarouter` trên `PATH`. Package `libsumo` trong môi trường Python không thay thế `duarouter`.

```bash
uv python install 3.12
uv sync --locked
sumo --version
duarouter --version
uv run intellilight-rl audit
uv run intellilight-rl train
```

`audit` kiểm tra/trích catalog và dựng route strict; không phải chứng nhận an toàn chương trình đèn. Root là uv workspace với `package = false`; package `intellilight-rl` được cài editable và cung cấp các lệnh `intellilight-rl`, `intellilight-predict`.

Runner tạo thư mục run riêng trong `outputs/`; ghi đường dẫn ở dòng `[OUTPUT]`. `train` mặc định chạy 30 episodes × 600 giây, quyết định mỗi 5 giây. Tất cả CLI, cách dùng model và điều kiện tương thích nằm trong [hướng dẫn DQN](docs/DQN_GUIDE.md).

Thử trực tiếp mạng đã lưu bằng vector mẫu, không mở SUMO:

```bash
uv run intellilight-predict --model outputs/<run_id>/best_model.zip
```

Thay `<run_id>` bằng thư mục đã train trên máy; model và output không đi kèm bản clone vì được Git bỏ qua. Cấu hình hiện tại ở [packages/rl/configs/shared_dqn.json](packages/rl/configs/shared_dqn.json).

## Tài liệu

| Tài liệu | Nội dung |
|---|---|
| [ArchitectDoc](docs/ArchitectDoc.md) | Kiến trúc hiện tại và thiết kế hạ tầng độc lập với model |
| [ModuleDescribe](docs/ModuleDescribe.md) | Contract catalog/state/decision, đơn vị, kiểm tra dữ liệu và tích hợp BigData |
| [DQN_MODEL_CONTRACT](docs/DQN_MODEL_CONTRACT.md) | Vector 15, công thức tổng quát, model profile, chọn model và adapter |
| [RUNTIME_SPEC](docs/RUNTIME_SPEC.md) | Đồng hồ, KEEP/NEXT, chuyển pha, reward, lifecycle và telemetry hiện tại |
| [DQN_GUIDE](docs/DQN_GUIDE.md) | Cài đặt, train, evaluate, view, dự đoán trực tiếp và đổi map |
| [RESULTS](docs/RESULTS.md) | Bằng chứng train/test hiện có và giới hạn kết quả |
| [ROADMAP](docs/ROADMAP.md) | Các bước triển khai contract và nhiều model, tiêu chí nghiệm thu |
| [TEAM_WORK_PLAN](docs/TEAM_WORK_PLAN.md) | Phân công theo ranh giới module và thứ tự tích hợp |
| [REPOSITORY_STRUCTURE](docs/REPOSITORY_STRUCTURE.md) | Cấu trúc monorepo, dependency, chỗ thêm code và lệnh sau migration |
| [Schema dữ liệu](packages/contracts/schemas/traffic-contract.v1.schema.json) | JSON Schema cho contract mục tiêu, chưa tích hợp vào runtime |
| [Ví dụ contract](packages/contracts/examples/README.md) | Catalog/state 0, 1, 2, 4, 6 pha, profile model và decision minh họa |

## Source và dữ liệu

```text
apps/
  api/                  # FastAPI: quản lý run, model, catalog (chưa triển khai)
  web/                  # React: dashboard (chưa triển khai)
packages/
  rl/                   # Package Python RL đang chạy: source, CLI, config
  contracts/            # Schema và fixture dùng chung cho RL/API/UI/data
services/
  data-pipeline/        # Consumer và job phân tích dữ liệu (chưa triển khai)
infra/
  deploy/               # Cấu hình build/container/deploy (chưa triển khai)
  monitoring/           # Dashboard, scrape và alert (chưa triển khai)
experiments/rl/         # Thử nghiệm SUMO-RL cũ
scenarios/hcm_dien_bien_phu/
outputs/                # Model, cache, log đã sinh; Git bỏ qua
docs/
```

Code RL được import bằng `intellilight_rl`; các lệnh CLI nằm trong package, không cần chỉnh `sys.path`. API/worker tương lai dùng lại package thay vì chép thuật toán. Contract không phụ thuộc Torch/SUMO. React quản lý dependency Node riêng; pipeline Spark có thể dùng môi trường riêng khi cần. Xem [cấu trúc chi tiết và đường dẫn cũ → mới](docs/REPOSITORY_STRUCTURE.md).

Kết quả local hiện tại hoàn tất train nhưng **chưa đạt các kiểm tra cải thiện trên test**; xem [RESULTS](docs/RESULTS.md). Map mới hoặc input cùng shape chưa bảo đảm model tương thích hoặc tổng quát hóa tốt.

Commit source, config, docs, `.python-version`, các `pyproject.toml` và `uv.lock`. `.gitignore` loại môi trường Python, build/cache, `node_modules/`, `.env` và `outputs/`; `.env.example` được phép commit. Model phát hành cần được quản lý như artifact có version/checksum.

## Quy trình quản lý source code

### 1. Quy ước nhánh và nhận việc

- `main`: bản ổn định, dùng để phát hành/demo.
- `dev`: tích hợp các tính năng đã được review.
- `feat/<ma-task>-<mo-ta>`: tính năng mới, ví dụ `feat/12-sumo-collector`.
- `fix/<ma-task>-<mo-ta>`, `docs/<ma-task>-<mo-ta>`, `chore/<ma-task>-<mo-ta>`: sửa lỗi, tài liệu, cấu hình.

Mỗi task có một issue, một người phụ trách và tiêu chí hoàn thành; mỗi nhánh nên giải quyết một task nhỏ. Tạo nhánh công việc từ `dev`, mở pull request (PR) về `dev`. Không commit trực tiếp lên `dev` hoặc `main`.

### 2. Tạo nhánh mới từ `dev` mới nhất

Kiểm tra và commit hoặc cất thay đổi đang làm trước khi chuyển nhánh. Thay tên nhánh ví dụ dưới đây bằng tên task của bạn.

```bash
git status
git switch dev
git pull --ff-only origin dev
git switch -c feat/12-sumo-collector
```

Nếu `--ff-only` báo hai nhánh đã phân kỳ, dừng lại kiểm tra lịch sử với người phụ trách; không reset hoặc force-push để bỏ qua lỗi.

### 3. Làm việc, kiểm thử và commit

Chạy test của module và kiểm tra contract liên quan. Ví dụ một thay đổi tài liệu:

```bash
git status
git diff
git add docs/TEAM_WORK_PLAN.md
git diff --cached
git commit -m "docs: clarify team responsibilities"
```

Với source code, thay đường dẫn sau `git add` bằng các file thuộc task. Viết commit ngắn gọn, thể hiện mục đích, ví dụ `feat: publish traffic snapshots` hoặc `fix: reject stale signal commands`.

### 4. Đồng bộ nhánh công việc bằng rebase

Thực hiện định kỳ và trước khi yêu cầu merge. Đảm bảo thay đổi đã commit; đứng trên nhánh công việc của mình:

```bash
git fetch origin
git rebase origin/dev
```

Rebase đặt các commit của bạn lên đầu phiên bản `dev` mới nhất và có thể đổi mã commit. Chỉ rebase nhánh công việc cá nhân; không rebase `dev`, `main` hoặc nhánh đang được nhiều người cùng phát triển. [Tham khảo Git rebase](https://git-scm.com/docs/git-rebase).

Nếu có conflict:

1. Chạy `git status` để xem file xung đột.
2. Mở file, hiểu thay đổi hai bên và sửa nội dung; xóa các dấu `<<<<<<<`, `=======`, `>>>>>>>`.
3. Chạy `git add <file-da-sua>`, rồi `git rebase --continue`. Lặp lại nếu có conflict ở commit tiếp theo.
4. Chạy lại test sau khi rebase hoàn tất.

Nếu chưa giải quyết được, dùng `git rebase --abort` để quay về trạng thái trước rebase và trao đổi với tác giả phần liên quan. Không dùng `--skip` chỉ để hết lỗi vì có thể bỏ mất thay đổi.

Nếu cần cất tạm công việc chưa commit, dùng `git stash push -u -m "WIP before rebase"` trước rebase và `git stash pop` sau đó. Nếu pop bị conflict, sửa và kiểm tra lại; đây không còn là conflict của rebase.

### 5. Push và mở pull request

Lần đầu đưa nhánh lên GitHub:

```bash
git push -u origin feat/12-sumo-collector
```

Những lần tiếp theo dùng `git push`. Nếu vừa rebase các commit đã push, cần cập nhật lịch sử nhánh cá nhân:

```bash
git push --force-with-lease origin feat/12-sumo-collector
```

Chỉ dùng lệnh này cho nhánh do mình làm một mình. Không dùng `--force` và không force-push `dev`/`main`. Nếu lease bị từ chối, kiểm tra thay đổi mới trên remote với người liên quan trước khi tiếp tục. [Tham khảo Git push](https://git-scm.com/docs/git-push).

Trên GitHub, tạo PR với **base: `dev`**, **compare: nhánh công việc**. Có thể mở Draft PR sớm để trao đổi. Mô tả PR gồm:

- Issue/task và thay đổi chính.
- Cách chạy, test đã thực hiện; ảnh minh họa nếu có UI.
- Thay đổi contract, dependency, cấu hình hoặc database nếu có.

### 6. Review và merge

Ít nhất một thành viên khác review; nếu đổi contract thì cần người sử dụng contract đó review. Sửa góp ý trên cùng nhánh, push lại và chạy lại kiểm tra liên quan.

Chỉ merge khi test/CI liên quan đạt, các trao đổi đã được xử lý và nhánh không xung đột với `dev`. Khi CI chưa được thiết lập, ghi rõ các bước kiểm tra thủ công; khi CI có sẵn thì yêu cầu check thành công trước merge. Dùng **Squash and merge** cho PR công việc vào `dev` để mỗi task tạo một commit dễ theo dõi.

Quản trị repository cần cấu hình bảo vệ `dev` và `main`: yêu cầu PR, review và CI khi đã có; cấm force-push. Đây là quy ước cần thiết lập trên GitHub, không phải cấu hình đã được bật bởi README này.

### 7. Sau khi merge

```bash
git switch dev
git pull --ff-only origin dev
git branch -d feat/12-sumo-collector
git fetch --prune
```

Sau squash merge, `git branch -d` có thể từ chối vì mã commit khác nhau. Chỉ khi đã xác nhận PR merged và không còn thay đổi riêng cần giữ, mới dùng `git branch -D feat/12-sumo-collector`. Có thể xóa nhánh remote bằng nút **Delete branch** của PR đã merge. Task tiếp theo luôn tạo nhánh mới từ `dev` vừa cập nhật.

### 8. Đưa bản ổn định lên `main`

Người phụ trách đợt phát hành mở PR **`dev` → `main`**, kiểm thử luồng tích hợp và demo trước khi merge. Dùng **Create a merge commit** cho PR này để giữ quan hệ lịch sử giữa hai nhánh lâu dài; không squash hoặc rebase nhánh `dev`. Gắn tag phiên bản khi cần, ví dụ `v0.1.0`.

Sau phát hành, mở PR **`main` → `dev`** và merge bằng merge commit để đồng bộ lịch sử. Thông thường lỗi được sửa qua nhánh `fix/...` từ `dev`. Trường hợp khẩn cấp cần sửa đúng bản đang phát hành: tạo `hotfix/...` từ `main`, PR về `main`, kiểm thử, rồi PR `main` → `dev` để đưa bản sửa về nhánh phát triển; không rebase các nhánh chung.
