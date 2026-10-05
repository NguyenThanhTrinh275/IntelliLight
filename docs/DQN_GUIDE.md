# Chạy Shared DQN hiện tại

Cập nhật 06/10/2026. Các lệnh trong tài liệu này dành cho code đang có; model registry và contract mục tiêu chưa có CLI. Xem [runtime](RUNTIME_SPEC.md), [input/model](DQN_MODEL_CONTRACT.md) và [kết quả](RESULTS.md).

## 1. Chuẩn bị

Chạy lệnh từ thư mục gốc repository. Cài Python 3.12, uv và SUMO binary; kiểm tra `sumo`, `duarouter`, cùng `sumo-gui` nếu cần GUI.

```bash
uv python install 3.12
uv sync --locked
sumo --version
duarouter --version
uv run intellilight-rl --help
```

Dependency RL khai báo tại `packages/rl/pyproject.toml`, dùng `uv.lock` chung của workspace. `uv sync --locked` cài package `intellilight-rl` editable và hai entry point `intellilight-rl`, `intellilight-predict`; cũng có thể chạy bằng `python -m intellilight_rl.cli.train`/`predict`. Bản binary và thư viện SUMO cần tương thích; `libsumo==1.27.1` đang được pin. `SUMO_HOME` cần trỏ tới cài đặt SUMO nếu dùng các công cụ như `randomTrips.py`; không sửa source trong `.venv`. Xem [cấu trúc repo](REPOSITORY_STRUCTURE.md) cho dependency API/web/data và migration đường dẫn.

`packages/rl/configs/shared_dqn.json` hiện chọn scenario Điện Biên Phủ. `prepare_scenario()` cần `osm.net.xml.gz` và ba file `osm.{bus,motorcycle,passenger}.trips.xml`; nó tạo `traffic.rou.xml` trong `outputs/scenario_cache/` bằng `duarouter`, seed routing và checksum input.

## 2. Kiểm tra scenario và smoke

```bash
uv run intellilight-rl audit
uv run intellilight-rl benchmark --seconds 60
uv run intellilight-rl train \
  --episodes 2 --seconds 60 --eval-every 1 \
  --learning-starts-decisions 1 --eval-seeds 42 --test-seeds 101 \
  --eval-workers 1 --skip-test --telemetry
```

`audit` trích catalog/manifest và kiểm tra khả năng dựng route; chưa kiểm chứng an toàn hoặc hiệu quả. `benchmark` dùng action ngẫu nhiên KEEP/NEXT, không dùng checkpoint DQN; trường `policy=dqn` trong result là nhãn của world, không có nghĩa benchmark đã chạy mạng neural. Smoke kiểm tra pipeline; `--skip-test` dành cho thử ngắn, không dùng để công bố hiệu quả.

Mỗi lệnh tạo output mới và in `[OUTPUT]`. Nếu dùng `--output outputs/my_run`, thư mục đó phải chưa tồn tại. `plot` là ngoại lệ: dùng output đã có. `seconds` phải là bội số dương của `delta` (hiện 5).

## 3. Train và artifact

```bash
uv run intellilight-rl train --config packages/rl/configs/shared_dqn.json
```

Mặc định 30 episodes, 600 giây/episode, 48 đèn. Một bước world tạo 48 local transitions. Ngân sách 30 × (600/5) × 48 = 172.800 transitions; không phải 172.800 lần tiến SUMO. Warmup/target-update theo quyết định được nhân số đèn trước khi đưa cho SB3.

| Artifact | Công dụng |
|---|---|
| `config.json`, `manifest.json` | Tham số và input/catalog đã dùng |
| `episodes.csv`, `evaluation.csv`, `baseline.csv` | Learning curve và paired validation |
| `best_model.zip` + `.json` | Checkpoint được chọn trên validation; có thể vẫn chưa đạt tất cả checks |
| `best_validation.json` | Episode và bằng chứng chọn checkpoint |
| `last_model.zip` + `.json` | Trạng thái model cuối training |
| `replay_buffer.pkl` | Kinh nghiệm để train tiếp |
| `checkpoints/` | Model ở các mốc validation |
| `test_native.csv`, `test_dqn.csv`, `test_comparison.json` | Held-out SUMO seeds nếu không bỏ test |
| `run.finished.json` | COMPLETED/STOPPED/FAILED; hoàn tất không đồng nghĩa cải thiện |
| `report.html`, `learning_curves.svg`, `learning_curves.png` | Báo cáo từ CSV/JSON |
| `live_chart_final.png` | Có khi live GUI chart hoạt động |

Thiếu GUI backend cho live chart không ngăn training. Biểu đồ file dùng được headless. `Ctrl+C` yêu cầu dừng tại ranh giới xử lý tiếp theo; kiểm tra terminal artifact vì lỗi/interrupt cũng có thể kết thúc FAILED.

## 4. Evaluate, xem SUMO GUI và dựng lại biểu đồ

Thay `<run_id>` bằng run có model thực trên máy. Các lệnh evaluate/view phải dùng config có signature tương thích với model.

```bash
uv run intellilight-rl evaluate \
  --model outputs/<run_id>/best_model.zip
uv run intellilight-rl view \
  --model outputs/<run_id>/best_model.zip
uv run intellilight-rl plot --output outputs/<run_id>
```

`evaluate` dùng `eval_seeds` trong config để chạy paired native/DQN; tên file `test_comparison.json` không tự biến các seed đó thành test chưa sử dụng. Nếu cần đánh giá cuối độc lập, tạo config đánh giá ghi rõ seed mới và bảo đảm chưa dùng chọn model. `view` dùng TraCI + SUMO GUI, seed validation đầu tiên. GUI hiện không thêm polygon vào world RL. Mở `osm.sumocfg` trực tiếp là chạy chương trình SUMO gốc, không nạp DQN.

## 5. Thử riêng mạng neural

```bash
uv run intellilight-predict \
  --model outputs/<run_id>/best_model.zip \
  --observation 1 0.4 0.2 0.6 1 0.7 0.5 0.1 0 0 0 0 0.25 1 0
```

Bỏ `--observation` để dùng vector mẫu 15. Script nạp checkpoint trên CPU, in mạng, Q của hai action và action có Q cao hơn. Script không mở SUMO, không điều khiển thiết bị và không train. Nó kiểm tra input shape/range và action version; chưa kiểm tra snapshot, phase mapping, timing hoặc scenario như `load_model()` của runner. Vector mẫu là tình huống giả định, không phải phép đo thực.

Model local đang lưu có mạng `15 → 128 → 128 → 2` với ReLU ở hai tầng ẩn. Model tương lai có thể khác kiến trúc; script đọc kích thước từ model. Q là ước lượng giá trị hành động; không diễn giải thành phần trăm xác suất.

## 6. Train tiếp

```bash
uv run intellilight-rl train \
  --resume outputs/<run_id>/last_model.zip
```

Output mới được tạo; signature phải khớp. Replay buffer được nạp nếu có file cạnh model. Checkpoint trong `checkpoints/` không tự tìm buffer ở thư mục cha của run. Resume chưa khôi phục toàn bộ tiến độ run, best-score hoặc lịch episode/seed; theo cấu hình seed mặc định có thể lặp lại các training seed. Đây là tiếp tục trọng số/kinh nghiệm, không phải khôi phục chính xác tiến trình bị ngắt. Chọn seed phù hợp trong config mới và ghi rõ vào báo cáo.

## 7. Map khác và số pha khác

Tạo config JSON mới dựa trên config đang có, đổi `scenario`, rồi chạy `audit`/train qua `--config`. Factory hiện chỉ nhận bố cục HCM gồm network gzip và ba bộ trips nêu ở mục 1; chưa nhận một SUMO scenario bất kỳ bằng cách chỉ thay tên thư mục. Map dùng file `.net.xml`, route có sẵn hoặc nhu cầu loại khác cần mở rộng factory theo [ROADMAP](ROADMAP.md).

Code tự tính `P_max` trên đèn có ít nhất hai pha xanh và tạo input `4P_max+3`; không có flag `--max-phases` hoặc `--model-profile`. Map với `P_max=4` sẽ train mạng input 19, `P_max=6` sẽ train mạng input 27. Các chương trình branched `next`, nhiều program cho một đèn và clearance không được hỗ trợ sẽ bị factory từ chối.

Model cũ 15 giá trị không nạp được cho map 19 giá trị. Map mới cùng input 15 vẫn có thể bị từ chối vì khác network hash, ID/thứ tự đèn hoặc timing. Không bỏ kiểm tra signature để ép chạy. Thiết kế chọn model khác nhau cho từng nút giao nằm trong [DQN_MODEL_CONTRACT](DQN_MODEL_CONTRACT.md); chưa được thực thi bởi CLI này.
