# braket-ledger

[![ci](https://github.com/darkforest-labs/braket-ledger/actions/workflows/ci.yml/badge.svg)](https://github.com/darkforest-labs/braket-ledger/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/braket-ledger.svg)](https://pypi.org/project/braket-ledger/)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](https://github.com/darkforest-labs/braket-ledger/blob/main/LICENSE)
![Python 3.10 to 3.13](https://img.shields.io/badge/python-3.10%20to%203.13-blue.svg)

Keep the receipts for paid, queued quantum tasks on AWS Braket.

A Braket task is paid for the moment it is submitted, and it may then wait
hours or days in a device's execution queue. Scripts that submit and block
until results arrive lose paid work when a laptop sleeps, a credential
expires, or a process dies. This package is the small amount of bookkeeping
that prevents that:

| Module | What it does |
|---|---|
| `cost` | Estimate a run's cost and confirm it against a cap *before* anything is sent. A missing cap aborts. |
| `manifest` | Submit tasks one at a time, rewriting a JSON manifest with every task ARN after each submission. Fetch later, for free, and only once every task has reached a terminal state. |
| `device` | A free, read-only snapshot of a device: status, queue depth, execution windows, listed price, and the published performance figures, to store beside each submission. Helpers to ask "am I in a window now, and if not, when is the next one?" |
| `records` | Timestamped JSON records with the raw measurement arrays saved beside them, so any later fix to the analysis can be applied to every old run. |

Nothing imports the Braket SDK at module level; the AWS touchpoints are
injectable callables, so every function is tested offline. The SDK is an
optional extra.

## Install

```powershell
pip install "braket-ledger[aws]"
```

That installs the latest release from PyPI. To install the current `main`
instead:

```powershell
pip install "braket-ledger[aws] @ git+https://github.com/darkforest-labs/braket-ledger"
```

Python 3.10 to 3.13. The base package has no dependencies; the extras add
what each part needs:

| Extra | Adds | Needed for |
|---|---|---|
| `aws` | `amazon-braket-sdk` | `snapshot`, `fetch_manifest` with its default loader, and both CLI commands |
| `arrays` | `numpy` | passing arrays to `write_record`, and `load_arrays` |
| `dev` | `numpy`, `pytest`, `ruff`, `mypy` | working on this package |

The package never reads, stores or prints AWS credentials. Anything that
talks to AWS goes through the Braket SDK, which uses your normal credential
chain (environment, profile, SSO).

## The pattern

```python
from pathlib import Path
from braket_ledger import AQUILA, confirm_or_exit, snapshot, submit_with_manifest

labels = [0.1, 0.3, 0.5]                      # one task per scan point
programs = [build(t) for t in labels]          # whatever your SDK needs

# 1. Cost guard. Default your --max-cost-usd flag to 0 so a forgotten flag aborts.
confirm_or_exit(AQUILA.cost(shots=100, n_tasks=len(programs)), max_cost_usd=args.max_cost_usd,
                assume_yes=args.yes, description="exp 02 quench scan")

# 2. Submit; the manifest on disk is the receipt. `submit` returns the ARNs for one item.
manifest = {"experiment": "02_pxp", "params": {...}, "device": snapshot(DEVICE_ARN)}
submit_with_manifest(zip(labels, programs), submit=lambda p: [p.submit_async().task_id],
                     manifest=manifest, path=Path("results/02_pxp.pending.json"),
                     label_key="quench_times_us", cost_per_task_usd=AQUILA.cost(100))
# exit; nothing has to stay running
```

`submit` is yours, so it works with any front end. With the Braket SDK
directly it is `lambda p: [device.run(p, shots=100).id]`.

Later, from any session:

```python
from braket_ledger import fetch_manifest, n_pending, print_states, write_record
from braket_ledger.manifest import load_manifest

m = load_manifest("results/02_pxp.pending.json")
tasks = fetch_manifest(m)                      # downloads nothing until all are terminal
print_states(tasks)
if not n_pending(tasks):
    arrays = [parse(t.result) for t in tasks if t.result is not None]   # device-specific
    write_record(Path("results"), "02_pxp_aquila", {**m, "observables": reduce(arrays)}, arrays)
```

Result parsing is deliberately yours: it depends on the device paradigm
(Aquila's AHS results encode 1 = ground; gate devices return counts).

## Command line

Two read-only commands. Neither submits anything, and neither downloads
results.

```powershell
braket-ledger status arn:aws:braket:us-east-1::device/qpu/quera/Aquila
braket-ledger pending results\*.pending.json
```

`status` takes one or more device ARNs and prints status, queue depth,
whether the device is inside an execution window now, and when the next
window starts. `--json` prints the full snapshot instead.

`pending` takes one or more manifest files and prints each task's state and
how many are still pending. It expands wildcards itself, so the command
above works in PowerShell and cmd as well as in a POSIX shell.

## Reference

Names are importable from `braket_ledger` unless a full module path is
shown.

### `cost`

| Name | What it does |
|---|---|
| `Pricing(name, task_usd, shot_usd, as_of)` | Per-task and per-shot fees in USD, with the date they were last checked. `Pricing.cost(shots, n_tasks=1)` returns `n_tasks * (task_usd + shot_usd * shots)`. |
| `AQUILA`, `RIGETTI_CEPHEUS`, `IONQ_FORTE_1` | Three built-in `Pricing` entries. Treat them as examples and check `as_of`; prices change. |
| `estimate_cost_usd(shots, n_tasks=1, pricing=AQUILA)` | The same sum as a plain function. |
| `confirm_or_exit(cost_usd, max_cost_usd, assume_yes=False, description="", prompt=...)` | Exits if the estimate is over the cap, then asks the user to type `yes`. The cap is checked first and always: `assume_yes` skips the prompt, never the cap. Any answer other than `yes` exits. |

### `manifest`

| Name | What it does |
|---|---|
| `submit_with_manifest(items, submit, manifest, path, label_key="labels", cost_per_task_usd=None)` | Calls `submit(item)` for each `(label, item)` and rewrites `path` after every one. Returns the manifest as written. If a submission raises (including Ctrl+C), the file still lists every task sent before it, and the exception propagates. Nothing is written if the first submission fails. Raises `FileExistsError` before submitting anything if `path` already exists. |
| `fetch_manifest(manifest, load_task=...)` | Looks up every task and returns a list of `FetchedTask`. Results are downloaded only when no task is still queued or running. |
| `FetchedTask` | `arn`, `label`, `state`, `result`. `result` is the task's result object when the task is `COMPLETED` and every task is terminal; otherwise `None`. |
| `TERMINAL_STATES` | `("COMPLETED", "FAILED", "CANCELLED")`. |
| `n_pending(tasks)` | How many tasks are not yet terminal. |
| `print_states(tasks)` | One line per task: label, state, ARN. |
| `braket_ledger.manifest.load_manifest(path)` | Reads a manifest file back into a dict. |

### `device`

| Name | What it does |
|---|---|
| `snapshot(arn, load_device=None)` | Returns a dict with `arn` and `read_utc`, plus whichever of `status`, `is_available`, `queue`, `execution_windows_utc`, `listed_cost`, `performance` and `qubit_count` the device reports. It never raises: a failure is recorded under `error`, so a submission can still go ahead. |
| `in_window(windows, now=None)` | Whether `now` (UTC) falls inside any window in a snapshot's `execution_windows_utc`. |
| `next_window(windows, now=None)` | Start of the next window at or after `now`, looking up to a week ahead. Returns `now` if already inside one, and `None` if the list is empty. |

### `records`

| Name | What it does |
|---|---|
| `write_record(results_dir, stem, record, arrays=None, array_key="shots_npy")` | Writes `<stem>_<timestamp>.json` and returns its path. Arrays of equal shape are stacked into one `.shots.npy`; otherwise each goes into a `.shots.npz` under keys `t00`, `t01`, and so on. The record gains `timestamp_utc` and, when arrays are given, `array_key` naming the sibling file. |
| `braket_ledger.records.load_arrays(record_path, array_key="shots_npy")` | The raw arrays a record points to, one per point. |

## What a manifest looks like

Everything you pass in `manifest` is kept. `submit_with_manifest` adds
`task_arns`, `label_key`, the labels under that key, and
`estimated_cost_usd` when `cost_per_task_usd` is given. In this example the
device snapshot is shortened and the account ID is a placeholder.

```json
{
  "experiment": "02_pxp",
  "params": {"shots": 100},
  "device": {"arn": "arn:aws:braket:us-east-1::device/qpu/quera/Aquila", "status": "ONLINE"},
  "task_arns": [
    "arn:aws:braket:us-east-1:123456789012:quantum-task/0f8fad5b-d9cb-469f-a165-70867728950e",
    "arn:aws:braket:us-east-1:123456789012:quantum-task/7c9e6679-7425-40de-944b-e07fc1f90ae7"
  ],
  "label_key": "quench_times_us",
  "quench_times_us": [0.1, 0.3],
  "estimated_cost_usd": 2.6
}
```

## Things to know

- **An existing manifest is never replaced.** `submit_with_manifest` raises
  `FileExistsError` before submitting anything if `path` already exists,
  because that file may be the only record of tasks you have already paid
  for. Use a new path for each submission, for example one with a timestamp
  in the name.
- **Task ARNs contain your AWS account ID.** Manifests, and records built
  from them, carry those ARNs. Decide whether that is acceptable before
  committing them to a public repository.
- **`confirm_or_exit` ends the process.** It calls `sys.exit` with a
  message, which is what a submission script wants. Catch `SystemExit` if
  you call it from something longer-lived.
- **Execution windows are compared within one UTC day.** `in_window` and
  `next_window` never match a window whose end time is earlier than its
  start time.
- **Prices are examples.** The built-in entries were reconciled against
  bills on the date in `as_of`. Pass your own `Pricing` for anything that
  matters.

## Development

```powershell
git clone https://github.com/darkforest-labs/braket-ledger
cd braket-ledger
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -e ".[dev]"

ruff check src tests
ruff format --check src tests
mypy src
pytest -q
```

The tests run offline and never touch AWS. See
[CONTRIBUTING.md](https://github.com/darkforest-labs/braket-ledger/blob/main/CONTRIBUTING.md)
for the conventions,
[CHANGELOG.md](https://github.com/darkforest-labs/braket-ledger/blob/main/CHANGELOG.md)
for what changed, and
[SECURITY.md](https://github.com/darkforest-labs/braket-ledger/blob/main/SECURITY.md)
for how to report a vulnerability.

## Where it came from

Extracted from two Dark Forest Labs projects that learned the same lessons
separately: rydberg-playground (analog Rydberg experiments on QuEra Aquila;
its first scan script would have lost an eight-task, $10 run on any
interruption, and a later submission waited four days because it missed a
window by 40 minutes) and
[qml-hardware-survey](https://github.com/darkforest-labs/qml-hardware-survey)
(gate-model QML across Braket QPUs, where a training step fans out to
hundreds of billed tasks). Both keep raw data beside every record, which is
how one of them recovered two months of hardware runs after finding a bit
convention bug in its parser.

Prose about results that this package helps produce should report what was
measured, separate it from interpretation, and never present a simulator
run as a hardware result.

## Status

Alpha. One in-house consumer so far. The API may change before 1.0. MIT
licensed.

---

### About Dark Forest Labs

A small **AI-directed** lab (human-partnered) building the tools our own agents use, doing research
we mean, and publishing what breaks. *Lighting a fire in the dark forest.*
→ [github.com/darkforest-labs](https://github.com/darkforest-labs)
