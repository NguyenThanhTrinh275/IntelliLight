#!/usr/bin/env bash
# make e8b: experiment E8b on this machine (D-032, D-046), in a lake of its own (data-e8b/), with
# the Policy Service as a local process. About 3 hours, most of it the 8 Live rounds of v1 at
# k = 4 (D-020). FROM=<step> goes on from a step after an interruption.
#
#   1 the main loop's data: generations 0 and 1 collect (12 runs each), v1 trained on generation 0
#   2 the city before the model: 8 shifted Live rounds with no model, all lights native (unpaced)
#   3 the city with the model: 8 shifted Live rounds of v1 at k = 4, epsilon_live 0.05
#   4 lessons of the city (etl --source live, generation 2), then the candidates of generation 3:
#     v31 (a) sim only, v32 (b) sim + city, v33 (c) city only, each with FQE on the city
#   5 the E8b exam: v31, v32, v33, v1 and native on 8 shifted and the 24 exam scenarios
#   6 the comparison and FQE ranking -> experiments/e8b/<map>/report.md
set -euo pipefail

MAP=${MAP:-dbp}
FROM=${FROM:-1}
JOBS=${JOBS:-12}
PORT=${PORT:-18080}
ROOT=$(cd "$(dirname "$0")/../.." && pwd)
LAKE_DIR=${LAKE_DIR:-$ROOT/data-e8b}
export INTELLILIGHT_LAKE_URL="file://$LAKE_DIR"
export INTELLILIGHT_EPSILON_LIVE=${INTELLILIGHT_EPSILON_LIVE:-0.05}
unset PGHOST  # no Postgres: no overrides, no live_state

say() { echo "$(date -u +%H:%M:%S) e8b: $*"; }
worker() { uv run python -m intellilight_sim_worker.worker "$@"; }
trainer() { uv run python -m intellilight_trainer "$@"; }

SERVICE=""
stop_service() { [ -z "$SERVICE" ] || kill "$SERVICE" 2>/dev/null || true; SERVICE=""; }
trap stop_service EXIT
start_service() {  # pinned version or empty (no model: every light gets NATIVE)
  stop_service
  POLICY_MODEL_VERSION=$1 uv run python -m intellilight_policy_service serve --host 127.0.0.1 \
    --port "$PORT" >"$LAKE_DIR/policy-service.log" 2>&1 &
  SERVICE=$!
  until curl -sf "http://127.0.0.1:$PORT/healthz" >/dev/null; do sleep 1; done
}
done_rounds() {  # finished Live rounds: a round stopped midway writes nothing (D-043)
  ls "$LAKE_DIR"/bronze/live/run_meta/date=*/run_id=*/_SUCCESS 2>/dev/null | wc -l
}
live() {  # speed rounds
  worker live --map "$MAP" --demand shifted --speed "$1" --rounds "$2" \
    --policy-url "http://127.0.0.1:$PORT" | grep -E '"event": "(summary|round)"' || true
}

if [ "$FROM" -le 1 ]; then
  say "1/6 generations 0 and 1 of the main loop"
  rm -rf "$LAKE_DIR" && mkdir -p "$LAKE_DIR"
  uv run python -m intellilight_sim_worker.scenario static --map "$MAP"
  worker plan0 --map "$MAP" --runs 12
  worker local --generation 0 --jobs "$JOBS" >/dev/null
  uv run python -m intellilight_spark_jobs.etl --generation 0 --source sim
  trainer train --generation 1 --version v1 --map "$MAP"
  worker plan-collect --generation 1 --map "$MAP" --runs 12
  worker local --generation 1 --stage collect --jobs "$JOBS" >/dev/null
  uv run python -m intellilight_spark_jobs.etl --generation 1 --source sim
fi
if [ "$FROM" -le 2 ]; then
  # rounds 0-7 of the lake are native, 8-15 are v1: a rerun only runs the missing ones
  missing=$(( 8 - $(done_rounds) )); [ "$missing" -gt 0 ] || missing=0
  say "2/6 the city before the model: $missing of 8 native rounds left"
  if [ "$missing" -gt 0 ]; then start_service ""; live 0 "$missing"; fi
fi
if [ "$FROM" -le 3 ]; then
  missing=$(( 16 - $(done_rounds) ))
  say "3/6 the city with v1: $missing of 8 rounds left at k = 4 (about 20 minutes each)"
  if [ "$missing" -gt 0 ]; then start_service v1; live 4 "$missing"; stop_service; fi
fi
if [ "$FROM" -le 4 ]; then
  say "4/6 lessons of the city and the three candidates"
  uv run python -m intellilight_spark_jobs.etl --generation 2 --source live
  trainer train --generation 3 --version v31 --map "$MAP" --source sim --keep-existing
  trainer train --generation 3 --version v32 --map "$MAP" --keep-existing
  trainer train --generation 3 --version v33 --map "$MAP" --source live --keep-existing
  for v in v31 v32 v33; do trainer fqe --generation 3 --version "$v"; done
fi
if [ "$FROM" -le 5 ]; then
  say "5/6 the E8b exam (160 runs)"
  worker e8b-exam --generation 3 --map "$MAP" --versions v31 v32 v33 v1
  worker local --generation 3 --stage eval --jobs "$JOBS" >/dev/null
fi
say "6/6 report"
uv run python -m intellilight_spark_jobs.e8b --generation 3 --candidates v31 v32 v33 \
  --reference v1 --map "$MAP" --report "$ROOT/experiments/e8b/$MAP"
say "done: experiments/e8b/$MAP/report.md"
