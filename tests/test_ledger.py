"""Everything offline: the AWS touchpoints are injected fakes."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from enum import Enum
from types import SimpleNamespace

import numpy as np
import pytest

from braket_ledger import (
    AQUILA,
    Pricing,
    confirm_or_exit,
    fetch_manifest,
    in_window,
    n_pending,
    next_window,
    snapshot,
    submit_with_manifest,
    write_record,
)
from braket_ledger.cli import main
from braket_ledger.records import load_arrays

# ---------------------------------------------------------------- cost


def test_pricing_and_cap():
    assert AQUILA.cost(100, n_tasks=8) == pytest.approx(10.40)
    p = Pricing("x", 0.30, 0.08, "2026-10-03")
    assert p.cost(200) == pytest.approx(16.30)
    with pytest.raises(SystemExit):
        confirm_or_exit(1.30, max_cost_usd=0.0, assume_yes=True)  # a missing cap aborts
    confirm_or_exit(1.30, max_cost_usd=2.0, assume_yes=True)


def test_prompt_accepts_only_yes(monkeypatch):
    monkeypatch.setattr("builtins.input", lambda _: " YES ")
    confirm_or_exit(1.0, 2.0)
    monkeypatch.setattr("builtins.input", lambda _: "y")
    with pytest.raises(SystemExit):
        confirm_or_exit(1.0, 2.0)


# ---------------------------------------------------------------- manifest


def _fake_submit(fail_on=None):
    sent: list[str] = []

    def submit(item):
        if fail_on is not None and len(sent) == fail_on:
            raise RuntimeError("network down")
        arn = f"arn:fake:{len(sent)}"
        sent.append(arn)
        return [arn]

    return submit, sent


def test_submit_rewrites_manifest_after_every_task(tmp_path):
    submit, sent = _fake_submit()
    path = tmp_path / "x.pending.json"
    out = submit_with_manifest(
        [(0.1, "a"), (0.3, "b")],
        submit,
        {"experiment": "e"},
        path,
        "times_us",
        cost_per_task_usd=1.3,
    )
    on_disk = json.loads(path.read_text())
    assert on_disk == out
    assert on_disk["task_arns"] == sent
    assert on_disk["times_us"] == [0.1, 0.3]
    assert on_disk["label_key"] == "times_us"
    assert on_disk["estimated_cost_usd"] == pytest.approx(2.6)


def test_submit_failure_keeps_paid_tasks_on_disk(tmp_path):
    submit, _ = _fake_submit(fail_on=1)
    path = tmp_path / "x.pending.json"
    with pytest.raises(RuntimeError):
        submit_with_manifest([(0.1, "a"), (0.3, "b")], submit, {}, path)
    assert json.loads(path.read_text())["task_arns"] == ["arn:fake:0"]
    submit, _ = _fake_submit(fail_on=0)
    with pytest.raises(RuntimeError):
        submit_with_manifest([(0.1, "a")], submit, {}, tmp_path / "y.json")
    assert not (tmp_path / "y.json").exists()


def test_submit_refuses_to_overwrite_an_existing_manifest(tmp_path):
    submit, sent = _fake_submit()
    path = tmp_path / "x.pending.json"
    submit_with_manifest([(0.1, "a")], submit, {}, path)
    receipt = path.read_text()
    with pytest.raises(FileExistsError, match="already exists"):
        submit_with_manifest([(0.3, "b")], submit, {}, path)
    assert path.read_text() == receipt  # the first receipt survives
    assert sent == ["arn:fake:0"]  # and the refused call submitted nothing


def _loader(states, downloaded):
    def load(arn):
        def result():
            downloaded.append(arn)
            return {"arn": arn}

        return SimpleNamespace(state=lambda: states[arn], result=result)

    return load


def test_fetch_downloads_nothing_until_all_terminal():
    manifest = {"task_arns": ["a", "b"], "label_key": "t", "t": [1, 2]}
    downloaded: list[str] = []
    tasks = fetch_manifest(
        manifest, load_task=_loader({"a": "COMPLETED", "b": "RUNNING"}, downloaded)
    )
    assert n_pending(tasks) == 1 and downloaded == []
    tasks = fetch_manifest(
        manifest, load_task=_loader({"a": "COMPLETED", "b": "FAILED"}, downloaded)
    )
    assert n_pending(tasks) == 0 and downloaded == ["a"]
    assert tasks[0].result == {"arn": "a"} and tasks[1].result is None
    assert [t.label for t in tasks] == [1, 2]


# ---------------------------------------------------------------- device


class _QueueType(Enum):  # the SDK keys queue depth by an enum whose .value is the name
    NORMAL = "Normal"


def test_snapshot_never_raises_and_records_the_error():
    def broken(arn):
        raise ConnectionError("no network")

    snap = snapshot("arn:x", load_device=broken)
    assert snap["arn"] == "arn:x" and "ConnectionError" in snap["error"]


def test_snapshot_reads_windows_queue_and_performance():
    windows = [
        SimpleNamespace(
            executionDay=SimpleNamespace(value="Friday"),
            windowStartHour="04:00:00",
            windowEndHour="11:59:59",
        )
    ]
    perf = SimpleNamespace(json=lambda: json.dumps({"rydberg": {"rabiFrequencyErrorRel": 0.03}}))
    dev = SimpleNamespace(
        status="ONLINE",
        is_available=True,
        queue_depth=lambda: SimpleNamespace(quantum_tasks={_QueueType.NORMAL: "3"}),
        properties=SimpleNamespace(
            service=SimpleNamespace(
                executionWindows=windows, deviceCost=SimpleNamespace(price=0.01, unit="shot")
            ),
            paradigm=SimpleNamespace(performance=perf, qubitCount=256),
        ),
    )
    snap = snapshot("arn:x", load_device=lambda arn: dev)
    assert snap["status"] == "ONLINE" and snap["queue"] == {"Normal": "3"}
    assert snap["execution_windows_utc"] == [
        {"day": "Friday", "start": "04:00:00", "end": "11:59:59"}
    ]
    assert snap["performance"]["rydberg"]["rabiFrequencyErrorRel"] == 0.03
    assert snap["qubit_count"] == 256


WINDOWS = [
    {"day": "Friday", "start": "04:00:00", "end": "11:59:59"},
    {"day": "Monday", "start": "01:00:00", "end": "03:59:59"},
]


def test_in_window_and_next_window():
    fri_early = datetime(2026, 10, 2, 3, 0, tzinfo=timezone.utc)  # Friday 03:00
    fri_mid = datetime(2026, 10, 2, 8, 0, tzinfo=timezone.utc)
    assert not in_window(WINDOWS, fri_early)
    assert in_window(WINDOWS, fri_mid)
    assert next_window(WINDOWS, fri_early) == datetime(2026, 10, 2, 4, 0, tzinfo=timezone.utc)
    assert next_window(WINDOWS, fri_mid) == fri_mid  # already inside: now
    sun = datetime(2026, 10, 4, 12, 0, tzinfo=timezone.utc)
    assert next_window(WINDOWS, sun) == datetime(2026, 10, 5, 1, 0, tzinfo=timezone.utc)
    assert next_window([], sun) is None


# ---------------------------------------------------------------- records


def test_write_record_stacks_equal_arrays_and_zips_ragged(tmp_path):
    a = np.ones((5, 3), dtype=np.int8)
    out = write_record(tmp_path, "r", {"k": 1}, [a, a])
    rec = json.loads(out.read_text())
    assert rec["k"] == 1 and "timestamp_utc" in rec and rec["shots_npy"].endswith(".shots.npy")
    assert [x.shape for x in load_arrays(out)] == [(5, 3), (5, 3)]
    out2 = write_record(tmp_path, "r2", {}, [a, a[:2]])
    assert json.loads(out2.read_text())["shots_npy"].endswith(".shots.npz")
    assert [x.shape for x in load_arrays(out2)] == [(5, 3), (2, 3)]
    out3 = write_record(tmp_path, "r3", {"only": "json"})
    assert "shots_npy" not in json.loads(out3.read_text())


# ---------------------------------------------------------------- cli


def test_pending_expands_wildcards_itself(tmp_path, capsys):
    # PowerShell and cmd hand `*.pending.json` to the program unexpanded.
    for name in ("a", "b"):
        (tmp_path / f"{name}.pending.json").write_text(json.dumps({"task_arns": []}))
    main(["pending", str(tmp_path / "*.pending.json")])
    out = capsys.readouterr().out
    assert "a.pending.json" in out and "b.pending.json" in out
    assert out.count("0 of 0 still pending") == 2
    with pytest.raises(SystemExit, match="No manifest found"):
        main(["pending", str(tmp_path / "*.missing.json")])
