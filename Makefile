.PHONY: sync test lint format contracts map-static map-check sim-smoke run-native run-random \
	run-measure gen0 etl train exam analytics promote loop aws-check aws-smoke-up aws-smoke-down \
	images local-up local-down gen rollback live-fault live-logs

MAP ?= dbp
# Local lake unless INTELLILIGHT_LAKE_URL is already set (invariant 7: all storage via fsspec)
export INTELLILIGHT_LAKE_URL ?= file://$(CURDIR)/data

sync:
	uv sync

test:
	uv run pytest

lint:
	uv run ruff check .
	uv run ruff format --check .

format:
	uv run ruff check --fix .
	uv run ruff format .

contracts:
	uv run python -m intellilight_core.contracts --write

map-static:
	uv run python -m intellilight_sim_worker.scenario static --map $(MAP)

map-check:
	uv run python -m intellilight_sim_worker.scenario check --map $(MAP) --demand high \
		--seeds 1001-1008 --report experiments/m2_map/$(MAP)

sim-smoke:
	uv run pytest services/sim-worker/tests/test_worker_run.py -q

run-native:
	uv run python -m intellilight_sim_worker.worker native --map $(MAP) --demand mid --seed 1

# Milestone 5: the random policy of generation 0 on the signal controller, level high
run-random:
	uv run python -m intellilight_sim_worker.worker random --map $(MAP) --demand high --seed 1 \
		--index 1

run-measure:
	uv run python -m intellilight_sim_worker.worker measure --map $(MAP) \
		--report experiments/m3_run/$(MAP)

# Milestone 6: generation 0 on this machine, its lessons, and a first model
RUNS ?= 12
JOBS ?= 12
G ?= 0
V ?= v1
gen0:
	uv run python -m intellilight_sim_worker.worker plan0 --map $(MAP) --runs $(RUNS)
	uv run python -m intellilight_sim_worker.worker local --generation 0 --jobs $(JOBS)

etl:
	uv run python -m intellilight_spark_jobs.etl --generation $(G)

train:
	uv run python -m intellilight_trainer train --generation $(G) --version $(V) --map $(MAP)

# Milestone 7: the exam of generation G (candidate v<G>, D-041), its gold tables and decision
REPORT ?=
exam:
	uv run python -m intellilight_sim_worker.worker exam --generation $(G) --map $(MAP)
	uv run python -m intellilight_sim_worker.worker local --generation $(G) --stage eval \
		--jobs $(JOBS)

analytics:
	uv run python -m intellilight_spark_jobs.analytics --generation $(G) \
		$(if $(REPORT),--report $(REPORT))

promote:
	uv run python -m intellilight_trainer promote --generation $(G)

# Milestone 7 (cột mốc 1): generation 0 collects, generation 1 trains v1, sits the exam against
# native and decides. Runs in a lake of its own, rebuilt from empty every time.
LOOP_LAKE ?= $(CURDIR)/data-loop
loop:
	rm -rf $(LOOP_LAKE)
	$(MAKE) map-static gen0 INTELLILIGHT_LAKE_URL=file://$(LOOP_LAKE)
	$(MAKE) etl G=0 INTELLILIGHT_LAKE_URL=file://$(LOOP_LAKE)
	$(MAKE) train G=1 V=v1 INTELLILIGHT_LAKE_URL=file://$(LOOP_LAKE)
	$(MAKE) exam G=1 INTELLILIGHT_LAKE_URL=file://$(LOOP_LAKE)
	$(MAKE) analytics G=1 REPORT=experiments/m7_loop/$(MAP) INTELLILIGHT_LAKE_URL=file://$(LOOP_LAKE)
	$(MAKE) promote G=1 INTELLILIGHT_LAKE_URL=file://$(LOOP_LAKE)

# Milestone 8: the same loop on kind + Argo. `make local-up` builds the images and brings up the
# cluster (MinIO, Argo, Spark Operator, Postgres); `make gen G=0`, then `make gen G=1`, run one
# generation each from the WorkflowTemplate `generation`.
CLUSTER ?= intellilight
KUBE_CONTEXT ?= kind-$(CLUSTER)
IMAGE_TAG ?= $(shell git rev-parse --short HEAD)$(shell git diff --quiet HEAD 2>/dev/null || echo -dirty)
COLLECT_RUNS ?= 12
SUMMARY ?= experiments/m8_kind/$(MAP)/g$(G).json
REASON ?=
images:
	for s in sim-worker spark-jobs trainer policy-service; do \
		docker build -f services/$$s/Dockerfile -t intellilight/$$s:$(IMAGE_TAG) . || exit 1; \
	done
	@echo "IMAGE_TAG=$(IMAGE_TAG)"

local-up: images
	CLUSTER=$(CLUSTER) IMAGE_TAG=$(IMAGE_TAG) infra/local/up.sh

local-down:
	CLUSTER=$(CLUSTER) infra/local/down.sh

gen:
	uv run python infra/local/generation.py --context $(KUBE_CONTEXT) generation \
		-p generation=$(G) -p map=$(MAP) -p collect-runs=$(COLLECT_RUNS) --summary $(SUMMARY)

# Point models/current.json back at a version that was current, with a reason (D-025, D-041)
rollback:
	@test -n "$(REASON)" || (echo "usage: make rollback V=<version> REASON='<why>'"; exit 1)
	uv run python infra/local/generation.py --context $(KUBE_CONTEXT) rollback \
		-p version=$(V) -p "reason=$(REASON)"

# Milestone 9: the Live Simulator asks the Policy Service in namespace serving. live-fault takes
# the service down for DOWN real seconds and measures FALLBACK and recovery (E5(a), D-043).
DOWN ?= 120
live-fault:
	uv run python infra/local/live_fault.py --context $(KUBE_CONTEXT) --down $(DOWN) --map $(MAP) \
		--report experiments/m9_live/$(MAP)

live-logs:
	kubectl --context $(KUBE_CONTEXT) -n serving logs -f deployment/live-simulator

# Milestone 4: read-only account check, then a throwaway EKS cluster (costs money while it runs)
aws-check:
	uv run python infra/aws-check/check.py --report experiments/m4_aws

aws-smoke-up:
	terraform -chdir=infra/terraform/smoke init -input=false
	terraform -chdir=infra/terraform/smoke apply

aws-smoke-down:
	terraform -chdir=infra/terraform/smoke destroy
