# ruff: noqa: E501  (draw.io style strings and Vietnamese labels are long by nature)
"""Build aws-deployment.drawio: where IntelliLight runs on AWS (milestone 13, D-045, D-049, D-050).

Standard library only. Run: python3 docs/diagrams/gen_aws_deployment.py
Open the output with draw.io (app.diagrams.net or the VS Code extension) to edit or export.
"""

from __future__ import annotations

import html
from pathlib import Path

OUT = Path(__file__).with_name("aws-deployment.drawio")

ICON = (
    "sketch=0;points=[];outlineConnect=0;fontColor=#232F3E;dashed=0;html=1;"
    "fontSize=12;fontStyle=0;aspect=fixed;strokeColor=#ffffff;"
)
RIGHT_LABEL = "verticalLabelPosition=middle;labelPosition=right;align=left;verticalAlign=middle;spacingLeft=6;"
BELOW_LABEL = "verticalLabelPosition=bottom;verticalAlign=top;align=center;"
GROUP = (
    "points=[];outlineConnect=0;gradientColor=none;html=1;whiteSpace=wrap;fontSize=13;fontStyle=1;"
    "container=1;pointerEvents=0;collapsible=0;recursiveResize=0;shape=mxgraph.aws4.group;"
    "verticalAlign=top;align=left;spacingLeft=30;dashed=0;"
)
NS = (
    "rounded=1;arcSize=3;dashed=1;fillColor=none;strokeColor=#5A6C86;verticalAlign=top;align=left;"
    "spacingLeft=6;fontSize=12;fontStyle=1;fontColor=#3B4A5E;html=1;whiteSpace=wrap;container=1;"
    "collapsible=0;"
)
EDGE = "edgeStyle=orthogonalEdgeStyle;rounded=1;html=1;fontSize=11;endArrow=block;endFill=1;strokeWidth=2;"

cells: list[str] = []
pos: dict[str, tuple[float, float]] = {"1": (0.0, 0.0)}


def add(
    cid: str, parent: str, x: float, y: float, w: float, h: float, value: str, style: str
) -> None:
    """Add a vertex at absolute (x, y); stored relative to its parent so groups move as one."""
    px, py = pos[parent]
    pos[cid] = (x, y)
    cells.append(
        f'<mxCell id="{cid}" value="{html.escape(value)}" style="{style}" vertex="1" parent="{parent}">'
        f'<mxGeometry x="{x - px}" y="{y - py}" width="{w}" height="{h}" as="geometry"/></mxCell>'
    )


def edge(
    cid: str,
    src: str,
    dst: str,
    label: str = "",
    style: str = "",
    points: list[tuple[int, int]] = (),
) -> None:
    pts = "".join(f'<mxPoint x="{x}" y="{y}"/>' for x, y in points)
    arr = f'<Array as="points">{pts}</Array>' if pts else ""
    cells.append(
        f'<mxCell id="{cid}" value="{html.escape(label)}" style="{EDGE}{style}" edge="1" parent="1" '
        f'source="{src}" target="{dst}"><mxGeometry relative="1" as="geometry">{arr}</mxGeometry></mxCell>'
    )


def icon(
    cid: str,
    parent: str,
    x: float,
    y: float,
    size: float,
    shape: str,
    fill: str,
    label: str,
    resource: bool = True,
    below: bool = False,
) -> None:
    kind = (
        f"shape=mxgraph.aws4.resourceIcon;resIcon=mxgraph.aws4.{shape};"
        if resource
        else f"shape=mxgraph.aws4.{shape};strokeColor=none;"
    )
    add(
        cid,
        parent,
        x,
        y,
        size,
        size,
        label,
        ICON + (BELOW_LABEL if below else RIGHT_LABEL) + f"fillColor={fill};" + kind,
    )


def pod(
    cid: str, parent: str, x: float, y: float, w: float, label: str, fill: str, stroke: str
) -> None:
    add(
        cid,
        parent,
        x,
        y,
        w,
        34,
        label,
        f"rounded=1;arcSize=20;html=1;whiteSpace=wrap;fontSize=11;fillColor={fill};strokeColor={stroke};",
    )


# Title
add(
    "title",
    "1",
    250,
    -40,
    1440,
    30,
    "IntelliLight – Triển khai trên AWS (us-east-1, mốc 13)",
    "text;html=1;fontSize=20;fontStyle=1;align=center;verticalAlign=middle;",
)

# Outside AWS
icon(
    "laptop",
    "1",
    95,
    90,
    60,
    "client",
    "#232F3D",
    "Laptop nhóm<br>Terraform · Helm · kubectl<br>make images-push, port-forward",
    resource=False,
    below=True,
)
icon(
    "users",
    "1",
    95,
    330,
    60,
    "users",
    "#232F3D",
    "Người trực / thầy<br>(trình duyệt)",
    resource=False,
    below=True,
)

# AWS Cloud > Region
add(
    "cloud",
    "1",
    250,
    10,
    1440,
    1150,
    "AWS Cloud",
    GROUP
    + "grIcon=mxgraph.aws4.group_aws_cloud_alt;strokeColor=#232F3E;fillColor=none;fontColor=#232F3E;",
)
add(
    "region",
    "cloud",
    270,
    50,
    1400,
    1090,
    "Region us-east-1",
    GROUP
    + "grIcon=mxgraph.aws4.group_region;strokeColor=#00A4A6;fillColor=none;fontColor=#147EBA;dashed=1;",
)

# Managed services above the VPC
icon(
    "eks_cp",
    "region",
    600,
    95,
    56,
    "eks",
    "#ED7100",
    "<b>Amazon EKS</b> control plane<br>AWS quản lý, Kubernetes 1.36",
)
icon(
    "ecr",
    "region",
    960,
    95,
    56,
    "ecr",
    "#ED7100",
    "<b>Amazon ECR</b><br>6 kho image, giữ 5 bản mỗi kho",
)

# Services on the right, outside the VPC
icon(
    "s3",
    "region",
    1375,
    270,
    56,
    "s3",
    "#7AA116",
    "<b>Amazon S3</b><br>Data lake: bronze, silver, gold,<br>models, checkpoints (không xóa)<br>+ bucket Terraform state",
)
icon(
    "iam",
    "region",
    1375,
    520,
    56,
    "identity_and_access_management",
    "#DD344C",
    "<b>AWS IAM + EKS Pod Identity</b><br>9 role theo service account,<br>mỗi bước chỉ ghi prefix của mình",
)
icon(
    "ebs",
    "region",
    1375,
    690,
    56,
    "elastic_block_store",
    "#7AA116",
    "<b>Amazon EBS gp3</b> (mã hóa)<br>Postgres, Prometheus, Kafka",
)
icon(
    "budgets",
    "region",
    1375,
    860,
    56,
    "budgets",
    "#7AA116",
    "<b>AWS Budgets</b><br>$200/tháng, email ở<br>$50 / $100 / $150",
)
icon(
    "cost",
    "region",
    1375,
    1010,
    56,
    "cost_explorer",
    "#7AA116",
    "<b>Cost Explorer</b><br>lọc tag project=intellilight",
)

# VPC > public subnets
add(
    "vpc",
    "region",
    290,
    200,
    1040,
    920,
    "VPC 10.40.0.0/16 · không có NAT Gateway",
    GROUP + "grIcon=mxgraph.aws4.group_vpc2;strokeColor=#8C4FFF;fillColor=none;fontColor=#6B3FC2;",
)
add(
    "subnet",
    "vpc",
    330,
    240,
    980,
    860,
    "2 public subnet · use1-az1, use1-az2 (tag kubernetes.io/role/elb)",
    GROUP
    + "grIcon=mxgraph.aws4.group_security_group;grStroke=0;strokeColor=#7AA116;fillColor=#F2F6E8;fontColor=#248814;",
)
icon("igw", "1", 266, 375, 48, "internet_gateway", "#8C4FFF", "", resource=False)
add(
    "igw_label", "1", 175, 425, 130, 30, "Internet Gateway", "text;html=1;fontSize=11;align=center;"
)
icon("vpce", "1", 1306, 420, 48, "endpoints", "#8C4FFF", "", resource=False)
add(
    "vpce_label",
    "1",
    1250,
    470,
    160,
    30,
    "S3 Gateway Endpoint",
    "text;html=1;fontSize=11;align=center;",
)

icon(
    "clb",
    "subnet",
    360,
    290,
    50,
    "classic_load_balancer",
    "#8C4FFF",
    "<b>Classic LB</b> web-public :80<br>chỉ khi WEB_PUBLIC=1, giới hạn IP (D-049)",
    resource=False,
)

# EKS data plane
add(
    "cluster",
    "subnet",
    350,
    400,
    950,
    670,
    "EKS cluster intellilight · 3 managed node group",
    "rounded=1;arcSize=2;dashed=1;fillColor=none;strokeColor=#ED7100;strokeWidth=2;verticalAlign=top;"
    "align=left;spacingLeft=36;spacingTop=4;fontSize=13;fontStyle=1;fontColor=#C25E00;html=1;whiteSpace=wrap;"
    "container=1;collapsible=0;",
)
icon("cluster_icon", "cluster", 356, 404, 26, "eks", "#ED7100", "")

ASG = (
    "points=[];outlineConnect=0;html=1;whiteSpace=wrap;fontSize=12;fontStyle=1;container=1;collapsible=0;"
    "recursiveResize=0;shape=mxgraph.aws4.groupCenter;grIcon=mxgraph.aws4.group_auto_scaling_group;grStroke=1;"
    "strokeColor=#D86613;fillColor=none;verticalAlign=top;align=center;fontColor=#C25E00;dashed=1;spacingTop=25;"
)
add("ng_system", "cluster", 370, 440, 580, 615, "Node group system · 3–4 × t3.large On-Demand", ASG)
add("ng_batch", "cluster", 970, 440, 320, 430, "Node group batch · Spot 0–4 × .2xlarge", ASG)
add("ng_serving", "cluster", 970, 890, 320, 165, "Node group serving · 0–2 × c6i.large", ASG)

# system pool: namespaces and pods
BLUE = ("#DAE8FC", "#6C8EBF")
GREEN = ("#D5E8D4", "#82B366")
ORANGE = ("#FFE6CC", "#D79B00")
PURPLE = ("#E1D5E7", "#9673A6")
GREY = ("#F5F5F5", "#666666")

add("ns_platform", "ng_system", 390, 490, 260, 230, "ns platform", NS)
pod("p_web", "ns_platform", 405, 520, 230, "Web (nginx + React)", *GREEN)
pod("p_backend", "ns_platform", 405, 565, 230, "Backend (FastAPI, WebSocket)", *GREEN)
pod("p_pg", "ns_platform", 405, 610, 230, "PostgreSQL (StatefulSet, EBS)", *GREY)
pod("p_argo", "ns_platform", 405, 655, 230, "Argo Workflows (controller + UI)", *PURPLE)

add("ns_serving", "ng_system", 670, 490, 260, 230, "ns serving", NS)
pod("p_policy", "ns_serving", 685, 520, 230, "Policy Service (HPA 1–8 bản sao)", *BLUE)
pod("p_live", "ns_serving", 685, 565, 230, "Live Simulator (SUMO, 48 đèn, k = 4)", *BLUE)
add(
    "serving_note",
    "ns_serving",
    685,
    615,
    230,
    90,
    "Policy Service chỉ đọc models/ trên S3 và bảng overrides; E2 cũng chạy trên pool này (D-050)",
    "text;html=1;whiteSpace=wrap;fontSize=10;fontColor=#5A6C86;align=left;verticalAlign=top;",
)

add("ns_obs", "ng_system", 390, 735, 260, 130, "ns observability", NS)
pod("p_prom", "ns_obs", 405, 765, 230, "Prometheus (EBS gp3 10 GiB)", *GREY)
pod("p_graf", "ns_obs", 405, 810, 230, "Grafana (dashboard IntelliLight)", *GREY)

add("ns_stream", "ng_system", 670, 735, 260, 130, "ns streaming (chỉ khi bật)", NS)
pod("p_kafka", "ns_stream", 685, 765, 230, "Kafka Strimzi (1 broker KRaft)", *ORANGE)
pod("p_sstream", "ns_stream", 685, 810, 230, "Spark Streaming (driver)", *ORANGE)

add("ns_ops", "ng_system", 390, 880, 540, 160, "Điều khiển cụm và driver", NS)
pod("p_ca", "ns_ops", 405, 910, 250, "Cluster Autoscaler (batch 0 ↔ 4 node)", *PURPLE)
pod("p_sop", "ns_ops", 405, 955, 250, "Spark Operator", *PURPLE)
pod("p_sdrv", "ns_ops", 405, 1000, 250, "Spark driver etl/analytics (ns jobs)", *ORANGE)
pod("p_csi", "ns_ops", 665, 910, 250, "EBS CSI driver", *GREY)
pod("p_pia", "ns_ops", 665, 955, 250, "Pod Identity Agent", *GREY)
pod("p_ms", "ns_ops", 665, 1000, 250, "metrics-server (cho HPA)", *GREY)

# batch pool
icon("spot", "ng_batch", 982, 450, 30, "spot_instance", "#ED7100", "", resource=False)
add("ns_jobs", "ng_batch", 990, 495, 280, 360, "ns jobs · c6i/c6a/c5.2xlarge, có taint", NS)
for i, (pid, text, color) in enumerate(
    [
        ("p_worker", "Simulation Worker (Indexed Job ≤ 32 pod)", PURPLE),
        ("p_exec", "Spark executor (etl, analytics)", ORANGE),
        ("p_train", "Trainer · FQE (PyTorch CPU)", PURPLE),
        ("p_promote", "promote · sync · plan-*", PURPLE),
        ("p_replay", "Replay Producer (×10, tiền tố r0-)", ORANGE),
        ("p_k6", "k6 (thí nghiệm E2)", GREY),
    ]
):
    pod(pid, "ns_jobs", 1005, 530 + 52 * i, 250, text, *color)

add(
    "serving_pool_note",
    "ng_serving",
    990,
    940,
    280,
    90,
    "Dành cho E2 theo thiết kế (D-030); thực tế 0 node suốt hai buổi, Policy Service chạy trên system",
    "text;html=1;whiteSpace=wrap;fontSize=11;fontColor=#5A6C86;align=left;verticalAlign=top;",
)

# Edges
edge(
    "e_tf",
    "laptop",
    "eks_cp",
    "terraform apply · helm · kubectl",
    style="exitX=1;exitY=0.4;entryX=0;entryY=0.5;",
)
edge(
    "e_push",
    "laptop",
    "ecr",
    "make images-push (6 image)",
    style="strokeColor=#ED7100;fontColor=#C25E00;",
    points=[(190, 135), (190, 175), (988, 175)],
)
edge(
    "e_pull", "ecr", "cluster", "kéo image", style="strokeColor=#ED7100;fontColor=#C25E00;dashed=1;"
)
edge("e_user_igw", "users", "igw", "HTTP :80")
edge("e_igw_clb", "igw", "clb", "")
edge("e_clb_web", "clb", "p_web", "")
edge(
    "e_vpce",
    "cluster",
    "vpce",
    "",
    style="strokeColor=#7AA116;exitX=1;exitY=0.066;entryX=0;entryY=0.5;startArrow=block;startFill=1;",
)
edge(
    "e_s3",
    "vpce",
    "s3",
    "Parquet, model",
    style="strokeColor=#7AA116;fontColor=#3F6212;exitX=1;exitY=0.5;entryX=0.5;entryY=1;startArrow=block;startFill=1;",
)
edge(
    "e_iam",
    "iam",
    "cluster",
    "role",
    style="dashed=1;strokeColor=#DD344C;fontColor=#B4233A;exitX=0;exitY=0.5;entryX=1;entryY=0.221;",
)
edge(
    "e_ebs",
    "ebs",
    "cluster",
    "PVC",
    style="dashed=1;strokeColor=#7AA116;fontColor=#3F6212;exitX=0;exitY=0.5;entryX=1;entryY=0.475;",
)

xml = (
    '<mxfile host="app.diagrams.net"><diagram id="aws" name="AWS deployment">'
    '<mxGraphModel dx="1800" dy="1200" grid="1" gridSize="10" guides="1" tooltips="1" connect="1" arrows="1" '
    'fold="1" page="0" pageScale="1" math="0" shadow="0"><root><mxCell id="0"/><mxCell id="1" parent="0"/>'
    + "".join(cells)
    + "</root></mxGraphModel></diagram></mxfile>"
)
OUT.write_text(xml, encoding="utf-8")
print(f"wrote {OUT}")
