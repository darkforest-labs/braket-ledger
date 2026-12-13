"""
    braket-ledger status <device-arn> [...]      snapshot, window and queue, read-only
    braket-ledger pending <manifest.json> [...]  task states for submitted manifests

Both are free. Neither submits anything.
"""

from __future__ import annotations

import argparse
import glob
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

from .device import in_window, next_window, snapshot
from .manifest import fetch_manifest, load_manifest, n_pending, print_states


def _expand(patterns: list[str]) -> list[Path]:
    """Expand wildcards here: PowerShell and cmd pass `*.json` through unexpanded."""
    paths: list[Path] = []
    for pattern in patterns:
        matches = [pattern] if os.path.isfile(pattern) else sorted(glob.glob(pattern))
        if not matches:
            sys.exit(f"No manifest found for {pattern!r}.")
        paths.extend(Path(m) for m in matches)
    return paths


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(prog="braket-ledger", description=__doc__.strip().splitlines()[-1])
    sub = p.add_subparsers(dest="cmd", required=True)
    st = sub.add_parser("status", help="device status, queue, windows (read-only)")
    st.add_argument("arns", nargs="+")
    st.add_argument("--json", action="store_true", help="print the full snapshot")
    pe = sub.add_parser("pending", help="task states for manifests (read-only)")
    pe.add_argument("manifests", nargs="+", help="manifest files; wildcards are expanded")
    args = p.parse_args(argv)

    if args.cmd == "status":
        now = datetime.now(timezone.utc)
        for arn in args.arns:
            snap = snapshot(arn)
            if args.json:
                print(json.dumps(snap, indent=2))
                continue
            windows = snap.get("execution_windows_utc", [])
            nxt = next_window(windows, now) if windows else None
            print(
                f"{arn}\n  status {snap.get('status', '?')}, queue {snap.get('queue', '?')}, "
                f"in window now: {in_window(windows, now) if windows else 'unknown'}"
                + (f", next window {nxt.isoformat(timespec='minutes')}" if nxt else "")
                + (f"\n  error: {snap['error']}" if "error" in snap else "")
            )
    else:
        for m in _expand(args.manifests):
            tasks = fetch_manifest(load_manifest(m), load_task=_state_only)
            print(f"=== {m}")
            print_states(tasks)
            print(f"  {n_pending(tasks)} of {len(tasks)} still pending")


def _state_only(arn: str) -> object:
    """A task object that reports state but never downloads results."""
    from braket.aws import AwsQuantumTask

    task = AwsQuantumTask(arn)

    class _T:
        def state(self) -> str:
            return str(task.state())

        def result(self) -> None:
            return None

    return _T()
