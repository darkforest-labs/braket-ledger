"""
Submit with a manifest; fetch only when every task is terminal.

The manifest is a JSON file holding whatever the eventual record needs
(parameters, geometry, a device snapshot) plus `task_arns` and a matching
list of labels. It is rewritten after *every* submission, so a crash midway
leaves every submitted task on disk, and an existing manifest is never
replaced by a later run. Each rewrite swaps the whole file in one step, so a
crash during a write cannot damage the receipt already there. Fetching is
free and repeatable: it reports
task states and returns results only once no task is still queued or
running, so a record is never built from part of a run.

The two AWS touchpoints are injected: `submit(item) -> list[str]` returns the
ARNs for one item, and `load_task(arn)` returns something with `.state()`
and `.result()` (an `AwsQuantumTask`). Result parsing is the caller's job,
because it depends on the device paradigm.

When something else does the submitting (the PennyLane plugin, a Qiskit
provider, a call that only returns once the result is back), use
`open_manifest` and call `.record(arn)` as each task is created.

A task ARN contains the AWS account number. The manifest holds each ARN in
full; what is printed has the account number masked (`mask_account`), except
when a task exists and its manifest could not be written.
"""

from __future__ import annotations

import json
import os
import re
import threading
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from .provenance import provenance as _provenance

TERMINAL_STATES = ("COMPLETED", "FAILED", "CANCELLED")
MANIFEST_VERSION = 2  # files written before 0.2.0 carry no version and count as 1
# arn:<partition>:<service>:<region>:<account>:... with the account as twelve digits
_ACCOUNT_IN_ARN = re.compile(r"(arn:aws[a-z-]*:[a-z0-9-]+:[a-z0-9-]*:)\d{12}(?=:)")


@dataclass(frozen=True)
class FetchedTask:
    arn: str
    label: Any
    state: str
    result: Any  # the task's result object when COMPLETED and all tasks are terminal; else None


def mask_account(text: str) -> str:
    """`text` with the account number in every AWS ARN replaced by twelve X's.

    A task ARN contains the number of the AWS account that owns the task,
    and what a run prints is often kept, pasted or published. Everything
    else stays as it was, so the task can still be matched to its manifest:
    `arn:aws:braket:us-east-1:XXXXXXXXXXXX:quantum-task/0f8fad5b-...`.

    Only a number in the account position of an ARN is replaced. A device
    ARN has none, and a twelve-digit number anywhere else is left alone.
    """
    return _ACCOUNT_IN_ARN.sub(r"\g<1>" + "X" * 12, text)


def load_braket_task(arn: str) -> Any:
    from braket.aws import AwsQuantumTask

    return AwsQuantumTask(arn)


def submit_with_manifest(
    items: Iterable[tuple[Any, Any]],
    submit: Callable[[Any], list[str]],
    manifest: dict[str, Any],
    path: Path,
    label_key: str = "labels",
    cost_per_task_usd: float | None = None,
    describe: Callable[[Any], Any] | None = None,
    provenance: bool = True,
) -> dict[str, Any]:
    """Submit each `(label, item)` and rewrite `path` after every one.

    `manifest` is copied and gains `manifest_version`, `task_arns`,
    `label_key`, the labels under `label_key`, and, if `cost_per_task_usd`
    is given, `estimated_cost_usd` for what has actually been submitted. If
    a submission raises, the file on disk still lists every task sent before
    it; nothing is written if the first submission fails.

    `describe(item)` is called before each item is submitted, and what it
    returns is stored under `programs`, one entry per task: the program
    text, or `content_hash` of it. AWS does not hand a task's program back,
    so this is the only record of what was sent.

    Unless `provenance` is false or `manifest` already has a `provenance`
    entry, the git commit and package versions are recorded under that key.

    One line is printed for each item, with the account number in its ARNs
    masked as in `mask_account`. The file and the returned manifest hold the
    ARNs in full. If the file cannot be written after a submission, the ARNs
    are printed in full, because the screen is then the only record of them.

    Raises `FileExistsError` before anything is submitted if `path` already
    exists: an existing manifest may be the only record of tasks that are
    already paid for, so it is never replaced. Raises `TypeError` before
    submitting an item if the manifest, its label or its description cannot
    be written as JSON.
    """
    if path.exists():
        raise FileExistsError(
            f"{path} already exists and may list tasks that are already paid for. "
            "Nothing was submitted. Use a new path for each submission."
        )
    out = _start(manifest, label_key, provenance)
    if describe is not None:
        out["programs"] = []
    json.dumps(out)  # a manifest that cannot be saved must fail here, before anything is sent
    path.parent.mkdir(parents=True, exist_ok=True)
    for label, item in items:
        try:
            described = describe(item) if describe is not None else None
            json.dumps([label, described])  # the same check, for this item's part
            arns = list(submit(item))
        except BaseException:
            n = len(out["task_arns"])
            print(
                f"\nSubmission stopped at {label!r} after {n} task(s). "
                + (
                    f"Tasks already submitted are listed in {path}."
                    if n
                    else "Nothing was submitted."
                )
            )
            raise
        out["task_arns"].extend(arns)
        out[label_key].extend([label] * len(arns))
        if describe is not None:
            out["programs"].extend([described] * len(arns))
        if cost_per_task_usd is not None:
            out["estimated_cost_usd"] = round(cost_per_task_usd * len(out["task_arns"]), 6)
        try:
            _replace(path, json.dumps(out, indent=2))
        except BaseException:
            print(
                f"\nCould not write {path}. Submitted for {label!r} but NOT in the manifest: "
                f"{arns}. Keep these ARNs: they are the only record of tasks already sent."
            )
            raise
        print(f"submitted {label!r} -> {mask_account(str(arns))}")
    return out


def _start(manifest: dict[str, Any], label_key: str, provenance: bool) -> dict[str, Any]:
    out = dict(manifest)
    out["manifest_version"] = MANIFEST_VERSION
    if provenance:
        out.setdefault("provenance", _provenance())
    out["task_arns"] = []
    out["label_key"] = label_key
    out[label_key] = []
    return out


def _saveable(value: Any) -> Any:
    """`value` if JSON can hold it, else its `repr`."""
    try:
        json.dumps(value)
    except (TypeError, ValueError):
        return repr(value)
    return value


class OpenManifest:
    """A manifest on disk that tasks are added to as they are created.

    Made by `open_manifest`. `manifest` is what the file holds; `path` is
    where it is.
    """

    def __init__(
        self,
        path: Path,
        manifest: dict[str, Any],
        label_key: str,
        cost_per_task_usd: float | None,
    ) -> None:
        self.path = path
        self.manifest = manifest
        self._label_key = label_key
        self._cost_per_task_usd = cost_per_task_usd
        self._lock = threading.Lock()

    def record(self, arns: str | Iterable[str], label: Any = None, described: Any = None) -> None:
        """Add one task ARN, or several, and rewrite the file before returning.

        An ARN already in the manifest is skipped, so this can be called on
        every report of a task, not only the first. It can be called from
        several threads. `described` is stored under `programs`, beside the
        task, as in `submit_with_manifest`.

        The task already exists when this is called, so nothing here refuses
        it: a label or description that JSON cannot hold is stored as its
        `repr`. The ARNs themselves are not printed, because an ARN contains
        the AWS account id and a run's output is often kept.

        If the file cannot be written, the ARNs are printed and the error is
        raised. Inside an SDK callback, catch it: raising there ends the
        caller's wait for a task that is still running and still billed.
        """
        wanted = [arns] if isinstance(arns, str) else list(arns)
        with self._lock:
            out = self.manifest
            new = [a for a in dict.fromkeys(wanted) if a not in out["task_arns"]]
            if not new:
                return
            before = len(out["task_arns"])
            out["task_arns"].extend(new)
            out[self._label_key].extend([_saveable(label)] * len(new))
            if described is not None or "programs" in out:
                out.setdefault("programs", [None] * before).extend(
                    [_saveable(described)] * len(new)
                )
            if self._cost_per_task_usd is not None:
                out["estimated_cost_usd"] = round(
                    self._cost_per_task_usd * len(out["task_arns"]), 6
                )
            try:
                _replace(self.path, json.dumps(out, indent=2))
            except BaseException:
                print(
                    f"\nCould not write {self.path}. Created but NOT in the manifest: {new}. "
                    "Keep these ARNs: they are the only record of tasks already sent."
                )
                raise
            total = len(out["task_arns"])
            print(
                f"recorded {len(new)} task{'' if len(new) == 1 else 's'} in {self.path} "
                f"({total} so far)"
            )


def open_manifest(
    manifest: dict[str, Any],
    path: Path | str,
    label_key: str = "labels",
    cost_per_task_usd: float | None = None,
    provenance: bool = True,
) -> OpenManifest:
    """Start a manifest for tasks that something else submits.

    `submit_with_manifest` needs to make each submission itself. Use this
    when it cannot: the PennyLane plugin, a Qiskit provider, or any call
    that returns only once the result is back. The file is written here,
    with no tasks yet, so a path that cannot be written fails before
    anything is spent. Call `.record(arn)` on what this returns as each task
    is created; with the Braket SDK, a `braket.tracking.Tracker` subclass
    sees every task's ARN in `receive_event` the moment it exists.

    Open it after the confirmation prompt and just before submitting, with a
    new path for each run. `manifest` is copied and gains the same keys as
    in `submit_with_manifest`.

    Raises `FileExistsError` if `path` already exists, and `TypeError` if
    the manifest cannot be written as JSON. Neither leaves a file behind.
    """
    path = Path(path)
    out = _start(manifest, label_key, provenance)
    text = json.dumps(out, indent=2)  # a manifest that cannot be saved fails here, before a file
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with open(path, "x", encoding="utf-8") as f:
            f.write(text)
    except FileExistsError:
        raise FileExistsError(
            f"{path} already exists and may list tasks that are already paid for. "
            "Nothing was recorded. Use a new path for each submission."
        ) from None
    return OpenManifest(path, out, label_key, cost_per_task_usd)


def _replace(path: Path, text: str) -> None:
    """Put `text` at `path` in one step, so a kill mid-write cannot truncate the receipt.

    If the swap is refused, the file is written in place instead: a receipt
    written the risky way is worth more than none. Windows refuses when
    another program has the manifest open.
    """
    tmp = path.with_name(path.name + ".tmp")
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except OSError:
        path.write_text(text, encoding="utf-8")
        tmp.unlink(missing_ok=True)


def fetch_manifest(
    manifest: dict[str, Any],
    load_task: Callable[[str], Any] = load_braket_task,
) -> list[FetchedTask]:
    """Look up every task in a manifest. Submits nothing and costs nothing.

    Results are downloaded only once no task is still queued or running.
    Failed and cancelled tasks come back with `result=None`.
    """
    arns = manifest["task_arns"]
    label_key = manifest.get("label_key", "labels")
    labels = manifest.get(label_key) or [None] * len(arns)
    tasks = [load_task(arn) for arn in arns]
    states = [str(t.state()) for t in tasks]
    finished = all(s in TERMINAL_STATES for s in states)
    return [
        FetchedTask(
            arn=arn,
            label=label,
            state=state,
            result=task.result() if finished and state == "COMPLETED" else None,
        )
        for arn, label, task, state in zip(arns, labels, tasks, states)
    ]


class TaskLike(Protocol):
    """Anything with a state, a label and an ARN: `FetchedTask`, or a consumer's own."""

    @property
    def arn(self) -> str: ...

    @property
    def label(self) -> Any: ...

    @property
    def state(self) -> str: ...


def n_pending(tasks: Sequence[TaskLike]) -> int:
    return sum(1 for t in tasks if t.state not in TERMINAL_STATES)


def print_states(tasks: Sequence[TaskLike], show_account: bool = False) -> None:
    """Print one line per task: label, state, ARN.

    The account number in each ARN is masked as in `mask_account`, unless
    `show_account` is true. The manifest holds every ARN in full.
    """
    for t in tasks:
        text = f"{t.label:.4g}" if isinstance(t.label, float) else str(t.label)
        label = "" if t.label is None else f"{text:<8} "
        arn = t.arn if show_account else mask_account(t.arn)
        print(f"  {label}{t.state:<10} {arn}")


def load_manifest(path: Path) -> dict[str, Any]:
    return json.loads(Path(path).read_text())
