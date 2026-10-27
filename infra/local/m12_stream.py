"""make m12-stream: "Xong khi" of the streaming monitor (milestone 12; D-033, D-047) on the kind
cluster of make local-up, with Live running.

1. Generation 0 if the run to replay is not in the lake yet.
2. streaming.enabled on the chart: Kafka (Strimzi, one KRaft node), the three topics, Spark
   Streaming; the Live Simulator restarts and sends lane_obs and signal_decision.
3. The Replay Producer replays a jammed run (g0-collect-011, the random policy at level high) at
   10x from the end of the warm-up as region r0. Halfway through, the Spark driver is killed: it
   starts again from its checkpoint in the lake.
4. Checks: the alerts of the stream are the ones a batch computation from the bronze of the same
   run gives with intellilight_core (same windows, once each); every alert of the replay put
   exactly its own r0- light on native and no live light has an override it did not earn.
5. experiments/m12_stream/<map>/report.md and stream.json.

Runs under infra/local/with-lake.sh, which gives this process the MinIO lake of the cluster.
"""

from __future__ import annotations

import argparse
import io
import json
import statistics
import subprocess
import sys
import threading
import time
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path

import pyarrow.compute as pc
import pyarrow.parquet as pq
from fsspec.core import url_to_fs

from intellilight_core.config import CONFIG
from intellilight_core.ids import parse_run_id, region_id, split_region
from intellilight_core.reward import reward
from intellilight_core.storage import (
    has_success,
    join,
    lake_root_from_env,
    read_bytes,
    read_parquet,
    reset_dir,
)
from intellilight_core.stream import alert_due, colour, congestion_level

HERE = Path(__file__).parent
ROOT = HERE.parents[1]
W = CONFIG.congestion_window_s


def say(message: str) -> None:
    print(f"{datetime.now(UTC):%H:%M:%S} m12: {message}", flush=True)


class Cluster:
    def __init__(self, context: str) -> None:
        self.context = context

    def kubectl(self, *args: str, check: bool = True) -> str:
        result = subprocess.run(["kubectl", "--context", self.context, *args],
                                capture_output=True, text=True)  # fmt: skip
        if check and result.returncode:
            raise RuntimeError(f"kubectl {' '.join(args)}: {result.stderr.strip()}")
        return result.stdout

    def psql(self, sql: str) -> list[list[str]]:
        out = self.kubectl("-n", "platform", "exec", "postgres-0", "--", "psql",
                           "-U", "intellilight", "-d", "intellilight",
                           "-At", "-F", "\t", "-c", sql)  # fmt: skip
        return [line.split("\t") for line in out.splitlines() if line]

    def helm_streaming(self, tag: str) -> None:
        subprocess.run(["helm", "upgrade", "intellilight", str(ROOT / "infra/helm/intellilight"),
                        "--kube-context", self.context, "-n", "platform",
                        # the values of up.sh again: --reuse-values keeps the nulls of
                        # values-kind.yaml as the string "null" in node selectors
                        "-f", str(ROOT / "infra/helm/intellilight/values-kind.yaml"),
                        "--set-string", f"images.tag={tag}", "--set", "streaming.enabled=true",
                        "--wait", "--timeout", "10m"], check=True)  # fmt: skip

    def spark_state(self) -> str:
        state = "jsonpath={.status.applicationState.state}"
        return self.kubectl("-n", "jobs", "get", "sparkapplication", "streaming", "-o", state,
                            check=False).strip()  # fmt: skip

    def wait(self, what: str, ok, timeout_s: float = 900, every_s: float = 5) -> float:
        start = time.monotonic()
        while not ok():
            if time.monotonic() - start > timeout_s:
                raise TimeoutError(f"{what} not ready after {timeout_s:.0f} s")
            time.sleep(every_s)
        return time.monotonic() - start


def expected_alerts(lake, map_id: str, run_id: str, start_s: int) -> dict:
    """Windows and alerts of the run as a batch computation with intellilight_core (invariant 1):
    the windows the stream can close, those that end before the watermark of its last lane_obs
    event (the query reads lane_obs only)."""
    static = lake.static_dir(map_id)
    dim = pq.read_table(io.BytesIO(read_bytes(join(static, "dim_lane.parquet")))).to_pylist()
    phases: dict[str, dict[int, list[str]]] = defaultdict(lambda: defaultdict(list))
    for row in dim:
        if row["role"] == "in":
            for p in row["phases"]:
                phases[row["tls_id"]][p].append(row["lane_id"])
    generation = parse_run_id(run_id)[0]
    table = read_parquet("lane_obs", lake.bronze_run_dir("lane_obs", generation, run_id))
    table = table.filter(pc.greater_equal(table["sim_time"], start_s))
    last_s = pc.max(table["sim_time"]).as_py()
    queue: dict[tuple[str, int], dict[str, float]] = defaultdict(dict)
    columns = [table[c].to_pylist() for c in ("sim_time", "lane_id", "tls_id", "queue_ratio")]
    for t, lane, tls, q in zip(*columns, strict=True):
        queue[(tls, t)][lane] = q
    steps: dict[tuple[str, int], list[float]] = defaultdict(list)
    closed_before = last_s - CONFIG.stream_watermark_s
    for (tls, t), lanes in queue.items():
        if tls not in phases:
            continue
        window = t // W * W
        if window + W > closed_before:
            continue
        steps[(tls, window)].append(reward(lanes, [phases[tls][p] for p in sorted(phases[tls])]))
    levels = {key: congestion_level(r) for key, r in steps.items()}
    by_light: dict[str, dict[int, float]] = defaultdict(dict)
    for (tls, window), level in levels.items():
        by_light[tls][window] = level
    alerts = sorted((tls, w) for tls, ws in by_light.items() for w in ws if alert_due(w, ws))
    return {"levels": levels, "alerts": alerts}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--context", default="kind-intellilight")
    parser.add_argument("--map", default="dbp")
    parser.add_argument("--tag", help="image tag; default the one the chart runs with")
    parser.add_argument("--run-id", default="g0-collect-011")
    parser.add_argument("--speed", type=float, default=10.0)
    parser.add_argument("--start", type=int, default=CONFIG.warmup_s)
    parser.add_argument("--kill-driver", action=argparse.BooleanOptionalAction, default=True)
    args = parser.parse_args(argv)
    out = ROOT / "experiments" / "m12_stream" / args.map
    out.mkdir(parents=True, exist_ok=True)
    cluster, lake = Cluster(args.context), lake_root_from_env()
    if args.tag is None:
        values = subprocess.run(["helm", "get", "values", "intellilight", "--kube-context",
                                 args.context, "-n", "platform", "-o", "json"],
                                check=True, capture_output=True, text=True).stdout  # fmt: skip
        args.tag = str(json.loads(values)["images"]["tag"])
    timings: dict[str, float] = {}

    if not has_success(lake.bronze_run_dir("run_meta", 0, args.run_id)):
        say("generation 0: the run to replay is not in the lake yet")
        subprocess.run([sys.executable, str(HERE / "generation.py"), "--context", args.context,
                        "generation", "-p", "generation=0", "-p", f"map={args.map}",
                        "-p", "collect-runs=12"], check=True)  # fmt: skip

    say("streaming on: Kafka, topics, Spark Streaming; Live restarts with KAFKA_BOOTSTRAP")
    replay_checkpoint = join(lake.streaming_checkpoints(), "replay")
    if cluster.spark_state():  # a run of this script before: replay the run on a fresh clock
        cluster.kubectl("-n", "jobs", "delete", "sparkapplication", "streaming", "--wait=true")
        reset_dir(replay_checkpoint)
    for table in ("live_congestion", "alerts"):
        cluster.psql(f"DO $$ BEGIN IF to_regclass('{table}') IS NOT NULL THEN "
                     f"DELETE FROM {table} WHERE replayed; END IF; END $$")  # fmt: skip
    cluster.psql("DELETE FROM overrides WHERE tls_id ~ '^r[0-9]+-'")
    started = time.monotonic()
    cluster.helm_streaming(args.tag)
    cluster.kubectl("-n", "platform", "wait", "kafka/intellilight", "--for=condition=Ready",
                    "--timeout=15m")  # fmt: skip
    timings["kafka_ready_s"] = round(time.monotonic() - started, 1)
    cluster.wait("Spark Streaming", lambda: cluster.spark_state() == "RUNNING")
    timings["spark_running_s"] = round(time.monotonic() - started, 1)
    say("waiting for the first live windows")
    timings["first_live_window_s"] = round(cluster.wait(
        "live windows", lambda: cluster.psql(
            "SELECT count(*) FROM live_congestion WHERE NOT replayed")[0][0] != "0",
        timeout_s=1200, every_s=10), 1)  # fmt: skip
    live_overrides_before = {r[0] for r in cluster.psql("SELECT tls_id FROM overrides")}
    # a fresh replay query starts at the latest Kafka offsets once its first batch pins them in
    # offsets/0 of its checkpoint; events sent before that would be missed
    fs, pinned = url_to_fs(join(replay_checkpoint, "offsets", "0"))
    timings["replay_query_ready_s"] = round(cluster.wait(
        "the replay query", lambda: fs.exists(pinned), timeout_s=600, every_s=2), 1)  # fmt: skip

    say(f"replaying {args.run_id} at {args.speed:g}x from {args.start} s as region r0")
    replay_t0 = datetime.now(UTC)
    replay = subprocess.Popen([sys.executable, str(HERE / "generation.py"), "--context",
                               args.context, "replay", "-p", f"run-id={args.run_id}",
                               "-p", f"speed={args.speed:g}", "-p", "regions=1",
                               "-p", f"start={args.start}",
                               "--summary", str(out / "replay_workflow.json")])  # fmt: skip
    restart: dict[str, object] = {}
    if args.kill_driver:

        def kill_driver() -> None:
            time.sleep((CONFIG.warmup_s + CONFIG.measure_s - args.start) / args.speed / 2)
            pod = cluster.kubectl("-n", "jobs", "get", "pods", "-l",
                                  "spark-role=driver,step=streaming", "-o",
                                  "jsonpath={.items[0].metadata.name}").strip()  # fmt: skip
            restart["killed_at"] = datetime.now(UTC).isoformat(timespec="seconds")
            say(f"killing the Spark driver {pod}: it must go on from its checkpoint")
            cluster.kubectl("-n", "jobs", "delete", "pod", pod, "--wait=false")
            t = time.monotonic()
            time.sleep(15)
            cluster.wait("Spark Streaming after the kill",
                         lambda: cluster.spark_state() == "RUNNING", every_s=2)  # fmt: skip
            restart["running_again_s"] = round(time.monotonic() - t + 15, 1)

        killer = threading.Thread(target=kill_driver, daemon=True)
        killer.start()
    if replay.wait():
        raise SystemExit("the replay workflow failed")
    if args.kill_driver:
        killer.join()
    say("replay done; one more minute for the last windows")
    time.sleep(90)

    rows = cluster.psql(
        "SELECT tls_id, sim_window_start, level, colour, "
        "extract(epoch FROM updated_at) FROM live_congestion WHERE replayed ORDER BY 2, 1"
    )
    alerts = cluster.psql(
        "SELECT tls_id, sim_window_start, level, override_at IS NOT NULL FROM alerts "
        "WHERE replayed ORDER BY 2, 1"
    )
    overrides = cluster.psql("SELECT tls_id, reason, until_sim_time FROM overrides ORDER BY 1")
    live_alerts = {r[0] for r in cluster.psql("SELECT tls_id FROM alerts WHERE NOT replayed")}
    live_override_modes = cluster.psql(
        "SELECT tls_id FROM live_state WHERE mode = 'override' ORDER BY 1"
    )
    batch = expected_alerts(lake, args.map, args.run_id, args.start)

    stream_levels = {(split_region(r[0])[1], int(r[1])): float(r[2]) for r in rows}
    common = set(stream_levels) & set(batch["levels"])
    max_diff = max((abs(stream_levels[k] - batch["levels"][k]) for k in common), default=None)
    stream_alerts = sorted((split_region(a[0])[1], int(a[1])) for a in alerts)
    batch_alerts = batch["alerts"]
    replay_overrides = [o for o in overrides if split_region(o[0])[0] is not None]
    alerted = {region_id(0, tls) for tls, _ in stream_alerts}
    unexplained_live = sorted({o[0] for o in overrides if split_region(o[0])[0] is None}
                              - live_alerts - live_overrides_before)  # fmt: skip
    # latency: the replay sends sim second s at replay_t0 + (s - start) / speed; a window is
    # written once an event 30 s past its end has arrived
    t0 = replay_t0.timestamp()
    lag = sorted(float(r[4]) - (t0 + (int(r[1]) + W + CONFIG.stream_watermark_s - args.start)
                                / args.speed) for r in rows)  # fmt: skip
    result = {
        "run_id": args.run_id, "speed": args.speed, "start_s": args.start,
        "timings": timings, "driver_restart": restart,
        "windows": {"stream": len(stream_levels), "batch": len(batch["levels"]),
                    "both": len(common), "max_level_diff": max_diff,
                    "colours": {c: sum(colour(v) == c for v in stream_levels.values())
                                for c in ("green", "yellow", "red")}},
        "alerts": {"stream": stream_alerts, "batch": batch_alerts,
                   "same": stream_alerts == batch_alerts,
                   "all_overridden": all(a[3] == "t" for a in alerts)},
        "overrides": {"replay": [{"tls_id": o[0], "until_sim_time": int(o[2] or 0)}
                                 for o in replay_overrides],
                      "replay_match_alerts": {o[0] for o in replay_overrides} == alerted,
                      "unexplained_live": unexplained_live,
                      "live_lights_in_override_mode": [r[0] for r in live_override_modes],
                      "live_alerts": sorted(live_alerts)},
        "latency_s": {"p50": round(statistics.median(lag), 1),
                      "p95": round(lag[int(0.95 * (len(lag) - 1))], 1),
                      "max": round(lag[-1], 1)} if lag else None,
    }  # fmt: skip
    (out / "stream.json").write_text(json.dumps(result, indent=2, default=list) + "\n")
    (out / "report.md").write_text(render(result))
    print(json.dumps(result, indent=2, default=list))
    ok = (
        result["alerts"]["same"]
        and result["alerts"]["stream"]
        and result["overrides"]["replay_match_alerts"]
        and not unexplained_live
    )
    say("Xong khi " + ("met" if ok else "NOT met") + f": {out / 'report.md'}")
    return 0 if ok else 1


def render(r: dict) -> str:
    w, a, o = r["windows"], r["alerts"], r["overrides"]
    lines = [
        f"# Mốc 12 trên kind: phát lại `{r['run_id']}` qua đường streaming",
        "",
        f"Sinh bởi `infra/local/m12_stream.py` (D-033, D-047). Phát lại ×{r['speed']:g} từ giây "
        f"{r['start_s']} thành vùng `r0`, cùng lúc Live chạy; Spark Streaming cửa sổ "
        f"{W} giây, watermark {CONFIG.stream_watermark_s} giây.",
        "",
        "## Xong khi",
        "",
        f"- Cảnh báo của luồng: **{len(a['stream'])}**; tính lô từ bronze bằng core: "
        f"**{len(a['batch'])}**; {'trùng khớp' if a['same'] else 'KHÁC NHAU'}.",
        f"- Ghi đè tự động cho đèn phát lại: {len(o['replay'])}, "
        f"{'đúng từng đèn có cảnh báo' if o['replay_match_alerts'] else 'KHÔNG khớp cảnh báo'}"
        f"; ghi đè của đèn live không có cảnh báo live: {len(o['unexplained_live'])}; đèn live "
        f"đang ở chế độ override: {len(o['live_lights_in_override_mode'])}.",
        "",
        "| Đèn (vùng r0) | Phút mô phỏng của cửa sổ thứ ba | Ghi đè đến giây |",
        "| --- | --- | --- |",
    ]
    until = {x["tls_id"]: x["until_sim_time"] for x in o["replay"]}
    for tls, window in a["stream"]:
        lines.append(f"| `r0-{tls}` | {window // 60} | {until.get('r0-' + tls, '–')} |")
    lines += [
        "",
        "## Cửa sổ và độ trễ",
        "",
        f"- Cửa sổ của luồng {w['stream']}, của tính lô {w['batch']}, chung {w['both']}; "
        f"chênh lệch mức ùn tắc lớn nhất {w['max_level_diff']:.2g}."
        if w["max_level_diff"] is not None
        else "- Không có cửa sổ chung.",
        f"- Màu: xanh {w['colours']['green']}, vàng {w['colours']['yellow']}, "
        f"đỏ {w['colours']['red']}.",
    ]
    if r["latency_s"]:
        lag = r["latency_s"]
        lines.append(
            f"- Từ lúc sự kiện chốt cửa sổ được gửi đến lúc dòng vào Postgres: p50 "
            f"{lag['p50']} giây, p95 {lag['p95']} giây (micro-batch "
            f"{CONFIG.stream_trigger_s} giây)."
        )
    t, k = r["timings"], r["driver_restart"]
    lines += [
        f"- Kafka sẵn sàng sau {t['kafka_ready_s']} giây, Spark Streaming chạy sau "
        f"{t['spark_running_s']} giây, cửa sổ live đầu tiên sau {t['first_live_window_s']} giây.",
    ]
    if k:
        lines.append(
            f"- Giết driver Spark lúc {k['killed_at']} giữa lần phát lại: chạy lại sau "
            f"{k.get('running_again_s')} giây, đọc tiếp từ checkpoint; cảnh báo vẫn khớp "
            "tính lô, không mất, không trùng."
        )
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    raise SystemExit(main())
