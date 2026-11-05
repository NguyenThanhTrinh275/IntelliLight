"""Trainer CLI.

    python -m intellilight_trainer train   --generation 1 --version v1 --algo discrete_cql --map dbp
    python -m intellilight_trainer fqe     --generation 2 --version v2
    python -m intellilight_trainer promote --generation 1
    python -m intellilight_trainer sync    --generation 1
    python -m intellilight_trainer promote --rollback v1 --reason "v2 stalls the morning peak"

`train` learns from gold/transitions of the last collection generations before --generation and
writes models/<version>/ (--keep-existing: a rerun goes on with a candidate already there).
`fqe` estimates the value of models/<version>/ on the live lessons before --generation and
writes models/<version>/fqe.json (D-024, D-046). `sync` rebuilds the web tables of a generation
in Postgres from its gold tables (D-046). `promote` applies gold/promotion_decision of the
generation to models/current.json; `--rollback` points it back at a version that was current
before. The lake root comes from INTELLILIGHT_LAKE_URL (or --lake); with PGHOST set, the models
and promotions tables in Postgres follow every step (D-042).
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from dataclasses import asdict

import numpy as np

from intellilight_core.config import CONFIG
from intellilight_core.model import (
    METADATA_FILE,
    ModelMetadata,
    compute_signature,
    load_model,
    q_values,
    state_contract,
)
from intellilight_core.storage import LakeLayout, join, lake_root_from_env, read_bytes

from .data import load_lessons
from .fqe import run_fqe
from .promote import promote, rollback
from .qlearning import ALGOS
from .registry import registry_from_env
from .sync import PostgresWeb, web_rows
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
    train.add_argument("--source", choices=("sim", "live"),
                       help="lessons of one source only (E8b, D-032); default both")  # fmt: skip
    train.add_argument("--keep-existing", action="store_true",
                       help="keep models/<version>/ if it already holds a model")  # fmt: skip
    fqe_cmd = sub.add_parser("fqe", help="FQE of a candidate on live logs, before its exam")
    fqe_cmd.add_argument("--generation", type=int, required=True)
    fqe_cmd.add_argument("--version", required=True)
    fqe_cmd.add_argument(
        "--steps", type=int, help=f"gradient steps (default {CONFIG.gradient_steps})"
    )
    sync_cmd = sub.add_parser("sync", help="rebuild the web tables of a generation in Postgres")
    sync_cmd.add_argument("--generation", type=int, required=True)
    promote_cmd = sub.add_parser("promote", help="apply the promotion decision of a generation")
    target = promote_cmd.add_mutually_exclusive_group(required=True)
    target.add_argument("--generation", type=int)
    target.add_argument("--rollback", metavar="VERSION", help="a version that was current before")
    promote_cmd.add_argument("--reason", help="why, recorded in promotions (with --rollback)")
    args = parser.parse_args(argv)
    lake = LakeLayout(args.lake) if args.lake else lake_root_from_env()
    if args.command == "fqe":
        config = CONFIG if args.steps is None else CONFIG.model_copy(
            update={"gradient_steps": args.steps})  # fmt: skip
        print(json.dumps(asdict(run_fqe(lake, args.generation, args.version, config))))
        return 0
    if args.command == "sync":
        if not os.environ.get("PGHOST"):
            parser.error("sync needs Postgres: set the PG* variables")
        rows = web_rows(lake, args.generation)
        PostgresWeb().write(args.generation, rows)
        print(json.dumps({"generation": args.generation, **{t: len(r) for t, r in rows.items()}}))
        return 0
    registry = registry_from_env()
    if args.command == "promote":
        if args.rollback is not None:
            if not args.reason:
                parser.error("--rollback needs --reason")
            result = rollback(lake, args.rollback, args.reason, registry)
        else:
            result = promote(lake, args.generation, registry=registry)
        print(json.dumps(asdict(result)))
        return 0

    config = CONFIG if args.steps is None else CONFIG.model_copy(
        update={"gradient_steps": args.steps})  # fmt: skip
    data, used = load_lessons(lake, args.generation, config, args.source)
    started = time.monotonic()
    out = train_model(lake, args.generation, args.version, args.algo, args.map, config, args.seed,
                      args.keep_existing, args.source)  # fmt: skip
    seconds = time.monotonic() - started
    metadata = ModelMetadata.model_validate_json(read_bytes(join(out, METADATA_FILE)))
    if registry is not None:
        registry.add_candidate(metadata)
    model = load_model(out, compute_signature(state_contract(p_max_of(data.dim))))
    q = q_values(model.weights, data.obs)
    greedy_next = float(np.mean(q[:, 1] > q[:, 0]))
    print(json.dumps({"out": out, "algo": metadata.algo, "generations": used, "lessons": len(data),
                      "steps": config.gradient_steps, "train_s": round(seconds, 1),
                      "mean_q": round(float(q.max(axis=1).mean()), 4),
                      "greedy_next_share": round(greedy_next, 4)}))  # fmt: skip
    return 0


if __name__ == "__main__":
    sys.exit(main())
