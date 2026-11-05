"""The leftover check of make aws-down (D-028 step 4) against canned AWS CLI answers."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location(
    "leftovers", Path(__file__).with_name("leftovers.py")
)
leftovers = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = leftovers  # dataclasses look their module up while it executes
_SPEC.loader.exec_module(leftovers)

C = "intellilight"
NOT_FOUND = leftovers.Result(254, "", "An error occurred (ResourceNotFoundException) when "
                             "calling the DescribeCluster operation: No cluster found")  # fmt: skip


def ok(payload: dict) -> leftovers.Result:
    return leftovers.Result(0, json.dumps(payload), "")


def clean(args: list[str]) -> leftovers.Result:
    """An account where make aws-down left nothing behind."""
    service, op = args[0], args[1]
    if (service, op) == ("eks", "describe-cluster"):
        return NOT_FOUND
    empty = {
        "describe-instances": {"Reservations": []},
        "describe-network-interfaces": {"NetworkInterfaces": []},
        "describe-volumes": {"Volumes": []},
        "describe-vpcs": {"Vpcs": []},
        "describe-security-groups": {"SecurityGroups": []},
    }
    if service == "ec2":
        return ok(empty[op])
    if (service, op) == ("elbv2", "describe-load-balancers"):
        return ok({"LoadBalancers": []})
    if (service, op) == ("elb", "describe-load-balancers"):
        return ok({"LoadBalancerDescriptions": []})
    raise AssertionError(f"unexpected call {args}")


def dirty(args: list[str]) -> leftovers.Result:
    """An ALB of the cluster, one of another cluster, a volume found by two tags, an ENI,
    a security group and the VPC itself."""
    text = " ".join(args)
    if args[:2] == ["eks", "describe-cluster"]:
        return NOT_FOUND
    if args[:2] == ["ec2", "describe-volumes"]:
        if f"tag:cluster,Values={C}" in text or f"tag:kubernetes.io/cluster/{C}" in text:
            return ok({"Volumes": [{"VolumeId": "vol-1", "Size": 10, "State": "available"}]})
        return ok({"Volumes": []})
    if args[:2] == ["ec2", "describe-network-interfaces"]:
        if "vpc-id,Values=vpc-1" in text:
            return ok(
                {"NetworkInterfaces": [{"NetworkInterfaceId": "eni-1", "Status": "available"}]}
            )
        return ok({"NetworkInterfaces": []})
    if args[:2] == ["ec2", "describe-vpcs"]:
        return ok({"Vpcs": [{"VpcId": "vpc-1"}]})
    if args[:2] == ["ec2", "describe-security-groups"]:
        if "elbv2.k8s.aws/cluster" in text:
            return ok({"SecurityGroups": [{"GroupId": "sg-1", "GroupName": "k8s-web"}]})
        return ok({"SecurityGroups": []})
    if args[:2] == ["elbv2", "describe-load-balancers"]:
        return ok({"LoadBalancers": [{"LoadBalancerArn": f"arn:alb/{n}", "Type": "application"}
                                     for n in ("mine", "other")]})  # fmt: skip
    if args[:2] == ["elbv2", "describe-tags"]:
        owners = (("mine", C), ("other", "x"))
        return ok({"TagDescriptions": [
            {"ResourceArn": f"arn:alb/{n}", "Tags": [{"Key": "elbv2.k8s.aws/cluster", "Value": v}]}
            for n, v in owners
        ]})  # fmt: skip
    return clean(args)


def test_nothing_left() -> None:
    assert leftovers.find_leftovers(clean, C) == []


def test_every_kind_of_leftover_is_found_once() -> None:
    found = {(f.kind, f.resource) for f in leftovers.find_leftovers(dirty, C)}
    assert found == {
        ("Load balancer", "arn:alb/mine"),
        ("Volume EBS", "vol-1"),
        ("ENI", "eni-1"),
        ("Security group", "sg-1"),
        ("VPC", "vpc-1"),
    }


def test_a_cluster_still_up_is_a_leftover() -> None:
    def up(args: list[str]) -> leftovers.Result:
        if args[:2] == ["eks", "describe-cluster"]:
            return ok({"cluster": {"name": C, "status": "DELETING"}})
        return clean(args)

    assert [(f.kind, f.detail) for f in leftovers.find_leftovers(up, C)] == [("EKS", "DELETING")]


def test_an_unreadable_answer_fails_the_check() -> None:
    def denied(args: list[str]) -> leftovers.Result:
        if args[:2] == ["ec2", "describe-volumes"]:
            return leftovers.Result(254, "", "An error occurred (UnauthorizedOperation) when "
                                    "calling the DescribeVolumes operation: denied")  # fmt: skip
        return clean(args)

    try:
        leftovers.find_leftovers(denied, C)
    except leftovers.CheckError as exc:
        assert "UnauthorizedOperation" in str(exc)
    else:
        raise AssertionError("an AWS error must not read as a clean account")


def test_main_exit_codes(tmp_path: Path, capsys) -> None:
    out = tmp_path / "leftovers.json"
    assert leftovers.main(["--cluster", C, "--json", str(out)], run=clean) == 0
    assert json.loads(out.read_text()) == {"cluster": C, "clean": True, "leftovers": []}
    assert leftovers.main(["--cluster", C], run=dirty) == 1
    assert "vol-1" in capsys.readouterr().out
