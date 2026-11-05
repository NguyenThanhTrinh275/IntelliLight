"""Map check for milestone 2: native runs with the sumo binary, teleports, detector lengths.

The run layout follows D-018: departures in [0, warmup_s + measure_s), then up to cooldown_max_s
of drain; teleports count over the whole run, including the drain.
"""

from __future__ import annotations

import re
import time
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path

from pydantic import BaseModel, ConfigDict

from intellilight_core.config import CONFIG

from . import sumo
from .demand import ROUTES_FILE, VTYPES_FILE
from .detectors import LaneDetector, Stop
from .network import Network

SHORT_DETECTOR_M = 50.0
LENGTH_BINS_M = (0.0, 15.0, 50.0, 100.0, 150.0)
_TELEPORT = re.compile(r"Teleporting vehicle '[^']+'; waited too long \((\w+)\), lane='([^']+)'")


class RunCheck(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    scenario_id: str
    sumo_seed: int
    n_loaded: int
    n_inserted: int
    n_arrived: int
    n_running_at_end: int
    n_pending_insert: int
    teleports: int
    teleports_by_reason: dict[str, int]
    teleports_by_node: dict[str, int]
    teleport_share: float
    arrival_share: float
    drained_at_s: float | None
    mean_wait_s: float
    wall_s: float
    passed: bool


def _node_of(net: Network, lane_id: str) -> str:
    if lane_id.startswith(":"):
        return lane_id[1:].rsplit("_", 2)[0]
    return net.lane_edge(lane_id).to_node if lane_id in net.lanes else lane_id


def run_native(
    net: Network,
    net_file: Path,
    detectors_file: Path,
    scenario_dir: Path,
    scenario_id: str,
    sumo_seed: int,
    work_dir: Path,
) -> RunCheck:
    work_dir.mkdir(parents=True, exist_ok=True)
    demand_end = CONFIG.warmup_s + CONFIG.measure_s
    started = time.monotonic()
    sumo.run(
        [
            sumo.binary("sumo"), "-n", str(net_file),
            "-a", f"{detectors_file},{scenario_dir / VTYPES_FILE}",
            "-r", str(scenario_dir / ROUTES_FILE),
            "--begin", "0", "--end", str(demand_end + CONFIG.cooldown_max_s),
            "--seed", str(sumo_seed), "--time-to-teleport", str(CONFIG.time_to_teleport_s),
            "--no-step-log", "--log", "sumo.log", "--statistic-output", "stats.xml",
            "--tripinfo-output", "tripinfo.xml",
            "--tripinfo-output.write-unfinished", "true",
            "--tripinfo-output.write-undeparted", "true",
        ],
        cwd=work_dir,
    )  # fmt: skip
    wall = time.monotonic() - started
    stats = ET.parse(work_dir / "stats.xml").getroot()
    vehicles = stats.find("vehicles").attrib
    teleports = stats.find("teleports").attrib
    loaded = int(vehicles["loaded"])
    by_node = Counter(
        _node_of(net, lane)
        for _, lane in _TELEPORT.findall((work_dir / "sumo.log").read_text(errors="replace"))
    )
    arrivals, waits = [], []
    for trip in ET.parse(work_dir / "tripinfo.xml").getroot().iter("tripinfo"):
        arrival = float(trip.get("arrival"))
        if arrival >= 0:
            arrivals.append(arrival)
        waits.append(float(trip.get("waitingTime")) + float(trip.get("departDelay", 0)))
    running, waiting = int(vehicles["running"]), int(vehicles["waiting"])
    total = int(teleports["total"])
    share = total / loaded if loaded else 0.0
    return RunCheck(
        scenario_id=scenario_id,
        sumo_seed=sumo_seed,
        n_loaded=loaded,
        n_inserted=int(vehicles["inserted"]),
        n_arrived=len(arrivals),
        n_running_at_end=running,
        n_pending_insert=waiting,
        teleports=total,
        teleports_by_reason={k: int(teleports[k]) for k in ("jam", "yield", "wrongLane")},
        teleports_by_node=dict(by_node.most_common(10)),
        teleport_share=share,
        arrival_share=len(arrivals) / loaded if loaded else 0.0,
        drained_at_s=max(arrivals) if arrivals and running == waiting == 0 else None,
        mean_wait_s=sum(waits) / len(waits) if waits else 0.0,
        wall_s=round(wall, 1),
        passed=share < CONFIG.map_max_teleport_share,
    )


_STOP_REASON = {
    Stop.LIGHT: "gặp nút có đèn khác ngay phía trước",
    Stop.LOOP: "vòng xoay: chuỗi làn quay về chính nó",
    Stop.NO_STRAIGHT: "chỗ nhập làn không có kết nối đi thẳng (D-019)",
    Stop.NETWORK_EDGE: "làn ở rìa bản đồ, không có làn phía trước",
    Stop.MAX_LENGTH: "đủ chiều dài tối đa",
}


def short_detector_reason(row: LaneDetector, net: Network) -> str:
    reason = _STOP_REASON[row.stop]
    if net.lights[row.tls_id].n_green_phases < 2:
        reason += "; đèn một pha xanh, luôn chạy native, không vào state và reward (D-005)"
    return reason


def length_histogram(rows: list[LaneDetector]) -> list[tuple[str, int]]:
    lengths = [r.detector_len_m for r in rows]
    out = []
    for low, high in zip(LENGTH_BINS_M, LENGTH_BINS_M[1:], strict=False):
        out.append((f"[{low:g}, {high:g}) m", sum(low <= x < high for x in lengths)))
    out.append((f"= {LENGTH_BINS_M[-1]:g} m", sum(x >= LENGTH_BINS_M[-1] for x in lengths)))
    return out


def render_report(
    map_id: str, net: Network, rows: list[LaneDetector], runs: list[RunCheck], demand: str
) -> str:
    incoming = [r for r in rows if r.role == "in"]
    outgoing = [r for r in rows if r.role == "out"]
    short = sorted(
        (r for r in incoming if r.detector_len_m < SHORT_DETECTOR_M), key=lambda r: r.lane_id
    )
    n_green = Counter(light.n_green_phases for light in net.lights.values())
    threshold = CONFIG.map_max_teleport_share
    passed = all(r.passed for r in runs)
    lines = [
        f"# Kiểm tra bản đồ `{map_id}` (mốc 2)",
        "",
        "Sinh bằng `make map-check`; không sửa tay.",
        "",
        "## Kết luận",
        "",
        f"- Run native mức `{demand}`: **{'đạt' if passed else 'không đạt'}**. "
        f"{sum(r.passed for r in runs)}/{len(runs)} run có teleport dưới "
        f"{threshold:.0%} số xe được sinh ra (tính cả giai đoạn xả).",
        f"- Detector làn vào dưới {SHORT_DETECTOR_M:g} m: **{len(short)}** trên {len(incoming)} "
        "làn, mỗi làn có lý do ở bảng dưới.",
        "",
        "## Bản đồ",
        "",
        f"- {len(net.lights)} đèn; số pha xanh: "
        + ", ".join(f"{k} pha: {v} đèn" for k, v in sorted(n_green.items()))
        + f". {sum(v for k, v in n_green.items() if k >= 2)} đèn do model điều khiển.",
        f"- {len(incoming)} làn vào, {len(outgoing)} làn ra; "
        f"{len({r.detector_id for r in rows})} detector (dùng chung khi trùng đoạn phủ).",
        "",
        "## Phân bố chiều dài detector",
        "",
        "| Khoảng | Làn vào | Làn ra |",
        "| --- | --- | --- |",
    ]
    for (label, n_in), (_, n_out) in zip(
        length_histogram(incoming), length_histogram(outgoing), strict=True
    ):
        lines.append(f"| {label} | {n_in} | {n_out} |")
    stops = Counter(r.stop for r in incoming)
    lines += [
        "",
        "Lý do chuỗi làn vào dừng: "
        + ", ".join(f"`{s.value}` {stops[s]}" for s in Stop if stops[s])
        + ".",
        "",
        f"## Làn vào có detector dưới {SHORT_DETECTOR_M:g} m",
        "",
        "| Đèn | Làn | Dài làn (m) | Detector (m) | Lý do |",
        "| --- | --- | --- | --- | --- |",
    ]
    for r in short:
        lines.append(
            f"| `{r.tls_id}` | `{r.lane_id}` | {r.length_m:.1f} | {r.detector_len_m:.1f} | "
            f"{short_detector_reason(r, net)} |"
        )
    lines += [
        "",
        f"## Run native mức `{demand}`",
        "",
        "| Kịch bản | Xe sinh ra | Đến đích | Teleport | Tỷ lệ | jam / yield / wrongLane "
        "| Chờ TB W (s) | Mạng trống lúc (s) | Thời gian thật (s) |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for r in runs:
        t = r.teleports_by_reason
        drained = f"{r.drained_at_s:.0f}" if r.drained_at_s is not None else "chưa trống"
        lines.append(
            f"| `{r.scenario_id}` | {r.n_loaded} | {r.n_arrived} | {r.teleports} | "
            f"{r.teleport_share:.2%} | {t['jam']} / {t['yield']} / {t['wrongLane']} | "
            f"{r.mean_wait_s:.0f} | {drained} | {r.wall_s:.0f} |"
        )
    nodes = Counter()
    for r in runs:
        nodes.update(r.teleports_by_node)
    if nodes:
        top = ", ".join(f"`{n}` {c}" for n, c in nodes.most_common(10))
        lines += ["", f"Nút có nhiều teleport nhất (cộng mọi run): {top}."]
    lines += [
        "",
        "W = `waitingTime` + `departDelay` của mọi xe được sinh ra, kể cả xe chưa đến đích "
        "(D-018). Run kéo dài tối đa "
        f"{CONFIG.warmup_s + CONFIG.measure_s + CONFIG.cooldown_max_s} giây; xe chỉ xuất phát "
        f"trong [0, {CONFIG.warmup_s + CONFIG.measure_s}).",
        "",
    ]
    return "\n".join(lines)
