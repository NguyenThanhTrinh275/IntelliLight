"""Copy the files under one lake prefix into a local directory (milestone 13, D-050).

    infra/aws/with-lake.sh uv run python infra/measure/fetch.py \
        reports/final_test/generation=5 experiments/m13_aws/dbp/final_test

Reports that cluster jobs write to the lake (the final test, Spark timings) end up in the repo
beside the CSV of the measurements.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from fsspec.core import url_to_fs

from intellilight_core.storage import LakeLayout, join, lake_root_from_env


def fetch(lake: LakeLayout, prefix: str, out: Path) -> list[Path]:
    fs, root = url_to_fs(join(lake.root, prefix))
    if not fs.exists(root):
        raise FileNotFoundError(f"nothing under {prefix} in the lake")
    written = []
    for path in sorted(fs.find(root)):
        target = out / path[len(root) :].lstrip("/")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(fs.cat_file(path))
        written.append(target)
    return written


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("prefix", help="path under the lake root, e.g. reports/final_test")
    parser.add_argument("out", type=Path)
    args = parser.parse_args(argv)
    for path in fetch(lake_root_from_env(), args.prefix, args.out):
        print(path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
