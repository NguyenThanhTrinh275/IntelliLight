#!/usr/bin/env bash
# make m11-live: "Xong khi" of Nối nhánh Live (milestone 11, D-046) on the kind cluster of
# make local-up. About 1.5 hours:
#   generation 0 collects; generation 1 trains v1, which the Live Simulator serves pinned (D-043);
#   ROUNDS Live rounds of v1 finish; generation 2 takes them into gold/transitions (source live);
#   generation 3 judges its candidate with FQE on those live lessons before the exam; analytics
#   writes the report with FQE beside the exam into experiments/m11_live/<map>/.
set -euo pipefail

CTX=${KUBE_CONTEXT:-kind-intellilight}
MAP=${MAP:-dbp}
ROUNDS=${ROUNDS:-2}
FROM=${FROM:-0}
HERE=$(cd "$(dirname "$0")" && pwd)
ROOT=$(cd "$HERE/../.." && pwd)
OUT="$ROOT/experiments/m11_live/$MAP"
mkdir -p "$OUT"

say() { echo "$(date -u +%H:%M:%S) m11: $*"; }
gen() {
  say "generation $1"
  uv run python "$HERE/generation.py" --context "$CTX" generation -p "generation=$1" \
    -p "map=$MAP" -p collect-runs=12 --summary "$OUT/g$1.json"
}
rounds_of_v1() {
  kubectl --context "$CTX" -n serving logs deployment/live-simulator 2>/dev/null \
    | grep '"state": "end"' | grep -c '"model_version": "v1"' || true
}

[ "$FROM" -gt 0 ] || gen 0
[ "$FROM" -gt 1 ] || gen 1
if [ "$FROM" -le 2 ]; then
  kubectl --context "$CTX" -n serving rollout restart deployment/live-simulator >/dev/null
  say "waiting for $ROUNDS Live rounds of v1 (about $((ROUNDS * 20)) minutes)"
  until [ "$(rounds_of_v1)" -ge "$ROUNDS" ]; do sleep 60; done
  gen 2
fi
[ "$FROM" -gt 3 ] || gen 3

say "report"
# The gold tables come from the workflow; the report is drawn from them, no Spark on this machine
"$HERE/with-lake.sh" uv run python - "$OUT" <<'EOF'
import json, sys
from collections import Counter
from intellilight_core.storage import lake_root_from_env, read_bytes, read_parquet
from intellilight_spark_jobs.analytics import EXAM_GOLD
from intellilight_spark_jobs.report import render_report
lake = lake_root_from_env()
tables = {t: read_parquet(t, lake.gold_dir(t, 3)).to_pylist() for t in EXAM_GOLD}
open(f"{sys.argv[1]}/report.md", "w").write(render_report(3, tables))
summary = {}
for g in (2, 3):
    t = read_parquet("transitions", lake.gold_dir("transitions", g))
    summary[f"g{g}"] = dict(Counter(t["source"].to_pylist()))
    try:  # rounds.json exists only for a generation that took Live rounds
        summary[f"g{g}_rounds"] = json.loads(read_bytes(lake.live_rounds(g)))
    except FileNotFoundError:
        summary[f"g{g}_rounds"] = []
ope = read_parquet("ope_compare", lake.gold_dir("ope_compare", 3)).to_pylist()[0]
summary["ope_compare_g3"] = ope
open(f"{sys.argv[1]}/live_lessons.json", "w").write(json.dumps(summary, indent=2) + "\n")
print(json.dumps(summary, indent=2))
EOF
say "done: $OUT/report.md and live_lessons.json"
