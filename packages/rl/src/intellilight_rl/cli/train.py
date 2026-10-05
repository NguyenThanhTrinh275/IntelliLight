"""Train/evaluate one DQN shared by all eligible HCM traffic signals."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import signal
import time
from dataclasses import asdict
from datetime import datetime, timezone

from intellilight_rl.scenario import prepare_scenario, write_json
from intellilight_rl.sumo import TrafficWorld, WorldConfig, signature
from intellilight_rl.paths import repository_root


def arguments(root: Path):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("command", choices=["train", "evaluate", "view", "benchmark", "audit", "plot"], nargs="?", default="train")
    p.add_argument("--config", type=Path, default=root / "packages/rl/configs/shared_dqn.json")
    p.add_argument("--output", type=Path)
    p.add_argument("--model", type=Path)
    p.add_argument("--resume", type=Path)
    p.add_argument("--episodes", type=int)
    p.add_argument("--seconds", type=int)
    p.add_argument("--eval-every", type=int)
    p.add_argument("--eval-seeds", type=int, nargs="+")
    p.add_argument("--test-seeds", type=int, nargs="+")
    p.add_argument("--eval-workers", type=int)
    p.add_argument("--sumo-threads", type=int)
    p.add_argument("--backend", choices=["libsumo", "traci"])
    p.add_argument("--train-seed", type=int)
    p.add_argument("--learning-starts-decisions", type=int)
    p.add_argument("--max-wall-seconds", type=float)
    p.add_argument("--telemetry", action=argparse.BooleanOptionalAction, default=None)
    p.add_argument("--skip-test", action="store_true", help="Skip final held-out evaluation for smoke tests only")
    return p.parse_args()


def load_config(args) -> dict:
    config = json.loads(args.config.read_text())
    for key in config:
        value = getattr(args, key, None)
        if value is not None:
            config[key] = value
    for key in ("episodes", "eval_every", "eval_workers", "batch_size", "buffer_size", "target_update_decisions"):
        if config[key] < 1:
            raise ValueError(f"{key} must be positive")
    for key in ("eval_seeds", "test_seeds"):
        if not config[key] or len(set(config[key])) != len(config[key]):
            raise ValueError(f"{key} must contain unique seeds")
    train_seeds = set(range(config["train_seed"], config["train_seed"] + config["episodes"]))
    if train_seeds.intersection(config["eval_seeds"]) or train_seeds.intersection(config["test_seeds"]) or set(config["eval_seeds"]).intersection(config["test_seeds"]):
        raise ValueError("Training, validation and test SUMO seeds must be disjoint")
    return config


def world_config(config: dict, gui: bool = False) -> WorldConfig:
    return WorldConfig(seconds=config["seconds"], delta=config["delta"], min_green=config["min_green"],
                       max_green=config["max_green"], teleport=config["teleport"],
                       backend="traci" if gui else config["backend"], sumo_threads=config["sumo_threads"],
                       telemetry=config["telemetry"], gui=gui)


def train(scenario, world_cfg, config, output, args, stopped):
    import torch
    from stable_baselines3 import DQN
    from intellilight_rl.shared_dqn import (SharedSignalVecEnv, TrainingProgress, append_csv, comparison,
                                        evaluate_many, evaluation_pool, load_model, save_model)
    from intellilight_rl.reporting import render_report, LiveChart
    torch.set_num_threads(1)
    count = len(scenario.controlled)
    world = TrafficWorld(scenario, world_cfg, output / "training", run_id=output.name)
    env = SharedSignalVecEnv(world, config["train_seed"])
    model = None
    status = "FAILED"

    # Khởi tạo live chart (tắt yên lặng nếu không có display)
    live_chart = None
    try:
        live_chart = LiveChart(
            title=f"IntelliLight — Shared DQN  |  {count} đèn  |  {config['episodes']} episodes"
        )
        print("[CHART] Live training chart đã mở.", flush=True)
    except Exception as exc:
        print(f"[CHART] Không mở được live chart ({exc}). Train vẫn tiếp tục bình thường.", flush=True)

    try:
        if args.resume:
            model = load_model(args.resume.resolve(), scenario, world_cfg, env)
            replay = args.resume.resolve().parent / "replay_buffer.pkl"
            if replay.exists():
                model.load_replay_buffer(str(replay))
        else:
            model = DQN("MlpPolicy", env, device="cpu", seed=config["train_seed"], verbose=0,
                        learning_rate=config["learning_rate"], buffer_size=config["buffer_size"],
                        learning_starts=count * config["learning_starts_decisions"], batch_size=config["batch_size"],
                        train_freq=(1, "step"), gradient_steps=config["gradient_steps"],
                        target_update_interval=count * config["target_update_decisions"],
                        exploration_fraction=config["exploration_fraction"], exploration_final_eps=config["exploration_final_eps"],
                        gamma=config["gamma"], policy_kwargs={"net_arch": config["net_arch"]})
        model.intellilight_signature = signature(scenario, world_cfg)
        with evaluation_pool(config["eval_workers"]) as pool:
            print(f"[BASELINE] {len(config['eval_seeds'])} paired validation seeds", flush=True)
            baseline = evaluate_many(pool, scenario, world_cfg, output / "native_validation", config["eval_seeds"], None)
            for row in baseline:
                append_csv(output / "baseline.csv", row)
            callback = TrainingProgress(scenario, world_cfg, output, pool, config["eval_seeds"], baseline,
                                        config["eval_every"], config["episodes"], stopped, config["max_wall_seconds"],
                                        live_chart=live_chart)
            callback.init_callback(model)
            callback.evaluate(0)
            render_report(output)
            transitions = config["episodes"] * (config["seconds"] // config["delta"]) * count
            print(f"[TRAIN] {count} signals share one DQN; {transitions:,} local transitions; {config['episodes']} episodes", flush=True)
            if not stopped():
                model.learn(total_timesteps=transitions, callback=callback, reset_num_timesteps=not bool(args.resume))
            status = "COMPLETED" if callback.completed_episodes >= config["episodes"] else "STOPPED"
            save_model(model, output / "last_model", scenario, world_cfg)
            model.save_replay_buffer(str(output / "replay_buffer.pkl"))
            if world.active and world.steps:
                world.finish("STOPPED")
            else:
                world.close()
            if status == "COMPLETED" and model._n_updates == 0:
                raise RuntimeError("No gradient updates occurred: increase episode budget or reduce learning_starts_decisions")
            if not args.skip_test and not stopped() and status == "COMPLETED":
                selected = output / "best_model.zip"
                print(f"[TEST] Held-out seeds {config['test_seeds']}", flush=True)
                native_test = evaluate_many(pool, scenario, world_cfg, output / "test_native", config["test_seeds"], None)
                learned_test = evaluate_many(pool, scenario, world_cfg, output / "test_dqn", config["test_seeds"], selected)
                for name, data in (("test_native.csv", native_test), ("test_dqn.csv", learned_test)):
                    for row in data:
                        append_csv(output / name, row)
                report = comparison(native_test, learned_test)
                write_json(output / "test_comparison.json", report)
                print(f"[TEST] queue reduction={report['queue_reduction_pct']}%; improved={report['improved_under_checks']}", flush=True)
            render_report(output)
            # Lưu snapshot cuối của live chart
            if live_chart is not None:
                try:
                    live_chart.save(output / "live_chart_final.png")
                    print(f"[CHART] Snapshot đã lưu: {output / 'live_chart_final.png'}", flush=True)
                except Exception as exc:
                    print(f"[CHART] Không lưu được snapshot: {exc}", flush=True)
            return {"status": status, "completed_episodes": callback.completed_episodes,
                    "agent_transitions": model.num_timesteps, "gradient_updates": model._n_updates,
                    "model": str(output / "best_model.zip"), "last_model": str(output / "last_model.zip")}
    finally:
        if live_chart is not None:
            live_chart.close()
        env.close()


def main():
    root = repository_root()
    args = arguments(root)
    if args.command == "plot":
        if args.output is None:
            raise ValueError("plot requires --output with an existing run directory")
        os.environ.setdefault("MPLCONFIGDIR", str(args.output.resolve() / ".matplotlib"))
        from intellilight_rl.reporting import render_report
        render_report(args.output.resolve())
        return
    config = load_config(args)
    world_cfg = world_config(config, args.command == "view")
    world_cfg.validate()
    output = (args.output or root / "outputs" / f"shared_dqn_{datetime.now(timezone.utc):%Y%m%dT%H%M%S_%fZ}").resolve()
    output.mkdir(parents=True, exist_ok=False)
    os.environ.setdefault("MPLCONFIGDIR", str(output / ".matplotlib"))
    write_json(output / "config.json", {"command": args.command, **config, "world": asdict(world_cfg)})
    started = time.perf_counter()
    stop = {"requested": False}
    def request_stop(signum, frame):
        stop["requested"] = True
        print("[STOP] Stop requested; closing at next safe boundary", flush=True)
    signal.signal(signal.SIGINT, request_stop)
    signal.signal(signal.SIGTERM, request_stop)
    result = {"status": "FAILED"}
    try:
        scenario = prepare_scenario(root / config["scenario"], root / "outputs/scenario_cache", config["routing_seed"])
        write_json(output / "manifest.json", scenario.manifest)
        print(f"[SCENARIO] {len(scenario.signals)} lights; {len(scenario.controlled)} learned, {len(scenario.signals)-len(scenario.controlled)} native; {scenario.manifest['vehicles']} vehicles", flush=True)
        if args.command == "audit":
            result = {"status": "COMPLETED", "signature": signature(scenario, world_cfg)}
        elif args.command == "train":
            result = train(scenario, world_cfg, config, output, args, lambda: stop["requested"])
        elif args.command in ("evaluate", "view"):
            if args.model is None:
                raise ValueError("evaluate/view requires --model")
            from intellilight_rl.shared_dqn import append_csv, comparison, evaluate_many, evaluation_pool, load_model
            if args.command == "view":
                model = load_model(args.model.resolve(), scenario, world_cfg)
                world = TrafficWorld(scenario, world_cfg, output / "view")
                try:
                    obs = world.reset(config["eval_seeds"][0])
                    done = False
                    while not done and not stop["requested"]:
                        obs, _, done, _ = world.step(model.predict(obs, deterministic=True)[0])
                    result = world.finish("COMPLETED" if done else "STOPPED")
                finally:
                    world.close()
            else:
                with evaluation_pool(config["eval_workers"]) as pool:
                    native = evaluate_many(pool, scenario, world_cfg, output / "native", config["eval_seeds"], None)
                    learned = evaluate_many(pool, scenario, world_cfg, output / "dqn", config["eval_seeds"], args.model.resolve())
                for row in native:
                    append_csv(output / "baseline.csv", row)
                for row in learned:
                    append_csv(output / "evaluation.csv", {"training_episode": 0, "training_transitions": 0, **row})
                write_json(output / "test_comparison.json", comparison(native, learned))
                from intellilight_rl.reporting import render_report
                render_report(output)
                result = {"status": "COMPLETED"}
        else:
            import numpy as np
            world = TrafficWorld(scenario, world_cfg, output / "benchmark")
            try:
                world.reset(config["train_seed"])
                done = False
                rng = np.random.default_rng(config["train_seed"])
                while not done and not stop["requested"]:
                    _, _, done, _ = world.step(rng.integers(0, 2, len(scenario.controlled)))
                result = world.finish("COMPLETED" if done else "STOPPED")
                write_json(output / "benchmark.json", result)
                print(json.dumps(result, indent=2), flush=True)
            finally:
                world.close()
    except BaseException as exc:
        result = {"status": "FAILED", "error_code": type(exc).__name__, "message": str(exc)}
        raise
    finally:
        write_json(output / "run.finished.json", {"schema_version": 3, "event": "run.finished", "run_id": output.name,
                   "wall_seconds": time.perf_counter() - started, **result})
        print(f"[OUTPUT] {output}", flush=True)


if __name__ == "__main__":
    main()