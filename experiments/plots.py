"""Charts and summary of milestone 13 (architecture: Thí nghiệm và cách đo, D-050).

    uv run python experiments/plots.py experiments/m13_aws/dbp/results.csv \
        experiments/m13_aws/dbp/charts [--generations-dir <gold generation_summary>] \
        [--final-test experiments/m13_aws/dbp/final_test/final_test.json]

Reads the rows of results.csv (rule 6) and writes one PNG per experiment that has data, plus
summary.md: a table and one sentence with numbers per experiment, for the slides. E5b is a few
headline numbers, so it is a sentence, not a chart. E4 is the batch pool over a session, from
--e4-metrics; --compare (gold/policy_compare) adds every candidate to E8, since the current
model alone hides a candidate that got worse. Medians over repeats (rule 3).
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import math
import statistics
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.ticker import MaxNLocator  # noqa: E402

# Reference palette of the dataviz method (validated: categorical slots 1-4 on a light surface;
# slots 3 and 4 sit below 3:1, so every series is labelled directly)
SERIES = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100"]
SURFACE, INK, INK_2, MUTED, GRID, AXIS = ("#fcfcfb", "#0b0b0b", "#52514e", "#898781", "#e1e0d9",
                                          "#c3c2b7")  # fmt: skip
E2_P95_LIMIT_MS = 50  # architecture, E2: lights one replica serves with p95 under this


def _params(text: str) -> dict[str, str]:
    return dict(item.split("=", 1) for item in text.split(";") if item)


def _rows(rows: list[dict[str, str]], experiment: str) -> list[dict[str, Any]]:
    return [{**r, **_params(r["params"]), "value": float(r["value"])}
            for r in rows if r["experiment"] == experiment]  # fmt: skip


def e1_table(rows: list[dict[str, str]]) -> list[dict[str, Any]]:
    by: dict[int, list[float]] = defaultdict(list)
    runs = {}
    for r in _rows(rows, "E1"):
        if r["metric"] == "seconds":
            by[int(r["workers"])].append(r["value"])
            runs[int(r["workers"])] = int(r["runs"])
    if 1 not in by:
        return []
    t1 = statistics.median(by[1])
    table = []
    for n in sorted(by):
        median = statistics.median(by[n])
        table.append({"workers": n, "median_s": median, "min_s": min(by[n]), "max_s": max(by[n]),
                      "repeats": len(by[n]), "speedup": t1 / median,
                      "efficiency": t1 / median / n,
                      "runs_per_hour": runs[n] / median * 3600})  # fmt: skip
    return table


def e2_table(rows: list[dict[str, str]]) -> list[dict[str, Any]]:
    by: dict[tuple[str, int], dict[str, Any]] = {}
    for r in _rows(rows, "E2"):
        key = (r["hpa"], int(r["lights"]))
        by.setdefault(key, {"hpa": key[0], "lights": key[1]})[r["metric"]] = r["value"]
    return [by[k] for k in sorted(by)]


def e3_table(rows: list[dict[str, str]]) -> list[dict[str, Any]]:
    by: dict[tuple[float, int], list[float]] = defaultdict(list)
    for r in _rows(rows, "E3"):
        if r["metric"] == "seconds":
            by[(float(r["share"]), int(r["executors"]))].append(r["value"])
    table = []
    for (share, n), values in sorted(by.items()):
        base = by.get((share, 1))
        median = statistics.median(values)
        table.append({"share": share, "executors": n, "median_s": median,
                      "speedup": statistics.median(base) / median if base else None})  # fmt: skip
    return table


def e2_conclusion(table: list[dict[str, Any]]) -> str:
    """The most lights each mode served under the p95 limit of E2 without errors."""
    parts = []
    for hpa, name in (("off", "Một bản sao"), ("on", "HPA bật")):
        served = [r for r in table if r["hpa"] == hpa and not r.get("error_rate")
                  and r.get("p95_ms", math.inf) < E2_P95_LIMIT_MS]  # fmt: skip
        if not served:
            continue
        best = max(served, key=lambda r: r["lights"])
        replicas = f" với {best['max_replicas']:.0f} bản sao" if hpa == "on" else ""
        parts.append(f"{name}: tới {best['lights']} đèn{replicas} (p95 {best['p95_ms']:.1f} ms)")
    return "; ".join(parts) + f", p95 dưới {E2_P95_LIMIT_MS} ms và không lỗi." if parts else ""


def e3_conclusion(table: list[dict[str, Any]]) -> str:
    """The fastest executor count on the largest share of the data."""
    share = max(r["share"] for r in table)
    best = min((r for r in table if r["share"] == share), key=lambda r: r["median_s"])
    return (f"Với {round(100 * share)} % số run, nhanh nhất ở {best['executors']} executor, "
            f"speedup {_fmt(best['speedup'], 2)} so với 1 executor.")  # fmt: skip


def _metric(rows: list[dict[str, str]], experiment: str, metric: str) -> float | None:
    values = [r["value"] for r in _rows(rows, experiment) if r["metric"] == metric]
    return statistics.median(values) if values else None


def _axes(title: str, xlabel: str, ylabel: str):  # noqa: ANN202 (matplotlib types)
    fig, ax = plt.subplots(figsize=(7.2, 4.2), dpi=150)
    fig.patch.set_facecolor(SURFACE)
    ax.set_facecolor(SURFACE)
    ax.set_title(title, loc="left", color=INK, fontsize=12, fontweight="bold")
    ax.set_xlabel(xlabel, color=INK_2)
    ax.set_ylabel(ylabel, color=INK_2)
    ax.grid(True, color=GRID, linewidth=0.6)
    ax.set_axisbelow(True)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(AXIS)
    ax.tick_params(colors=MUTED)
    return fig, ax


def _line(ax, xs, ys, i: int, label: str) -> None:  # noqa: ANN001
    ax.plot(xs, ys, color=SERIES[i], linewidth=2, marker="o", markersize=6,
            markeredgecolor=SURFACE, markeredgewidth=1.5, label=label)  # fmt: skip
    ax.annotate(label, (xs[-1], ys[-1]), xytext=(6, 0), textcoords="offset points",
                color=INK_2, fontsize=9, va="center")  # fmt: skip


def _save(fig, path: Path) -> Path:  # noqa: ANN001
    fig.tight_layout()
    fig.savefig(path, facecolor=SURFACE)
    plt.close(fig)
    return path


def chart_e1(table: list[dict[str, Any]], path: Path) -> Path:
    fig, ax = _axes("E1: tăng tốc bước thu thập", "Số worker song song", "Speedup S(n)")
    xs = [r["workers"] for r in table]
    ax.plot(xs, xs, color=MUTED, linewidth=1, linestyle="--")
    ax.annotate("lý tưởng", (xs[-1], xs[-1]), xytext=(6, 0), textcoords="offset points",
                color=MUTED, fontsize=9, va="center")  # fmt: skip
    _line(ax, xs, [r["speedup"] for r in table], 0, "đo được")
    ax.set_xscale("log", base=2)
    ax.set_xticks(xs, [str(x) for x in xs])
    return _save(fig, path)


def chart_e2(table: list[dict[str, Any]], path: Path) -> Path:
    fig, ax = _axes("E2: độ trễ Policy Service theo số đèn", "Số đèn (mỗi đèn 1 request / 5 giây)",
                    "Độ trễ p95 (ms)")  # fmt: skip
    for i, mode in enumerate(("off", "on")):
        rows = [r for r in table if r["hpa"] == mode and "p95_ms" in r]
        if rows:
            _line(
                ax,
                [r["lights"] for r in rows],
                [r["p95_ms"] for r in rows],
                i,
                f"HPA {'tắt' if mode == 'off' else 'bật'}",
            )
    ax.set_xscale("log")
    levels = sorted({r["lights"] for r in table})
    ax.set_xticks(levels, [str(n) for n in levels])
    ax.minorticks_off()
    ax.legend(frameon=False, loc="upper left", labelcolor=INK_2)
    return _save(fig, path)


def chart_e3(table: list[dict[str, Any]], path: Path) -> Path:
    fig, ax = _axes(
        "E3: thời gian Spark etl theo số executor", "Số executor", "Thời gian job (giây)"
    )
    shares = sorted({r["share"] for r in table})
    for i, share in enumerate(shares):
        rows = [r for r in table if r["share"] == share]
        _line(ax, [r["executors"] for r in rows], [r["median_s"] for r in rows], i % 4,
              f"{round(100 * share)} % số run")  # fmt: skip
    xs = sorted({r["executors"] for r in table})
    ax.set_xscale("log", base=2)
    ax.set_xticks(xs, [str(x) for x in xs])
    ax.legend(frameon=False, loc="upper right", labelcolor=INK_2)
    return _save(fig, path)


def chart_e6(rows: list[dict[str, str]], path: Path) -> Path | None:
    gens = [r for r in _rows(rows, "E6") if r.get("scope") == "generation"
            and r["metric"] == "total"]  # fmt: skip
    if not gens:
        return None
    fig, ax = _axes("E6: chi phí mỗi thế hệ", "Workflow thế hệ", "USD")
    names = [g["workflow"] for g in gens]
    ax.bar(range(len(gens)), [g["value"] for g in gens], color=SERIES[0], width=0.6)
    ax.set_xticks(range(len(gens)), names, rotation=30, ha="right", fontsize=8)
    for i, g in enumerate(gens):
        ax.annotate(f"${g['value']:.2f}", (i, g["value"]), xytext=(0, 3),
                    textcoords="offset points", ha="center", color=INK_2, fontsize=9)  # fmt: skip
    return _save(fig, path)


def generation_curve(directory: Path) -> list[dict[str, Any]]:
    """Rows of gold/generation_summary fetched from the lake (one directory per generation)."""
    import pyarrow.parquet as pq

    rows = []
    for path in sorted(directory.rglob("*.parquet")):
        rows += pq.read_table(io.BytesIO(path.read_bytes())).to_pylist()
    return sorted(rows, key=lambda r: r["generation"])


def curve_points(curve: list[dict[str, Any]]) -> list[tuple[int, float, float, float]]:
    """(generation, change vs native, CI low, CI high) in percent; the interval is stored in d."""
    return [(r["generation"], 100 * r["vs_native_pct_change"],
             100 * math.expm1(r["vs_native_ci_low"]), 100 * math.expm1(r["vs_native_ci_high"]))
            for r in curve if r.get("vs_native_pct_change") is not None]  # fmt: skip


def candidate_scores(directory: Path) -> list[dict[str, Any]]:
    """Every candidate against native and current, over all levels, in percent.

    Rows of gold/policy_compare fetched from the lake; the generation is the directory name.
    """
    import pyarrow.parquet as pq

    scores = []
    for path in sorted(directory.rglob("*.parquet")):
        rows = pq.read_table(io.BytesIO(path.read_bytes())).to_pylist()
        pick = {r["baseline"]: r for r in rows
                if r["policy"] == "candidate" and r["demand"] == "all"}  # fmt: skip
        native = pick["native"]
        current = pick.get("current")
        scores.append({"generation": int(path.parent.name.split("=")[1]),
                       "vs_native": 100 * native["pct_change"],
                       "low": 100 * math.expm1(native["ci_low"]),
                       "high": 100 * math.expm1(native["ci_high"]),
                       "vs_current": 100 * current["pct_change"] if current else None})  # fmt: skip
    return sorted(scores, key=lambda s: s["generation"])


def chart_e8(
    curve: list[dict[str, Any]], path: Path, candidates: list[dict[str, Any]] | None = None
) -> Path | None:
    points = curve_points(curve)
    if not points and not candidates:
        return None
    title = "E8: ứng viên và model hiện tại so với native" if candidates else \
        "E8: model hiện tại so với native"  # fmt: skip
    fig, ax = _axes(title, "Thế hệ", "Thời gian chờ so với native (%)")
    ax.axhline(0, color=AXIS, linewidth=1)
    ticks: set[int] = set()
    if points:
        xs, ys, low, high = (list(column) for column in zip(*points, strict=True))
        ax.fill_between(xs, low, high, color=SERIES[0], alpha=0.15, linewidth=0)
        _line(ax, xs, ys, 0, "model hiện tại")
        ticks.update(xs)
    if candidates:
        xs = [c["generation"] for c in candidates]
        ax.fill_between(xs, [c["low"] for c in candidates], [c["high"] for c in candidates],
                        color=SERIES[1], alpha=0.15, linewidth=0)  # fmt: skip
        _line(ax, xs, [c["vs_native"] for c in candidates], 1, "ứng viên")
        ticks.update(xs)
    ax.set_xticks(sorted(ticks))
    return _save(fig, path)


def chart_e4(metrics: dict[str, Any], path: Path) -> Path | None:
    """The batch pool over one session: up from 0 nodes for each step, back to 0 after it."""
    series = metrics["queries"]["batch_nodes"]["series"]
    if not series:
        return None
    values = series[0]["values"]
    start = float(values[0][0])
    minutes = [(float(t) - start) / 60 for t, _ in values]
    fig, ax = _axes("E4: số node pool batch theo thời gian", "Phút từ đầu buổi", "Số node")
    ax.step(minutes, [float(n) for _, n in values], where="post", color=SERIES[0], linewidth=2)
    ax.set_ylim(bottom=0)
    ax.yaxis.set_major_locator(MaxNLocator(integer=True))
    return _save(fig, path)


def _fmt(value: float | None, digits: int = 1) -> str:
    return "–" if value is None else f"{value:.{digits}f}"


def _pct(value: float | None) -> str:
    return "–" if value is None else f"{value:+.1f} %"


def summary(
    rows: list[dict[str, str]],
    curve: list[dict[str, Any]],
    final: dict | None,
    candidates: list[dict[str, Any]] | None = None,
) -> str:
    lines = ["# Mốc 13: kết quả đo", "", "Sinh bởi `experiments/plots.py` từ `results.csv`; "
             "trung vị qua các lần lặp (quy tắc 3).", ""]  # fmt: skip
    e1 = e1_table(rows)
    if e1:
        last = e1[-1]
        lines += ["## E1: mở rộng mô phỏng", "",
                  f"S({last['workers']}) = {last['speedup']:.1f}, hiệu suất "
                  f"{100 * last['efficiency']:.0f} %: {last['runs_per_hour']:.0f} run mỗi giờ "
                  f"so với {e1[0]['runs_per_hour']:.0f} với 1 worker.", "",
                  "| Worker | Trung vị (s) | Min–max | Lặp | S(n) | Hiệu suất |",
                  "| --- | --- | --- | --- | --- | --- |"]  # fmt: skip
        lines += [f"| {r['workers']} | {r['median_s']:.0f} | {r['min_s']:.0f}–{r['max_s']:.0f} | "
                  f"{r['repeats']} | {r['speedup']:.2f} | {100 * r['efficiency']:.0f} % |"
                  for r in e1]  # fmt: skip
        lines.append("")
    e2 = e2_table(rows)
    if e2:
        lines += ["## E2: hiệu năng phục vụ", "", e2_conclusion(e2), "",
                  "| HPA | Đèn | p50 (ms) | p95 (ms) | p99 (ms) | Lỗi | Bản sao |",
                  "| --- | --- | --- | --- | --- | --- | --- |"]  # fmt: skip
        lines += [f"| {r['hpa']} | {r['lights']} | {_fmt(r.get('p50_ms'))} | "
                  f"{_fmt(r.get('p95_ms'))} | {_fmt(r.get('p99_ms'))} | "
                  f"{_fmt(100 * r['error_rate'] if 'error_rate' in r else None, 2)} % | "
                  f"{_fmt(r.get('max_replicas'), 0)} |" for r in e2]  # fmt: skip
        lines.append("")
    e3 = e3_table(rows)
    if e3:
        lines += ["## E3: mở rộng Spark", "", e3_conclusion(e3), "",
                  "| Dữ liệu | Executor | Trung vị (s) | Speedup |",
                  "| --- | --- | --- | --- |"]  # fmt: skip
        lines += [f"| {round(100 * r['share'])} % | {r['executors']} | {r['median_s']:.0f} | "
                  f"{_fmt(r['speedup'], 2)} |" for r in e3]  # fmt: skip
        lines.append("")
    first, zero = _metric(rows, "E4", "first_pod_running_s"), _metric(rows, "E4", "scale_to_zero_s")
    if first is not None or zero is not None:
        parts = []
        if first is not None:
            parts.append(f"pod đầu tiên chạy sau {first:.0f} giây khi pool `batch` từ 0 node")
        if zero is not None:
            parts.append(f"pool về 0 node {zero:.0f} giây sau lần chạy cuối")
        lines += ["## E4: co giãn tự động", "", "; ".join(parts).capitalize() + ".", ""]
    extra, same = _metric(rows, "E5b", "extra_seconds"), _metric(rows, "E5b", "same_data_runs")
    if extra is not None:
        runs = _rows(rows, "E5b")[0]["runs"]
        lines += ["## E5b: mất một node Spot", "",
                  f"Thêm {extra:.0f} giây so với trung vị cùng mức; {same:.0f}/{runs} run có dữ "
                  "liệu giống hệt lần chạy trước (D-027).", ""]  # fmt: skip
    gens = [r for r in _rows(rows, "E6") if r.get("scope") == "generation"]
    if gens:
        per = [r["value"] for r in gens if r["metric"] == "per_1000_runs"]
        month = _metric(rows, "E6", "month")
        lines += ["## E6: chi phí", "",
                  f"Trung vị ${statistics.median(per):.2f} mỗi 1000 run; phục vụ 1000 đèn một "
                  f"tháng khoảng ${_fmt(month, 0)}.", ""]  # fmt: skip
        for r in _rows(rows, "E6"):
            if r.get("scope") == "bill":
                lines += [f"Hóa đơn Cost Explorer theo tag `project` từ {r['from']} đến trước "
                          f"{r['to']}: ${r['value']:.2f}.", ""]  # fmt: skip
    if curve:
        scores = {c["generation"]: c for c in candidates or []}
        extra = "Ứng viên so với native | Ứng viên so với model hiện tại | " if scores else ""
        rule = "--- | --- | " if scores else ""
        lines += ["## E8: đường cong học", "",
                  f"| Thế hệ | Ứng viên | Thăng cấp | {extra}Model hiện tại so với native |",
                  f"| --- | --- | --- | {rule}--- |"]  # fmt: skip
        for r in curve:
            score = scores.get(r["generation"])
            cells = ""
            if scores:
                against = score["vs_current"] if score and r.get("previous_version") else None
                cells = f"{_pct(score['vs_native'] if score else None)} | {_pct(against)} | "
            current = r.get("vs_native_pct_change")
            lines.append(f"| {r['generation']} | {r['candidate_version']} | "
                         f"{'có' if r['promoted'] else 'không'} | {cells}"
                         f"{_pct(100 * current if current is not None else None)} |")  # fmt: skip
        lines.append("")
    if final:
        overall = next(c for c in final["compare"] if c["demand"] == "all")
        lines += ["## E8: tập kiểm tra cuối", "",
                  f"{final['current']} chờ {100 * overall['pct_change']:+.1f} % so với native "
                  f"trên {overall['n_pairs']} kịch bản chưa từng dùng để chọn model.",
                  ""]  # fmt: skip
    return "\n".join(lines)


def render_all(
    results: Path,
    out: Path,
    generations: Path | None = None,
    final_test: Path | None = None,
    compare: Path | None = None,
    e4_metrics: Path | None = None,
) -> list[Path]:
    with results.open(newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    out.mkdir(parents=True, exist_ok=True)
    written = []
    if table := e1_table(rows):
        written.append(chart_e1(table, out / "e1.png"))
    if table := e2_table(rows):
        written.append(chart_e2(table, out / "e2.png"))
    if table := e3_table(rows):
        written.append(chart_e3(table, out / "e3.png"))
    if path := chart_e6(rows, out / "e6.png"):
        written.append(path)
    if e4_metrics and (path := chart_e4(json.loads(e4_metrics.read_text()), out / "e4.png")):
        written.append(path)
    curve = generation_curve(generations) if generations else []
    candidates = candidate_scores(compare) if compare else None
    if curve and (path := chart_e8(curve, out / "e8.png", candidates)):
        written.append(path)
    final = json.loads(final_test.read_text()) if final_test else None
    (out / "summary.md").write_text(summary(rows, curve, final, candidates), encoding="utf-8")
    written.append(out / "summary.md")
    return written


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("results", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--generations-dir", type=Path, help="fetched gold/generation_summary")
    parser.add_argument("--final-test", type=Path, help="final_test.json")
    parser.add_argument("--compare", type=Path, help="fetched gold/policy_compare")
    parser.add_argument("--e4-metrics", type=Path, help="metrics.json of the session of E4")
    args = parser.parse_args(argv)
    for path in render_all(
        args.results, args.out, args.generations_dir, args.final_test, args.compare, args.e4_metrics
    ):
        print(path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
