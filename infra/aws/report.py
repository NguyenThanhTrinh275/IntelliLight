"""The milestone 10 report (cột mốc 2): one generation of 16 runs on EKS, the batch pool scaling up
and back to 0, make aws-down exporting the metrics and leaving nothing behind.

    uv run python infra/aws/report.py --dir experiments/m10_aws/dbp --map dbp --image <tag>

Reads g0.json (make aws-gen), session.json (make export-metrics), leftovers.json
(make aws-leftovers) and timings.json (make aws-up / aws-down) from --dir and writes report.md
there. A missing file is a failed condition, never a pass.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

RUNS = 16


def _num(value: float, digits: int = 2) -> str:
    return f"{value:.{digits}f}".replace(".", ",")


def _clock(iso: str | None) -> str:
    return "–" if iso is None else datetime.fromisoformat(iso).astimezone(UTC).strftime("%H:%M:%S")


def failures(generation: dict | None, session: dict | None, leftovers: dict | None) -> list[str]:
    out = []
    if generation is None:
        out.append("chưa chạy thế hệ trên EKS")
    else:
        if generation.get("phase") != "Succeeded":
            out.append(f"workflow `{generation.get('workflow')}` {generation.get('phase')}")
        counts = [s["outputs"].get("count") for s in generation.get("steps", [])
                  if s["step"].startswith("plan-collect")]  # fmt: skip
        if counts and counts[0] != str(RUNS):
            out.append(f"thu thập {counts[0]} run thay vì {RUNS}")
    if session is None:
        out.append("chưa xuất số liệu Prometheus")
    else:
        batch = session["pools"]["batch"]
        if batch["max_nodes"] == 0:
            out.append("pool `batch` không tăng node")
        elif batch["back_to_zero"] is None:
            out.append("pool `batch` chưa về 0")
    if leftovers is None:
        out.append("chưa kiểm tài nguyên sót")
    elif not leftovers["clean"]:
        out.append(f"còn {len(leftovers['leftovers'])} tài nguyên sót")
    return out


def render(meta: dict, generation: dict | None, session: dict | None, leftovers: dict | None,
           timings: dict | None) -> str:  # fmt: skip
    failed = failures(generation, session, leftovers)
    lines = [
        "# Mốc 10: lên AWS (cột mốc 2)",
        "",
        "Sinh bằng `infra/aws/report.py`; không sửa tay. Bản đồ "
        f"`{meta['map']}`, {meta['date']}, image `{meta['image']}`, region `us-east-1`. "
        "Quyết định: D-045.",
        "",
        "## Xong khi: một thế hệ 16 run trên EKS, pool `batch` tự tăng rồi về 0, "
        "`make aws-down` xuất số liệu và xóa sạch",
        "",
        "**Đạt.**" if not failed else "**Chưa đạt.** " + "; ".join(failed) + ".",
        "",
    ]
    if generation is not None:
        lines += [
            f"## Thế hệ 0 trên EKS: {RUNS} run thu thập rồi `etl`",
            "",
            f"Workflow `{generation['workflow']}` {generation['phase']} trong "
            f"{generation['seconds']:.0f} giây.",
            "",
            "| Bước | Giây |",
            "| --- | --- |",
            *[f"| {s['step'].split('(')[0]} | {s['seconds']:.0f} |" for s in generation["steps"]],
            "",
        ]
    if session is not None:
        lines += [
            "## Node theo pool (Prometheus, `kube_node_labels`)",
            "",
            "| Pool | Nhiều nhất | Node đầu tiên lên | Về 0 | Node-giờ |",
            "| --- | --- | --- | --- | --- |",
            *[
                f"| `{name}` | {p['max_nodes']} node | {_clock(p['first_up'])} | "
                f"{_clock(p['back_to_zero'])} | {_num(p['node_hours'])} |"
                for name, p in session["pools"].items()
            ],  # fmt: skip
            "",
            f"Số liệu của buổi ({_clock(session['window']['start'])}–"
            f"{_clock(session['window']['end'])} UTC) nằm ở `reports/sessions/` và cùng đường dẫn "
            "trong lake.",
            "",
        ]
    if timings:
        lines += ["## Dựng và gỡ cụm", "", "| Lệnh | Giây |", "| --- | --- |",
                  *[f"| `make {k}` | {v:.0f} |" for k, v in timings.items()], ""]  # fmt: skip
    if leftovers is not None:
        lines += ["## Tài nguyên sót sau `make aws-down`", ""]
        if leftovers["clean"]:
            lines.append("Không còn EKS, EC2, load balancer, volume EBS, security group, VPC hay "
                         "ENI nào mang tag của cụm.")  # fmt: skip
        else:
            lines += ["| Loại | Tài nguyên | Chi tiết |", "| --- | --- | --- |",
                      *[f"| {f['kind']} | `{f['resource']}` | {f['detail']} |"
                        for f in leftovers["leftovers"]]]  # fmt: skip
        lines.append("")
    return "\n".join(lines)


def _load(path: Path) -> dict | None:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dir", type=Path, required=True)
    parser.add_argument("--map", default="dbp")
    parser.add_argument("--image", required=True)
    args = parser.parse_args(argv)
    parts = {name: _load(args.dir / f"{file}.json") for name, file in
             (("generation", "g0"), ("session", "session"), ("leftovers", "leftovers"),
              ("timings", "timings"))}  # fmt: skip
    meta = {"map": args.map, "image": args.image, "date": f"{datetime.now(UTC):%d/%m/%Y}"}
    text = render(meta, **parts)
    (args.dir / "report.md").write_text(text, encoding="utf-8")
    print(text)
    return 0 if not failures(parts["generation"], parts["session"], parts["leftovers"]) else 1


if __name__ == "__main__":
    sys.exit(main())
