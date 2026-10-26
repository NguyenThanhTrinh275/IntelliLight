"""Step 4 of make aws-down (D-028): is anything of the cluster left that still bills or blocks the
next apply? Read-only, with the AWS CLI v2.

    uv run python infra/aws/leftovers.py --cluster intellilight --json <file>   (make aws-leftovers)

Looks by tag for the EKS cluster, its EC2 instances, load balancers (ALB/NLB and classic), EBS
volumes, security groups made by controllers, the VPC of the cluster stack and every ENI still in
it. Exit 0 when nothing is left, 1 when something is, 2 when an AWS answer could not be read: an
unreadable account never passes as clean.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from collections.abc import Callable, Iterable
from dataclasses import asdict, dataclass
from pathlib import Path

REGION = os.environ.get("AWS_REGION", "us-east-1")  # D-034
_ERROR = re.compile(r"An error occurred \((\w+)\)[^:]*: ?(.*)")
LIVE_INSTANCES = "pending,running,stopping,stopped,shutting-down"


@dataclass(frozen=True)
class Result:
    code: int
    stdout: str
    stderr: str

    @property
    def error_code(self) -> str | None:
        match = _ERROR.search(self.stderr)
        return match.group(1) if match else None


Runner = Callable[[list[str]], Result]


class CheckError(RuntimeError):
    pass


@dataclass(frozen=True)
class Leftover:
    kind: str
    resource: str
    detail: str = ""


def run_aws(args: list[str]) -> Result:
    proc = subprocess.run(
        ["aws", *args, "--region", REGION, "--output", "json"], capture_output=True, text=True
    )
    return Result(proc.returncode, proc.stdout, proc.stderr)


def _call(run: Runner, args: list[str]) -> dict:
    result = run(args)
    if result.code:
        raise CheckError(f"aws {' '.join(args[:2])}: {result.stderr.strip() or result.code}")
    return json.loads(result.stdout or "{}")


def _chunks(items: list[str], size: int = 20) -> Iterable[list[str]]:
    for i in range(0, len(items), size):
        yield items[i : i + size]


def _owned(tags: list[dict], cluster: str) -> bool:
    """Tags that the cluster stack (cluster), the AWS Load Balancer Controller, the in-tree and
    CSI volume provisioners put on what they create."""
    for tag in tags:
        key, value = tag.get("Key"), tag.get("Value")
        if key in ("cluster", "elbv2.k8s.aws/cluster", "KubernetesCluster") and value == cluster:
            return True
        if key == f"kubernetes.io/cluster/{cluster}":
            return True
    return False


def _cluster(run: Runner, cluster: str) -> list[Leftover]:
    result = run(["eks", "describe-cluster", "--name", cluster])
    if result.code and result.error_code == "ResourceNotFoundException":
        return []
    if result.code:
        raise CheckError(f"aws eks describe-cluster: {result.stderr.strip()}")
    status = json.loads(result.stdout)["cluster"].get("status", "")
    return [Leftover("EKS", cluster, status)]


def _instances(run: Runner, cluster: str) -> list[Leftover]:
    answer = _call(run, ["ec2", "describe-instances", "--filters",
                         f"Name=tag:eks:cluster-name,Values={cluster}",
                         f"Name=instance-state-name,Values={LIVE_INSTANCES}"])  # fmt: skip
    return [Leftover("EC2", i["InstanceId"], i.get("State", {}).get("Name", ""))
            for r in answer.get("Reservations", []) for i in r.get("Instances", [])]  # fmt: skip


def _by_tags(run: Runner, op: str, key: str, id_key: str, filters: list[str]) -> dict[str, dict]:
    found: dict[str, dict] = {}
    for f in filters:
        for item in _call(run, ["ec2", op, "--filters", f]).get(key, []):
            found.setdefault(item[id_key], item)
    return found


def _volumes(run: Runner, cluster: str) -> list[Leftover]:
    filters = [f"Name=tag:cluster,Values={cluster}",
               f"Name=tag:kubernetes.io/cluster/{cluster},Values=owned",
               f"Name=tag:KubernetesCluster,Values={cluster}"]  # fmt: skip
    found = _by_tags(run, "describe-volumes", "Volumes", "VolumeId", filters)
    return [Leftover("Volume EBS", v, f"{d.get('Size', '?')} GiB, {d.get('State', '')}")
            for v, d in sorted(found.items())]  # fmt: skip


def _security_groups(run: Runner, cluster: str) -> list[Leftover]:
    filters = [f"Name=tag:elbv2.k8s.aws/cluster,Values={cluster}",
               f"Name=tag:kubernetes.io/cluster/{cluster},Values=owned"]  # fmt: skip
    found = _by_tags(run, "describe-security-groups", "SecurityGroups", "GroupId", filters)
    return [Leftover("Security group", g, d.get("GroupName", "")) for g, d in sorted(found.items())]


def _vpcs_and_enis(run: Runner, cluster: str) -> list[Leftover]:
    vpcs = _call(run, ["ec2", "describe-vpcs", "--filters", f"Name=tag:cluster,Values={cluster}"])
    vpc_ids = sorted(v["VpcId"] for v in vpcs.get("Vpcs", []))
    filters = [f"Name=tag:cluster.k8s.amazonaws.com/name,Values={cluster}"]
    filters += [f"Name=vpc-id,Values={v}" for v in vpc_ids]
    enis = _by_tags(run, "describe-network-interfaces", "NetworkInterfaces", "NetworkInterfaceId",
                    filters)  # fmt: skip
    return [Leftover("VPC", v) for v in vpc_ids] + [
        Leftover("ENI", e, d.get("Status", "")) for e, d in sorted(enis.items())
    ]


def _tagged(descriptions: list[dict], name_key: str, cluster: str, detail: str = "") -> list:
    return [Leftover("Load balancer", d[name_key], detail)
            for d in descriptions if _owned(d.get("Tags", []), cluster)]  # fmt: skip


def _load_balancers(run: Runner, cluster: str) -> list[Leftover]:
    out = []
    v2 = _call(run, ["elbv2", "describe-load-balancers"]).get("LoadBalancers", [])
    for chunk in _chunks([lb["LoadBalancerArn"] for lb in v2]):
        tags = _call(run, ["elbv2", "describe-tags", "--resource-arns", *chunk])
        out += _tagged(tags.get("TagDescriptions", []), "ResourceArn", cluster)
    classic = _call(run, ["elb", "describe-load-balancers"]).get("LoadBalancerDescriptions", [])
    for chunk in _chunks([lb["LoadBalancerName"] for lb in classic]):
        tags = _call(run, ["elb", "describe-tags", "--load-balancer-names", *chunk])
        out += _tagged(tags.get("TagDescriptions", []), "LoadBalancerName", cluster, "classic")
    return out


def find_leftovers(run: Runner, cluster: str) -> list[Leftover]:
    checks = (_cluster, _instances, _load_balancers, _volumes, _security_groups, _vpcs_and_enis)
    return [left for check in checks for left in check(run, cluster)]


def main(argv: list[str] | None = None, run: Runner = run_aws) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--cluster", default="intellilight")
    parser.add_argument("--json", type=Path, help="write the result here too")
    args = parser.parse_args(argv)
    try:
        found = find_leftovers(run, args.cluster)
    except CheckError as exc:
        print(f"Không kiểm được: {exc}", file=sys.stderr)
        return 2
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        body = {
            "cluster": args.cluster,
            "clean": not found,
            "leftovers": [asdict(f) for f in found],
        }
        args.json.write_text(json.dumps(body, indent=2) + "\n", encoding="utf-8")
    if not found:
        print(f"Không còn tài nguyên nào của cụm {args.cluster} ({REGION}).")
        return 0
    print(f"Còn {len(found)} tài nguyên của cụm {args.cluster} ({REGION}):")
    for f in found:
        print(f"  {f.kind:15} {f.resource} {f.detail}".rstrip())
    return 1


if __name__ == "__main__":
    sys.exit(main())
