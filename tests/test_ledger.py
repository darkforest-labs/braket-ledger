"""Everything offline: the AWS touchpoints are injected fakes."""

from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timezone
from enum import Enum
from types import SimpleNamespace

import numpy as np
import pytest

from braket_ledger import (
    AQT_IBEX_Q1,
    AQUILA,
    IONQ_FORTE_1,
    IONQ_FORTE_ENTERPRISE_1,
    IQM_EMERALD,
    IQM_GARNET,
    RIGETTI_CEPHEUS,
    Pricing,
    confirm_or_exit,
    content_hash,
    estimate_cost_usd,
    fetch_manifest,
    in_window,
    n_pending,
    next_window,
    snapshot,
    submit_with_manifest,
    write_record,
)
from braket_ledger.cli import main
from braket_ledger.device import describe_device, window_closes
from braket_ledger.records import load_arrays

# ---------------------------------------------------------------- cost


def test_pricing_and_cap():
    assert AQUILA.cost(100, n_tasks=8) == pytest.approx(10.40)
    p = Pricing("x", 0.30, 0.08, "2026-10-03")
    assert p.cost(200) == pytest.approx(16.30)
    with pytest.raises(SystemExit):
        confirm_or_exit(1.30, max_cost_usd=0.0, assume_yes=True)  # a missing cap aborts
    confirm_or_exit(1.30, max_cost_usd=2.0, assume_yes=True)


@pytest.mark.parametrize(("cost", "cap"), [(float("nan"), 5.0), (1000.0, float("nan"))])
def test_a_cost_or_cap_that_is_not_a_number_aborts(cost, cap):
    # Every comparison with NaN is false, so `cost > cap` let both of these through.
    with pytest.raises(SystemExit, match="exceeds the cap"):
        confirm_or_exit(cost, max_cost_usd=cap, assume_yes=True)


def test_a_negative_estimate_aborts():
    # A task count that went below zero would otherwise pass any cap.
    with pytest.raises(SystemExit, match="below zero"):
        confirm_or_exit(estimate_cost_usd(100, n_tasks=-3), max_cost_usd=0.0, assume_yes=True)


def test_prompt_accepts_only_yes(monkeypatch):
    monkeypatch.setattr("builtins.input", lambda _: " YES ")
    confirm_or_exit(1.0, 2.0)
    monkeypatch.setattr("builtins.input", lambda _: "y")
    with pytest.raises(SystemExit):
        confirm_or_exit(1.0, 2.0)


def test_assume_yes_still_prints_what_was_approved(capsys, monkeypatch):
    def prompted(_):
        raise AssertionError("assume_yes must not prompt")

    monkeypatch.setattr("builtins.input", prompted)
    confirm_or_exit(1.30, 2.0, assume_yes=True, description="scan")
    out = capsys.readouterr().out
    assert "Paid submission: scan" in out
    assert "  estimated cost : $1.3000 (upper bound)" in out
    assert "  cost cap       : $2.0000" in out


def test_prompt_shows_the_device_window_and_the_aws_limit(capsys):
    snap = {"status": "ONLINE", "execution_windows_utc": WINDOWS}
    confirm_or_exit(1.30, 2.0, assume_yes=True, device=snap, spending_limits={"limits": []})
    out = capsys.readouterr().out
    assert "  device         : ONLINE" in out
    assert "  window         : " in out
    assert "  AWS limit      : none set for this device" in out


def test_prompt_warns_when_the_price_table_disagrees_with_the_device(capsys):
    snap = {"status": "ONLINE", "listed_cost": {"price": 0.012, "unit": "shot"}}
    confirm_or_exit(1.30, 2.0, assume_yes=True, device=snap, pricing=AQUILA)
    assert "  WARNING        : the device lists $0.012 per shot" in capsys.readouterr().out


def test_every_qpu_on_the_pricing_page_has_an_entry():
    # Per-shot prices as printed on aws.amazon.com/braket/pricing on 2026-12-19. The page
    # prices "Forte" as a family; both Forte devices list $0.08 in their own properties.
    page = {
        AQT_IBEX_Q1: 0.0235,
        IONQ_FORTE_1: 0.08,
        IONQ_FORTE_ENTERPRISE_1: 0.08,
        IQM_EMERALD: 0.0016,
        IQM_GARNET: 0.00145,
        AQUILA: 0.01,
        RIGETTI_CEPHEUS: 0.000425,
    }
    for pricing, shot_usd in page.items():
        assert (pricing.task_usd, pricing.shot_usd) == (0.30, shot_usd), pricing.name


def test_a_program_set_pays_one_task_fee_for_up_to_100_programs():
    # 100 circuits of 100 shots on Cepheus: $34.25 as 100 tasks, $4.55 as one program set.
    assert RIGETTI_CEPHEUS.cost(100, n_tasks=100) == pytest.approx(34.25)
    assert RIGETTI_CEPHEUS.program_set_cost(100, n_programs=100) == pytest.approx(4.55)
    # The 101st program needs a second set, so a second task fee.
    assert RIGETTI_CEPHEUS.program_set_cost(100, n_programs=101) == pytest.approx(4.8925)


def test_ionq_error_mitigation_needs_2500_shots():
    # AWS's own example: 2,500 mitigated shots on Forte cost $200.30. Fewer shots fail.
    assert IONQ_FORTE_1.cost(2500, error_mitigation=True) == pytest.approx(200.30)
    with pytest.raises(ValueError, match="at least 2500 shots"):
        IONQ_FORTE_1.cost(1000, error_mitigation=True)
    assert IONQ_FORTE_1.cost(1000) == pytest.approx(80.30)  # no mitigation, no minimum


def test_pricing_notices_when_the_device_lists_a_different_shot_price():
    warning = AQUILA.listed_price_warning({"listed_cost": {"price": 0.012, "unit": "shot"}})
    assert warning is not None and "$0.012" in warning and "$0.01 " in warning
    assert AQUILA.listed_price_warning({"listed_cost": {"price": 0.01, "unit": "shot"}}) is None
    assert AQUILA.listed_price_warning({"listed_cost": {"price": 2500.0, "unit": "hour"}}) is None
    assert AQUILA.listed_price_warning({"error": "no network"}) is None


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


def test_manifest_says_which_layout_it_uses_and_where_the_code_came_from(tmp_path):
    submit, _ = _fake_submit()
    path = tmp_path / "m.json"
    submit_with_manifest([(0.1, "a")], submit, {}, path)
    on_disk = json.loads(path.read_text())
    assert on_disk["manifest_version"] == 2
    assert on_disk["provenance"]["python"] == sys.version.split()[0]
    assert on_disk["provenance"]["packages"]["braket-ledger"]


def test_manifest_provenance_can_be_left_out_or_supplied(tmp_path):
    submit, _ = _fake_submit()
    out = submit_with_manifest([(0.1, "a")], submit, {}, tmp_path / "a.json", provenance=False)
    assert "provenance" not in out
    mine = {"provenance": {"notebook": "02_pxp.ipynb"}}
    out = submit_with_manifest([(0.1, "a")], submit, mine, tmp_path / "b.json")
    assert out["provenance"] == {"notebook": "02_pxp.ipynb"}


def test_describe_stores_what_was_sent_beside_each_task(tmp_path):
    submit, _ = _fake_submit()
    path = tmp_path / "m.json"
    submit_with_manifest(
        [(0.1, "prog-a"), (0.3, "prog-b")], submit, {}, path, describe=content_hash
    )
    assert json.loads(path.read_text())["programs"] == [
        content_hash("prog-a"),
        content_hash("prog-b"),
    ]
    # sha256 of "abc", the standard test vector
    assert content_hash("abc") == (
        "sha256:ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
    )


def test_a_program_that_cannot_be_described_is_not_submitted(tmp_path):
    submit, sent = _fake_submit()
    path = tmp_path / "m.json"

    def describe(item):
        if item == "b":
            raise ValueError("cannot serialise")
        return item

    with pytest.raises(ValueError):
        submit_with_manifest([(0.1, "a"), (0.3, "b")], submit, {}, path, describe=describe)
    assert sent == ["arn:fake:0"]
    assert json.loads(path.read_text())["programs"] == ["a"]


def test_a_manifest_that_cannot_be_saved_stops_before_anything_is_submitted(tmp_path):
    submit, sent = _fake_submit()
    not_json = {"params": {1, 2}}  # a set cannot be written as JSON
    with pytest.raises(TypeError):
        submit_with_manifest([(0.1, "a")], submit, not_json, tmp_path / "m.json")
    assert sent == [] and not (tmp_path / "m.json").exists()


def test_a_label_that_cannot_be_saved_is_not_submitted(tmp_path):
    submit, sent = _fake_submit()
    with pytest.raises(TypeError):
        submit_with_manifest([(0.1, "a"), ({"x"}, "b")], submit, {}, tmp_path / "m.json")
    assert sent == ["arn:fake:0"]


def test_each_rewrite_replaces_the_manifest_instead_of_writing_over_it(tmp_path):
    # An interrupted rewrite must not damage the receipt already on disk. A hard link to
    # the first version shows whether its bytes were ever written over.
    path, first = tmp_path / "m.json", tmp_path / "first-version.json"
    sent: list[str] = []

    def submit(item):
        if sent:
            try:
                os.link(path, first)
            except OSError:
                pytest.skip("hard links are not available here")
        sent.append(f"arn:fake:{len(sent)}")
        return [sent[-1]]

    submit_with_manifest([(1, "a"), (2, "b")], submit, {}, path)
    assert json.loads(first.read_text())["task_arns"] == ["arn:fake:0"]
    assert json.loads(path.read_text())["task_arns"] == ["arn:fake:0", "arn:fake:1"]
    assert sorted(f.name for f in tmp_path.iterdir()) == ["first-version.json", "m.json"]


def test_the_manifest_is_still_rewritten_while_another_program_has_it_open(tmp_path):
    # Windows refuses to replace a file that is open elsewhere. The receipt must land anyway.
    path = tmp_path / "m.json"
    sent: list[str] = []
    held = []

    def submit(item):
        if sent:
            held.append(open(path))  # noqa: SIM115 - kept open on purpose, closed below
        sent.append(f"arn:fake:{len(sent)}")
        return [sent[-1]]

    try:
        submit_with_manifest([(1, "a"), (2, "b")], submit, {}, path)
    finally:
        for handle in held:
            handle.close()
    assert json.loads(path.read_text())["task_arns"] == ["arn:fake:0", "arn:fake:1"]
    assert [f.name for f in tmp_path.iterdir()] == ["m.json"]


def test_a_task_whose_receipt_cannot_be_written_is_named_on_screen(tmp_path, capsys):
    path = tmp_path / "m.json"
    sent: list[str] = []

    def submit(item):
        if sent:  # before the second task, the manifest path stops being a writable file
            path.unlink()
            path.mkdir()
        sent.append(f"arn:fake:{len(sent)}")
        return [sent[-1]]

    with pytest.raises(OSError):
        submit_with_manifest([(1, "a"), (2, "b")], submit, {}, path)
    out = capsys.readouterr().out
    assert "NOT in the manifest" in out and "arn:fake:1" in out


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


def _gate_device():
    """Shaped like a gate-model QPU: no `paradigm.performance`, figures elsewhere."""

    def section(payload):
        return SimpleNamespace(json=lambda: json.dumps(payload))

    return SimpleNamespace(
        status="ONLINE",
        is_available=True,
        queue_depth=lambda: SimpleNamespace(quantum_tasks={_QueueType.NORMAL: "5"}),
        properties=SimpleNamespace(
            service=SimpleNamespace(
                executionWindows=[],
                deviceCost=SimpleNamespace(price=0.08, unit="shot"),
                shotsRange=(100, 5000),
                updatedAt=datetime(2026, 11, 26, tzinfo=timezone.utc),
            ),
            paradigm=SimpleNamespace(qubitCount=36),
            standardized=section({"twoQubitGateFidelity": [{"fidelity": 0.9685}]}),
            provider=section({"errorMitigation": {"Debias": {"minimumShots": 2500}}}),
        ),
    )


def test_snapshot_keeps_the_calibration_figures_of_a_gate_model_device():
    snap = snapshot("arn:forte", load_device=lambda arn: _gate_device())
    assert snap["calibration"] == {
        "standardized": {"twoQubitGateFidelity": [{"fidelity": 0.9685}]},
        "provider": {"errorMitigation": {"Debias": {"minimumShots": 2500}}},
    }
    assert "error" not in snap


def test_snapshot_records_the_shot_range_and_when_aws_last_updated_the_listing():
    snap = snapshot("arn:forte", load_device=lambda arn: _gate_device())
    assert snap["shots_range"] == [100, 5000]
    assert snap["properties_updated_utc"] == "2026-11-26T00:00:00+00:00"


def test_snapshot_can_leave_the_calibration_out():
    snap = snapshot("arn:forte", load_device=lambda arn: _gate_device(), calibration=False)
    assert "calibration" not in snap and snap["qubit_count"] == 36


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


def _utc(*args):
    return datetime(*args, tzinfo=timezone.utc)


def test_window_that_ends_after_midnight_stays_open_past_midnight():
    # The SDK's `is_available` treats end < start as running into the next day.
    wrap = [{"day": "Friday", "start": "22:00:00", "end": "02:00:00"}]
    assert in_window(wrap, _utc(2026, 10, 2, 23, 0))  # Friday 23:00
    assert in_window(wrap, _utc(2026, 10, 3, 1, 0))  # Saturday 01:00, still Friday's window
    assert not in_window(wrap, _utc(2026, 10, 3, 3, 0))
    assert not in_window(wrap, _utc(2026, 10, 2, 1, 0))  # Friday 01:00: Thursday has no window
    assert next_window(wrap, _utc(2026, 10, 3, 1, 0)) == _utc(2026, 10, 3, 1, 0)
    assert next_window(wrap, _utc(2026, 10, 3, 3, 0)) == _utc(2026, 10, 9, 22, 0)


def test_the_last_second_of_a_window_is_inside_it():
    # Windows are listed to the second: 11:59:59 means "until noon".
    assert in_window(WINDOWS, datetime(2026, 10, 2, 11, 59, 59, 700_000, tzinfo=timezone.utc))


def test_window_closes_follows_back_to_back_windows_across_midnight():
    # IonQ Forte-1's listing, 2026-12-19: Sunday evening runs straight into Monday.
    forte = [
        {"day": "Sunday", "start": "18:30:00", "end": "23:59:59"},
        {"day": "Monday", "start": "00:00:00", "end": "17:59:59"},
        {"day": "Monday", "start": "18:30:00", "end": "23:59:59"},
    ]
    sun_evening = _utc(2026, 10, 4, 20, 0)
    assert window_closes(forte, sun_evening) == _utc(2026, 10, 5, 17, 59, 59)
    assert window_closes(forte, _utc(2026, 10, 5, 18, 10)) is None  # in the half-hour gap
    assert window_closes(WINDOWS, _utc(2026, 10, 2, 8, 0)) == _utc(2026, 10, 2, 11, 59, 59)


def test_window_closes_is_none_for_a_device_that_never_closes():
    always = [{"day": "Everyday", "start": "00:00:00", "end": "23:59:59"}]
    now = _utc(2026, 10, 4, 20, 0)
    assert in_window(always, now) and window_closes(always, now) is None


def test_describe_device_says_when_an_open_window_closes():
    snap = {"status": "ONLINE", "queue": {"Normal": "12", "Priority": "0"}}
    snap["execution_windows_utc"] = WINDOWS
    lines = describe_device(snap, now=_utc(2026, 10, 2, 11, 19))  # Friday, 40 minutes left
    assert lines == [
        "  device         : ONLINE, queue 12 normal, 0 priority",
        "  window         : open, closes Fri 2026-10-02 11:59 UTC (in 40m)",
    ]


def test_describe_device_says_when_a_closed_window_next_opens():
    snap = {"status": "ONLINE", "execution_windows_utc": WINDOWS}
    lines = describe_device(snap, now=_utc(2026, 10, 2, 12, 40))  # Friday, 40 minutes late
    assert lines == [
        "  device         : ONLINE",
        (
            "  window         : CLOSED, next opens Mon 2026-10-05 01:00 UTC (in 2d12h); "
            "tasks sent now wait in the queue until then"
        ),
    ]


def test_describe_device_does_not_call_an_offline_device_open():
    # Seen live on 2026-12-19: Forte-1 was OFFLINE inside one of its listed windows.
    snap = {"status": "OFFLINE", "execution_windows_utc": WINDOWS}
    lines = describe_device(snap, now=_utc(2026, 10, 2, 8, 0))  # inside Friday's window
    assert lines[1] == (
        "  window         : scheduled open until Fri 2026-10-02 11:59 UTC (in 3h59m), "
        "but the device is OFFLINE"
    )


def test_describe_device_reports_a_snapshot_that_failed():
    lines = describe_device({"arn": "arn:x", "error": "ConnectionError('no network')"})
    assert lines == ["  device         : could not be read: ConnectionError('no network')"]


def test_windows_are_utc_whatever_zone_now_is_given_in():
    from datetime import timedelta

    plus_two = timezone(timedelta(hours=2))
    # 05:30 at UTC+2 is 03:30 UTC on Friday: half an hour before the window opens.
    assert not in_window(WINDOWS, datetime(2026, 10, 2, 5, 30, tzinfo=plus_two))
    assert in_window(WINDOWS, datetime(2026, 10, 2, 6, 30, tzinfo=plus_two))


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


def test_one_dimensional_arrays_come_back_one_per_point(tmp_path):
    out = write_record(tmp_path, "r", {}, [np.full(5, i) for i in range(3)])
    back = load_arrays(out)
    assert [x.shape for x in back] == [(5,), (5,), (5,)]
    assert [int(x[0]) for x in back] == [0, 1, 2]


def test_more_than_a_hundred_uneven_arrays_come_back_in_order(tmp_path):
    # "t100" sorts before "t11" as text.
    out = write_record(tmp_path, "r", {}, [np.full((1 + i % 2, 2), i) for i in range(120)])
    assert [int(x[0, 0]) for x in load_arrays(out)] == list(range(120))


def test_write_record_never_replaces_an_earlier_record(tmp_path):
    # Two records written in the same second used to share a file name.
    stamp = {"timestamp_utc": "2026-12-19T12:00:00+00:00"}
    ones = np.ones((2, 3), dtype=np.int8)
    first = write_record(tmp_path, "r", {**stamp, "run": 1}, [ones])
    second = write_record(tmp_path, "r", {**stamp, "run": 2}, [ones * 0])
    assert first != second
    assert json.loads(first.read_text())["run"] == 1
    assert load_arrays(first)[0].sum() == 6 and load_arrays(second)[0].sum() == 0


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


def test_status_prints_the_window_and_the_aws_limit(monkeypatch, capsys):
    snap = {"status": "ONLINE", "queue": {"Normal": "3"}, "execution_windows_utc": WINDOWS}
    monkeypatch.setattr("braket_ledger.cli.snapshot", lambda arn, **_: {"arn": arn, **snap})
    monkeypatch.setattr("braket_ledger.cli.spending_limits", lambda arn: {"limits": []})
    main(["status", "arn:x"])
    out = capsys.readouterr().out
    assert out.startswith("arn:x\n  device         : ONLINE, queue 3 normal\n  window         : ")
    assert "  AWS limit      : none set for this device" in out


def test_status_json_leaves_the_calibration_out_unless_asked(monkeypatch, capsys):
    asked: list[bool] = []

    def fake_snapshot(arn, calibration=True):
        asked.append(calibration)
        return {"arn": arn}

    monkeypatch.setattr("braket_ledger.cli.snapshot", fake_snapshot)
    monkeypatch.setattr("braket_ledger.cli.spending_limits", lambda arn: {"limits": []})
    main(["status", "arn:x", "--json"])
    assert json.loads(capsys.readouterr().out) == {
        "arn": "arn:x",
        "spending_limits": {"limits": []},
    }
    main(["status", "arn:x", "--json", "--calibration"])
    assert asked == [False, True]
