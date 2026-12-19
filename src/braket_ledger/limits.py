"""
AWS's own spending limits for a device, read-only.

Since November 2025 Braket can hold a spending limit per device: every task
is checked against it when it is created, and a task that would take the
total past the limit is rejected. That check runs on AWS's side, counts
tasks still waiting in the queue, and binds every script and every person
using the account, which no check inside one script can do. The cap in
`confirm_or_exit` shows the number and forces a pause; the AWS limit is the
lock.

This module only reads limits. Creating or changing one is a decision about
your account, so it is left to you: see the README for the command.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from ._text import as_utc, row


def spending_limits(device_arn: str, client: Any = None) -> dict[str, Any]:
    """The spending limits AWS holds for `device_arn`. Free, and submits nothing.

    Returns `device_arn`, `read_utc` and `limits`: one entry per limit with
    `limit_usd`, `spent_usd`, `queued_usd`, `remaining_usd` and the period
    it covers. An empty list means no limit is set.

    `client` is a boto3 Braket client; by default one is made for the
    device's own region, because limits are held per region.

    Never raises: a failure, such as credentials that may not call
    `braket:SearchSpendingLimits`, is recorded under `error`.
    """
    out: dict[str, Any] = {
        "device_arn": device_arn,
        "read_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    try:
        if client is None:
            import boto3

            client = boto3.client("braket", region_name=device_arn.split(":")[3])
        request: dict[str, Any] = {
            "filters": [{"name": "deviceArn", "values": [device_arn], "operator": "EQUAL"}]
        }
        limits = []
        while True:
            page = client.search_spending_limits(**request)
            for entry in page.get("spendingLimits", []):
                if entry.get("deviceArn") != device_arn:
                    continue
                limit, spent, queued = (
                    float(entry[key]) for key in ("spendingLimit", "totalSpend", "queuedSpend")
                )
                limits.append(
                    {
                        "limit_usd": limit,
                        "spent_usd": spent,
                        "queued_usd": queued,
                        "remaining_usd": round(limit - spent - queued, 6),
                        "period_start_utc": _iso(entry["timePeriod"]["startAt"]),
                        "period_end_utc": _iso(entry["timePeriod"]["endAt"]),
                    }
                )
            if not page.get("nextToken"):
                break
            request["nextToken"] = page["nextToken"]
        out["limits"] = limits
    except Exception as e:  # noqa: BLE001 - recorded, never raised
        out["error"] = repr(e)
    return out


def _iso(moment: Any) -> str:
    """boto3 returns times in the machine's own zone; records keep UTC."""
    return as_utc(moment).isoformat() if isinstance(moment, datetime) else str(moment)


def describe_limits(
    found: dict[str, Any], cost_usd: float | None = None, now: datetime | None = None
) -> list[str]:
    """What `spending_limits` found, as lines for the confirmation prompt.

    Given `cost_usd`, adds a warning when the estimate is more than what is
    left under a limit whose period covers `now`.
    """
    if "error" in found:
        return [row("AWS limit", f"could not be read: {found['error']}")]
    if not found.get("limits"):
        return [
            row(
                "AWS limit",
                "none set for this device, so nothing on AWS's side stops a larger spend",
            )
        ]
    now = as_utc(now)
    lines = []
    for entry in found["limits"]:
        start, end = entry["period_start_utc"], entry["period_end_utc"]
        text = (
            f"${entry['limit_usd']:.2f} from {start[:10]} to {end[:10]}, "
            f"${entry['remaining_usd']:.2f} left "
            f"(${entry['spent_usd']:.2f} spent, ${entry['queued_usd']:.2f} queued)"
        )
        if now > as_utc(datetime.fromisoformat(end)):
            lines.append(row("AWS limit", f"{text} [period over]"))
            continue
        if now < as_utc(datetime.fromisoformat(start)):
            lines.append(row("AWS limit", f"{text} [period not started]"))
            continue
        lines.append(row("AWS limit", text))
        if cost_usd is not None and cost_usd > entry["remaining_usd"]:
            lines.append(
                row(
                    "WARNING",
                    f"this estimate is more than the ${entry['remaining_usd']:.2f} left under "
                    "the AWS limit; AWS rejects tasks that would go past it",
                )
            )
    return lines
