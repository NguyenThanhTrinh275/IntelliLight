# ruff: noqa: E501  (draw.io style strings and Vietnamese labels are long by nature)
"""Build architecture-flow.drawio: the logical view of IntelliLight (three paths, two joints).

Standard library only. Run: python3 docs/diagrams/gen_flow.py
The deployment view (EKS, VPC, IAM) is aws-deployment.drawio.
"""

from __future__ import annotations

import html
from pathlib import Path

OUT = Path(__file__).with_name("architecture-flow.drawio")

BOX = "rounded=1;arcSize=10;html=1;whiteSpace=wrap;fontSize=12;strokeWidth=2;"
ZONE = "rounded=1;arcSize=2;html=1;whiteSpace=wrap;strokeWidth=1;verticalAlign=top;align=left;spacingLeft=12;spacingTop=6;fontSize=15;fontStyle=1;"
EDGE = "edgeStyle=orthogonalEdgeStyle;rounded=1;html=1;fontSize=11;endArrow=block;endFill=1;jumpStyle=arc;jumpSize=10;labelBackgroundColor=#ffffff;"

DATA = "strokeColor=#333333;strokeWidth=1.5;"
JOINT = "strokeColor=#15803D;strokeWidth=4;fontColor=#15803D;fontStyle=1;"
ONLINE = "strokeColor=#1D4ED8;strokeWidth=2;fontColor=#1D4ED8;"
POLL = "strokeColor=#333333;strokeWidth=1.5;dashed=1;"
STREAM = "strokeColor=#C2410C;strokeWidth=2;fontColor=#C2410C;"
CONTROL = "strokeColor=#15803D;strokeWidth=1.5;fontColor=#15803D;"

PURPLE = "fillColor=#E5DBFF;strokeColor=#7C3AED;"
PINK = "fillColor=#FCE7F3;strokeColor=#DB2777;"
GREEN = "fillColor=#DCFCE7;strokeColor=#16A34A;"
BLUE = "fillColor=#DBEAFE;strokeColor=#2563EB;"
TEAL = "fillColor=#CCFBF1;strokeColor=#0D9488;"
ORANGE = "fillColor=#FFEDD5;strokeColor=#EA580C;"
YELLOW = "fillColor=#FEF9C3;strokeColor=#CA8A04;"

cells: list[str] = []


def add(cid: str, x: float, y: float, w: float, h: float, value: str, style: str) -> None:
    cells.append(
        f'<mxCell id="{cid}" value="{html.escape(value)}" style="{style}" vertex="1" parent="1">'
        f'<mxGeometry x="{x}" y="{y}" width="{w}" height="{h}" as="geometry"/></mxCell>'
    )


def edge(
    cid: str, src: str, dst: str, label: str, style: str, points: list[tuple[float, float]] = ()
) -> None:
    pts = "".join(f'<mxPoint x="{x}" y="{y}"/>' for x, y in points)
    arr = f'<Array as="points">{pts}</Array>' if pts else ""
    cells.append(
        f'<mxCell id="{cid}" value="{html.escape(label)}" style="{EDGE}{style}" edge="1" parent="1" '
        f'source="{src}" target="{dst}"><mxGeometry relative="1" as="geometry">{arr}</mxGeometry></mxCell>'
    )


def sample(cid: str, x: float, y: float, style: str) -> None:
    """A short free-standing line for the legend."""
    cells.append(
        f'<mxCell id="{cid}" value="" style="{EDGE}{style}" edge="1" parent="1"><mxGeometry relative="1" as="geometry">'
        f'<mxPoint x="{x}" y="{y}" as="sourcePoint"/><mxPoint x="{x + 70}" y="{y}" as="targetPoint"/></mxGeometry></mxCell>'
    )


def text(
    cid: str,
    x: float,
    y: float,
    w: float,
    h: float,
    value: str,
    size: int = 12,
    color: str = "#333333",
    bold: bool = False,
    align: str = "left",
) -> None:
    add(
        cid,
        x,
        y,
        w,
        h,
        value,
        f"text;html=1;whiteSpace=wrap;fontSize={size};fontColor={color};align={align};verticalAlign=middle;"
        + ("fontStyle=1;" if bold else ""),
    )


text(
    "title",
    20,
    0,
    1560,
    36,
    "IntelliLight – Luồng hoạt động: ba đường tách biệt, hai điểm nối",
    size=22,
    color="#111111",
    bold=True,
    align="center",
)

# ① Learning path
add(
    "zA",
    20,
    50,
    1560,
    200,
    "① ĐƯỜNG HỌC (batch) · một thế hệ là một Workflow Argo, mỗi bước là Job hoặc SparkApplication",
    ZONE + "fillColor=#F5F3FF;strokeColor=#7C3AED;fontColor=#5B21B6;",
)
steps = [
    ("s1", "<b>1 · Scenario Builder</b><br>bước static, plan-*<br>→ static/, scenarios/", PURPLE),
    (
        "s2",
        "<b>2 · Simulation Worker</b><br>bước collect (Indexed Job)<br>→ bronze/ (5 bảng)",
        PURPLE,
    ),
    ("s3", "<b>3 · Spark etl</b><br>bước etl<br>bronze → gold/transitions", PINK),
    ("s4", "<b>4 · Trainer + FQE</b><br>bước train, fqe (CQL)<br>→ models/v&lt;g&gt;/", PURPLE),
    ("s5", "<b>5 · Kỳ thi</b><br>bước plan-exam, exam<br>24 kịch bản, ε = 0", PURPLE),
    ("s6", "<b>6 · Spark analytics</b><br>bước analytics<br>KPI → promotion_decision", PINK),
    ("s7", "<b>7 · Promoter</b><br>bước promote, sync<br>4 điều kiện → current.json", GREEN),
]
for i, (sid, label, color) in enumerate(steps):
    add(sid, 40 + 220 * i, 115, 200, 80, label, BOX + color)
    if i:
        edge(f"h{i}", steps[i - 1][0], sid, "", DATA)
edge(
    "loop",
    "s7",
    "s2",
    "thế hệ sau: thu thập bằng model current mới (ε giảm dần)",
    CONTROL + "dashed=1;exitX=0.5;exitY=0;entryX=0.5;entryY=0;",
    points=[(1460, 100), (360, 100)],
)
text(
    "noteA",
    40,
    205,
    1500,
    36,
    "Thế hệ 0 chỉ có bước 1, 2, 3 (nửa native, nửa random). Thế hệ g ≥ 1 chạy 4 → 7 rồi 2 → 3. Mutex: mỗi lúc một thế hệ.",
    size=12,
    color="#5B21B6",
)

# S3
add(
    "s3lake",
    40,
    290,
    1400,
    70,
    "<b>S3 data lake</b> (mọi đường dẫn qua fsspec) · static/ · scenarios/ · runs/ · bronze/ · bronze/live/ · silver/ · gold/ · models/current.json · checkpoints/ · reports/",
    BOX + TEAL + "fontSize=13;",
)
for i, (sid, label) in enumerate(
    [
        ("s1", "ghi"),
        ("s2", "ghi"),
        ("s3", "đọc · ghi"),
        ("s4", "đọc · ghi"),
        ("s5", "ghi"),
        ("s6", "đọc · ghi"),
        ("s7", "ghi"),
    ]
):
    both = "startArrow=block;startFill=1;" if "đọc" in label else ""
    edge(
        f"v{i}",
        sid,
        "s3lake",
        label,
        DATA
        + both
        + "exitX=0.5;exitY=1;entryX="
        + f"{(140 + 220 * i - 40) / 1400:.3f}"
        + ";entryY=0;",
    )

# ② Online control path
add(
    "zB",
    20,
    410,
    960,
    370,
    "② ĐIỀU KHIỂN (online, mili giây)",
    ZONE + "fillColor=#EFF6FF;strokeColor=#2563EB;fontColor=#1D4ED8;spacingLeft=170;",
)
add(
    "live",
    40,
    560,
    220,
    100,
    "<b>Live Simulator</b><br>SUMO 48 đèn, k = 4<br>bộ điều khiển đèn (luật an toàn)",
    BOX + BLUE,
)
add(
    "policy",
    420,
    560,
    230,
    100,
    "<b>Policy Service</b><br>POST /v1/act · numpy<br>HPA 1–8 bản sao",
    BOX + BLUE,
)
add(
    "pg",
    760,
    555,
    200,
    115,
    "<b>PostgreSQL</b><br>overrides · live_state<br>live_congestion · alerts<br>models · kpi_summary",
    BOX + TEAL,
)
edge("c1", "live", "policy", "state + chữ ký", ONLINE + "exitX=1;exitY=0.25;entryX=0;entryY=0.25;")
edge(
    "c2",
    "policy",
    "live",
    "KEEP / NEXT / NATIVE",
    ONLINE + "exitX=0;exitY=0.75;entryX=1;entryY=0.75;",
)
edge("c3", "pg", "policy", "overrides (2 s)", POLL + "exitX=0;exitY=0.45;entryX=1;entryY=0.5;")
edge(
    "c4",
    "live",
    "pg",
    "live_state",
    DATA + "exitX=0.9;exitY=1;entryX=0;entryY=0.87;",
    points=[(238, 680), (700, 680), (700, 655)],
)
edge(
    "j1",
    "live",
    "s3lake",
    "ĐIỂM NỐI 2 · log Live + prob → bronze/live/",
    JOINT + "exitX=0.25;exitY=0;entryX=0.071;entryY=1;",
)
edge(
    "j2",
    "s3lake",
    "policy",
    "ĐIỂM NỐI 1 · models/current.json (10 s)",
    JOINT + "exitX=0.36;exitY=1;entryX=0.5;entryY=0;",
)
add(
    "fb",
    100,
    695,
    470,
    65,
    "Quá 200 ms ×3 → đèn vào FALLBACK, chạy native tại biên pha xanh; 5 lần thành công liên tiếp → về CLOUD. Đèn không bao giờ chờ cloud.",
    BOX + YELLOW + "strokeWidth=1;fontSize=11;",
)

# Platform
add(
    "zP",
    1000,
    410,
    580,
    370,
    "PLATFORM (Backend + Web)",
    ZONE + "fillColor=#F0FDF4;strokeColor=#16A34A;fontColor=#15803D;",
)
add("web", 1030, 470, 220, 70, "<b>Web React</b><br>màn Live, màn Thế hệ", BOX + GREEN)
add(
    "op",
    1350,
    470,
    210,
    70,
    "<b>Người trực / thầy</b><br>port-forward hoặc Classic LB",
    BOX + YELLOW,
)
add(
    "be",
    1030,
    610,
    220,
    100,
    "<b>Backend FastAPI</b><br>REST + WebSocket<br>basic auth · tắt/bật Policy Service",
    BOX + GREEN,
)
edge("p1", "op", "web", "trình duyệt", DATA)
edge("p2", "web", "be", "", DATA + "startArrow=block;startFill=1;")
edge(
    "p3",
    "be",
    "pg",
    "",
    DATA + "startArrow=block;startFill=1;exitX=0;exitY=0.5;entryX=1;entryY=0.9;",
)
edge(
    "p4",
    "be",
    "zA",
    "nộp Workflow generation",
    CONTROL + "exitX=1;exitY=0.5;entryX=0.987;entryY=1;",
    points=[(1560, 660)],
)

# ③ Streaming path
add(
    "zD",
    20,
    820,
    960,
    230,
    "③ GIÁM SÁT (streaming, chỉ bật khi cần)",
    ZONE + "fillColor=#FFF7ED;strokeColor=#EA580C;fontColor=#C2410C;spacingLeft=120;",
)
add(
    "replay",
    40,
    920,
    230,
    100,
    "<b>Replay Producer</b><br>phát lại bronze cũ ×10<br>tiền tố vùng r0-",
    BOX + ORANGE,
)
add(
    "kafka",
    360,
    920,
    210,
    100,
    "<b>Kafka (Strimzi)</b><br>lane_obs · probe<br>signal_decision · giữ 24 giờ",
    BOX + ORANGE,
)
add(
    "ss",
    660,
    920,
    290,
    100,
    "<b>Spark Structured Streaming</b><br>cửa sổ 1 phút, watermark 30 s<br>đỏ 3 cửa sổ liền → cảnh báo",
    BOX + ORANGE,
)
edge("t1", "replay", "kafka", "", STREAM)
edge("t2", "kafka", "ss", "", STREAM)
edge(
    "t3",
    "live",
    "kafka",
    "sự kiện JSON",
    STREAM + "exitX=0.1;exitY=1;entryX=0.5;entryY=0;",
    points=[(62, 885), (465, 885)],
)
edge(
    "t4",
    "ss",
    "pg",
    "upsert congestion, alerts",
    STREAM + "exitX=0.69;exitY=0;entryX=0.5;entryY=1;",
)

# Legend
add(
    "legend",
    1000,
    820,
    580,
    230,
    "Chú thích",
    ZONE + "fillColor=#FFFFFF;strokeColor=#9CA3AF;fontColor=#374151;fontSize=13;",
)
for i, (style, label) in enumerate(
    [
        (JOINT, "Hai điểm nối học ↔ điều khiển (chỉ đi qua S3)"),
        (ONLINE, "Request / response online của đèn (hạn 200 ms)"),
        (DATA, "Đọc / ghi dữ liệu (hai đầu mũi tên = đọc và ghi)"),
        (POLL, "Đọc định kỳ (polling)"),
        (STREAM, "Sự kiện streaming"),
        (CONTROL, "Điều khiển vòng học (nộp workflow, thế hệ kế)"),
    ]
):
    y = 868 + 28 * i
    sample(f"lg{i}", 1025, y, style)
    text(f"lgt{i}", 1110, y - 12, 460, 24, label, size=12)

text(
    "foot",
    20,
    1060,
    1560,
    30,
    "Kafka và Spark không nằm trên đường request của đèn. Policy Service chỉ đọc models/ và bảng overrides. Hạ tầng AWS (EKS, VPC, IAM): xem aws-deployment.png.",
    size=12,
    color="#6B7280",
    align="center",
)

xml = (
    '<mxfile host="app.diagrams.net"><diagram id="flow" name="Luồng hoạt động">'
    '<mxGraphModel dx="1600" dy="1100" grid="1" gridSize="10" guides="1" tooltips="1" connect="1" arrows="1" '
    'fold="1" page="0" pageScale="1" math="0" shadow="0"><root><mxCell id="0"/><mxCell id="1" parent="0"/>'
    + "".join(cells)
    + "</root></mxGraphModel></diagram></mxfile>"
)
OUT.write_text(xml, encoding="utf-8")
print(f"wrote {OUT}")
