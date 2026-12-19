"""A manifest for tasks that something else submits (a plugin, a provider, the SDK)."""

from __future__ import annotations

import json
import threading
from types import SimpleNamespace

import pytest

from braket_ledger import fetch_manifest, open_manifest
from braket_ledger import manifest as manifest_module
from braket_ledger.manifest import load_manifest


def test_the_receipt_is_on_disk_before_any_task_exists(tmp_path):
    path = tmp_path / "runs" / "garnet.pending.json"
    receipt = open_manifest({"experiment": "parity"}, path)
    on_disk = json.loads(path.read_text())
    assert on_disk == receipt.manifest
    assert on_disk["experiment"] == "parity"
    assert on_disk["manifest_version"] == 2
    assert on_disk["task_arns"] == [] and on_disk["labels"] == []
    assert on_disk["label_key"] == "labels"
    assert "python" in on_disk["provenance"]


def test_every_recorded_task_is_on_disk_when_record_returns(tmp_path):
    path = tmp_path / "m.json"
    receipt = open_manifest({}, path, label_key="batch", provenance=False)
    receipt.record("arn:fake:0", label="first contact")
    assert json.loads(path.read_text())["task_arns"] == ["arn:fake:0"]
    receipt.record(["arn:fake:1", "arn:fake:2"], label="full split")
    on_disk = json.loads(path.read_text())
    assert on_disk["task_arns"] == ["arn:fake:0", "arn:fake:1", "arn:fake:2"]
    assert on_disk["batch"] == ["first contact", "full split", "full split"]
    assert on_disk == receipt.manifest
    assert "provenance" not in on_disk


def test_a_task_recorded_twice_is_listed_once(tmp_path):
    # the SDK reports the same task again every time its state is read
    path = tmp_path / "m.json"
    receipt = open_manifest({}, path)
    receipt.record("arn:fake:0", label="a")
    receipt.record("arn:fake:0", label="a")
    receipt.record(["arn:fake:0", "arn:fake:1"], label="b")
    on_disk = json.loads(path.read_text())
    assert on_disk["task_arns"] == ["arn:fake:0", "arn:fake:1"]
    assert on_disk["labels"] == ["a", "b"]


def test_open_manifest_never_replaces_an_existing_manifest(tmp_path):
    path = tmp_path / "m.json"
    open_manifest({}, path).record("arn:fake:0")
    before = path.read_text()
    with pytest.raises(FileExistsError, match="already exists"):
        open_manifest({}, path)
    assert path.read_text() == before


def test_a_manifest_that_cannot_be_saved_is_refused_and_leaves_no_file(tmp_path):
    path = tmp_path / "m.json"
    with pytest.raises(TypeError):
        open_manifest({"device": object()}, path)
    assert not path.exists()


def test_a_label_that_cannot_be_saved_never_costs_the_task_its_receipt(tmp_path):
    # the task already exists, so refusing the label would only lose the ARN
    path = tmp_path / "m.json"
    receipt = open_manifest({}, path)
    label = SimpleNamespace(theta=0.5)
    receipt.record("arn:fake:0", label=label)
    on_disk = json.loads(path.read_text())
    assert on_disk["task_arns"] == ["arn:fake:0"]
    assert on_disk["labels"] == [repr(label)]


def test_descriptions_stay_beside_their_tasks(tmp_path):
    path = tmp_path / "m.json"
    receipt = open_manifest({}, path)
    receipt.record("arn:fake:0")
    assert "programs" not in json.loads(path.read_text())
    receipt.record("arn:fake:1", described="sha256:abc")
    receipt.record("arn:fake:2")
    assert json.loads(path.read_text())["programs"] == [None, "sha256:abc", None]


def test_the_estimate_follows_the_number_of_tasks_recorded(tmp_path):
    path = tmp_path / "m.json"
    receipt = open_manifest({}, path, cost_per_task_usd=1.3)
    receipt.record(["arn:fake:0", "arn:fake:1"])
    assert json.loads(path.read_text())["estimated_cost_usd"] == pytest.approx(2.6)


def test_tasks_recorded_from_several_threads_are_all_kept(tmp_path):
    # the SDK creates the tasks of a batch from a pool of threads
    path = tmp_path / "m.json"
    receipt = open_manifest({}, path)

    def work(k):
        for i in range(10):
            receipt.record(f"arn:fake:{k}-{i}", label=k)

    threads = [threading.Thread(target=work, args=(k,)) for k in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    on_disk = json.loads(path.read_text())
    assert len(on_disk["task_arns"]) == 60 and len(set(on_disk["task_arns"])) == 60
    assert [int(a.split(":")[-1].split("-")[0]) for a in on_disk["task_arns"]] == on_disk["labels"]


def test_a_task_that_cannot_be_recorded_is_named_on_screen(tmp_path, capsys, monkeypatch):
    path = tmp_path / "m.json"
    receipt = open_manifest({}, path)
    receipt.record("arn:fake:0")

    def refuse(path, text):
        raise OSError("disk full")

    monkeypatch.setattr(manifest_module, "_replace", refuse)
    with pytest.raises(OSError):
        receipt.record("arn:fake:1")
    out = capsys.readouterr().out
    assert "NOT in the manifest" in out and "arn:fake:1" in out


def test_record_does_not_print_task_arns(tmp_path, capsys):
    # an ARN contains the AWS account id, and a run's output is often kept
    path = tmp_path / "m.json"
    receipt = open_manifest({}, path)
    capsys.readouterr()
    receipt.record("arn:fake:0")
    out = capsys.readouterr().out
    assert "arn:fake:0" not in out
    assert "1 task" in out and str(path) in out


def test_a_manifest_recorded_this_way_can_be_fetched(tmp_path):
    path = tmp_path / "m.json"
    receipt = open_manifest({}, path)
    receipt.record("arn:fake:0", label="full split")
    task = SimpleNamespace(state=lambda: "COMPLETED", result=lambda: {"counts": 1})
    fetched = fetch_manifest(load_manifest(path), load_task=lambda arn: task)
    assert [(t.arn, t.label, t.state) for t in fetched] == [
        ("arn:fake:0", "full split", "COMPLETED")
    ]
    assert fetched[0].result == {"counts": 1}
