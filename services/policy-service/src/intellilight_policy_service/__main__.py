"""Policy Service CLI.

    python -m intellilight_policy_service serve [--host 0.0.0.0] [--port 8080]
    python -m intellilight_policy_service init-db

`serve` answers POST /v1/act. The lake root comes from INTELLILIGHT_LAKE_URL, the Postgres of
the overrides table from the PG* variables (none: no overrides), epsilon_live from
INTELLILIGHT_EPSILON_LIVE (default CONFIG.epsilon_live; 0 turns exploration off), and
POLICY_MODEL_VERSION pins a version on kind and in tests only (D-043). `init-db` creates the
overrides table, as the init container of the Deployment, so the service itself only reads.
"""

from __future__ import annotations

import argparse
import logging
import os
import sys

from pydantic import BaseModel, ConfigDict, Field

from intellilight_core.config import CONFIG
from intellilight_core.storage import LakeLayout, lake_root_from_env

from .app import Policy, create_app
from .models import ModelStore
from .overrides import OverrideCache, overrides_from_env

PINNED_ENV = "POLICY_MODEL_VERSION"
EPSILON_ENV = "INTELLILIGHT_EPSILON_LIVE"


class Settings(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    pinned: str | None = Field(default=None, pattern=r"^v\d+$")
    epsilon_live: float = Field(default=CONFIG.epsilon_live, ge=0, le=1)

    @classmethod
    def from_env(cls, env: dict[str, str] | None = None) -> Settings:
        env = os.environ if env is None else env
        values: dict = {}
        if env.get(PINNED_ENV):
            values["pinned"] = env[PINNED_ENV]
        if env.get(EPSILON_ENV):
            values["epsilon_live"] = float(env[EPSILON_ENV])
        return cls(**values)


def build_policy(lake: LakeLayout, settings: Settings) -> Policy:
    store = ModelStore(lake, pinned=settings.pinned)
    if settings.pinned is not None:
        logging.warning("serving pinned version %s, not models/current.json (kind and tests "
                        "only, D-043)", settings.pinned)  # fmt: skip
    store.refresh()
    policy = Policy(store, OverrideCache(overrides_from_env()), settings.epsilon_live)
    policy.overrides.refresh(policy.clock())
    return policy


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m intellilight_policy_service")
    sub = parser.add_subparsers(dest="command", required=True)
    serve = sub.add_parser("serve", help="answer POST /v1/act")
    serve.add_argument("--host", default="0.0.0.0")
    serve.add_argument("--port", type=int, default=8080)
    sub.add_parser("init-db", help="create the overrides table if needed")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")

    if args.command == "init-db":
        source = overrides_from_env()
        if source is None:
            print("no PGHOST: nothing to create")
            return 0
        source.create_table()
        print("overrides table ready")
        return 0

    import uvicorn

    policy = build_policy(lake_root_from_env(), Settings.from_env())
    uvicorn.run(create_app(policy, refresh=True), host=args.host, port=args.port,
                access_log=False)  # fmt: skip
    return 0


if __name__ == "__main__":
    sys.exit(main())
