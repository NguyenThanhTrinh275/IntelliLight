.PHONY: sync test lint format contracts map-static map-check sim-smoke run-native run-random \
	run-measure gen0 etl train exam analytics promote loop aws-check aws-smoke-up aws-smoke-down \
	images local-up local-down gen rollback live-fault live-logs aws-bootstrap aws-data \
	images-push aws-up aws-gen export-metrics aws-down aws-leftovers aws-report ui ui-password e8b \
	m11-live m12-stream e1 aws-e1 final-test e3 e2 e6 plots grafana grafana-password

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
# Evaluated once (:=): a tree edited during a long build must not change the tag between building
# the images and loading or pushing them
ifndef IMAGE_TAG
IMAGE_TAG := $(shell git rev-parse --short HEAD)$(shell git diff --quiet HEAD 2>/dev/null || echo -dirty)
endif
COLLECT_RUNS ?= 12
SUMMARY ?= experiments/m8_kind/$(MAP)/g$(G).json
REASON ?=
images:
	for s in sim-worker spark-jobs trainer policy-service backend web; do \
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

# Milestone 10 (cột mốc 2): the same loop on EKS. aws-bootstrap and aws-data run once (state bucket;
# lake, ECR, budget alerts to BUDGET_EMAIL, never committed). Each session: images-push, aws-up,
# aws-gen, then aws-down (D-028), which exports the metrics, destroys platform and cluster and
# checks for leftovers. The cluster bills from aws-up to aws-down: ask before running them.
EKS_CONTEXT ?= intellilight-eks
AWS_REPORT ?= experiments/m10_aws/$(MAP)
BUDGET_EMAIL ?=
aws-bootstrap:
	terraform -chdir=infra/terraform/bootstrap init -input=false
	terraform -chdir=infra/terraform/bootstrap apply -input=false -auto-approve

aws-data:
	@test -n "$(BUDGET_EMAIL)" || (echo "usage: make aws-data BUDGET_EMAIL=<address>"; exit 1)
	TF_VAR_budget_email=$(BUDGET_EMAIL) infra/aws/tf.sh data apply -input=false -auto-approve

images-push: images
	IMAGE_TAG=$(IMAGE_TAG) infra/aws/push.sh

# WEB_PUBLIC=1: the Web behind a load balancer, open to WEB_ALLOW (CIDRs) or this machine only
WEB_PUBLIC ?= 0
WEB_ALLOW ?=
aws-up:
	IMAGE_TAG=$(IMAGE_TAG) CLUSTER=$(CLUSTER) EKS_CONTEXT=$(EKS_CONTEXT) \
		WEB_PUBLIC=$(WEB_PUBLIC) WEB_ALLOW=$(WEB_ALLOW) \
		TIMINGS=$(AWS_REPORT)/timings.json infra/aws/up.sh

AWS_COLLECT_RUNS ?= 16
aws-gen:
	$(MAKE) gen KUBE_CONTEXT=$(EKS_CONTEXT) COLLECT_RUNS=$(AWS_COLLECT_RUNS) \
		SUMMARY=$(AWS_REPORT)/g$(G).json

export-metrics:
	eval "$$(aws configure export-credentials --format env)" && \
	INTELLILIGHT_LAKE_URL=$$(infra/aws/tf.sh data output -raw lake_url) uv run python \
		infra/aws/export_metrics.py --context $(EKS_CONTEXT) --summary $(AWS_REPORT)/session.json

aws-down:
	CLUSTER=$(CLUSTER) EKS_CONTEXT=$(EKS_CONTEXT) SUMMARY_DIR=$(AWS_REPORT) infra/aws/down.sh

aws-leftovers:
	uv run python infra/aws/leftovers.py --cluster $(CLUSTER) --json $(AWS_REPORT)/leftovers.json

aws-report:
	uv run python infra/aws/report.py --dir $(AWS_REPORT) --map $(MAP) --image $(IMAGE_TAG)

# Milestone 11: the web (Thế hệ, Live) at http://localhost:8088 while the cluster runs; changes ask
# for the operator's password, a random one kept in the Secret backend-credentials (D-031)
UI_PORT ?= 8088
ui:
	@echo "web on http://localhost:$(UI_PORT) (password: make ui-password)"
	kubectl --context $(KUBE_CONTEXT) -n platform port-forward svc/web $(UI_PORT):8080

ui-password:
	@kubectl --context $(KUBE_CONTEXT) -n platform get secret backend-credentials \
		-o jsonpath='{.data.password}' | base64 -d; echo

# The web alone at http://localhost:5173 (or the next free port Vite prints) over a Backend of
# made-up data (password dev): no cluster, no Postgres; edits under services/web/src show at once.
# Needs static/<map>/ in the lake (make map-static).
UI_DEV_BACKEND_PORT ?= 8090
.PHONY: ui-dev
ui-dev:
	@test -d services/web/node_modules || (cd services/web && npm ci)
	@trap 'kill 0' INT TERM EXIT; \
		uv run python -m intellilight_backend serve-demo --port $(UI_DEV_BACKEND_PORT) & \
		cd services/web && BACKEND_URL=http://127.0.0.1:$(UI_DEV_BACKEND_PORT) npm run dev

# Milestone 11: experiment E8b on this machine, in data-e8b/ (D-032, D-046); about 3 hours.
# FROM=<1..6> goes on from a step after an interruption.
e8b:
	MAP=$(MAP) JOBS=$(JOBS) FROM=$(or $(FROM),1) infra/local/e8b.sh

# Milestone 11: Live rounds into the lessons and FQE beside the exam, on kind (about 1.5 hours)
m11-live:
	KUBE_CONTEXT=$(KUBE_CONTEXT) MAP=$(MAP) infra/local/m11_live.sh

# Milestone 12 on kind with Live running: streaming on, replay of a jammed run at 10x as region r0
# with the Spark driver killed halfway, alerts checked against batch, report (D-033, D-047)
m12-stream:
	infra/local/with-lake.sh uv run python infra/local/m12_stream.py --context $(KUBE_CONTEXT) \
		--map $(MAP)

# Milestone 13 (D-050). E1, E4 and E5b rerun the planned collection runs of generation 0 with
# 32 ... 1 workers; on EKS first `make aws-gen G=0 AWS_COLLECT_RUNS=64 AWS_REPORT=$(M13_REPORT)`.
# On kind: make e1 E1_RUNS=12 E1_LEVELS='4 2 1' E1_KILL=2 LAKE_WRAP=infra/local/with-lake.sh
M13_REPORT ?= experiments/m13_aws/$(MAP)
E1_RUNS ?= 64
E1_LEVELS ?= 32 16 8 4 2 1
E1_SINGLE ?= 2 1
E1_KILL ?= 16
WAIT_ZERO ?= 0
LAKE_WRAP ?= infra/aws/with-lake.sh
e1:
	uv run python infra/measure/e1.py --context $(KUBE_CONTEXT) --runs $(E1_RUNS) \
		--levels $(E1_LEVELS) --single $(E1_SINGLE) --wait-zero $(WAIT_ZERO) \
		$(if $(E1_KILL),--kill $(E1_KILL) --digest-cmd "$(LAKE_WRAP) uv run python \
		infra/measure/digests.py --generation 0 --runs $(E1_RUNS)") \
		--results $(M13_REPORT)/results.csv

aws-e1:
	$(MAKE) e1 KUBE_CONTEXT=$(EKS_CONTEXT) WAIT_ZERO=1800

# E8 (D-050): once after the last generation G, the current model and native on the final test
# set, then its report from the lake into $(M13_REPORT)/final_test/
final-test:
	uv run python infra/local/generation.py --context $(KUBE_CONTEXT) final-test \
		-p generation=$(G) -p map=$(MAP) --summary $(M13_REPORT)/final_test/workflow.json
	$(LAKE_WRAP) uv run python infra/measure/fetch.py reports/final_test/generation=$(G) \
		$(M13_REPORT)/final_test

# E3 (D-050): etl of generation E3_G with 8, 4, 2, 1 executors on 10, 50, 100 % of its runs,
# written under bench/e3/ (gold never changes)
E3_G ?= 0
E3_EXECUTORS ?= 1 2 4 8
E3_SHARES ?= 0.1 0.5 1
E3_REPEATS ?= 1
e3:
	uv run python infra/measure/e3.py --context $(KUBE_CONTEXT) --generation $(E3_G) \
		--executors $(E3_EXECUTORS) --shares $(E3_SHARES) --repeats $(E3_REPEATS) \
		--results $(M13_REPORT)/results.csv

# E2 (D-050): k6 on the batch pool, 100 ... 5000 lights against the Policy Service, its HPA
# pinned to one replica (off) then free (on); states from the lessons of generation E2_G.
# On kind: make e2 E2_HPA=off E2_LEVELS='100 500' E2_VERSION=v1 LAKE_WRAP=infra/local/with-lake.sh
E2_G ?= 1
E2_VERSION ?=
E2_LEVELS ?= 100 1000 5000 10000 20000
E2_HPA ?= off on
E2_DURATION ?= 120
e2:
	uv run python infra/measure/e2.py --context $(KUBE_CONTEXT) --levels $(E2_LEVELS) \
		--hpa $(E2_HPA) --duration $(E2_DURATION) --results $(M13_REPORT)/results.csv \
		--states-cmd "$(LAKE_WRAP) uv run python infra/measure/e2_states.py \
		--generation $(E2_G) $(if $(E2_VERSION),--version $(E2_VERSION))"

# E6 (D-050): cost per session, per generation and of serving 1000 lights, from the exported
# Prometheus series; COST_FROM/COST_TO (dates) also read Cost Explorer by tag project, which
# must be activated once as a cost allocation tag in the Billing console
E2_REPLICAS_1000 ?=
COST_FROM ?=
COST_TO ?=
E6_METRICS ?= reports/sessions/*/metrics.json
e6:
	uv run python infra/measure/e6.py --metrics $(E6_METRICS) \
		--generations $(wildcard $(M13_REPORT)/g*.json) --results $(M13_REPORT)/results.csv \
		$(if $(E2_REPLICAS_1000),--replicas-1000 $(E2_REPLICAS_1000)) \
		$(if $(COST_FROM),--cost-explorer $(COST_FROM) $(COST_TO))

# Charts and summary of milestone 13 from results.csv; the learning curve, the candidates and
# the final test come from the lake: $(LAKE_WRAP) uv run python infra/measure/fetch.py \
#   gold/generation_summary $(M13_REPORT)/generation_summary (and gold/policy_compare).
# E4_METRICS: reports/sessions/<start>/metrics.json of the session that ran E4
E4_METRICS ?=
plots:
	uv run python experiments/plots.py $(M13_REPORT)/results.csv $(M13_REPORT)/charts \
		$(if $(wildcard $(M13_REPORT)/generation_summary),--generations-dir \
		$(M13_REPORT)/generation_summary) \
		$(if $(wildcard $(M13_REPORT)/final_test/final_test.json),--final-test \
		$(M13_REPORT)/final_test/final_test.json) \
		$(if $(wildcard $(M13_REPORT)/policy_compare),--compare $(M13_REPORT)/policy_compare) \
		$(if $(E4_METRICS),--e4-metrics $(E4_METRICS))

# Grafana of the EKS cluster with the IntelliLight dashboard (D-050), through a port-forward
grafana:
	@echo "Grafana on http://localhost:3000, dashboard IntelliLight (user admin, make grafana-password)"
	kubectl --context $(EKS_CONTEXT) -n observability port-forward svc/kube-prometheus-stack-grafana 3000:80

grafana-password:
	@kubectl --context $(EKS_CONTEXT) -n observability get secret kube-prometheus-stack-grafana \
		-o jsonpath='{.data.admin-password}' | base64 -d; echo
