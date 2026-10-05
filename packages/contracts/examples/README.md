# Fixture contract mục tiêu

Các JSON trong thư mục này là **ví dụ giả lập** để thiết kế hạ tầng; không phải record do runner hiện tại phát hoặc model đã train. Checksum toàn 0 và URI artifact giả không được dùng để triển khai. [Module contract](../../../docs/ModuleDescribe.md) giải thích field/semantic rules, [schema](../schemas/traffic-contract.v1.schema.json) kiểm tra cấu trúc.

| File | Nội dung |
|---|---|
| catalog.p0 / state.p0 | Nút không có tín hiệu, không có phase; OBSERVE_ONLY |
| catalog.p1 / state.p1 | Một pha xanh; native |
| catalog.p2 / state.p2 | Hai pha xanh; fixture cơ sở cho input DQN15 |
| catalog.p4 / state.p4 | Bốn pha xanh; traffic schema giữ đủ bốn pha |
| catalog.p6 / state.p6 | Sáu pha xanh; không có giới hạn số pha theo model trong schema |
| model-profile.p3 | Profile giả lập capacity 3, input 15, output KEEP/NEXT |
| model-profile.p6 | Profile giả lập capacity 6, input 27; không có artifact model P6 thật đi kèm |
| decision.model-p3 | Đề xuất NEXT cho fixture 2 pha |
| decision.fallback-p4 | Native fallback khi thử dùng profile P3 cho 4 pha |
| decision.observe-p0 | Quan sát nút không có tín hiệu |
| actuation.accepted | Chấp nhận NEXT, pha thực tế ngay sau lệnh là y0 (yellow) |
| state.missing | Measurement thiếu là null/quality MISSING; adapter phải chặn inference |

Tên file ở bảng có phần mở rộng `.json`. Mỗi catalog có mảng GREEN/YELLOW/ALL_RED và graph transition; số pha nói trong tên là **số pha GREEN**, không phải số nhánh đường hoặc tổng phase gồm clearance.

Với state.p2, profile P3 và công thức đã khóa, vector mong đợi:

```text
[1,.4,.2,.6, 1,.7,.5,.1, 0,0,0,0, .25,1,0]
```

Profile P6 có thể encode state.p4 thành 27 số với hai nhóm cuối padding và state.p6 thành 27 số không padding, nếu support/scope checks đều đạt. Profile P3 phải từ chối state.p4/p6 thay vì cắt bớt pha. Việc fixture được encode chỉ chứng minh contract, không chứng minh model thật tổng quát hóa.

Kiểm tra cấu trúc bằng validator Draft 2020-12, ví dụ chạy ở root bằng Python có package jsonschema:

```bash
python3 - <<'PYCODE'
import json
from pathlib import Path
from jsonschema import Draft202012Validator, FormatChecker
schema = json.loads(Path('packages/contracts/schemas/traffic-contract.v1.schema.json').read_text())
Draft202012Validator.check_schema(schema)
validator = Draft202012Validator(schema, format_checker=FormatChecker())
for path in sorted(Path('packages/contracts/examples').glob('*.json')):
    validator.validate(json.loads(path.read_text()))
    print('OK', path)
PYCODE
```

Package jsonschema là công cụ kiểm tra tài liệu, chưa là dependency của runtime trong pyproject. Validate schema không thay thế các semantic checks giữa catalog/state/profile/decision/result ở [ModuleDescribe mục 7](../../../docs/ModuleDescribe.md#7-semantic-validation-bắt-buộc).
