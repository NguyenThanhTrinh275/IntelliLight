"""Write or check the golden contract files (`make contracts` / `--check`)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from intellilight_core.api import build_openapi
from intellilight_core.model import ModelMetadata
from intellilight_core.schema import describe, describe_events, describe_gold

CONTRACT_DIR = Path(__file__).parent


def generated() -> dict[str, Any]:
    return {
        "bronze_schema.json": describe(),
        "event_schema.json": describe_events(),
        "gold_schema.json": describe_gold(),
        "model_metadata.schema.json": ModelMetadata.model_json_schema(),
        "policy_service.openapi.json": build_openapi(),
    }


def render(document: Any) -> str:
    return json.dumps(document, indent=2, ensure_ascii=False, sort_keys=True) + "\n"


def stale_files() -> list[str]:
    stale = []
    for name, document in generated().items():
        path = CONTRACT_DIR / name
        if not path.exists() or path.read_text(encoding="utf-8") != render(document):
            stale.append(name)
    return stale


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m intellilight_core.contracts")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--write", action="store_true", help="regenerate the golden files")
    mode.add_argument("--check", action="store_true", help="fail if a golden file is stale")
    args = parser.parse_args(argv)
    if args.write:
        for name, document in generated().items():
            (CONTRACT_DIR / name).write_text(render(document), encoding="utf-8")
        print(f"wrote {len(generated())} contract files to {CONTRACT_DIR}")
        return 0
    stale = stale_files()
    if stale:
        print(f"stale contract files: {', '.join(stale)}; run `make contracts` and review the diff")
        return 1
    print("contract files are up to date")
    return 0


if __name__ == "__main__":
    sys.exit(main())
