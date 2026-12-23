"""
    braket-ledger status <device-arn> [...]      queue, window and AWS spending limit
    braket-ledger pending <manifest.json> [...]  task states for submitted manifests

Both are free. Neither submits anything.
"""

from __future__ import annotations

import argparse
import glob
import json
import os
import sys
from pathlib import Path

from .device import describe_device, snapshot
from .limits import describe_limits, spending_limits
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
    st = sub.add_parser("status", help="device queue, window, AWS spending limit (read-only)")
    st.add_argument("arns", nargs="+")
    st.add_argument("--json", action="store_true", help="print the snapshot and the limits as JSON")
    st.add_argument(
        "--calibration",
        action="store_true",
        help="with --json, include the device's calibration figures (can be very long)",
    )
    pe = sub.add_parser("pending", help="task states for manifests (read-only)")
    pe.add_argument("manifests", nargs="+", help="manifest files; wildcards are expanded")
    pe.add_argument(
        "--show-account",
        action="store_true",
        help="print each task ARN with the AWS account number in it (masked by default)",
    )
    args = p.parse_args(argv)

    if args.cmd == "status":
        for arn in args.arns:
            snap = snapshot(arn, calibration=args.json and args.calibration)
            limits = spending_limits(arn)
            if args.json:
                print(json.dumps({**snap, "spending_limits": limits}, indent=2))
            else:
                print("\n".join([arn, *describe_device(snap), *describe_limits(limits)]))
    else:
        for m in _expand(args.manifests):
            tasks = fetch_manifest(load_manifest(m), load_task=_state_only)
            print(f"=== {m}")
            print_states(tasks, show_account=args.show_account)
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
