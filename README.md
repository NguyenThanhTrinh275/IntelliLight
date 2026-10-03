# IntelliLight

IntelliLight là dự án mô phỏng điều khiển đèn giao thông bằng SUMO. Thiết kế hiện tại dự kiến dùng SUMO-RL làm environment và Stable-Baselines3 DQN làm thuật toán học cho MVP một đèn giao thông.

Runner chạy đồng bộ vòng `observation → policy chọn pha xanh → env.step(action) → observation/reward mới`. State, action, reward và thời gian chuyển pha theo SUMO-RL; Kafka/Spark chỉ nhận dữ liệu sau mỗi bước khi bổ sung hạ tầng phân tích. Xem [kiến trúc đề xuất](docs/ArchitectDoc.md) và [phân tích ngắn SUMO-RL](docs/SUMO_RL_ARCHITECTURE_ANALYSIS.md).

Repository đã có script thử nghiệm SUMO-RL + DQN; các service và Docker Compose của hệ thống tổng thể chưa được triển khai.

## Tài liệu

- [Kiến trúc hệ thống](docs/ArchitectDoc.md)
- [SUMO-RL hoạt động như thế nào?](docs/SUMO_RL_ARCHITECTURE_ANALYSIS.md)
- [Input/output các module](docs/ModuleDescribe.md)
- [Quy tắc chạy với SUMO-RL](docs/RUNTIME_SPEC.md)
- [Sơ đồ kiến trúc hiện hành](docs/ArchitectPicture.svg)
- [Phân công công việc](docs/TEAM_WORK_PLAN.md)
- [Chạy RL đầu tiên](docs/RL_FIRST_RUN.md)
- [Kết quả RL đầu tiên](docs/RL_FIRST_RESULT.md)
- [Chạy DQN trên bản đồ Điện Biên Phủ](docs/HCM_DQN_RUN.md)

## Chuẩn bị môi trường Python

Cài Git và [uv](https://docs.astral.sh/uv/getting-started/installation/), sau đó:

```bash
git clone https://github.com/NguyenThanhTrinh275/IntelliLight.git
cd IntelliLight
git switch dev
uv python install 3.12
uv sync --locked
uv run python --version
```

Project gốc đang dùng `package = false`: uv quản lý dependency, chưa có lệnh ứng dụng `intellilight`. Các lệnh trên chỉ chuẩn bị môi trường. Hướng dẫn chạy từng service và Docker sẽ được bổ sung khi có implementation.

Commit `pyproject.toml`, `.python-version` và `uv.lock` khi có thay đổi tương ứng. Không commit `.venv/`, `.env`, cache, dữ liệu chạy mô phỏng hoặc model lớn; cần cấu hình `.gitignore` trước khi thêm chúng.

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
