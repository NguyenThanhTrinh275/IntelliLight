"""Take the Policy Service down while Live runs and measure FALLBACK and recovery (milestone 9).

    python infra/local/live_fault.py --context kind-intellilight --down 120 \
        --report experiments/m9_live/dbp

Waits until every light of the running Live round is on CLOUD and rl, scales the Deployment
policy-service to 0 for --down seconds of real time (E5(a): 2 minutes), scales it back, waits
until every light is on CLOUD and rl again, then writes report.md and events.jsonl. The timeline
comes from the JSON events the Live Simulator prints (link changes, program switches, status);
times are real seconds from the scale-down, and from the service being ready again for the
recovery. Exits non-zero unless every light that fell back recovered.
"""

from __future__ import annotations

import argparse
import json
import statistics
import subprocess
import sys
import threading
import time
from datetime import UTC, datetime
from pathlib import Path

NAMESPACE = "serving"


def _time(value: str) -> datetime:
    return datetime.fromisoformat(value)


def settled(status: dict, lights: int) -> bool:
    """Every light on CLOUD and on its rl program."""
    return status.get("cloud") == lights and status.get("on_rl") == lights


def analyse(events: list[dict], lights: int, down_at: datetime, ready_at: datetime) -> dict:
    """The outage seen by the lights: who fell back, when, and how long recovery took.

    lights comes from the round start, which the event stream lacks when the round began first.
    """
    after = [e for e in events if e["event"] in ("link", "program") and _time(e["at"]) >= down_at]

    def first(kind: str, key: str, value: str, since: datetime) -> dict[str, float]:
        out: dict[str, float] = {}
        for e in after:
            if e["event"] == kind and e[key] == value and _time(e["at"]) >= since:
                out.setdefault(e["tls_id"], (_time(e["at"]) - since).total_seconds())
        return out

    fallback = first("link", "state", "fallback", down_at)
    native = first("program", "program", "native", down_at)
    cloud = first("link", "state", "cloud", ready_at)
    rl = first("program", "program", "rl", ready_at)
    recovered = bool(fallback) and set(fallback) <= set(cloud) and set(native) <= set(rl)
    return {
        "lights": lights,
        "fallback_lights": sorted(fallback),
        "native_lights": sorted(native),
        "to_first_fallback_s": min(fallback.values(), default=None),
        "to_all_fallback_s": max(fallback.values(), default=None),
        "to_all_native_s": max(native.values(), default=None),
        "to_median_cloud_s": statistics.median(cloud.values()) if cloud else None,
        "to_all_cloud_s": max(cloud.values()) if recovered else None,
        "to_all_rl_s": max(rl.values()) if recovered else None,
        "recovered": recovered,
        "per_light": {k: {"fallback": fallback.get(k), "native": native.get(k),
                          "cloud": cloud.get(k), "rl": rl.get(k)} for k in sorted(fallback)},
    }  # fmt: skip


def _s(value: float | None) -> str:
    return "–" if value is None else f"{value:.1f}"


def render_report(map_id: str, result: dict, meta: dict) -> str:
    done = result["recovered"] and len(result["fallback_lights"]) == result["lights"]
    lines = [
        "# Mốc 9: tắt Policy Service khi Live đang chạy",
        "",
        f"Bản đồ `{map_id}`, {meta.get('date', '')}. Live Simulator chạy với k = {meta['speed']}; "
        f"Policy Service về 0 bản sao trong {meta['down_s']} giây thật rồi bật lại. "
        f"Image `{meta['image']}`. Quyết định: D-043.",
        "",
        "## Xong khi: tắt Policy Service thì đèn về FALLBACK rồi tự hồi phục",
        "",
        ("**Đạt.**" if done else "**Chưa đạt.**")
        + f" {len(result['fallback_lights'])} trên {result['lights']} đèn vào FALLBACK và "
        f"{len(result['native_lights'])} đèn chuyển sang chương trình native tại biên pha xanh; "
        + ("mọi đèn tự về CLOUD và về chương trình `rl`." if result["recovered"]
           else "có đèn không hồi phục."),
        "",
        "| Đại lượng | Giây thật |",
        "| --- | --- |",
        f"| Từ lúc tắt đến đèn đầu tiên vào FALLBACK | {_s(result['to_first_fallback_s'])} |",
        f"| Từ lúc tắt đến khi mọi đèn vào FALLBACK | {_s(result['to_all_fallback_s'])} |",
        f"| Từ lúc tắt đến khi mọi đèn chạy native | {_s(result['to_all_native_s'])} |",
        f"| Từ lúc dịch vụ sẵn sàng lại đến trung vị đèn về CLOUD | "
        f"{_s(result['to_median_cloud_s'])} |",
        f"| Từ lúc dịch vụ sẵn sàng lại đến khi mọi đèn về CLOUD | "
        f"{_s(result['to_all_cloud_s'])} |",
        f"| Từ lúc dịch vụ sẵn sàng lại đến khi mọi đèn về `rl` | {_s(result['to_all_rl_s'])} |",
        "",
        "## Từng đèn (giây thật)",
        "",
        "| Đèn | FALLBACK | native | CLOUD | `rl` |",
        "| --- | --- | --- | --- | --- |",
    ]  # fmt: skip
    for tls_id, t in result["per_light"].items():
        lines.append(f"| {tls_id} | {_s(t['fallback'])} | {_s(t['native'])} | {_s(t['cloud'])} "
                     f"| {_s(t['rl'])} |")  # fmt: skip
    lines += [
        "",
        "FALLBACK và native tính từ lúc tắt; CLOUD và `rl` tính từ lúc Policy Service sẵn sàng "
        "lại. Đèn chỉ hỏi ở điểm quyết định, nên cần 3 điểm quyết định không có trả lời để vào "
        "FALLBACK và 5 điểm có trả lời để về CLOUD (D-020); chuyển chương trình chỉ ở biên pha "
        "xanh nên đèn về native và về `rl` muộn hơn thêm tối đa một pha xanh.",
        "",
    ]
    return "\n".join(lines)


def _kubectl(context: str, *args: str) -> str:
    return subprocess.run(["kubectl", "--context", context, "-n", NAMESPACE, *args],
                          check=True, capture_output=True, text=True).stdout  # fmt: skip


class LiveLog:
    """The JSON lines of the Live Simulator, followed from now on."""

    def __init__(self, context: str) -> None:
        self.events: list[dict] = []
        self.proc = subprocess.Popen(
            ["kubectl", "--context", context, "-n", NAMESPACE, "logs", "-f",
             "deployment/live-simulator", "--since=1s"],
            stdout=subprocess.PIPE, text=True,
        )  # fmt: skip
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self) -> None:
        for line in self.proc.stdout:
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(event, dict) and "event" in event:
                self.events.append(event)

    def last_status(self) -> dict | None:
        return next((e for e in reversed(self.events) if e["event"] == "status"), None)

    def stop(self) -> None:
        self.proc.terminate()


def _lights(context: str, log: LiveLog) -> int:
    start = next((e for e in reversed(log.events) if e["event"] == "round"), None)
    if start and "lights" in start:
        return start["lights"]
    # the round started earlier: read its start from the pod log
    for line in _kubectl(context, "logs", "deployment/live-simulator").splitlines():
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if event.get("event") == "round" and event.get("state") == "start":
            start = event
    if start is None:
        raise RuntimeError("the Live Simulator has not started a round")
    return start["lights"]


def _wait_settled(log: LiveLog, lights: int, timeout_s: float, after: datetime) -> None:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        status = log.last_status()
        if status and _time(status["at"]) > after and settled(status, lights):
            return
        time.sleep(1)
    raise TimeoutError(f"not every light on CLOUD and rl within {timeout_s:.0f} s")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--context", required=True)
    parser.add_argument("--down", type=float, default=120.0, help="real seconds without service")
    parser.add_argument("--map", default="dbp")
    parser.add_argument("--report", type=Path, required=True, help="report directory")
    parser.add_argument("--timeout", type=float, default=900.0)
    args = parser.parse_args(argv)

    deployment = json.loads(_kubectl(args.context, "get", "deployment/live-simulator", "-o",
                                     "json"))  # fmt: skip
    container = deployment["spec"]["template"]["spec"]["containers"][0]
    speed = container["command"][container["command"].index("--speed") + 1]
    log = LiveLog(args.context)
    try:
        lights = _lights(args.context, log)
        print(f"waiting for all {lights} lights on CLOUD and rl", flush=True)
        _wait_settled(log, lights, args.timeout, datetime.now(UTC))
        down_at = datetime.now(UTC)
        print(f"{down_at:%H:%M:%S} scale policy-service to 0 for {args.down:.0f} s", flush=True)
        _kubectl(args.context, "scale", "deployment/policy-service", "--replicas=0")
        time.sleep(args.down)
        _kubectl(args.context, "scale", "deployment/policy-service", "--replicas=1")
        _kubectl(args.context, "rollout", "status", "deployment/policy-service", "--timeout=5m")
        ready_at = datetime.now(UTC)
        print(f"{ready_at:%H:%M:%S} policy-service ready again", flush=True)
        _wait_settled(log, lights, args.timeout, ready_at)
        time.sleep(2)
    finally:
        log.stop()
    result = analyse(log.events, lights, down_at, ready_at)
    args.report.mkdir(parents=True, exist_ok=True)
    meta = {"down_s": round(args.down), "speed": speed, "date": f"{down_at:%d/%m/%Y}",
            "image": container["image"].rsplit(":", 1)[-1]}  # fmt: skip
    (args.report / "report.md").write_text(render_report(args.map, result, meta), encoding="utf-8")
    with (args.report / "events.jsonl").open("w", encoding="utf-8") as f:
        for event in log.events:
            f.write(json.dumps(event) + "\n")
    print(json.dumps({k: v for k, v in result.items() if k != "per_light"}, indent=2))
    return 0 if result["recovered"] else 1


if __name__ == "__main__":
    sys.exit(main())
