"""Tests of the milestone 4 account check against canned AWS CLI answers."""

import importlib.util
import json
import sys
from pathlib import Path

import pytest

_SPEC = importlib.util.spec_from_file_location("aws_check", Path(__file__).with_name("check.py"))
check = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = check  # dataclasses look their module up while it executes
_SPEC.loader.exec_module(check)

ACCOUNT = "123456789012"
DRY_OK = "An error occurred (DryRunOperation) when calling the RunInstances operation: Request "
DRY_OK += "would have succeeded, but DryRun flag is set."
QUOTA_32 = {"Quota": {"Value": 32.0}}


def ok(payload) -> "check.Result":
    return check.Result(0, json.dumps(payload), "")


def err(code: str, message: str = "denied") -> "check.Result":
    text = f"An error occurred ({code}) when calling the X operation: {message}"
    return check.Result(254, "", text)


def account_answers(override: dict | None = None) -> dict:
    answers = {
        ("sts", "get-caller-identity"): ok({"Account": ACCOUNT, "Arn": "arn:aws:iam::1:user/p5"}),
        ("freetier", "get-account-plan-state"): ok(
            {
                "accountPlanType": "PAID",
                "accountPlanStatus": "ACTIVE",
                "accountPlanRemainingCredits": {"amount": 187.5, "unit": "USD"},
            }
        ),  # fmt: skip
        ("service-quotas", "get-service-quota", check.QUOTA_ON_DEMAND): ok(QUOTA_32),
        ("service-quotas", "get-service-quota", check.QUOTA_SPOT): ok(QUOTA_32),
        ("ec2", "describe-instance-type-offerings"): ok(
            {
                "InstanceTypeOfferings": [
                    {"InstanceType": t, "Location": az}
                    for t in [*check.ON_DEMAND_TYPES, *check.SPOT_TYPES]
                    for az in ("use1-az1", "use1-az2")
                ]
            }
        ),  # fmt: skip
        ("ssm", "get-parameter"): ok({"Parameter": {"Value": "ami-0abc"}}),
        ("ec2", "run-instances"): check.Result(254, "", DRY_OK),
        ("ec2", "describe-spot-price-history"): ok(
            {
                "SpotPriceHistory": [
                    {"InstanceType": "c6i.2xlarge", "SpotPrice": "0.1500", "AvailabilityZone": "a"},
                    {"InstanceType": "c6i.2xlarge", "SpotPrice": "0.1400", "AvailabilityZone": "b"},
                ]
            }
        ),  # fmt: skip
        ("eks", "list-clusters"): ok({"clusters": []}),
        ("budgets", "describe-budgets"): ok({"Budgets": [{"BudgetName": "intellilight"}]}),
    }
    return answers | (override or {})


def fake(answers: dict):
    calls = []

    def run(args: list[str]) -> "check.Result":
        calls.append(args)
        for key in sorted(answers, key=len, reverse=True):  # most specific key first
            if tuple(a for a in args if a in key) == key and args[:2] == list(key[:2]):
                return answers[key]
        raise AssertionError(f"unexpected call {args}")

    run.calls = calls
    return run


def test_account_ready_for_the_cluster() -> None:
    result = check.run_checks(fake(account_answers()))
    assert result.account == ACCOUNT
    assert all(c.status == "ok" for c in result.checks), result.checks
    report = check.render_report(result)
    assert ACCOUNT not in report and "********9012" in report  # account id masked
    assert "**đạt**" in report
    assert "0.1400" in report  # cheapest Spot price per type


@pytest.mark.parametrize(("spot_quota", "status"), [(32.0, "ok"), (16.0, "warn"), (8.0, "fail")])
def test_spot_quota_against_e1(spot_quota: float, status: str) -> None:
    answers = account_answers(
        {
            ("service-quotas", "get-service-quota", check.QUOTA_SPOT): ok(
                {"Quota": {"Value": spot_quota}}
            )
        }  # fmt: skip
    )
    result = check.run_checks(fake(answers))
    assert result.by_name("Hạn mức vCPU Spot").status == status


def test_free_plan_is_a_warning() -> None:
    answers = account_answers(
        {
            ("freetier", "get-account-plan-state"): ok(
                {"accountPlanType": "FREE", "accountPlanStatus": "ACTIVE"}
            )
        }  # fmt: skip
    )
    plan = check.run_checks(fake(answers)).by_name("Gói tài khoản")
    assert plan.status == "warn" and "FREE" in plan.detail


def test_blocked_instance_type_fails_and_reports_the_error_code() -> None:
    answers = account_answers({("ec2", "run-instances"): err("Unsupported", "not eligible")})
    result = check.run_checks(fake(answers))
    launch = result.by_name("Chạy thử t3.large on-demand")
    assert launch.status == "fail" and "Unsupported" in launch.detail
    assert "**không đạt**" in check.render_report(result)


def test_missing_default_vpc_makes_dry_runs_inconclusive() -> None:
    answers = account_answers({("ec2", "run-instances"): err("VPCIdNotSpecified")})
    launch = check.run_checks(fake(answers)).by_name("Chạy thử c6i.2xlarge Spot")
    assert launch.status == "unknown"


def test_spot_dry_run_asks_for_spot_capacity() -> None:
    run = fake(account_answers())
    check.run_checks(run)
    spot = [c for c in run.calls if c[:2] == ["ec2", "run-instances"] and "c6i.2xlarge" in c]
    assert spot and all("--dry-run" in c for c in run.calls if c[:2] == ["ec2", "run-instances"])
    assert any("--instance-market-options" in c for c in spot)


def test_no_credentials_stops_early() -> None:
    result = check.run_checks(fake({("sts", "get-caller-identity"): err("InvalidClientTokenId")}))
    assert result.account is None
    assert [c.status for c in result.checks] == ["fail"]


def test_mask() -> None:
    assert check.mask("123456789012") == "********9012"


def test_missing_budget_is_a_warning() -> None:
    answers = account_answers({("budgets", "describe-budgets"): ok({"Budgets": []})})
    result = check.run_checks(fake(answers))
    assert result.by_name("AWS Budgets").status == "warn" and result.passed
