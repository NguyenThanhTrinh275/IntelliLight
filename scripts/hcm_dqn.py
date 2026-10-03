"""DQN điều khiển một đèn trong bản đồ Điện Biên Phủ.

Luồng: đọc trạng thái → DQN chọn pha xanh → SUMO chạy delta_time giây → nhận reward.

Chạy (train):
    uv run python scripts/hcm_dqn.py --mode train --train-steps 20000 --episode-seconds 1800

Chạy (so sánh DQN vs fixed):
    uv run python scripts/hcm_dqn.py --mode eval --eval-seeds 42 43 44

Xem GUI:
    uv run python scripts/hcm_dqn.py --mode view
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
from pathlib import Path
from statistics import mean

from stable_baselines3 import DQN
from sumo_rl import SumoEnvironment


# ── Đường dẫn cố định ─────────────────────────────────────────────────────────
ROOT = Path(__file__).resolve().parents[1]
SCENARIO = ROOT / "scenarios/hcm_dien_bien_phu"
NET_FILE = SCENARIO / "osm.net.xml.gz"
ROUTE_FILES = [SCENARIO / f"osm.{kind}.trips.xml" for kind in ("bus", "motorcycle", "passenger")]

# ── Hằng số cấu hình (có thể override qua CLI) ────────────────────────────────
TS_ID = "411926415"          # Điện Biên Phủ – Trần Quốc Thảo
DELTA_TIME = 5               # SUMO chạy 5s giữa hai lần DQN quyết định
YELLOW_TIME = 2              # Thời gian đèn vàng khi đổi pha
MIN_GREEN = 5                # Thời gian xanh tối thiểu (s)
REWARD_FN = "diff-waiting-time"
GUI_DELAY_MS = 100

DQN_PARAMS: dict = dict(
    learning_rate=0.001,
    learning_starts=200,
    buffer_size=50_000,
    batch_size=32,
    gamma=0.99,
    target_update_interval=500,
    exploration_fraction=0.3,
    exploration_final_eps=0.05,
)


# ── Environment ───────────────────────────────────────────────────────────────
class OneSignalEnv(SumoEnvironment):
    """Mở toàn bản đồ; chỉ TS_ID được DQN điều khiển (55 đèn còn lại chạy actuated)."""

    def __init__(self, **kwargs):
        super().__init__(reward_fn={TS_ID: REWARD_FN}, **kwargs)
        self.ts_ids = [TS_ID]
        self.observations = {TS_ID: None}
        self.rewards = {TS_ID: None}


def make_env(*, episode_seconds: int, seed: int, fixed: bool = False, use_gui: bool = False) -> OneSignalEnv:
    extra = "--ignore-route-errors false --no-step-log true --tls.actuated.jam-threshold 30"
    if use_gui:
        extra += f" --delay {GUI_DELAY_MS}"
    return OneSignalEnv(
        net_file=str(NET_FILE),
        route_file=",".join(map(str, ROUTE_FILES)),
        single_agent=True,
        use_gui=use_gui,
        num_seconds=episode_seconds,
        sumo_seed=seed,
        delta_time=DELTA_TIME,
        yellow_time=YELLOW_TIME,
        min_green=MIN_GREEN,
        time_to_teleport=300,
        add_system_info=True,
        fixed_ts=fixed,
        sumo_warnings=False,
        additional_sumo_cmd=extra,
    )


# ── SHA256 để ghi metadata ────────────────────────────────────────────────────
def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


# ── Train ─────────────────────────────────────────────────────────────────────
def train(args: argparse.Namespace, model_path: Path) -> None:
    print(f"[TRAIN] {args.train_steps} steps | episode {args.episode_seconds}s | seed {args.train_seed}")
    env = make_env(episode_seconds=args.episode_seconds, seed=args.train_seed)
    try:
        obs_shape = env.observation_space.shape
        n_actions = env.action_space.n
        print(f"[INFO]  Đèn {TS_ID}: observation={obs_shape}, actions={n_actions}")
        if n_actions < 2:
            raise ValueError("Đèn phải có ít nhất 2 pha xanh")

        model = DQN("MlpPolicy", env, seed=args.train_seed, device="cpu", verbose=1, **DQN_PARAMS)
        model.learn(total_timesteps=args.train_steps)
        model.save(str(model_path))
        print(f"[TRAIN] Đã lưu model: {model_path}.zip")
    finally:
        env.close()


# ── Evaluate một episode ──────────────────────────────────────────────────────
def evaluate_episode(
    *,
    policy_name: str,
    model: DQN | None,
    seed: int,
    episode_seconds: int,
    trace_path: Path,
) -> dict:
    env = make_env(episode_seconds=episode_seconds, seed=seed, fixed=(model is None))
    trace_path.parent.mkdir(parents=True, exist_ok=True)
    reward_total = 0.0
    stopped_samples: list[float] = []
    waiting_samples: list[float] = []
    last_info: dict = {}
    steps = 0

    try:
        obs, _ = env.reset(seed=seed)
        with trace_path.open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=[
                "policy", "seed", "step_index", "simulation_time",
                "requested_action", "signal_state", "reward",
                "stopped", "waiting_time_s",
                "arrived_cumulative", "teleported_cumulative",
            ])
            writer.writeheader()
            while True:
                if model is None:
                    action = None
                else:
                    predicted, _ = model.predict(obs, deterministic=True)
                    action = int(predicted)

                obs, reward, terminated, truncated, info = env.step(action)
                last_info = info
                reward_total += float(reward)
                stopped = float(info.get(f"{TS_ID}_stopped", 0))
                waiting = float(info.get(f"{TS_ID}_accumulated_waiting_time", 0))
                stopped_samples.append(stopped)
                waiting_samples.append(waiting)

                # Lấy trạng thái đèn thực tế từ SUMO
                try:
                    signal_state = env.sumo.trafficlight.getRedYellowGreenState(TS_ID)
                except Exception:
                    signal_state = ""

                writer.writerow({
                    "policy": policy_name,
                    "seed": seed,
                    "step_index": steps,
                    "simulation_time": float(info.get("step", 0)),
                    "requested_action": "" if action is None else action,
                    "signal_state": signal_state,
                    "reward": float(reward),
                    "stopped": stopped,
                    "waiting_time_s": waiting,
                    "arrived_cumulative": int(info.get("system_total_arrived", 0)),
                    "teleported_cumulative": int(info.get("system_total_teleported", 0)),
                })
                steps += 1
                if terminated or truncated:
                    break
    finally:
        env.close()

    return {
        "policy": policy_name,
        "seed": seed,
        "steps": steps,
        "simulation_time": float(last_info.get("step", 0)),
        "total_reward": round(reward_total, 4),
        "mean_stopped": round(mean(stopped_samples), 4) if stopped_samples else 0,
        "mean_waiting_time_s": round(mean(waiting_samples), 4) if waiting_samples else 0,
        "arrived": int(last_info.get("system_total_arrived", 0)),
        "teleported": int(last_info.get("system_total_teleported", 0)),
    }


# ── Eval: so sánh DQN vs Fixed trên nhiều seed ───────────────────────────────
def run_eval(args: argparse.Namespace, output_dir: Path, model_path: Path) -> None:
    model = DQN.load(str(model_path), device="cpu")
    print(f"[EVAL]  Model loaded: {model_path}.zip")
    print(f"[EVAL]  Seeds: {args.eval_seeds}")

    results: list[dict] = []
    for seed in args.eval_seeds:
        for policy_name, policy_model in (("fixed", None), ("dqn", model)):
            print(f"[EVAL]  {policy_name} | seed={seed} ...", flush=True)
            result = evaluate_episode(
                policy_name=policy_name,
                model=policy_model,
                seed=seed,
                episode_seconds=args.episode_seconds,
                trace_path=output_dir / "traces" / f"{policy_name}_seed_{seed}.csv",
            )
            results.append(result)
            print(f"         reward={result['total_reward']:+.2f}  "
                  f"stopped={result['mean_stopped']:.1f}  "
                  f"wait={result['mean_waiting_time_s']:.1f}s  "
                  f"arrived={result['arrived']}")

    # Ghi summary.csv
    with (output_dir / "summary.csv").open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(results[0]))
        writer.writeheader()
        writer.writerows(results)

    # Ghi comparison.json (trung bình qua các seed)
    comparison = {
        policy: {
            key: round(mean(float(row[key]) for row in rows), 4)
            for key in ("total_reward", "mean_stopped", "mean_waiting_time_s", "arrived", "teleported")
        }
        for policy in ("fixed", "dqn")
        if (rows := [r for r in results if r["policy"] == policy])
    }
    (output_dir / "comparison.json").write_text(
        json.dumps(comparison, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    # In bảng so sánh
    print("\n" + "=" * 60)
    print("KẾT QUẢ SO SÁNH (trung bình qua seeds)")
    print("=" * 60)
    for policy, metrics in comparison.items():
        print(f"  [{policy.upper():5s}]  "
              f"reward={metrics['total_reward']:+.2f}  "
              f"stopped={metrics['mean_stopped']:.1f}  "
              f"wait={metrics['mean_waiting_time_s']:.1f}s  "
              f"arrived={metrics['arrived']:.0f}")
    print("=" * 60)
    print(f"\nSummary : {output_dir / 'summary.csv'}")
    print(f"Compare : {output_dir / 'comparison.json'}")


# ── View (GUI) ────────────────────────────────────────────────────────────────
def run_view(args: argparse.Namespace, output_dir: Path, model_path: Path) -> None:
    model = DQN.load(str(model_path), device="cpu")
    env = make_env(episode_seconds=args.episode_seconds, seed=args.eval_seeds[0], use_gui=True)
    try:
        obs, _ = env.reset(seed=args.eval_seeds[0])
        # Canh camera về giao lộ
        try:
            points = [env.sumo.lane.getShape(lane)[-1] for lane in env.traffic_signals[TS_ID].lanes]
            cam = env.sumo.gui.getIDList()[0]
            env.sumo.gui.setOffset(cam,
                                   sum(p[0] for p in points) / len(points),
                                   sum(p[1] for p in points) / len(points))
            env.sumo.gui.setZoom(cam, 800)
        except Exception:
            pass

        log_file = output_dir / f"view_{TS_ID}.csv"
        with log_file.open("w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(["time_s", "action", "signal_state", "reward", "stopped", "waiting_s"])
            while True:
                action = int(model.predict(obs, deterministic=True)[0])
                obs, reward, terminated, truncated, info = env.step(action)
                try:
                    sig = env.sumo.trafficlight.getRedYellowGreenState(TS_ID)
                except Exception:
                    sig = ""
                writer.writerow([
                    info.get("step"), action, sig, float(reward),
                    info.get(f"{TS_ID}_stopped", 0),
                    info.get(f"{TS_ID}_accumulated_waiting_time", 0),
                ])
                if terminated or truncated:
                    break
        print(f"[VIEW]  Log: {log_file}")
    finally:
        env.close()


# ── Main ──────────────────────────────────────────────────────────────────────
def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--mode", choices=["train", "eval", "view"], default="train",
                   help="train: huấn luyện; eval: so sánh DQN vs fixed; view: xem GUI (default: train)")
    p.add_argument("--train-steps", type=int, default=20_000,
                   help="Số bước huấn luyện (default: 20000)")
    p.add_argument("--episode-seconds", type=int, default=1800,
                   help="Thời lượng mỗi episode tính bằng giây SUMO (default: 1800)")
    p.add_argument("--train-seed", type=int, default=123,
                   help="Seed cho quá trình train (default: 123)")
    p.add_argument("--eval-seeds", type=int, nargs="+", default=[42, 43, 44],
                   help="Seed cho eval (default: 42 43 44)")
    p.add_argument("--output-dir", type=Path, default=ROOT / "outputs/hcm_dqn",
                   help="Thư mục lưu kết quả (default: outputs/hcm_dqn)")
    return p.parse_args()


def main() -> None:
    args = parse_args()

    # Validate
    if args.episode_seconds < DELTA_TIME or args.episode_seconds % DELTA_TIME:
        raise ValueError(f"episode-seconds phải là bội dương của DELTA_TIME={DELTA_TIME}")
    for path in [NET_FILE, *ROUTE_FILES]:
        if not path.exists():
            raise FileNotFoundError(f"Không tìm thấy file: {path}")

    output_dir: Path = args.output_dir.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    model_path = output_dir / f"dqn_{TS_ID}"

    if args.mode == "train":
        train(args, model_path)
        # Ghi metadata sau khi train
        loaded = DQN.load(str(model_path), device="cpu")
        metadata = {
            "algorithm": "Stable-Baselines3 DQN",
            "scenario": "hcm_dien_bien_phu",
            "ts_id": TS_ID,
            "net_sha256": sha256(NET_FILE),
            "reward_fn": REWARD_FN,
            "delta_time": DELTA_TIME,
            "yellow_time": YELLOW_TIME,
            "min_green": MIN_GREEN,
            "train_steps": args.train_steps,
            "episode_seconds": args.episode_seconds,
            "train_seed": args.train_seed,
            "observation_shape": list(loaded.observation_space.shape),
            "action_count": int(loaded.action_space.n),
            "dqn_params": DQN_PARAMS,
        }
        (output_dir / "metadata.json").write_text(
            json.dumps(metadata, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
        print(f"[INFO]  Metadata: {output_dir / 'metadata.json'}")

    elif args.mode == "eval":
        if not model_path.with_suffix(".zip").exists():
            raise FileNotFoundError(f"Chưa có model. Chạy --mode train trước: {model_path}.zip")
        run_eval(args, output_dir, model_path)

    elif args.mode == "view":
        if not model_path.with_suffix(".zip").exists():
            raise FileNotFoundError(f"Chưa có model. Chạy --mode train trước: {model_path}.zip")
        run_view(args, output_dir, model_path)


if __name__ == "__main__":
    main()
