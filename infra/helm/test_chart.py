"""The intellilight chart as kind renders it (milestone 8): the generation workflow, its Jobs and
SparkApplications, and the rules of architecture Ghi đúng một lần, Node group and D-025, D-029."""

from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

CHART = Path(__file__).parent / "intellilight"
pytestmark = pytest.mark.skipif(shutil.which("helm") is None, reason="needs helm")


def _render(*values: str, sets: tuple[str, ...] = ()) -> list[dict]:
    args = ["helm", "template", "il", str(CHART), "--set", "images.tag=t1"]
    for s in sets:
        args += ["--set", s]
    for v in values:
        args += ["-f", str(CHART / v)]
    out = subprocess.run(args, check=True, capture_output=True, text=True).stdout
    return [d for d in yaml.safe_load_all(out) if d]


@pytest.fixture(scope="module")
def kind() -> list[dict]:
    return _render("values-kind.yaml")


def _find(docs: list[dict], kind: str, name: str) -> dict:
    return next(d for d in docs if d["kind"] == kind and d["metadata"]["name"] == name)


def _templates(docs: list[dict], workflow: str = "generation") -> dict[str, dict]:
    return {t["name"]: t for t in _find(docs, "WorkflowTemplate", workflow)["spec"]["templates"]}


def _argo(manifest: str, **params: str) -> dict:
    """A resource manifest after Argo substitutes its parameters."""
    for key, value in params.items():
        manifest = manifest.replace("{{" + key + "}}", value)
    assert "{{" not in manifest, manifest
    return yaml.safe_load(manifest)


PARAMS = {"workflow.parameters.generation": "1", "inputs.parameters.stage": "collect",
          "inputs.parameters.count": "12", "inputs.parameters.job": "etl"}  # fmt: skip


def _steps(template: dict) -> list[str]:
    return [step["name"] for group in template["steps"] for step in group]


def test_generation_order(kind: list[dict]) -> None:
    """D-041: train -> fqe -> exam -> analytics -> promote -> collect with the current model ->
    etl; FQE judges the candidate on live logs before its exam (D-024, D-046)."""
    templates = _templates(kind)
    assert _steps(templates["generation"]) == ["static", "learn", "plan-collect", "collect", "etl"]
    learn = templates["generation"]["steps"][1][0]
    assert learn["when"] == "{{workflow.parameters.generation}} > 0"  # generation 0 only collects
    assert _steps(templates["learn"]) == ["train", "fqe", "plan-exam", "exam", "analytics",
                                          "promote", "sync"]  # fmt: skip
    assert templates["sync"]["container"]["command"][2:4] == ["intellilight_trainer", "sync"]
    fqe = templates["fqe"]
    assert fqe["container"]["command"][2:] == ["intellilight_trainer", "fqe", "--generation",
                                               "{{workflow.parameters.generation}}", "--version",
                                               "v{{workflow.parameters.generation}}"]  # fmt: skip
    assert fqe["serviceAccountName"] == "trainer"  # writes models/<version>/fqe.json
    train = templates["train"]["container"]["command"]
    assert train[-5:] == ["--version", "v{{workflow.parameters.generation}}", "--map",
                          "{{workflow.parameters.map}}", "--keep-existing"]  # fmt: skip
    exam = templates["learn"]["steps"][3][0]["arguments"]["parameters"]
    assert {p["name"]: p["value"] for p in exam} == {
        "stage": "eval", "count": "{{steps.plan-exam.outputs.parameters.count}}"}  # fmt: skip


def test_one_generation_or_rollback_at_a_time(kind: list[dict]) -> None:
    """D-025: never two Promoters writing models/current.json."""
    for name in ("generation", "rollback", "final-test"):
        spec = _find(kind, "WorkflowTemplate", name)["spec"]
        assert spec["synchronization"] == {"mutexes": [{"name": "generation"}]}


def test_final_test_reuses_the_steps_of_a_generation(kind: list[dict]) -> None:
    """D-050: plan the final test set, run it as an Indexed Job, then the Spark job final-test,
    with the very templates of the generation workflow."""
    spec = _find(kind, "WorkflowTemplate", "final-test")["spec"]
    assert spec["serviceAccountName"] == "workflow"
    assert [p["name"] for p in spec["arguments"]["parameters"]] == ["generation", "map"]
    steps = [step for group in _templates(kind, "final-test")["final-test"]["steps"]
             for step in group]  # fmt: skip
    assert [(s["name"], s["templateRef"]) for s in steps] == [
        ("plan-test", {"name": "generation", "template": "plan"}),
        ("test", {"name": "generation", "template": "simulate"}),
        ("report", {"name": "generation", "template": "spark"}),
    ]  # fmt: skip
    args = [{p["name"]: p["value"] for p in s["arguments"]["parameters"]} for s in steps]
    assert args[0]["command"] == ("final-test --generation {{workflow.parameters.generation}} "
                                  "--map {{workflow.parameters.map}}")  # fmt: skip
    assert args[1] == {"stage": "test", "count": "{{steps.plan-test.outputs.parameters.count}}"}
    assert args[2] == {"job": "final-test"}
    app = _argo(_templates(kind)["spark"]["resource"]["manifest"],
                **{**PARAMS, "inputs.parameters.job": "final-test"})  # fmt: skip
    assert app["metadata"]["generateName"] == "g1-final-test-"  # a valid Kubernetes name


def test_simulation_jobs_rewrite_exactly_their_runs(kind: list[dict]) -> None:
    resource = _templates(kind)["simulate"]["resource"]
    assert resource["successCondition"] == "status.succeeded == {{inputs.parameters.count}}"
    job = _argo(resource["manifest"], **PARAMS)
    spec = job["spec"]
    assert (spec["completionMode"], spec["completions"]) == ("Indexed", 12)
    assert spec["podReplacementPolicy"] == "Failed"  # D-014
    assert spec["podFailurePolicy"] == {"rules": [  # D-029: reclaims never count as failures
        {"action": "Ignore", "onPodConditions": [{"type": "DisruptionTarget"}]}]}  # fmt: skip
    pod = spec["template"]["spec"]
    assert pod["restartPolicy"] == "Never" and pod["serviceAccountName"] == "sim-worker"
    command = pod["containers"][0]["command"]
    assert command[-5:] == ["run", "--generation", "1", "--stage", "collect"]


def test_every_pod_carries_generation_and_step(kind: list[dict]) -> None:
    """Cost per step comes from these labels (architecture: Nguồn số liệu)."""
    templates = _templates(kind)
    for name in ("static", "plan", "train", "promote"):
        assert {"generation", "step"} <= set(templates[name]["metadata"]["labels"]), name
    job = _argo(templates["simulate"]["resource"]["manifest"], **PARAMS)
    labels = job["spec"]["template"]["metadata"]["labels"]
    assert labels.items() >= {"generation": "1", "step": "collect"}.items()
    app = _argo(templates["spark"]["resource"]["manifest"], **PARAMS)
    for role in ("driver", "executor"):
        assert app["spec"][role]["labels"] == {"generation": "1", "step": "etl"}


def test_spark_driver_on_system_executors_on_batch(kind: list[dict]) -> None:
    app = _argo(_templates(kind)["spark"]["resource"]["manifest"], **PARAMS)
    spec = app["spec"]
    assert spec["mainApplicationFile"].endswith("/intellilight_spark_jobs/launch.py")
    assert spec["arguments"] == ["etl", "--generation", "1", "--cluster"]
    assert spec["driver"]["nodeSelector"] == {"intellilight.io/pool": "system"}
    assert spec["executor"]["nodeSelector"] == {"intellilight.io/pool": "batch"}
    assert spec["executor"]["tolerations"][0]["value"] == "batch"
    assert spec["sparkConf"]["spark.decommission.enabled"] == "true"  # D-029
    assert spec["sparkVersion"] == "3.5.9" and spec["driver"]["serviceAccount"] == "spark"


def test_kind_drops_the_eks_node_labels(kind: list[dict]) -> None:
    templates = _templates(kind)
    assert templates["static"]["nodeSelector"] == {"intellilight.io/pool": "batch"}
    assert templates["promote"]["nodeSelector"] == {"intellilight.io/pool": "system"}
    eks = _templates(_render(sets=("lake.url=s3://lake",)))
    assert eks["static"]["nodeSelector"] == {"eks.amazonaws.com/nodegroup": "batch"}


def test_no_secret_in_the_chart(kind: list[dict]) -> None:
    """Invariant 10: keys and passwords only come from Secrets created outside the chart."""
    assert not [d for d in kind if d["kind"] == "Secret"]
    text = yaml.safe_dump_all(kind)
    for name in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "PGPASSWORD", "POSTGRES_PASSWORD"):
        for match in re.finditer(rf"name: {name}\n(\s+)(\w+):", text):
            assert match.group(2) == "valueFrom", name
    for values in CHART.glob("values*.yaml"):
        assert not re.search(r"(?i)(password|secret_access_key|token)\s*:\s*\S", values.read_text())


def test_postgres_and_registry_env(kind: list[dict]) -> None:
    pg = _find(kind, "StatefulSet", "postgres")
    assert pg["metadata"]["namespace"] == "platform"
    env = {e["name"]: e for e in pg["spec"]["template"]["spec"]["containers"][0]["env"]}
    assert env["POSTGRES_PASSWORD"]["valueFrom"]["secretKeyRef"]["name"] == "postgres-credentials"
    for name in ("train", "promote"):
        env = {e["name"]: e for e in _templates(kind)[name]["container"]["env"]}
        assert env["PGHOST"]["value"] == "postgres.platform.svc.cluster.local"
        assert env["INTELLILIGHT_LAKE_URL"]["value"] == "s3://intellilight-lake"
    rollback = _templates(kind, "rollback")["rollback"]["container"]["command"]
    assert rollback[3:] == ["promote", "--rollback", "{{workflow.parameters.version}}",
                            "--reason", "{{workflow.parameters.reason}}"]  # fmt: skip


def test_images_need_a_tag() -> None:
    args = ["helm", "template", "il", str(CHART), "-f", str(CHART / "values-kind.yaml")]
    result = subprocess.run(args, capture_output=True, text=True)
    assert result.returncode != 0 and "images.tag is required" in result.stderr


def test_every_argo_pod_can_report_its_result() -> None:
    """The Argo executor of each step reports through WorkflowTaskResults with the service
    account of that step; without the right a finished step ends in Error (the replay of
    milestone 12 did, as sim-worker)."""
    docs = _render("values-kind.yaml", sets=("streaming.enabled=true",))
    accounts = set()
    for name in ("generation", "rollback", "replay"):
        spec = _find(docs, "WorkflowTemplate", name)["spec"]
        accounts.add(spec["serviceAccountName"])
        accounts |= {
            t["serviceAccountName"] for t in spec["templates"] if "serviceAccountName" in t
        }
    assert accounts == {"workflow", "trainer", "sim-worker"}
    roles = {d["metadata"]["name"]: d for d in docs if d["kind"] == "Role"}
    allowed = set()
    for binding in (d for d in docs if d["kind"] == "RoleBinding"):
        rules = roles[binding["roleRef"]["name"]]["rules"]
        if any("workflowtaskresults" in r["resources"] and {"create", "patch"} <= set(r["verbs"])
               for r in rules):  # fmt: skip
            allowed |= {s["name"] for s in binding["subjects"]}
    assert accounts <= allowed


# --- milestone 9: the control path in namespace serving (architecture: Đường điều khiển) --------


def _env(container: dict) -> dict[str, dict]:
    return {e["name"]: e for e in container["env"]}


def test_policy_service_serves_act_in_serving(kind: list[dict]) -> None:
    deployment = _find(kind, "Deployment", "policy-service")
    assert deployment["metadata"]["namespace"] == "serving"
    pod = deployment["spec"]["template"]["spec"]
    assert pod["serviceAccountName"] == "policy-service"
    assert pod["nodeSelector"] == {"intellilight.io/pool": "system"}
    (init,) = pod["initContainers"]  # the overrides table, so the service itself only reads
    assert init["command"][-1] == "init-db"
    (container,) = pod["containers"]
    assert container["image"] == "intellilight/policy-service:t1"
    assert container["command"] == ["python", "-m", "intellilight_policy_service", "serve",
                                    "--port", "8080"]  # fmt: skip
    assert container["readinessProbe"]["httpGet"]["path"] == "/healthz"
    env = _env(container)
    assert env["PGHOST"]["value"] == "postgres.platform.svc.cluster.local"
    assert env["INTELLILIGHT_EPSILON_LIVE"]["value"] == "0.05"
    service = _find(kind, "Service", "policy-service")
    assert service["metadata"]["namespace"] == "serving"
    assert service["spec"]["ports"][0]["port"] == 8080


def test_the_pinned_version_exists_on_kind_only(kind: list[dict]) -> None:
    """D-043: v1 was rejected, so kind serves it pinned; EKS always follows current.json."""
    container = _find(kind, "Deployment", "policy-service")["spec"]["template"]["spec"]
    assert _env(container["containers"][0])["POLICY_MODEL_VERSION"]["value"] == "v1"
    eks = _render(sets=("lake.url=s3://lake",))
    container = _find(eks, "Deployment", "policy-service")["spec"]["template"]["spec"]
    assert "POLICY_MODEL_VERSION" not in _env(container["containers"][0])
    assert "pinnedVersion" not in (CHART / "values.yaml").read_text().split("policyService:")[1]


def test_hpa_on_eks_only(kind: list[dict]) -> None:
    assert not [d for d in kind if d["kind"] == "HorizontalPodAutoscaler"]
    eks = _render(sets=("lake.url=s3://lake",))
    hpa = _find(eks, "HorizontalPodAutoscaler", "policy-service")["spec"]
    assert (hpa["minReplicas"], hpa["maxReplicas"]) == (1, 8)  # architecture: 1 to 8 replicas


def test_live_simulator_asks_the_policy_service(kind: list[dict]) -> None:
    deployment = _find(kind, "Deployment", "live-simulator")
    assert deployment["metadata"]["namespace"] == "serving"
    spec = deployment["spec"]
    assert spec["replicas"] == 1 and spec["strategy"]["type"] == "Recreate"
    pod = spec["template"]["spec"]
    assert pod["serviceAccountName"] == "live-simulator"
    (container,) = pod["containers"]
    assert container["image"] == "intellilight/sim-worker:t1"
    assert container["command"] == [
        "python",
        "-m",
        "intellilight_sim_worker.worker",
        "live",
        "--map",
        "dbp",
        "--speed",
        "4",
    ]  # rounds until stopped
    env = _env(container)
    assert env["INTELLILIGHT_POLICY_URL"]["value"] == (
        "http://policy-service.serving.svc.cluster.local:8080"
    )
    assert env["INTELLILIGHT_EPSILON_LIVE"]["value"] == "0.05"  # the same as the service
    assert env["POD_NAME"]["valueFrom"]["fieldRef"]["fieldPath"] == "metadata.name"
    assert env["PGHOST"]["value"] == "postgres.platform.svc.cluster.local"  # live_state (D-046)


def test_live_runs_at_k_4_at_most(kind: list[dict]) -> None:
    for docs in (kind, _render(sets=("lake.url=s3://lake",))):
        command = _find(docs, "Deployment", "live-simulator")["spec"]["template"]["spec"][
            "containers"][0]["command"]  # fmt: skip
        assert 0 < float(command[command.index("--speed") + 1]) <= 4


# --- EKS (milestone 10): the chart as make aws-up installs it -------------------------------------

REGISTRY = "123456789012.dkr.ecr.us-east-1.amazonaws.com/"
TERRAFORM_CLUSTER = Path(__file__).parents[1] / "terraform" / "cluster" / "main.tf"


@pytest.fixture(scope="module")
def eks() -> list[dict]:
    return _render(sets=(f"images.registry={REGISTRY}", "lake.url=s3://intellilight-lake-1"))


def _pod_specs(docs: list[dict]) -> list[tuple[str, dict]]:
    """(namespace, pod spec) of every Deployment, StatefulSet and step of the WorkflowTemplates,
    Jobs and SparkApplications included, after Argo substitutes its parameters."""
    out = []
    for d in docs:
        if d["kind"] in ("Deployment", "StatefulSet"):
            out.append((d["metadata"]["namespace"], d["spec"]["template"]["spec"]))
        if d["kind"] != "WorkflowTemplate":
            continue
        namespace = d["metadata"]["namespace"]
        default_sa = d["spec"].get("serviceAccountName")
        for t in d["spec"]["templates"]:
            if "container" in t:
                sa = t.get("serviceAccountName", default_sa)
                out.append((namespace, {"serviceAccountName": sa, "containers": [t["container"]]}))
            manifest = t.get("resource", {}).get("manifest")
            if not manifest:
                continue
            obj = _argo(manifest, **PARAMS)
            if obj["kind"] == "Job":
                out.append((obj["metadata"]["namespace"], obj["spec"]["template"]["spec"]))
            if obj["kind"] == "SparkApplication":
                for role in ("driver", "executor"):
                    spec = obj["spec"][role]
                    out.append((obj["metadata"]["namespace"],
                                {"serviceAccountName": spec.get("serviceAccount"),
                                 "containers": [{"image": obj["spec"]["image"],
                                                 "env": spec.get("env", [])}]}))  # fmt: skip
    return out


def _pod_identity_roles() -> set[tuple[str, str]]:
    """(namespace, service account) pairs with an IAM role in the cluster stack."""
    text = TERRAFORM_CLUSTER.read_text()
    return set(re.findall(r'^\s+([\w-]+)\s+=\s+\{ namespace = "([\w-]+)"', text, re.MULTILINE))


def test_eks_images_come_from_ecr(eks: list[dict]) -> None:
    images = {c["image"] for _, spec in _pod_specs(eks) for c in spec["containers"]}
    ours = {i for i in images if "intellilight/" in i}
    assert ours and all(i.startswith(REGISTRY) and i.endswith(":t1") for i in ours)


def test_eks_lake_access_is_pod_identity_only(eks: list[dict]) -> None:
    """No key and no MinIO endpoint on EKS: S3 rights come from the service account's role."""
    lake_users = 0
    for _, spec in _pod_specs(eks):
        for container in spec["containers"]:
            env = {e["name"]: e for e in container.get("env", [])}
            assert not {
                "AWS_ACCESS_KEY_ID",
                "AWS_SECRET_ACCESS_KEY",
                "FSSPEC_S3_ENDPOINT_URL",
            } & set(env)
            if "INTELLILIGHT_LAKE_URL" in env:
                lake_users += 1
                assert env["INTELLILIGHT_LAKE_URL"]["value"] == "s3://intellilight-lake-1"
    assert lake_users >= 8


def test_every_lake_user_has_a_pod_identity_role(eks: list[dict]) -> None:
    roles = {(ns, sa) for sa, ns in _pod_identity_roles()}
    used = {(ns, spec.get("serviceAccountName")) for ns, spec in _pod_specs(eks)
            if any("INTELLILIGHT_LAKE_URL" in {e["name"] for e in c.get("env", [])}
                   for c in spec["containers"])}  # fmt: skip
    assert used and used <= roles, used - roles
    assert ("jobs", "spark") in used  # executors too: Spark does not hand its role down


def test_only_the_policy_service_role_is_narrowed_to_models() -> None:
    text = TERRAFORM_CLUSTER.read_text()
    line = next(s for s in text.splitlines() if s.strip().startswith("policy-service"))
    assert 'read = ["models/"]' in line and "write = []" in line  # invariant 9


def test_an_all_digit_commit_is_still_a_tag() -> None:
    """A short commit like 8344753 must not turn into a number (milestone 10)."""
    for flag in ("--set", "--set-string"):
        args = ["helm", "template", "il", str(CHART), flag, "images.tag=8344753",
                "--set", "lake.url=s3://lake"]  # fmt: skip
        out = subprocess.run(args, check=True, capture_output=True, text=True).stdout
        assert "%!" not in out
        assert "intellilight/policy-service:8344753" in out


# --- Web (milestone 11, D-046) ----------------------------------------------------------------


def test_backend_reads_postgres_and_the_map_and_hides_its_password(kind: list[dict]) -> None:
    deployment = _find(kind, "Deployment", "backend")
    assert deployment["metadata"]["namespace"] == "platform"
    spec = deployment["spec"]["template"]["spec"]
    assert spec["serviceAccountName"] == "backend"
    (init,) = spec["initContainers"]
    assert init["command"][-1] == "init-db"  # web tables and overrides
    container = spec["containers"][0]
    assert container["command"][-3:] == ["serve", "--port", "8080"]
    env = _env(container)
    assert env["BACKEND_PASSWORD"]["valueFrom"]["secretKeyRef"] == {
        "name": "backend-credentials", "key": "password"}  # fmt: skip
    assert env["INTELLILIGHT_MAP"]["value"] == "dbp"
    assert {"INTELLILIGHT_LAKE_URL", "PGHOST"} <= set(env)
    service = _find(kind, "Service", "backend")
    assert service["spec"]["ports"][0]["port"] == 8080


def test_backend_may_run_generations_and_scale_the_policy_service_only(kind: list[dict]) -> None:
    """architecture: Namespace và quyền: Backend creates Workflows in jobs and changes the replicas
    of the Policy Service in serving, nothing else."""
    roles = {(d["metadata"]["namespace"], d["metadata"]["name"]): d for d in kind
             if d["kind"] == "Role" and d["metadata"]["name"].startswith("backend")}  # fmt: skip
    assert set(roles) == {("jobs", "backend"), ("serving", "backend")}
    assert roles[("jobs", "backend")]["rules"] == [
        {"apiGroups": ["argoproj.io"], "resources": ["workflows"],
         "verbs": ["create", "get", "list"]}]  # fmt: skip
    assert roles[("serving", "backend")]["rules"] == [
        {"apiGroups": ["apps"], "resources": ["deployments/scale"],
         "resourceNames": ["policy-service"], "verbs": ["get", "patch"]}]  # fmt: skip
    for ns in ("jobs", "serving"):
        binding = next(d for d in kind if d["kind"] == "RoleBinding"
                       and d["metadata"]["name"] == "backend"
                       and d["metadata"]["namespace"] == ns)  # fmt: skip
        assert binding["subjects"] == [{"kind": "ServiceAccount", "name": "backend",
                                         "namespace": "platform"}]  # fmt: skip


def test_web_serves_the_build_behind_nginx(kind: list[dict]) -> None:
    deployment = _find(kind, "Deployment", "web")
    container = deployment["spec"]["template"]["spec"]["containers"][0]
    assert container["image"] == "intellilight/web:t1"
    assert container["ports"][0]["containerPort"] == 8080
    assert _find(kind, "Service", "web")["spec"]["ports"][0]["port"] == 8080


def test_web_stays_private_unless_asked(kind: list[dict]) -> None:
    assert _find(kind, "Service", "web")["spec"].get("type", "ClusterIP") == "ClusterIP"
    eks = _render(sets=("lake.url=s3://lake",))
    assert not [d for d in eks if d["metadata"]["name"] == "web-public"]


def test_public_web_is_a_load_balancer_for_the_allowed_addresses() -> None:
    """make aws-up WEB_PUBLIC=1: a load balancer on port 80 in front of the web pods, open only to
    the given ranges; make aws-down deletes every Service of type LoadBalancer first (D-028)."""
    docs = _render(
        sets=(
            "lake.url=s3://lake",
            "web.public.enabled=true",
            "web.public.sourceRanges={203.0.113.7/32}",
        )
    )
    spec = _find(docs, "Service", "web-public")["spec"]
    assert spec["type"] == "LoadBalancer"
    assert spec["selector"] == {"app.kubernetes.io/name": "web"}
    assert spec["ports"] == [{"name": "http", "port": 80, "targetPort": "http"}]
    assert spec["loadBalancerSourceRanges"] == ["203.0.113.7/32"]
    with pytest.raises(subprocess.CalledProcessError):  # never open to the world by accident
        _render(sets=("lake.url=s3://lake", "web.public.enabled=true"))


def _env_values(container: dict) -> dict[str, object]:
    return {e["name"]: e.get("value", e.get("valueFrom")) for e in container.get("env", [])}


def test_streaming_is_off_unless_asked(kind: list[dict]) -> None:
    """Kafka and Spark Streaming only run in session 3 and the demo (D-033)."""
    kinds = {(d["kind"], d["metadata"]["name"]) for d in kind}
    assert not {k for k, _ in kinds} & {"Kafka", "KafkaNodePool", "KafkaTopic"}
    assert ("SparkApplication", "streaming") not in kinds
    assert ("WorkflowTemplate", "replay") not in kinds
    (live,) = _find(kind, "Deployment", "live-simulator")["spec"]["template"]["spec"]["containers"]
    assert "KAFKA_BOOTSTRAP" not in _env_values(live)


def test_streaming_objects(kind: list[dict]) -> None:
    """D-033, D-047: one KRaft node, the three topics of architecture Topic kept 24 hours, Spark
    Streaming reading Kafka into Postgres, Live and Replay sending to the same bootstrap."""
    docs = _render("values-kind.yaml", sets=("streaming.enabled=true",))
    bootstrap = "intellilight-kafka-bootstrap.platform.svc.cluster.local:9092"
    pool = _find(docs, "KafkaNodePool", "broker")
    assert pool["spec"]["replicas"] == 1 and set(pool["spec"]["roles"]) == {"controller", "broker"}
    topics = {d["spec"]["topicName"]: d["spec"] for d in docs if d["kind"] == "KafkaTopic"}
    assert {t: s["partitions"] for t, s in topics.items()} == {
        "lane_obs": 12, "probe": 12, "signal_decision": 6}  # fmt: skip
    assert {s["config"]["retention.ms"] for s in topics.values()} == {"86400000"}

    app = _find(docs, "SparkApplication", "streaming")
    assert app["metadata"]["namespace"] == "jobs"
    assert app["spec"]["restartPolicy"]["type"] == "Always"
    assert app["spec"]["arguments"][:3] == ["streaming", "--map", "dbp"]
    driver = _env_values(app["spec"]["driver"])
    assert driver["KAFKA_BOOTSTRAP"] == bootstrap and "PGHOST" in driver
    assert app["spec"]["driver"]["serviceAccount"] == "spark"

    replay = _templates(docs, "replay")["replay"]
    assert replay["serviceAccountName"] == "sim-worker"
    assert replay["container"]["command"][3] == "replay"
    assert _env_values(replay["container"])["KAFKA_BOOTSTRAP"] == bootstrap
    (live,) = _find(docs, "Deployment", "live-simulator")["spec"]["template"]["spec"]["containers"]
    assert _env_values(live)["KAFKA_BOOTSTRAP"] == bootstrap
    text = yaml.safe_dump_all(docs)
    assert "AWS_SECRET_ACCESS_KEY: " not in text and "password: " not in text.lower()


def test_grafana_dashboard_is_loaded_by_the_sidecar(kind: list[dict]) -> None:
    """D-050: kube-prometheus-stack's Grafana loads ConfigMaps labelled grafana_dashboard from
    every namespace (platform stack); the queries use the metrics that exist: the Policy Service
    histogram and counters, kube-state-metrics with the pool and step labels."""
    import json

    cm = _find(kind, "ConfigMap", "grafana-dashboard-intellilight")
    assert cm["metadata"]["labels"]["grafana_dashboard"] == "1"
    dashboard = json.loads(cm["data"]["intellilight.json"])
    assert dashboard["title"] == "IntelliLight" and dashboard["uid"] == "intellilight"
    exprs = " ".join(t["expr"] for p in dashboard["panels"] for t in p["targets"])
    for metric in (
        "label_intellilight_io_pool",
        "label_step",
        "act_latency_seconds_bucket",
        "act_responses_total",
        "act_errors_total",
        "kube_pod_status_phase",
    ):
        assert metric in exprs, metric
    assert all(p["datasource"] == {"type": "prometheus", "uid": "${datasource}"}
               for p in dashboard["panels"])  # fmt: skip


def test_the_spark_role_writes_where_its_jobs_write() -> None:
    """final-test writes reports/final_test/ and etl --bench-share writes bench/ (E3, E8): kind
    has no IAM, so only this test catches a missing prefix before an EKS session."""
    text = TERRAFORM_CLUSTER.read_text()
    line = next(s for s in text.splitlines() if s.strip().startswith("spark "))
    for prefix in ("silver/", "gold/", "checkpoints/", "reports/final_test/", "bench/"):
        assert f'"{prefix}"' in line.split("write")[1], prefix
    assert '"bench/"' in line.split("write")[0], "the s3a committer reads back what it writes"
