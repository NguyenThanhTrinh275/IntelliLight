"""Exam report of a generation: the promotion decision and the tables behind it, as Markdown."""

from __future__ import annotations

from typing import Any

import numpy as np

from intellilight_core.config import CONFIG

_LEVELS = ("low", "mid", "high")
_KPI = (("mean_wait_s", "W (s)"), ("mean_travel_time_s", "đi (s)"),
        ("p95_travel_time_s", "đi p95 (s)"), ("arrival_rate", "đến đích"),
        ("n_teleports", "teleport"), ("mean_queue_ratio", "queue_ratio"),
        ("discounted_return", "return"))  # fmt: skip


def _fmt(value: Any, digits: int = 3) -> str:
    if value is None:
        return "–"
    if isinstance(value, bool):
        return "đạt" if value else "**trượt**"
    if isinstance(value, float):
        return f"{value:.{digits}f}"
    return str(value)


def _table(header: list[str], rows: list[list[Any]]) -> list[str]:
    lines = ["| " + " | ".join(header) + " |", "|" + " --- |" * len(header)]
    lines += ["| " + " | ".join(_fmt(v) for v in row) + " |" for row in rows]
    return lines


def render_report(generation: int, tables: dict[str, list[dict[str, Any]]]) -> str:
    decision = tables["promotion_decision"][0]
    kpi, nodes = tables["run_kpi"], tables["node_delay"]
    current = decision["current_version"] or "native"
    verdict = "thăng cấp" if decision["promoted"] else "không thăng cấp"
    wait = next(
        c
        for c in tables["policy_compare"]
        if (c["policy"], c["baseline"], c["demand"]) == ("candidate", "current", "all")
    )
    lines = [
        f"# Kỳ thi thế hệ {generation}: {decision['candidate_version']} {verdict}",
        "",
        f"Ứng viên `{decision['candidate_version']}`, model hiện tại `{current}`, "
        f"{len(kpi)} run thi. Sinh bởi `intellilight_spark_jobs.analytics` (D-041).",
        "",
        "## Bốn điều kiện",
        "",
    ]
    lines += _table(["#", "Điều kiện", "Giá trị", "Ngưỡng", "Kết quả"], [
        [1, "Chờ ít hơn: trung bình d so với model hiện tại (D-051)",
         f"{wait['mean_d']:.3f} (CI 95 % [{wait['ci_low']:.3f}, {wait['ci_high']:.3f}])", "< 0",
         decision["wait_ok"]],
        [2, "Tỷ lệ đến đích giảm (điểm %)", decision["arrival_drop_pp"],
         f"≤ {CONFIG.max_arrival_drop_pp}", decision["arrival_ok"]],
        [3, "Teleport ứng viên / hiện tại", f"{decision['teleports_candidate']} / "
         f"{decision['teleports_current']}", f"≤ {decision['teleport_limit']:.1f}",
         decision["teleport_ok"]],
        [4, f"Ô (đèn × hướng vào, ≥ {CONFIG.node_min_vehicles} xe) trễ trung vị > "
         f"{CONFIG.node_delay_factor} × native và hơn native quá "
         f"{CONFIG.node_delay_min_excess_s:g} giây (D-048)", decision["n_bad_cells"],
         f"≤ {100 * CONFIG.node_max_bad_share:g} % số ô được chấm", decision["node_ok"]],
    ])  # fmt: skip
    lines += ["", "## So sánh ghép cặp (log tỷ lệ thời gian chờ, D-023)", ""]
    lines += _table(["Chính sách", "So với", "Mức", "Cặp", "Trung bình d", "CI 95 %", "Thay đổi"],
                    [[c["policy"], c["baseline"], c["demand"], c["n_pairs"], c["mean_d"],
                      f"[{c['ci_low']:.3f}, {c['ci_high']:.3f}]", f"{100 * c['pct_change']:+.1f} %"]
                     for c in tables["policy_compare"]])  # fmt: skip
    lines += ["", "## KPI trung bình theo vai trò và mức lưu lượng", ""]
    rows = []
    for role in ("candidate", "current", "native"):
        for level in _LEVELS:
            runs = [r for r in kpi if r["role"] == role and r["demand"] == level]
            if not runs:
                continue
            row: list[Any] = [role, level, len(runs)]
            for column, _ in _KPI:
                values = [r[column] for r in runs if r[column] is not None]
                row.append(float(np.mean(values)) if values else None)
            rows.append(row)
    lines += _table(["Vai trò", "Mức", "Run", *[label for _, label in _KPI]], rows)
    native = {(n["tls_id"], n["in_edge_id"]): n for n in nodes if n["role"] == "native"}
    worst = sorted(
        ((n, native[(n["tls_id"], n["in_edge_id"])]) for n in nodes
         if n["role"] == "candidate" and (n["tls_id"], n["in_edge_id"]) in native
         and min(n["n_vehicles"], native[(n["tls_id"], n["in_edge_id"])]["n_vehicles"])
         >= CONFIG.node_min_vehicles),
        key=lambda pair: max(pair[0]["median_delay_s"], 1) / max(pair[1]["median_delay_s"], 1),
        reverse=True,
    )[:10]  # fmt: skip
    ope = tables["ope_compare"][0]
    lines += ["", "## FQE trên log Live so với kỳ thi (D-024)", ""]
    if ope["fqe_value"] is None:
        exam = _fmt(ope["exam_discounted_return"])
        lines.append(f"Chưa có bài học Live trước thế hệ {generation}: không có FQE. Return có "
                     f"chiết khấu của {ope['candidate_version']} trong kỳ thi: {exam} "
                     f"({ope['exam_runs']} run).")  # fmt: skip
    else:
        keys = (
            "candidate_version",
            "fqe_value",
            "fqe_lessons",
            "exam_discounted_return",
            "exam_runs",
            "gap",
        )
        lines += _table(["Ứng viên", "FQE (log Live)", "Bài học Live", "Return kỳ thi",
                         "Run thi", "Chênh lệch"], [[ope[k] for k in keys]])  # fmt: skip
    lines += ["", "## Mười ô trễ nhất so với native", ""]
    lines += _table(["Đèn", "Hướng vào", "Xe (ứng viên)", "Trễ trung vị ứng viên (s)",
                     "Trễ trung vị native (s)"],
                    [[c["tls_id"], c["in_edge_id"], c["n_vehicles"], c["median_delay_s"],
                      n["median_delay_s"]] for c, n in worst])  # fmt: skip
    return "\n".join(lines) + "\n"
