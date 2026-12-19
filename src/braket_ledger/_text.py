"""How the lines of the confirmation prompt are laid out, and how they tell the time."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone


def row(label: str, text: str) -> str:
    return f"  {label:<15}: {text}"


def as_utc(now: datetime | None) -> datetime:
    """`now` in UTC. A datetime with no zone is taken to be UTC already."""
    if now is None:
        return datetime.now(timezone.utc)
    if now.tzinfo is None:
        return now.replace(tzinfo=timezone.utc)
    return now.astimezone(timezone.utc)


def when(moment: datetime, now: datetime) -> str:
    """A UTC time and how far off it is: `Fri 2026-10-02 11:59 UTC (in 40m)`."""
    return f"{moment:%a %Y-%m-%d %H:%M} UTC (in {_span(moment - now)})"


def _span(delta: timedelta) -> str:
    minutes = max(int(delta.total_seconds()) // 60, 0)
    days, hours, minutes = minutes // 1440, minutes % 1440 // 60, minutes % 60
    if days:
        return f"{days}d{hours}h"
    if hours:
        return f"{hours}h{minutes:02d}m"
    return f"{minutes}m"
