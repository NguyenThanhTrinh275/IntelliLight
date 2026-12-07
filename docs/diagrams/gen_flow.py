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
BOTH = "strokeColor=#333333;strokeWidth=1.5;startArrow=block;startFill=1;"
JOINT = "strokeColor=#15803D;strokeWidth=4;fontColor=#15803D;fontStyle=1;"
ONLINE = "strokeColor=#1D4ED8;strokeWidth=2;fontColor=#1D4ED8;"
POLL = "strokeColor=#333333;strokeWidth=1.5;dashed=1;"
STREAM = "strokeColor=#C2410C;strokeWidth=2;fontColor=#C2410C;"
CONTROL = "strokeColor=#15803D;strokeWidth=1.5;fontColor=#15803D;"
CONTROL_BOTH = "strokeColor=#15803D;strokeWidth=1.5;fontColor=#15803D;startArrow=block;startFill=1;"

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
    cid: str,
    src: str,
    dst: str,
    label: str,
    style: str,
    points: list[tuple[float, float]] = (),
    label_pos: tuple[float, float] | None = None,
    label_px: tuple[float, float] | None = None,
) -> None:
    pts = "".join(f'<mxPoint x="{x}" y="{y}"/>' for x, y in points)
    arr = f'<Array as="points">{pts}</Array>' if pts else ""
    attrs = ""
    if label_pos is not None:
        attrs = f' x="{label_pos[0]}" y="{label_pos[1]}"'
    offset = ""
    if label_px is not None:
        offset = f'<mxPoint x="{label_px[0]}" y="{label_px[1]}" as="offset"/>'
    geom = f'<mxGeometry{attrs} relative="1" as="geometry">{arr}{offset}</mxGeometry>'
    cells.append(
        f'<mxCell id="{cid}" value="{html.escape(label)}" style="{EDGE}{style}" edge="1" parent="1" '
        f'source="{src}" target="{dst}">{geom}</mxCell>'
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
    40,
    6,
    1660,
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
    75,
    52,
    1585,
    205,
    "① ĐƯỜNG HỌC (batch) · mỗi thế hệ là 1 Workflow Argo (container step · Indexed Job · SparkApplication)",
    ZONE + "fillColor=#F5F3FF;strokeColor=#7C3AED;fontColor=#5B21B6;",
)
text(
    "noteA",
    90,
    82,
    1555,
    24,
    "Thế hệ 0: 1 → 2 → 3 (nửa native, nửa random). Thế hệ g ≥ 1: static → 4 → 5 → 6 → 7 rồi plan-collect → 2 → 3. Mutex: mỗi lúc 1 thế hệ (chung với rollback, final-test).",
    size=12,
    color="#5B21B6",
)
# Wider gap between s3 and s4 so "g+1" sits cleanly without touching borders
STEP_XS = [90, 310, 530, 765, 985, 1205, 1425]
STEP_W = 196
steps = [
    ("s1", "<b>1 · Scenario Builder</b><br>static, plan-*<br>→ static/, scenarios/, runs/", PURPLE),
    ("s2", "<b>2 · Simulation Worker</b><br>collect (Indexed Job)<br>→ bronze/ (5 bảng)", PURPLE),
    (
        "s3",
        "<b>3 · Spark etl</b><br>etl (SparkApplication)<br>bronze + live → gold/transitions",
        PINK,
    ),
    (
        "s4",
        "<b>4 · Trainer + FQE</b><br>train (CQL), fqe<br>→ models/v&lt;g&gt;/ (npz, fqe.json)",
        PURPLE,
    ),
    ("s5", "<b>5 · Kỳ thi</b><br>plan-exam, exam (Indexed Job)<br>24 kịch bản, ε = 0", PURPLE),
    (
        "s6",
        "<b>6 · Spark analytics</b><br>analytics (SparkApplication)<br>KPI + 4 điều kiện → gold/",
        PINK,
    ),
    ("s7", "<b>7 · Promoter + Sync</b><br>promote, sync<br>→ current.json, history/, PG", GREEN),
]
for i, (sid, label, color) in enumerate(steps):
    add(sid, STEP_XS[i], 145, STEP_W, 88, label, BOX + color)
    if i:
        if i == 3:
            edge(
                f"h{i}",
                steps[i - 1][0],
                sid,
                "g+1",
                CONTROL + "dashed=1;",
                label_px=(0, -14),
            )
        else:
            edge(f"h{i}", steps[i - 1][0], sid, "", DATA)

edge(
    "loop",
    "s7",
    "s2",
    "cuối thế hệ g: plan-collect → collect bằng current mới (ε giảm dần)",
    CONTROL + "dashed=1;exitX=0.5;exitY=0;entryX=0.5;entryY=0;",
    points=[(STEP_XS[6] + STEP_W / 2, 122), (STEP_XS[1] + STEP_W / 2, 122)],
)

# S3 data lake (covers s1..s7 centers cleanly; y=318 leaves space for train->PG bus at y=274 and đọc·ghi labels at y=296)
S3_X, S3_Y, S3_W, S3_H = 90, 318, 1495, 64
add(
    "s3lake",
    S3_X,
    S3_Y,
    S3_W,
    S3_H,
    "<b>S3 data lake</b> (mọi đường dẫn qua fsspec) · static/ · scenarios/ · runs/ · bronze/ · bronze/live/ · gold/ · models/ (v&lt;g&gt;/, current.json, history/) · checkpoints/ · reports/",
    BOX + TEAL + "fontSize=12.5;",
)
for i, sid in enumerate(["s1", "s2", "s3", "s4", "s5", "s6", "s7"]):
    cx = STEP_XS[i] + STEP_W / 2
    entry_x = (cx - S3_X) / S3_W
    edge(
        f"v{i}",
        sid,
        "s3lake",
        "đọc · ghi",
        BOTH + f"exitX=0.5;exitY=1;entryX={entry_x:.4f};entryY=0;",
        label_pos=(0.48, 0),
    )

# ② Online control path (y=478 leaves a generous 96px band below S3 for Joint 1/2 and PG sync routes)
add(
    "zB",
    75,
    478,
    675,
    382,
    "② ĐIỀU KHIỂN (online, mili giây)",
    ZONE + "fillColor=#EFF6FF;strokeColor=#2563EB;fontColor=#1D4ED8;spacingLeft=265;",
)
add(
    "live",
    95,
    585,
    240,
    105,
    "<b>Live Simulator</b><br>SUMO 48/56 đèn điều khiển, k = 4<br>bộ điều khiển đèn (luật an toàn)",
    BOX + BLUE,
)
add(
    "policy",
    480,
    585,
    250,
    105,
    "<b>Policy Service</b><br>POST /v1/act · numpy · ε_live = 0.05<br>HPA 1–8 bản sao",
    BOX + BLUE,
)
add(
    "fb",
    165,
    770,
    565,
    72,
    "Quá 200 ms ×3 → đèn vào FALLBACK, chuyển native tại biên pha xanh; 5 lần thành công liên tiếp → về CLOUD.<br>Mỗi điểm lưới chờ tối đa 200 ms (không bao giờ treo theo cloud).",
    BOX + YELLOW + "strokeWidth=1;fontSize=11;",
)

# Shared PostgreSQL (namespace platform)
add(
    "pg",
    810,
    555,
    235,
    170,
    "<b>PostgreSQL</b> (platform)<br>overrides · live_state<br>live_congestion · alerts<br>models · promotions<br>generations · runs<br>kpi_summary · hotspot_summary",
    BOX + TEAL + "fontSize=11.5;",
)

# Control path edges
edge("c1", "live", "policy", "state + chữ ký", ONLINE + "exitX=1;exitY=0.28;entryX=0;entryY=0.28;")
edge(
    "c2",
    "policy",
    "live",
    "KEEP / NEXT / NATIVE",
    ONLINE + "exitX=0;exitY=0.72;entryX=1;entryY=0.72;",
)
edge("c3", "pg", "policy", "overrides<br>(2 s)", POLL + "exitX=0;exitY=0.49;entryX=1;entryY=0.5;")
edge(
    "c4",
    "live",
    "pg",
    "live_state (10 s)",
    DATA + "exitX=0.88;exitY=1;entryX=0;entryY=0.88;",
    points=[(306, 725), (780, 725), (780, 705)],
)

# Two joints through S3 (labels placed cleanly in the open band y=382..478, never hitting Zone ② title)
# Joint 2: Live -> S3 (bronze/live)
edge(
    "j1",
    "live",
    "s3lake",
    "ĐIỂM NỐI 2<br>5 bảng bronze (có prob)<br>→ bronze/live/",
    JOINT + "exitX=0.32;exitY=0;entryX=0.0548;entryY=1;",
    label_pos=(0.45, 0),
)
# Helper read/write edge for Live reading static/current.json and ensuring scenarios/
edge(
    "j1r",
    "s3lake",
    "live",
    "static/, current.json<br>đọc · ghi scenarios/",
    BOTH + "exitX=0.145;exitY=1;entryX=0.88;entryY=0;",
    label_pos=(0.35, 0),
)
# Joint 1: S3 -> Policy Service
edge(
    "j2",
    "s3lake",
    "policy",
    "ĐIỂM NỐI 1<br>models/current.json<br>+ v&lt;g&gt;/ (10 s)",
    JOINT + "exitX=0.3445;exitY=1;entryX=0.5;entryY=0;",
    label_pos=(-0.38, 0),
)

# Learning path -> PostgreSQL
# train writes models (candidate)
edge(
    "pg_train",
    "s4",
    "pg",
    "train: models (candidate)",
    DATA + "exitX=0.84;exitY=1;entryX=0.32;entryY=0;",
    points=[(930, 274), (1608, 274), (1608, 408), (885, 408)],
    label_pos=(-0.62, 0),
)
# promote & sync write models, promotions & web tables
edge(
    "pg_sync",
    "s7",
    "pg",
    "promote, sync: models · promotions · web tables",
    DATA + "exitX=0.86;exitY=1;entryX=0.68;entryY=0;",
    points=[(1594, 250), (1630, 250), (1630, 434), (970, 434)],
    label_pos=(-0.24, 0),
)

# Platform (Backend + Web)
add(
    "zP",
    1120,
    478,
    540,
    382,
    "PLATFORM (Backend + Web)",
    ZONE + "fillColor=#F0FDF4;strokeColor=#16A34A;fontColor=#15803D;",
)
add(
    "be",
    1145,
    578,
    245,
    135,
    "<b>Backend FastAPI</b><br>REST + WebSocket · basic auth<br>mỗi 2 s: alert → override 600 s mô phỏng<br>tắt/bật Policy Service (K8s API)",
    BOX + GREEN + "fontSize=11.5;",
)
add(
    "web",
    1445,
    578,
    195,
    80,
    "<b>Web React</b><br>màn Live, màn Thế hệ<br>(nginx proxy /api, /ws)",
    BOX + GREEN + "fontSize=11.5;",
)
add(
    "op",
    1445,
    728,
    195,
    76,
    "<b>Người trực / thầy</b><br>port-forward hoặc Classic LB",
    BOX + YELLOW + "fontSize=11.5;",
)
edge("p1", "op", "web", "trình duyệt", BOTH + "exitX=0.5;exitY=0;entryX=0.5;entryY=1;")
edge("p2", "web", "be", "", BOTH + "exitX=0;exitY=0.5;entryX=1;entryY=0.3;")
edge("p3", "be", "pg", "", BOTH + "exitX=0;exitY=0.46;entryX=1;entryY=0.5;")

# Backend reads static/<map>/net.xml from S3 (label placed cleanly below PLATFORM title, above Backend box)
edge(
    "p_s3",
    "s3lake",
    "be",
    "static/net.xml",
    DATA + "exitX=0.788;exitY=1;entryX=0.5;entryY=0;",
    label_pos=(0.55, 0),
)
# Backend scales Policy Service replicas (0..8) via K8s API (routed cleanly at y=525 above Postgres)
edge(
    "p_scale",
    "be",
    "policy",
    "scale replicas 0–8 (K8s API)",
    CONTROL + "dashed=1;exitX=0.18;exitY=0;entryX=0.84;entryY=0;",
    points=[(1189, 522), (690, 522)],
)
# Backend submits and reads Argo generation Workflows (routed cleanly along far-right margin x=1690)
edge(
    "p4",
    "be",
    "zA",
    "nộp &amp; đọc Workflow generation (Argo API)",
    CONTROL_BOTH + "exitX=0.5;exitY=1;entryX=1;entryY=0.55;",
    points=[(1268, 836), (1695, 836), (1695, 165)],
    label_pos=(-0.45, 0),
)

# ③ Streaming path
add(
    "zD",
    75,
    898,
    970,
    240,
    "③ GIÁM SÁT (streaming, chỉ bật khi cần)",
    ZONE + "fillColor=#FFF7ED;strokeColor=#EA580C;fontColor=#C2410C;spacingLeft=135;",
)
add(
    "replay",
    95,
    998,
    235,
    105,
    "<b>Replay Producer</b><br>Workflow replay · bronze cũ, nhanh ×10<br>N vùng r0-, r1-, … (mặc định 1)",
    BOX + ORANGE,
)
add(
    "kafka",
    410,
    998,
    235,
    105,
    "<b>Kafka (Strimzi)</b><br>lane_obs · signal_decision · probe<br>giữ 24 giờ · 1 broker KRaft",
    BOX + ORANGE,
)
add(
    "ss",
    720,
    998,
    305,
    105,
    "<b>Spark Structured Streaming</b><br>đọc lane_obs (2 query: live, replay)<br>cửa sổ 1 phút, watermark 30 s<br>đỏ 3 cửa sổ liền → cảnh báo",
    BOX + ORANGE + "fontSize=11.5;",
)
edge("t1", "replay", "kafka", "3 topic", STREAM + "exitX=1;exitY=0.5;entryX=0;entryY=0.5;")
edge("t2", "kafka", "ss", "lane_obs", STREAM + "exitX=1;exitY=0.5;entryX=0;entryY=0.5;")
edge(
    "t3",
    "live",
    "kafka",
    "lane_obs, signal_decision (JSON, khi bật streaming)",
    STREAM + "exitX=0.14;exitY=1;entryX=0.5;entryY=0;",
    points=[(129, 955), (528, 955)],
    label_pos=(0.15, 0),
)
edge(
    "t4",
    "ss",
    "pg",
    "upsert live_congestion, alerts<br>(đọc lại cửa sổ trước)",
    STREAM + "startArrow=block;startFill=1;exitX=0.68;exitY=0;entryX=0.5;entryY=1;",
)
# Replay Producer reads bronze/ from S3 along the clean left margin (plenty of whitespace)
edge(
    "t_replay_s3",
    "s3lake",
    "replay",
    "đọc<br>bronze/",
    DATA + "exitX=0;exitY=0.5;entryX=0;entryY=0.5;",
    points=[(38, 350), (38, 1050)],
    label_pos=(0.02, 0),
)
# Spark Structured Streaming reads dim_lane and reads/writes checkpoints/ in S3
edge(
    "t_ss_s3",
    "ss",
    "s3lake",
    "dim_lane ·<br>checkpoints/",
    BOTH + "exitX=1;exitY=0.5;entryX=0.664;entryY=1;",
    points=[(1083, 1050), (1083, 382)],
    label_pos=(-0.22, 0),
)

# Legend
add(
    "legend",
    1120,
    898,
    540,
    240,
    "Chú thích",
    ZONE + "fillColor=#FFFFFF;strokeColor=#9CA3AF;fontColor=#374151;fontSize=13;",
)
for i, (style, label) in enumerate(
    [
        (JOINT, "Hai điểm nối học ↔ điều khiển (chỉ đi qua S3)"),
        (ONLINE, "Request / response online của đèn (hạn 200 ms)"),
        (DATA, "Đọc / ghi dữ liệu (1 đầu = 1 chiều, 2 đầu = đọc & ghi)"),
        (POLL, "Đọc định kỳ (polling)"),
        (STREAM, "Sự kiện streaming (Kafka / Spark Streaming)"),
        (CONTROL, "Điều khiển vòng học & scale (Argo, K8s API, chuyển thế hệ)"),
    ]
):
    y = 948 + 30 * i
    sample(f"lg{i}", 1145, y, style)
    text(f"lgt{i}", 1230, y - 12, 420, 24, label, size=12)

text(
    "foot",
    40,
    1154,
    1660,
    28,
    "Kafka và Spark không nằm trên đường request của đèn. Policy Service chỉ đọc models/ và bảng overrides. Hạ tầng AWS (EKS, VPC, IAM): xem aws-deployment.png.",
    size=12,
    color="#6B7280",
    align="center",
)

xml = (
    '<mxfile host="app.diagrams.net"><diagram id="flow" name="Luồng hoạt động">'
    '<mxGraphModel dx="1760" dy="1200" grid="1" gridSize="10" guides="1" tooltips="1" connect="1" arrows="1" '
    'fold="1" page="0" pageScale="1" math="0" shadow="0"><root><mxCell id="0"/><mxCell id="1" parent="0"/>'
    + "".join(cells)
    + "</root></mxGraphModel></diagram></mxfile>"
)
OUT.write_text(xml, encoding="utf-8")
print(f"wrote {OUT}")
