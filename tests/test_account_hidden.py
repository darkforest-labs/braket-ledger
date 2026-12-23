"""What the package prints keeps the AWS account number off the screen."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from braket_ledger import (
    FetchedTask,
    mask_account,
    open_manifest,
    print_states,
    submit_with_manifest,
)
from braket_ledger import manifest as manifest_module
from braket_ledger.cli import main

ACCOUNT = "123456789012"
TASK = "quantum-task/0f8fad5b-d9cb-469f-a165-70867728950e"
ARN = f"arn:aws:braket:us-east-1:{ACCOUNT}:{TASK}"
MASKED = f"arn:aws:braket:us-east-1:XXXXXXXXXXXX:{TASK}"
DEVICE = "arn:aws:braket:us-east-1::device/qpu/quera/Aquila"


def test_mask_account_hides_the_account_number_and_keeps_the_rest():
    assert mask_account(ARN) == MASKED


def test_mask_account_finds_every_arn_in_a_longer_text():
    other = f"arn:aws:braket:eu-north-1:{ACCOUNT}:quantum-task/7c9e6679"
    masked = mask_account(f"submitted 'a' -> ['{ARN}', '{other}']")
    assert masked == (
        f"submitted 'a' -> ['{MASKED}', "
        "'arn:aws:braket:eu-north-1:XXXXXXXXXXXX:quantum-task/7c9e6679']"
    )


def test_mask_account_leaves_everything_that_is_not_an_account_in_an_arn():
    # a device ARN has no account in it, and a bare number may be anything
    text = f"{DEVICE} took {ACCOUNT} ns at 20261223T062256Z"
    assert mask_account(text) == text


def test_mask_account_covers_the_other_aws_partitions():
    arn = f"arn:aws-us-gov:braket:us-gov-west-1:{ACCOUNT}:quantum-task/abc"
    assert mask_account(arn) == "arn:aws-us-gov:braket:us-gov-west-1:XXXXXXXXXXXX:quantum-task/abc"


def test_print_states_hides_the_account_number(capsys):
    print_states([FetchedTask(ARN, "a", "QUEUED", None)])
    out = capsys.readouterr().out
    assert ACCOUNT not in out
    assert MASKED in out and "QUEUED" in out


def test_print_states_shows_the_account_number_when_asked(capsys):
    print_states([FetchedTask(ARN, "a", "QUEUED", None)], show_account=True)
    assert ARN in capsys.readouterr().out


def test_submitting_keeps_the_account_number_in_the_manifest_and_off_the_screen(tmp_path, capsys):
    path = tmp_path / "m.pending.json"
    out = submit_with_manifest([("a", 1)], lambda item: [ARN], {}, path, provenance=False)
    printed = capsys.readouterr().out
    assert ACCOUNT not in printed
    assert MASKED in printed
    assert out["task_arns"] == [ARN]
    assert json.loads(path.read_text())["task_arns"] == [ARN]


def test_pending_hides_the_account_number_unless_asked(tmp_path, capsys, monkeypatch):
    path = tmp_path / "m.pending.json"
    path.write_text(json.dumps({"task_arns": [ARN], "labels": ["a"]}))
    monkeypatch.setattr(
        "braket_ledger.cli._state_only",
        lambda arn: SimpleNamespace(state=lambda: "QUEUED", result=lambda: None),
    )
    main(["pending", str(path)])
    out = capsys.readouterr().out
    assert ACCOUNT not in out
    assert MASKED in out and "1 of 1 still pending" in out
    main(["pending", str(path), "--show-account"])
    assert ARN in capsys.readouterr().out


# When a task exists and its receipt could not be written, the screen is the only record
# of it, so there the ARN is printed whole.


def test_a_submitted_task_with_no_receipt_is_printed_in_full(tmp_path, capsys, monkeypatch):
    def refuse(path, text):
        raise OSError("disk full")

    monkeypatch.setattr(manifest_module, "_replace", refuse)
    with pytest.raises(OSError):
        submit_with_manifest([("a", 1)], lambda item: [ARN], {}, tmp_path / "m.json")
    out = capsys.readouterr().out
    assert "NOT in the manifest" in out and ARN in out


def test_a_recorded_task_with_no_receipt_is_printed_in_full(tmp_path, capsys, monkeypatch):
    receipt = open_manifest({}, tmp_path / "m.json")

    def refuse(path, text):
        raise OSError("disk full")

    monkeypatch.setattr(manifest_module, "_replace", refuse)
    with pytest.raises(OSError):
        receipt.record(ARN)
    out = capsys.readouterr().out
    assert "NOT in the manifest" in out and ARN in out
