"""
Free, read-only facts about a Braket device, to store beside a submission.

A device publishes error figures about itself: specifications for QuEra's
analog device, calibration data that changes from day to day for gate-model
devices. Braket serves the current figures and keeps no history, so what the
device said at submission time is the only calibration log a user can keep.
The execution windows decide whether a task runs in minutes or waits for
days.
"""

from __future__ import annotations

import json
from datetime import datetime, time, timedelta, timezone
from typing import Any

from ._text import as_utc, row, when

DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
_DAYS_AHEAD = 7  # how far the window helpers look


def snapshot(arn: str, load_device: Any = None, calibration: bool = True) -> dict[str, Any]:
    """Status, availability, queue depth, windows, listed price and error figures.

    The error figures are whatever the device publishes about itself:
    `performance` for QuEra's analog device, and for gate-model devices a
    `calibration` entry holding the `standardized` and `provider` sections
    of its properties. Braket keeps no history of these, so a snapshot taken
    at submission is the only copy there will ever be. The calibration of a
    large device runs to hundreds of kilobytes; pass `calibration=False` to
    leave it out.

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
            shots_range = getattr(svc, "shotsRange", None)
            if shots_range is not None:
                out["shots_range"] = [int(n) for n in shots_range]
            updated = getattr(svc, "updatedAt", None)
            if updated is not None:
                out["properties_updated_utc"] = (
                    updated.isoformat() if hasattr(updated, "isoformat") else str(updated)
                )
        paradigm = getattr(props, "paradigm", None)
        perf = getattr(paradigm, "performance", None)
        if perf is not None:
            out["performance"] = json.loads(perf.json())
        qc = getattr(paradigm, "qubitCount", None)
        if qc is not None:
            out["qubit_count"] = int(qc)
        if calibration:
            try:
                sections = {
                    name: json.loads(section.json())
                    for name in ("standardized", "provider")
                    if (section := getattr(props, name, None)) is not None
                }
                if sections:
                    out["calibration"] = sections
            except Exception as e:  # noqa: BLE001 - best effort
                out["calibration_error"] = repr(e)
    except Exception as e:  # noqa: BLE001 - recorded, never raised
        out["error"] = repr(e)
    return out


def _parse_hms(text: str) -> time:
    h, m, s = (int(x) for x in str(text).split(":")[:3])
    return time(h, m, s)


def _spans(windows: list[dict[str, str]], now: datetime) -> list[tuple[datetime, datetime]]:
    """Open spans from yesterday to a week ahead, as (first second, last second).

    A window whose end is earlier than its start runs into the next day, as
    in the SDK's `AwsDevice.is_available`. Windows that follow one another
    without a gap (23:59:59, then 00:00:00) are joined into one span.
    """
    spans: list[tuple[datetime, datetime]] = []
    for ahead in range(-1, _DAYS_AHEAD + 1):
        date = (now + timedelta(days=ahead)).date()
        name = DAYS[date.weekday()]
        group = "Weekdays" if date.weekday() < 5 else "Weekend"
        for w in windows:
            if w["day"] not in (name, "Everyday", group):
                continue
            start = datetime.combine(date, _parse_hms(w["start"]), tzinfo=timezone.utc)
            end = datetime.combine(date, _parse_hms(w["end"]), tzinfo=timezone.utc)
            if end < start:
                end += timedelta(days=1)
            spans.append((start, end))
    spans.sort()
    joined: list[tuple[datetime, datetime]] = []
    for start, end in spans:
        if joined and start <= joined[-1][1] + timedelta(seconds=1):
            joined[-1] = (joined[-1][0], max(joined[-1][1], end))
        else:
            joined.append((start, end))
    return joined


def _open_span(windows: list[dict[str, str]], now: datetime) -> tuple[datetime, datetime] | None:
    second = now.replace(microsecond=0)  # windows are listed to the second
    for start, end in _spans(windows, now):
        if start <= second <= end:
            return start, end
    return None


def in_window(windows: list[dict[str, str]], now: datetime | None = None) -> bool:
    """Is `now` inside any of the snapshot's execution windows?"""
    return _open_span(windows, as_utc(now)) is not None


def next_window(windows: list[dict[str, str]], now: datetime | None = None) -> datetime | None:
    """Start of the next window at or after `now`: `now` itself if a window is open.

    Looks a week ahead. None if the list is empty.
    """
    now = as_utc(now)
    if _open_span(windows, now) is not None:
        return now
    starts = [start for start, _ in _spans(windows, now) if start > now]
    return min(starts) if starts else None


def window_closes(windows: list[dict[str, str]], now: datetime | None = None) -> datetime | None:
    """The last second of the window that is open at `now`.

    Back-to-back windows count as one, so a device listed as open until
    23:59:59 and again from 00:00:00 closes when the second window does.
    None if no window is open, or if the device stays open all week.
    """
    now = as_utc(now)
    span = _open_span(windows, now)
    if span is None or span[1] >= now + timedelta(days=_DAYS_AHEAD):
        return None
    return span[1]


def describe_device(snap: dict[str, Any], now: datetime | None = None) -> list[str]:
    """A snapshot as lines for the confirmation prompt: status, queue, window.

    The window line says when an open window closes or when a closed one
    next opens. It makes no guess at how long the queue will take. A device
    that is not ONLINE is never called open, whatever its schedule says.
    """
    if "error" in snap:
        return [row("device", f"could not be read: {snap['error']}")]
    now = as_utc(now)
    status = str(snap.get("status", "?"))
    queue = ", ".join(f"{n} {kind.lower()}" for kind, n in snap.get("queue", {}).items())
    lines = [row("device", status + (f", queue {queue}" if queue else ""))]
    windows = snap.get("execution_windows_utc") or []
    if in_window(windows, now):
        closes = window_closes(windows, now)
        if status in ("ONLINE", "?"):
            text = f"open, closes {when(closes, now)}" if closes else "open all week"
        else:
            until = f"until {when(closes, now)}" if closes else "all week"
            text = f"scheduled open {until}, but the device is {status}"
        lines.append(row("window", text))
    elif (opens := next_window(windows, now)) is not None:
        lines.append(
            row(
                "window",
                f"CLOSED, next opens {when(opens, now)}; "
                "tasks sent now wait in the queue until then",
            )
        )
    return lines
