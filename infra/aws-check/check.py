"""Milestone 4: can this AWS account run the IntelliLight cluster? Read-only checks.

    uv run python infra/aws-check/check.py --report experiments/m4_aws      (or: make aws-check)

Needs the AWS CLI v2 and credentials of the project account (aws configure, or AWS_PROFILE).
Nothing is created: instance launches use --dry-run. Prints the result and writes report.md with
the account id masked (architecture: Rủi ro của tài khoản Free Tier, Node group, D-030, D-034).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

REGION = os.environ.get("AWS_REGION", "us-east-1")  # D-034
# Node groups (architecture: Node group): system 4 x t3.large, serving 0-2 x c6i.large (D-030),
# batch Spot nodes with 8 vCPU of several families
ON_DEMAND_TYPES = {"t3.large": "system", "c6i.large": "serving"}
SPOT_TYPES = {"c6i.2xlarge": "batch", "c6a.2xlarge": "batch", "c5.2xlarge": "batch"}
NEED_ON_DEMAND_VCPU = 4 * 2 + 2 * 2
NEED_SPOT_VCPU = 32  # E1 with 32 parallel workers
MIN_SPOT_VCPU = 16  # without a raise, E1 stops at 16 workers
QUOTA_ON_DEMAND = "L-1216C47A"  # Running On-Demand Standard (A, C, D, H, I, M, R, T, Z) instances
QUOTA_SPOT = "L-34B43A08"  # All Standard (A, C, D, H, I, M, R, T, Z) Spot Instance Requests
AMI_PARAMETER = "/aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-x86_64"
_ERROR = re.compile(r"An error occurred \((\w+)\)[^:]*: ?(.*)")


@dataclass(frozen=True)
class Result:
    code: int
    stdout: str
    stderr: str

    @property
    def error(self) -> str:
        match = _ERROR.search(self.stderr)
        return f"{match.group(1)}: {match.group(2).strip()}" if match else self.stderr.strip()

    @property
    def error_code(self) -> str | None:
        match = _ERROR.search(self.stderr)
        return match.group(1) if match else None

    def json(self):
        return json.loads(self.stdout)


Runner = Callable[[list[str]], Result]


def run_aws(args: list[str]) -> Result:
    proc = subprocess.run(
        ["aws", *args, "--region", REGION, "--output", "json"], capture_output=True, text=True
    )
    return Result(proc.returncode, proc.stdout, proc.stderr)


@dataclass(frozen=True)
class Check:
    name: str
    status: str  # ok, warn, fail, unknown
    detail: str


@dataclass
class CheckResult:
    account: str | None = None
    arn: str | None = None
    checks: list[Check] = field(default_factory=list)
    spot_prices: dict[str, float] = field(default_factory=dict)
    offered: dict[str, list[str]] = field(default_factory=dict)

    def by_name(self, name: str) -> Check:
        return next(c for c in self.checks if c.name == name)

    @property
    def passed(self) -> bool:
        return all(c.status in ("ok", "warn") for c in self.checks)


def mask(account: str) -> str:
    return "*" * (len(account) - 4) + account[-4:]


def _plan(run: Runner) -> Check:
    name = "Gói tài khoản"
    result = run(["freetier", "get-account-plan-state"])
    if result.code:
        return Check(name, "unknown", f"không đọc được gói ({result.error}); xem Billing console")
    state = result.json()
    credits = state.get("accountPlanRemainingCredits") or {}
    detail = f"{state.get('accountPlanType')} ({state.get('accountPlanStatus')})"
    if credits:
        detail += f", tín dụng còn {credits.get('amount')} {credits.get('unit')}"
    if state.get("accountPlanExpirationDate"):
        detail += f", hết hạn {state['accountPlanExpirationDate']}"
    if state.get("accountPlanType") == "FREE":
        return Check(
            name,
            "warn",
            detail + ". Gói Free có thể chặn EKS và loại máy ngoài free tier; nâng lên gói "
            "Paid vẫn giữ tín dụng (architecture: Rủi ro của tài khoản Free Tier)",
        )
    return Check(name, "ok", detail)


def _quota(run: Runner, name: str, code: str, need: int, minimum: int) -> Check:
    result = run(["service-quotas", "get-service-quota", "--service-code", "ec2",
                  "--quota-code", code])  # fmt: skip
    if result.code:
        return Check(name, "unknown", f"không đọc được hạn mức {code}: {result.error}")
    value = result.json()["Quota"]["Value"]
    detail = f"{value:g} vCPU, cần {need}"
    if value >= need:
        return Check(name, "ok", detail)
    if value >= minimum:
        return Check(name, "warn", f"{detail} (đủ mức tối thiểu {minimum}); xin nâng hạn mức")
    return Check(name, "fail", f"{detail}, tối thiểu {minimum}; xin nâng hạn mức")


def _offerings(run: Runner, types: list[str]) -> dict[str, list[str]]:
    values = f"Name=instance-type,Values={','.join(types)}"
    result = run(["ec2", "describe-instance-type-offerings", "--location-type",
                  "availability-zone-id", "--filters", values])  # fmt: skip
    offered: dict[str, list[str]] = {t: [] for t in types}
    if not result.code:
        for o in result.json()["InstanceTypeOfferings"]:
            offered[o["InstanceType"]].append(o["Location"])
    return {t: sorted(azs) for t, azs in offered.items()}


def _dry_run(run: Runner, ami: str | None, instance_type: str, spot: bool) -> Check:
    name = f"Chạy thử {instance_type} {'Spot' if spot else 'on-demand'}"
    if ami is None:
        return Check(name, "unknown", "không tìm được AMI Amazon Linux 2023 qua SSM")
    args = ["ec2", "run-instances", "--dry-run", "--image-id", ami,
            "--instance-type", instance_type, "--count", "1"]  # fmt: skip
    if spot:
        args += ["--instance-market-options", '{"MarketType":"spot"}']
    result = run(args)
    if result.error_code == "DryRunOperation":
        return Check(name, "ok", "AWS chấp nhận yêu cầu (dry-run)")
    if result.error_code in ("VPCIdNotSpecified", "MissingInput"):
        return Check(name, "unknown", f"không có default VPC để thử ({result.error})")
    return Check(name, "fail", result.error or "dry-run không trả DryRunOperation")


def _spot_prices(run: Runner, types: list[str]) -> dict[str, float]:
    result = run(["ec2", "describe-spot-price-history", "--instance-types", *types,
                  "--product-descriptions", "Linux/UNIX",
                  "--start-time", datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")])  # fmt: skip
    prices: dict[str, float] = {}
    if not result.code:
        for p in result.json()["SpotPriceHistory"]:
            price = float(p["SpotPrice"])
            prices[p["InstanceType"]] = min(price, prices.get(p["InstanceType"], price))
    return prices


def run_checks(run: Runner = run_aws) -> CheckResult:
    out = CheckResult()
    identity = run(["sts", "get-caller-identity"])
    if identity.code:
        out.checks.append(Check("Đăng nhập AWS", "fail", f"không có credential: {identity.error}"))
        return out
    out.account, out.arn = identity.json()["Account"], identity.json()["Arn"]
    out.checks.append(Check("Đăng nhập AWS", "ok", f"tài khoản {mask(out.account)}"))
    out.checks.append(_plan(run))
    out.checks.append(_quota(run, "Hạn mức vCPU on-demand", QUOTA_ON_DEMAND,
                             NEED_ON_DEMAND_VCPU, NEED_ON_DEMAND_VCPU))  # fmt: skip
    out.checks.append(_quota(run, "Hạn mức vCPU Spot", QUOTA_SPOT, NEED_SPOT_VCPU, MIN_SPOT_VCPU))
    types = [*ON_DEMAND_TYPES, *SPOT_TYPES]
    out.offered = _offerings(run, types)
    for t in types:
        azs = out.offered[t]
        status = "ok" if len(azs) >= 2 else "fail"  # EKS and the node groups span 2 AZs
        out.checks.append(Check(f"Có loại máy {t}", status, ", ".join(azs) or "không có ở region"))
    ami = run(["ssm", "get-parameter", "--name", AMI_PARAMETER])
    ami_id = None if ami.code else ami.json()["Parameter"]["Value"]
    for t in ON_DEMAND_TYPES:
        out.checks.append(_dry_run(run, ami_id, t, spot=False))
    for t in SPOT_TYPES:
        out.checks.append(_dry_run(run, ami_id, t, spot=True))
    out.spot_prices = _spot_prices(run, list(SPOT_TYPES))
    eks = run(["eks", "list-clusters"])
    out.checks.append(
        Check("Quyền EKS", "ok", "gọi được eks:ListClusters")
        if not eks.code
        else Check("Quyền EKS", "fail", eks.error)
    )
    budgets = run(["budgets", "describe-budgets", "--account-id", out.account])
    if budgets.code:
        out.checks.append(Check("AWS Budgets", "unknown", budgets.error))
    else:
        names = [b["BudgetName"] for b in budgets.json().get("Budgets", [])]
        out.checks.append(
            Check("AWS Budgets", "ok", ", ".join(names))
            if names
            else Check(
                "AWS Budgets", "warn", "chưa có budget; stack `data` tạo cảnh báo $50, $100, $150"
            )  # fmt: skip
        )
    return out


_MARK = {"ok": "đạt", "warn": "lưu ý", "fail": "**không đạt**", "unknown": "chưa rõ"}


def render_report(result: CheckResult) -> str:
    lines = [
        "# Kiểm tra tài khoản AWS (mốc 4)",
        "",
        "Sinh bằng `make aws-check`; không sửa tay. Chỉ đọc, không tạo tài nguyên (dry-run).",
        "",
        f"- Thời điểm: {datetime.now(UTC):%Y-%m-%d %H:%M} UTC; region `{REGION}`.",
        f"- Kết luận: **{'đạt' if result.passed else 'không đạt'}**"
        + ("" if result.passed else " (xem các dòng không đạt)")
        + ". Chạy thử một cụm EKS thật bằng `infra/terraform/smoke` mới chắc chắn hoàn toàn.",
        "",
        "| Kiểm tra | Kết quả | Chi tiết |",
        "| --- | --- | --- |",
    ]
    lines += [f"| {c.name} | {_MARK[c.status]} | {c.detail} |" for c in result.checks]
    if result.spot_prices:
        lines += ["", "## Giá Spot thấp nhất lúc kiểm", "", "| Loại máy | USD mỗi giờ |",
                  "| --- | --- |"]  # fmt: skip
        lines += [f"| `{t}` | {p:.4f} |" for t, p in sorted(result.spot_prices.items())]
    lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--report", type=Path, help="directory for report.md")
    args = parser.parse_args(argv)
    try:
        subprocess.run(["aws", "--version"], capture_output=True, check=True)
    except (FileNotFoundError, subprocess.CalledProcessError):
        print("AWS CLI v2 not found: https://docs.aws.amazon.com/cli/latest/userguide/"
              "getting-started-install.html", file=sys.stderr)  # fmt: skip
        return 2
    result = run_checks()
    report = render_report(result)
    print(report)
    if args.report:
        args.report.mkdir(parents=True, exist_ok=True)
        (args.report / "report.md").write_text(report, encoding="utf-8")
    return 0 if result.passed else 1


if __name__ == "__main__":
    sys.exit(main())
