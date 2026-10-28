"""Digests of the bronze files of a generation's runs, for E5b (D-027, D-050).

    infra/aws/with-lake.sh uv run python infra/measure/digests.py --generation 0 --runs 64

Prints {run_id: {table/file: digest}} as JSON. A rerun of a run writes the same bytes in every
table but run_meta (its start, end and pod change), so equal digests mean equal data. The digest
is the object store's ETag (the MD5 of a single-part upload), or the MD5 of the bytes where the
store gives none, so checking 64 runs reads no data.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys

from fsspec.core import url_to_fs

from intellilight_core.ids import Stage, format_run_id
from intellilight_core.schema import BRONZE_TABLES
from intellilight_core.storage import LakeLayout, lake_root_from_env

DATA_TABLES = tuple(t for t in BRONZE_TABLES if t != "run_meta")


def file_digest(fs, path: str) -> str:  # noqa: ANN001 (an fsspec filesystem)
    etag = fs.info(path).get("ETag")
    if etag:
        return str(etag).strip('"')
    return hashlib.md5(fs.cat_file(path)).hexdigest()


def run_digests(lake: LakeLayout, generation: int, run_id: str) -> dict[str, str]:
    """table/file -> digest of every file of the run's data tables, _SUCCESS included."""
    out = {}
    for table in DATA_TABLES:
        fs, root = url_to_fs(lake.bronze_run_dir(table, generation, run_id))
        if not fs.exists(root):
            continue
        for path in sorted(fs.find(root)):
            out[f"{table}/{path.rsplit('/', 1)[-1]}"] = file_digest(fs, path)
    return out


def digests(lake: LakeLayout, generation: int, runs: int, stage: Stage = Stage.COLLECT) -> dict:
    return {
        run_id: run_digests(lake, generation, run_id)
        for run_id in (format_run_id(generation, stage, i) for i in range(runs))
    }


def same_runs(before: dict[str, dict[str, str]], after: dict[str, dict[str, str]]) -> list[str]:
    """Runs whose files exist and match in both snapshots."""
    return sorted(r for r in before if before[r] and before[r] == after.get(r))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--generation", type=int, required=True)
    parser.add_argument("--runs", type=int, required=True, help="runs 0..N-1 of the stage")
    parser.add_argument("--stage", type=Stage, default=Stage.COLLECT)
    args = parser.parse_args(argv)
    json.dump(digests(lake_root_from_env(), args.generation, args.runs, args.stage), sys.stdout)
    return 0


if __name__ == "__main__":
    sys.exit(main())
