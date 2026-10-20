.PHONY: sync test lint format contracts map-static map-check sim-smoke run-native run-random \
	run-measure aws-check aws-smoke-up aws-smoke-down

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

# Milestone 4: read-only account check, then a throwaway EKS cluster (costs money while it runs)
aws-check:
	uv run python infra/aws-check/check.py --report experiments/m4_aws

aws-smoke-up:
	terraform -chdir=infra/terraform/smoke init -input=false
	terraform -chdir=infra/terraform/smoke apply

aws-smoke-down:
	terraform -chdir=infra/terraform/smoke destroy
