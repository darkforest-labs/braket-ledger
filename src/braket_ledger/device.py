"""
Free, read-only facts about a Braket device, to store beside a submission.

Vendors publish error *specifications* and execution *windows*, not daily
calibrations. Recording what the device claimed about itself at submission
time is the closest thing to a calibration log a user can keep, and the
windows decide whether a task runs in minutes or waits for days.
"""

from __future__ import annotations

from datetime import datetime, time, timedelta, timezone
from typing import Any

DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def snapshot(arn: str, load_device: Any = None) -> dict[str, Any]:
    """Status, availability, queue depth, windows and published performance figures.

    Never raises: a failure is recorded under `error`, so a submission can
    still go ahead and the record still says the snapshot was attempted.
    """
    out: dict[str, Any] = {
        "arn": arn,
        "read_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    try:
        if load_device is None:
            from braket.aws import AwsDevice

            load_device = AwsDevice
        dev = load_device(arn)
        out["status"] = str(dev.status)
        try:
            out["is_available"] = bool(dev.is_available)
        except Exception as e:  # noqa: BLE001 - best effort
            out["is_available_error"] = repr(e)
        try:
            depth = dev.queue_depth().quantum_tasks
            out["queue"] = {str(getattr(k, "value", k)): v for k, v in depth.items()}
        except Exception as e:  # noqa: BLE001 - best effort
            out["queue_error"] = repr(e)
        props = dev.properties
        svc = getattr(props, "service", None)
        if svc is not None:
            out["execution_windows_utc"] = [
                {
                    "day": str(getattr(w.executionDay, "value", w.executionDay)),
                    "start": str(w.windowStartHour),
                    "end": str(w.windowEndHour),
                }
                for w in (svc.executionWindows or [])
            ]
            cost = getattr(svc, "deviceCost", None)
            if cost is not None:
                out["listed_cost"] = {"price": float(cost.price), "unit": str(cost.unit)}
        paradigm = getattr(props, "paradigm", None)
        perf = getattr(paradigm, "performance", None)
        if perf is not None:
            import json

            out["performance"] = json.loads(perf.json())
        qc = getattr(paradigm, "qubitCount", None)
        if qc is not None:
            out["qubit_count"] = int(qc)
    except Exception as e:  # noqa: BLE001 - recorded, never raised
        out["error"] = repr(e)
    return out


def _parse_hms(text: str) -> time:
    h, m, s = (int(x) for x in str(text).split(":")[:3])
    return time(h, m, s)


def in_window(windows: list[dict[str, str]], now: datetime | None = None) -> bool:
    """Is `now` (UTC) inside any of the snapshot's execution windows?"""
    now = now or datetime.now(timezone.utc)
    day = DAYS[now.weekday()]
    t = now.time()
    group = "Weekdays" if now.weekday() < 5 else "Weekend"
    for w in windows:
        if w["day"] in (day, "Everyday", group) and _parse_hms(w["start"]) <= t <= _parse_hms(
            w["end"]
        ):
            return True
    return False


def next_window(windows: list[dict[str, str]], now: datetime | None = None) -> datetime | None:
    """Start of the next window at or after `now`, or None if the list is empty."""
    now = now or datetime.now(timezone.utc)
    best: datetime | None = None
    for ahead in range(8):
        day_dt = now + timedelta(days=ahead)
        name = DAYS[day_dt.weekday()]
        for w in windows:
            group = "Weekdays" if day_dt.weekday() < 5 else "Weekend"
            if w["day"] not in (name, "Everyday", group):
                continue
            start = datetime.combine(day_dt.date(), _parse_hms(w["start"]), tzinfo=timezone.utc)
            end = datetime.combine(day_dt.date(), _parse_hms(w["end"]), tzinfo=timezone.utc)
            if end < now:
                continue
            candidate = max(start, now) if start <= now <= end else start
            if best is None or candidate < best:
                best = candidate
    return best
