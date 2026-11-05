"""Milestone 3 report: rows, bytes and wall time of native runs, scaled to one generation."""

from __future__ import annotations

import os
import statistics
from collections.abc import Sequence

from intellilight_core.config import CONFIG
from intellilight_core.ids import Demand, parse_scenario_id
from intellilight_core.schema import BRONZE_TABLES

from ..scenario import sumo
from .run import RunSummary

# (demand, route_seed = sumo_seed, sublane resolution in m or None); collection seeds 1-999
MEASURE_PLAN: tuple[tuple[Demand, int, float | None], ...] = (
    (Demand.LOW, 1, None),
    (Demand.MID, 1, None),
    (Demand.HIGH, 1, None),
    (Demand.HIGH, 2, None),
    (Demand.HIGH, 3, None),
    (Demand.HIGH, 1, 0.8),  # motorcycle sublane model (architecture: Xe máy)
)
# Runs of one generation used for the estimate (architecture: Ước tính khối lượng: 136 runs,
# i.e. 64 collection runs and 72 evaluation runs)
GENERATION_RUNS = 136
_MB = 1024 * 1024


def _lateral(run: RunSummary) -> str | None:
    args = run.sumo_args
    return args[args.index("--lateral-resolution") + 1] if "--lateral-resolution" in args else None


def _level(run: RunSummary) -> str:
    return parse_scenario_id(run.scenario_id)[1].value


def render_report(map_id: str, runs: Sequence[RunSummary]) -> str:
    base = [r for r in runs if _lateral(r) is None]
    by_level: dict[str, list[RunSummary]] = {}
    for r in base:
        by_level.setdefault(_level(r), []).append(r)

    def per_level(value) -> float:
        """Levels weigh equally, as in the 24 evaluation scenarios (3 levels x 8 seeds)."""
        return statistics.mean(statistics.median(value(r) for r in rs) for rs in by_level.values())

    lines = [
        f"# Một run native ghi đủ 5 bảng bronze trên `{map_id}` (mốc 3)",
        "",
        "Sinh bằng `make run-measure`; không sửa tay.",
        "",
        f"- {sumo.version()}, `libsumo` nạp từ `SUMO_HOME`; máy có {os.cpu_count()} CPU logic, "
        "mỗi run dùng một tiến trình (một lõi).",
        f"- Mỗi run: warm-up {CONFIG.warmup_s} s, đo {CONFIG.measure_s} s, xả tối đa "
        f"{CONFIG.cooldown_max_s} s, dừng sớm khi mạng trống (D-018). Thời gian thật gồm cả đọc "
        "đầu vào, đọc output của SUMO và ghi Parquet vào lake.",
        "",
        "## Từng run",
        "",
        "| Run | Kịch bản | Làn con | Xe | Hết lúc (s) | Xả (s) | Teleport "
        "| SUMO + vòng 5 s (s) | Tổng (s) | Tốc độ (s mô phỏng / s thật) | MB |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for r in runs:
        lines.append(
            f"| `{r.run_id}` | `{r.scenario_id}` | {_lateral(r) or 'không'} | {r.n_loaded} | "
            f"{r.sim_end_s} | {r.cooldown_s} | {r.n_teleports} | {r.wall_sim_s:.1f} | "
            f"{r.wall_total_s:.1f} | {r.sim_speed:.0f} | {sum(r.bytes.values()) / _MB:.1f} |"
        )
    lines += [
        "",
        "## Số dòng và dung lượng mỗi bảng",
        "",
        "| Run | " + " | ".join(f"`{t}`" for t in BRONZE_TABLES) + " |",
        "| --- |" + " --- |" * len(BRONZE_TABLES),
    ]
    for r in runs:
        cells = [f"{r.rows[t]:,} ({r.bytes[t] / _MB:.2f} MB)" for t in BRONZE_TABLES]
        lines.append(f"| `{r.run_id}` | " + " | ".join(cells) + " |")
    rows = {t: per_level(lambda r, t=t: r.rows[t]) for t in BRONZE_TABLES}
    size = per_level(lambda r: sum(r.bytes.values()))
    wall = per_level(lambda r: r.wall_total_s)
    lines += [
        "",
        f"## Ước tính một thế hệ {GENERATION_RUNS} run",
        "",
        "Trung bình của trung vị từng mức lưu lượng (không tính run làn con):",
        "",
        "| Đại lượng | Một run | Một thế hệ |",
        "| --- | --- | --- |",
    ]
    for t in BRONZE_TABLES:
        lines.append(f"| Dòng `{t}` | {rows[t]:,.0f} | {rows[t] * GENERATION_RUNS:,.0f} |")
    total = sum(rows.values())
    lines += [
        f"| Tổng số dòng | {total:,.0f} | {total * GENERATION_RUNS:,.0f} |",
        f"| Dung lượng Parquet | {size / _MB:.1f} MB | "
        f"{size * GENERATION_RUNS / _MB / 1024:.2f} GB |",
        f"| Thời gian thật trên một lõi | {wall:.1f} s | "
        f"{wall * GENERATION_RUNS / 3600:.2f} giờ-lõi |",
    ]
    lateral = [r for r in runs if _lateral(r) is not None]
    if lateral:
        lines += ["", "## Mô hình làn con cho xe máy", ""]
        for r in lateral:
            same = [b for b in base if b.scenario_id == r.scenario_id]
            if same:
                ratio = r.wall_sim_s / statistics.median(b.wall_sim_s for b in same)
                lines.append(
                    f"- `{r.scenario_id}` với `--lateral-resolution {_lateral(r)}`: SUMO và vòng "
                    f"5 s mất {r.wall_sim_s:.1f} s, gấp {ratio:.1f} lần run cùng kịch bản không "
                    f"bật; {r.n_teleports} teleport."
                )
    lines.append("")
    return "\n".join(lines)
