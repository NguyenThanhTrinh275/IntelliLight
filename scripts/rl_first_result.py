from __future__ import annotations

import argparse
import csv
import hashlib
import json
from pathlib import Path
from statistics import mean

import sumo_rl
from stable_baselines3 import DQN
from sumo_rl import SumoEnvironment


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SCENARIO_DIR = PROJECT_ROOT / "scenarios/single-intersection"
NET_FILE = SCENARIO_DIR / "single-intersection.net.xml"
ROUTE_FILE = SCENARIO_DIR / "single-intersection.rou.xml"
TRAFFIC_SIGNAL_ID = "t"
DELTA_TIME = 5
YELLOW_TIME = 2
MIN_GREEN = 5
REWARD_FN = "diff-waiting-time"


def make_env(*, seconds: int, seed: int, fixed: bool = False) -> SumoEnvironment:
    return SumoEnvironment(
        net_file=str(NET_FILE),
        route_file=str(ROUTE_FILE),
        single_agent=True,
        ts_ids=[TRAFFIC_SIGNAL_ID],
        use_gui=False,
        num_seconds=seconds,
        delta_time=DELTA_TIME,
        yellow_time=YELLOW_TIME,
        min_green=MIN_GREEN,
        reward_fn=REWARD_FN,
        sumo_seed=seed,
        fixed_ts=fixed,
        sumo_warnings=False,
    )


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def evaluate_episode(
    *, policy_name: str, model: DQN | None, seed: int, seconds: int, trace_path: Path
) -> dict[str, int | float | str]:
    env = make_env(seconds=seconds, seed=seed, fixed=model is None)
    trace_path.parent.mkdir(parents=True, exist_ok=True)
    reward_total = 0.0
    stopped_samples: list[float] = []
    waiting_samples: list[float] = []
    last_info: dict = {}
    steps = 0

    try:
        observation, _ = env.reset(seed=seed)
        with trace_path.open("w", newline="", encoding="utf-8") as output:
            writer = csv.DictWriter(
                output,
                fieldnames=[
                    "policy",
                    "seed",
                    "step_index",
                    "simulation_time",
                    "requested_action",
                    "green_phase_after",
                    "reward",
                    "stopped",
                    "current_waiting_time_s",
                    "arrived_cumulative",
                    "teleported_cumulative",
                ],
            )
            writer.writeheader()

            while True:
                if model is None:
                    action = None
                else:
                    predicted, _ = model.predict(observation, deterministic=True)
                    action = int(predicted)

                observation, reward, terminated, truncated, info = env.step(action)
                last_info = info
                reward_total += float(reward)
                stopped = float(info[f"{TRAFFIC_SIGNAL_ID}_stopped"])
                current_waiting = float(info["system_total_waiting_time"])
                stopped_samples.append(stopped)
                waiting_samples.append(current_waiting)
                writer.writerow(
                    {
                        "policy": policy_name,
                        "seed": seed,
                        "step_index": steps,
                        "simulation_time": float(info["step"]),
                        "requested_action": "" if action is None else action,
                        # In fixed mode the library's green_phase field does not follow
                        # SUMO's autonomous signal program, so read SUMO itself.
                        "green_phase_after": (
                            env.sumo.trafficlight.getRedYellowGreenState(TRAFFIC_SIGNAL_ID)
                            if model is None
                            else env.traffic_signals[TRAFFIC_SIGNAL_ID].green_phase
                        ),
                        "reward": float(reward),
                        "stopped": stopped,
                        "current_waiting_time_s": current_waiting,
                        "arrived_cumulative": int(info["system_total_arrived"]),
                        "teleported_cumulative": int(info["system_total_teleported"]),
                    }
                )
                steps += 1
                if terminated or truncated:
                    break
    finally:
        env.close()

    return {
        "policy": policy_name,
        "seed": seed,
        "steps": steps,
        "simulation_time": float(last_info["step"]),
        "total_reward": round(reward_total, 4),
        "mean_stopped": round(mean(stopped_samples), 4),
        # This is the mean of *current-vehicle* waiting-time snapshots,
        # not the lifetime waiting time of all vehicles in the episode.
        "mean_current_waiting_time_s": round(mean(waiting_samples), 4),
        "arrived": int(last_info["system_total_arrived"]),
        "teleported": int(last_info["system_total_teleported"]),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--train-steps", type=int, default=2000)
    parser.add_argument("--episode-seconds", type=int, default=300)
    parser.add_argument("--train-seed", type=int, default=123)
    parser.add_argument("--eval-seeds", type=int, nargs="+", default=[42, 43, 44])
    parser.add_argument("--output-dir", type=Path, default=PROJECT_ROOT / "outputs/rl_first_result")
    args = parser.parse_args()

    if args.train_steps < 1 or args.episode_seconds < DELTA_TIME or not args.eval_seeds:
        parser.error("train-steps and eval-seeds must be positive; episode-seconds must be >= delta_time")
    for path in (NET_FILE, ROUTE_FILE):
        if not path.is_file():
            parser.error(f"Missing SUMO scenario file: {path}")

    output_dir = args.output_dir.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    model_path = output_dir / "dqn_single_intersection"
    train_env = make_env(seconds=args.episode_seconds, seed=args.train_seed)
    try:
        print(f"Training DQN for {args.train_steps} environment steps...", flush=True)
        model = DQN(
            "MlpPolicy",
            train_env,
            seed=args.train_seed,
            device="cpu",
            learning_rate=0.001,
            learning_starts=min(100, max(1, args.train_steps // 10)),
            buffer_size=10_000,
            batch_size=32,
            target_update_interval=250,
            exploration_fraction=0.3,
            exploration_final_eps=0.05,
            verbose=0,
        )
        model.learn(total_timesteps=args.train_steps)
        model.save(str(model_path))
    finally:
        train_env.close()

    # Evaluate the saved artifact, not the in-memory training instance.
    model = DQN.load(str(model_path), device="cpu")
    metadata = {
        "algorithm": "Stable-Baselines3 DQN",
        "sumo_rl_version": sumo_rl.__version__,
        "scenario": "single-intersection",
        "traffic_signal_id": TRAFFIC_SIGNAL_ID,
        "net_sha256": sha256(NET_FILE),
        "route_sha256": sha256(ROUTE_FILE),
        "reward_fn": REWARD_FN,
        "delta_time": DELTA_TIME,
        "yellow_time": YELLOW_TIME,
        "min_green": MIN_GREEN,
        "train_steps": args.train_steps,
        "episode_seconds": args.episode_seconds,
        "train_seed": args.train_seed,
        "eval_seeds": args.eval_seeds,
        "observation_shape": [int(size) for size in model.observation_space.shape],
        "action_count": int(model.action_space.n),
    }
    (output_dir / "metadata.json").write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf-8")

    results: list[dict[str, int | float | str]] = []
    for seed in args.eval_seeds:
        for policy_name, policy_model in (("fixed", None), ("dqn", model)):
            print(f"Evaluating {policy_name} with seed {seed}...", flush=True)
            result = evaluate_episode(
                policy_name=policy_name,
                model=policy_model,
                seed=seed,
                seconds=args.episode_seconds,
                trace_path=output_dir / "traces" / f"{policy_name}_seed_{seed}.csv",
            )
            results.append(result)
            print(result, flush=True)

    with (output_dir / "summary.csv").open("w", newline="", encoding="utf-8") as output:
        writer = csv.DictWriter(output, fieldnames=list(results[0]))
        writer.writeheader()
        writer.writerows(results)

    comparison = {
        policy: {
            key: round(mean(float(row[key]) for row in rows), 4)
            for key in ("total_reward", "mean_stopped", "mean_current_waiting_time_s", "arrived", "teleported")
        }
        for policy in ("fixed", "dqn")
        if (rows := [row for row in results if row["policy"] == policy])
    }
    (output_dir / "comparison.json").write_text(json.dumps(comparison, indent=2) + "\n", encoding="utf-8")
    print(f"\nModel: {model_path}.zip")
    print(f"Results: {output_dir / 'summary.csv'}")
    print("Mean across evaluation seeds:", json.dumps(comparison, ensure_ascii=False))


if __name__ == "__main__":
    main()
