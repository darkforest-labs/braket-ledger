"""AWS spending limits, read through an injected fake client. Nothing here reaches AWS."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from braket_ledger import describe_limits, spending_limits

AQUILA_ARN = "arn:aws:braket:us-east-1::device/qpu/quera/Aquila"
FORTE_ARN = "arn:aws:braket:us-east-1::device/qpu/ionq/Forte-1"
NOW = datetime(2026, 12, 19, 12, 0, tzinfo=timezone.utc)


def _limit(device_arn=AQUILA_ARN, limit="50", spent="12.30", queued="1.30"):
    """One entry as boto3 returns it: money as strings, times as datetimes."""
    return {
        "spendingLimitArn": "arn:aws:braket:us-east-1:123456789012:spending-limit/abc",
        "deviceArn": device_arn,
        "timePeriod": {
            "startAt": datetime(2026, 12, 1, tzinfo=timezone.utc),
            "endAt": datetime(2027, 1, 1, tzinfo=timezone.utc),
        },
        "spendingLimit": limit,
        "queuedSpend": queued,
        "totalSpend": spent,
        "createdAt": datetime(2026, 12, 1, tzinfo=timezone.utc),
        "updatedAt": datetime(2026, 12, 1, tzinfo=timezone.utc),
    }


class _Client:
    """Serves `pages` one per call and remembers what it was asked."""

    def __init__(self, pages):
        self.pages = list(pages)
        self.calls: list[dict] = []

    def search_spending_limits(self, **kwargs):
        self.calls.append(kwargs)
        page = {"spendingLimits": self.pages.pop(0)}
        if self.pages:
            page["nextToken"] = f"page-{len(self.calls) + 1}"
        return page


def test_spending_limits_reports_what_is_left_under_the_devices_limit():
    client = _Client([[_limit()]])
    found = spending_limits(AQUILA_ARN, client=client)
    assert found["device_arn"] == AQUILA_ARN and "read_utc" in found
    assert found["limits"] == [
        {
            "limit_usd": 50.0,
            "spent_usd": 12.3,
            "queued_usd": 1.3,
            "remaining_usd": 36.4,
            "period_start_utc": "2026-12-01T00:00:00+00:00",
            "period_end_utc": "2027-01-01T00:00:00+00:00",
        }
    ]
    assert client.calls[0]["filters"] == [
        {"name": "deviceArn", "values": [AQUILA_ARN], "operator": "EQUAL"}
    ]


def test_spending_limits_reports_the_period_in_utc():
    # boto3 hands back times in the machine's own zone.
    eastern = timezone(timedelta(hours=-5))
    entry = _limit()
    entry["timePeriod"] = {
        "startAt": datetime(2026, 11, 30, 19, 0, tzinfo=eastern),
        "endAt": datetime(2026, 12, 31, 19, 0, tzinfo=eastern),
    }
    found = spending_limits(AQUILA_ARN, client=_Client([[entry]]))
    assert found["limits"][0]["period_start_utc"] == "2026-12-01T00:00:00+00:00"
    assert found["limits"][0]["period_end_utc"] == "2027-01-01T00:00:00+00:00"


def test_spending_limits_reads_every_page_and_only_this_device():
    client = _Client(
        [[_limit(FORTE_ARN, limit="900")], [_limit(limit="20", spent="0", queued="0")]]
    )
    found = spending_limits(AQUILA_ARN, client=client)
    assert [entry["limit_usd"] for entry in found["limits"]] == [20.0]
    assert client.calls[1]["nextToken"] == "page-2"


def test_spending_limits_never_raises_and_records_the_error():
    class Denied:
        def search_spending_limits(self, **kwargs):
            raise PermissionError("not authorized to perform braket:SearchSpendingLimits")

    found = spending_limits(AQUILA_ARN, client=Denied())
    assert "PermissionError" in found["error"] and "limits" not in found


def test_describe_limits_says_so_when_no_limit_is_set():
    assert describe_limits({"limits": []}) == [
        "  AWS limit      : none set for this device, so nothing on AWS's side stops a larger spend"
    ]


def test_describe_limits_shows_the_limit_and_what_is_left():
    found = spending_limits(AQUILA_ARN, client=_Client([[_limit()]]))
    assert describe_limits(found, cost_usd=10.40, now=NOW) == [
        (
            "  AWS limit      : $50.00 from 2026-12-01 to 2027-01-01, "
            "$36.40 left ($12.30 spent, $1.30 queued)"
        )
    ]


def test_describe_limits_warns_when_the_estimate_is_more_than_what_is_left():
    found = spending_limits(AQUILA_ARN, client=_Client([[_limit(spent="45")]]))
    lines = describe_limits(found, cost_usd=10.40, now=NOW)
    assert len(lines) == 2 and lines[0].endswith("$3.70 left ($45.00 spent, $1.30 queued)")
    assert lines[1] == (
        "  WARNING        : this estimate is more than the $3.70 left under the AWS limit; "
        "AWS rejects tasks that would go past it"
    )


def test_describe_limits_marks_a_limit_whose_period_is_over():
    found = spending_limits(AQUILA_ARN, client=_Client([[_limit(spent="49")]]))
    later = datetime(2027, 2, 1, tzinfo=timezone.utc)
    lines = describe_limits(found, cost_usd=10.40, now=later)
    assert len(lines) == 1 and lines[0].endswith("[period over]")


def test_describe_limits_reports_a_read_that_failed():
    assert describe_limits({"error": "PermissionError('denied')"}) == [
        "  AWS limit      : could not be read: PermissionError('denied')"
    ]
