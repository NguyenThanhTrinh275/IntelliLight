"""Trainer CLI.

    python -m intellilight_trainer train   --generation 1 --version v1 --algo discrete_cql --map dbp
    python -m intellilight_trainer promote --generation 1

`train` learns from gold/transitions of the last collection generations before --generation and
writes models/<version>/. `promote` applies gold/promotion_decision of the generation to
models/current.json. The lake root comes from INTELLILIGHT_LAKE_URL (or --lake).
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from dataclasses import asdict

import numpy as np

from intellilight_core.config import CONFIG
from intellilight_core.model import compute_signature, load_model, q_values, state_contract
from intellilight_core.storage import LakeLayout, lake_root_from_env

from .data import load_lessons
from .promote import promote
from .qlearning import ALGOS
from .train import p_max_of, train_model


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m intellilight_trainer")
    parser.add_argument("--lake", help="lake root URL; default $INTELLILIGHT_LAKE_URL")
    sub = parser.add_subparsers(dest="command", required=True)
    train = sub.add_parser("train", help="train the candidate model of a generation")
    train.add_argument("--generation", type=int, required=True)
    train.add_argument("--version", required=True, help="models/<version>/, e.g. v1")
    train.add_argument("--algo", choices=ALGOS, default="discrete_cql")
    train.add_argument("--map", required=True, help="map whose bindings the model gets")
    train.add_argument(
        "--steps", type=int, help=f"gradient steps (default {CONFIG.gradient_steps})"
    )
    train.add_argument("--seed", type=int, help="default: the generation")
    promote_cmd = sub.add_parser("promote", help="apply the promotion decision of a generation")
    promote_cmd.add_argument("--generation", type=int, required=True)
    args = parser.parse_args(argv)
    lake = LakeLayout(args.lake) if args.lake else lake_root_from_env()
    if args.command == "promote":
        print(json.dumps(asdict(promote(lake, args.generation))))
        return 0

    config = CONFIG if args.steps is None else CONFIG.model_copy(
        update={"gradient_steps": args.steps})  # fmt: skip
    data, used = load_lessons(lake, args.generation, config)
    started = time.monotonic()
    out = train_model(lake, args.generation, args.version, args.algo, args.map, config, args.seed)
    seconds = time.monotonic() - started
    model = load_model(out, compute_signature(state_contract(p_max_of(data.dim))))
    q = q_values(model.weights, data.obs)
    greedy_next = float(np.mean(q[:, 1] > q[:, 0]))
    print(json.dumps({"out": out, "algo": args.algo, "generations": used, "lessons": len(data),
                      "steps": config.gradient_steps, "train_s": round(seconds, 1),
                      "mean_q": round(float(q.max(axis=1).mean()), 4),
                      "greedy_next_share": round(greedy_next, 4)}))  # fmt: skip
    return 0


if __name__ == "__main__":
    sys.exit(main())
