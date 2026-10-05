"""One SB3 DQN and replay buffer shared by all controlled traffic lights."""
from __future__ import annotations

import csv
import multiprocessing
import time
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict
from pathlib import Path

import numpy as np
import torch
from gymnasium import spaces
from stable_baselines3 import DQN
from stable_baselines3.common.callbacks import BaseCallback
from stable_baselines3.common.vec_env import VecEnv

from .scenario import Scenario, digest, write_json
from .sumo import TrafficWorld, WorldConfig, signature


def append_csv(path: Path, row: dict) -> None:
    exists = path.exists()
    with path.open("a", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(row))
        if not exists:
            writer.writeheader()
        writer.writerow(row)


class SharedSignalVecEnv(VecEnv):
    """VecEnv slots are correlated agents in ONE world, not independent SUMO copies.

    A call to step advances SUMO once and returns N local transitions. All agents
    end together. SB3 counts N timesteps per call, so budgets use decision steps
    explicitly. Timeout terminal observations preserve correct DQN bootstrapping.
    """
    def __init__(self, world: TrafficWorld, seed: int = 123):
        self.world = world
        self.base_seed = seed
        self.pending_actions = None
        super().__init__(len(world.signals), spaces.Box(0, 1, shape=(world.scenario.max_phases * 4 + 3,), dtype=np.float32), spaces.Discrete(2))

    def reset(self):
        if self._seeds[0] is not None:
            self.base_seed = int(self._seeds[0])
        self._reset_seeds()
        self._reset_options()
        if self.world.active:
            self.world.finish("STOPPED")
        return self.world.reset(self.base_seed + self.world.episode_index + 1)

    def step_async(self, actions):
        self.pending_actions = np.asarray(actions).copy()

    def step_wait(self):
        obs, rewards, done, metrics = self.world.step(self.pending_actions)
        infos = [{"ts_id": s["id"], "TimeLimit.truncated": done} for s in self.world.signals]
        if done:
            for i, info in enumerate(infos):
                info["terminal_observation"] = obs[i].copy()
            summary = self.world.finish()
            infos[0]["world_episode"] = summary
            obs = self.reset()
        return obs, rewards, np.full(self.num_envs, done, dtype=bool), infos

    def close(self):
        self.world.close()

    def get_attr(self, attr_name, indices=None):
        value = getattr(self.world, attr_name)
        return [value for _ in self._get_indices(indices)]

    def set_attr(self, attr_name, value, indices=None):
        if len(list(self._get_indices(indices))) != self.num_envs:
            raise ValueError("World attributes cannot be changed for only one signal slot")
        setattr(self.world, attr_name, value)

    def env_method(self, method_name, *args, indices=None, **kwargs):
        raise NotImplementedError("Use the world explicitly; signal slots do not own separate environments")

    def env_is_wrapped(self, wrapper_class, indices=None):
        return [False for _ in self._get_indices(indices)]


def load_model(path: Path, scenario: Scenario, config: WorldConfig, env=None) -> DQN:
    model = DQN.load(str(path), env=env, device="cpu")
    expected = signature(scenario, config)
    if getattr(model, "intellilight_signature", None) != expected:
        raise ValueError("Model signature mismatch (network, state/action, signal order, reward or timing). Retrain for this config.")
    return model


def save_model(model: DQN, path: Path, scenario: Scenario, config: WorldConfig) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    model.intellilight_signature = signature(scenario, config)
    model.save(str(path))
    artifact = path.with_suffix(".zip")
    write_json(path.with_suffix(".json"), {"model_file": artifact.name, "sha256": digest(artifact),
               "algorithm": "SB3_SHARED_DQN", "agent_transitions": model.num_timesteps,
               "signature": model.intellilight_signature, "training_route_sha256": scenario.manifest["route_sha256"]})


def evaluate_job(scenario: Scenario, config: WorldConfig, output: Path, seed: int, model_path: Path | None) -> dict:
    torch.set_num_threads(1)
    model = load_model(model_path, scenario, config) if model_path else None
    world = TrafficWorld(scenario, config, output, "dqn" if model else "native")
    try:
        obs = world.reset(seed)
        done = False
        while not done:
            actions = model.predict(obs, deterministic=True)[0] if model else None
            obs, _, done, _ = world.step(actions)
        return world.finish()
    finally:
        world.close()


def evaluation_pool(workers: int) -> ProcessPoolExecutor:
    return ProcessPoolExecutor(max_workers=workers, mp_context=multiprocessing.get_context("spawn"))


def evaluate_many(pool, scenario: Scenario, config: WorldConfig, output: Path,
                  seeds: list[int], model_path: Path | None) -> list[dict]:
    futures = [pool.submit(evaluate_job, scenario, config, output / f"seed_{seed}", seed, model_path) for seed in seeds]
    return [future.result() for future in futures]


def comparison(native: list[dict], learned: list[dict]) -> dict:
    keys = ("mean_stopped", "queue_area_vehicle_s", "mean_reward", "arrived", "departed", "running", "waiting_to_depart",
            "teleport_starts", "collision_events", "completed_trip_wait_s", "completed_trip_duration_s")
    def averages(rows):
        return {k: float(np.mean([r[k] for r in rows if r[k] is not None])) if any(r[k] is not None for r in rows) else None for k in keys}
    baseline, dqn = averages(native), averages(learned)
    reduction = (1 - dqn["mean_stopped"] / baseline["mean_stopped"]) * 100 if baseline["mean_stopped"] else None
    gates = {"queue_lower": dqn["mean_stopped"] < baseline["mean_stopped"],
             "arrived_at_least_98pct": dqn["arrived"] >= .98 * baseline["arrived"],
             "departed_at_least_98pct": dqn["departed"] >= .98 * baseline["departed"],
             "teleports_not_higher": dqn["teleport_starts"] <= baseline["teleport_starts"],
             "collisions_not_higher": dqn["collision_events"] is not None and baseline["collision_events"] is not None and dqn["collision_events"] <= baseline["collision_events"]}
    return {"native": baseline, "dqn": dqn, "queue_reduction_pct": reduction,
            "checks": gates, "improved_under_checks": all(gates.values()),
            "evaluation_scope": "same fixed routes, paired SUMO seeds; no claim of generalization to unseen demand"}


class TrainingProgress(BaseCallback):
    def __init__(self, scenario: Scenario, config: WorldConfig, output: Path, pool,
                 seeds: list[int], native: list[dict], eval_every: int, episodes: int,
                 stop_requested, max_wall_seconds: float = 0, live_chart=None):
        super().__init__()
        self.scenario, self.config, self.output = scenario, config, output
        self.pool, self.seeds, self.native = pool, seeds, native
        self.eval_every, self.episodes = eval_every, episodes
        self.stop_requested = stop_requested
        self.max_wall_seconds = max_wall_seconds
        self.started = time.perf_counter()
        self.completed_episodes = 0
        self.best_score = (float("inf"), float("inf"))
        self.best_path = None
        self.live_chart = live_chart  # LiveChart | None

    def evaluate(self, episode: int) -> None:
        checkpoint = self.output / "checkpoints" / f"episode_{episode:04d}"
        save_model(self.model, checkpoint, self.scenario, self.config)
        rows = evaluate_many(self.pool, self.scenario, self.config, self.output / "validation" / f"episode_{episode:04d}", self.seeds, checkpoint.with_suffix(".zip"))
        for row in rows:
            append_csv(self.output / "evaluation.csv", {"training_episode": episode, "training_transitions": self.num_timesteps, **row})
        report = comparison(self.native, rows)
        write_json(self.output / "validation" / f"episode_{episode:04d}" / "comparison.json", report)
        acceptable = all(report["checks"][k] for k in report["checks"] if k != "queue_lower")
        score = (0 if acceptable else 1, report["dqn"]["mean_stopped"])
        if score < self.best_score:
            self.best_score = score
            save_model(self.model, self.output / "best_model", self.scenario, self.config)
            self.best_path = self.output / "best_model.zip"
            write_json(self.output / "best_validation.json", {"training_episode": episode, **report})
        reduction = report["queue_reduction_pct"]
        reduction_text = f"{reduction:+.1f}%" if reduction is not None else "n/a"
        print(f"[VALIDATION {episode:03d}] stopped={report['dqn']['mean_stopped']:.2f} native={report['native']['mean_stopped']:.2f} reduction={reduction_text} checks={report['improved_under_checks']}", flush=True)
        # Cập nhật live chart với kết quả validation
        if self.live_chart is not None:
            try:
                self.live_chart.update_validation(
                    episode=episode,
                    dqn_stopped=report["dqn"]["mean_stopped"],
                    native_stopped=report["native"]["mean_stopped"],
                )
            except Exception as exc:
                print(f"[CHART] Validation update failed: {exc}", flush=True)

    def _on_step(self) -> bool:
        # Cập nhật GUI event loop để chống đơ cửa sổ (Not Responding)
        if self.live_chart is not None and self.num_timesteps % 100 == 0:
            try:
                self.live_chart._fig.canvas.flush_events()
            except Exception:
                pass

        summary = self.locals["infos"][0].get("world_episode")
        if summary:
            self.completed_episodes += 1
            row = {**summary, "training_transitions": self.num_timesteps,
                   "epsilon": self.model.exploration_rate, "gradient_updates": self.model._n_updates}
            append_csv(self.output / "episodes.csv", row)
            print(f"[TRAIN {self.completed_episodes:03d}/{self.episodes}] reward={row['mean_reward']:.4f} stopped={row['mean_stopped']:.2f} arrived={row['arrived']} teleport={row['teleport_starts']} elapsed={row['wall_seconds']:.1f}s epsilon={row['epsilon']:.3f}", flush=True)
            # Cập nhật live chart sau mỗi episode training
            if self.live_chart is not None:
                try:
                    self.live_chart.update_episode(
                        episode=self.completed_episodes,
                        mean_reward=float(row["mean_reward"]),
                        mean_stopped=float(row["mean_stopped"]),
                        arrived=int(row["arrived"]),
                        epsilon=float(row["epsilon"]),
                    )
                except Exception as exc:
                    print(f"[CHART] Episode update failed: {exc}", flush=True)
            if self.completed_episodes % self.eval_every == 0 or self.completed_episodes == self.episodes:
                self.evaluate(self.completed_episodes)
            from .reporting import render_report
            render_report(self.output)
        timed_out = self.max_wall_seconds > 0 and time.perf_counter() - self.started >= self.max_wall_seconds
        return not (self.stop_requested() or timed_out)
