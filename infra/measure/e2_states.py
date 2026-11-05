"""States for E2 from the lessons of a generation (architecture: Thí nghiệm và cách đo, D-050).

    infra/aws/with-lake.sh uv run python infra/measure/e2_states.py --generation 2 --version v2

Prints {"signature": ..., "states": [{"tls_id": ..., "state": [...]}, ...]}: a fixed random
sample of the obs vectors of gold/transitions, so k6 sends the Policy Service real states, with
the signature of the model it serves (the service refuses any other).
"""

from __future__ import annotations

import argparse
import io
import json
import sys

import numpy as np
import pyarrow.parquet as pq
from fsspec.core import url_to_fs

from intellilight_core.model import read_current
from intellilight_core.storage import LakeLayout, join, lake_root_from_env, read_bytes


def sample_states(
    lake: LakeLayout, generation: int, version: str, k: int, seed: int = 0
) -> dict[str, object]:
    fs, root = url_to_fs(lake.gold_dir("transitions", generation))
    files = sorted(p for p in fs.find(root) if p.endswith(".parquet"))
    if not files:
        raise FileNotFoundError(f"no transitions for generation {generation}")
    tables = [pq.read_table(io.BytesIO(fs.cat_file(p)), columns=["tls_id", "obs"]) for p in files]
    rows = [r for t in tables for r in t.to_pylist()]
    picked = np.random.default_rng(seed).choice(len(rows), size=min(k, len(rows)), replace=False)
    metadata = json.loads(read_bytes(join(lake.model_dir(version), "metadata.json")))
    return {"signature": metadata["signature"],
            "states": [{"tls_id": rows[i]["tls_id"], "state": rows[i]["obs"]}
                       for i in sorted(picked)]}  # fmt: skip


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--generation", type=int, required=True, help="lessons of this one")
    parser.add_argument("--version", help="model the service serves; default models/current.json")
    parser.add_argument("--k", type=int, default=500)
    args = parser.parse_args(argv)
    lake = lake_root_from_env()
    version = args.version or getattr(read_current(lake), "version", None)
    if version is None:
        raise SystemExit("no current model: pass --version")
    json.dump(sample_states(lake, args.generation, version, args.k), sys.stdout)
    return 0


if __name__ == "__main__":
    sys.exit(main())
