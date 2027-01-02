# braket-ledger

[![ci](https://github.com/darkforest-labs/braket-ledger/actions/workflows/ci.yml/badge.svg)](https://github.com/darkforest-labs/braket-ledger/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/braket-ledger.svg)](https://pypi.org/project/braket-ledger/)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](https://github.com/darkforest-labs/braket-ledger/blob/main/LICENSE)
![Python 3.10 to 3.14](https://img.shields.io/badge/python-3.10%20to%203.14-blue.svg)

Keep the receipts for paid, queued quantum tasks on AWS Braket.

A Braket task is committed the moment it is submitted: unless it fails or
is cancelled it will run and be billed, and it may first wait hours or days
in a device's queue. AWS keeps the task and its results. It does not keep
what the task was for. A script that submits and then blocks until results
arrive loses that when a laptop sleeps, a credential expires, or a process
dies: the tasks still run and still cost money, but nothing says which task
was which point of which experiment. This package is the small amount of
bookkeeping that prevents that, and it puts the cost, the queue and the
execution window in front of you before anything is sent:

| Module | What it does |
|---|---|
| `cost` | Estimate a run's cost and confirm it against a cap *before* anything is sent. A missing cap aborts. The same prompt can show the queue, the execution window and AWS's own spending limit. |
| `limits` | Read the spending limit AWS holds for a device. AWS checks it on every task, so it is the one limit a script cannot get around. |
| `manifest` | Submit tasks one at a time, rewriting a JSON manifest with every task ARN after each submission. Fetch later, for free, and only once every task has reached a terminal state. |
| `device` | A free, read-only snapshot of a device: status, queue depth, execution windows, listed price, and the calibration figures it publishes, to store beside each submission. Helpers to ask "is the window open, when does it close, and when is the next one?" |
| `provenance` | The git commit and package versions a submission came from, recorded in the manifest. |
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

Python 3.10 or later; the tests run on 3.10 to 3.14. The base package has
no dependencies; the extras add what each part needs:

| Extra | Adds | Needed for |
|---|---|---|
| `aws` | `amazon-braket-sdk` | `snapshot`, `spending_limits`, `fetch_manifest` with its default loader, and both CLI commands |
| `arrays` | `numpy` | passing arrays to `write_record`, and `load_arrays` |
| `dev` | `numpy`, `pytest`, `ruff`, `mypy` | working on this package |

The package never reads, stores or prints AWS credentials. Anything that
talks to AWS goes through the Braket SDK, which uses your normal credential
chain (environment, profile, SSO).

## The pattern

```python
from pathlib import Path
from braket_ledger import (AQUILA, confirm_or_exit, content_hash, snapshot,
                           spending_limits, submit_with_manifest)

labels = [0.1, 0.3, 0.5]                      # one task per scan point
programs = [build(t) for t in labels]          # whatever your SDK needs

# 1. Look before paying. Both calls are free and change nothing.
device = snapshot(DEVICE_ARN)
limits = spending_limits(DEVICE_ARN)

# 2. Cost guard. Default your --max-cost-usd flag to 0 so a forgotten flag aborts.
confirm_or_exit(AQUILA.cost(shots=100, n_tasks=len(programs)), max_cost_usd=args.max_cost_usd,
                assume_yes=args.yes, description="exp 02 quench scan",
                device=device, spending_limits=limits, pricing=AQUILA)

# 3. Submit; the manifest on disk is the receipt. `submit` returns the ARNs for one item.
manifest = {"experiment": "02_pxp", "params": {...}, "device": device}
submit_with_manifest(zip(labels, programs), submit=lambda p: [p.submit_async().task_id],
                     manifest=manifest, path=Path("results/02_pxp.pending.json"),
                     label_key="quench_times_us", cost_per_task_usd=AQUILA.cost(100),
                     describe=lambda p: content_hash(as_text(p)))
# exit; nothing has to stay running
```

Step 2 prints what you are about to agree to, then asks:

```text
Paid submission: exp 02 quench scan
  estimated cost : $3.9000 (upper bound)
  cost cap       : $5.0000
  device         : ONLINE, queue 0 normal, 0 priority
  window         : open, closes Sat 2026-12-19 23:59 UTC (in 2h50m)
  AWS limit      : none set for this device, so nothing on AWS's side stops a larger spend

Type 'yes' to submit:
```

`submit` is yours, so it works with any front end. With the Braket SDK
directly it is `lambda p: [device.run(p, shots=100).id]`.

`describe` is yours too, and optional. Whatever it returns for an item is
stored in the manifest beside that item's tasks: return the program's text
to keep all of it, or `content_hash` of the text to keep a fingerprint. AWS
does not hand a task's program back, so this is the only record of what was
sent. `as_text` above stands for whatever text form your programs have: for
a Braket circuit, `circuit.to_ir(IRType.OPENQASM).source`; for an analog
program, `program.to_ir().json()`.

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

### When something else submits

`submit_with_manifest` has to make each submission itself. Sometimes it
cannot: the PennyLane plugin and the Qiskit provider submit inside their own
calls, and a call that waits for the result returns hours later, long after
a receipt was needed. For that, open the manifest first and record each task
as it is created:

```python
from braket.tracking import Tracker
from braket_ledger import open_manifest

receipt = open_manifest({"experiment": "parity on Garnet", "device": device},
                        Path("results/garnet.pending.json"))   # written now, with no tasks yet

class Receipts(Tracker):                      # the SDK reports every task it creates
    def receive_event(self, event):
        try:
            receipt.record(event.arn, label="test split")
        except Exception as exc:              # a receipt problem must not end the wait
            print(f"ledger: {exc}")
        super().receive_event(event)

with Receipts():
    predictions = circuit(inputs)             # the plugin submits here and waits
```

The file exists before anything is sent, and each task is in it the moment
the SDK has an ARN for it. If the process dies during the wait, the task
still runs and is still billed, and `fetch_manifest` collects it later.
`record` skips an ARN it already has, so it is safe to call on every event.

## Command line

Two read-only commands. Neither submits anything, and neither downloads
results.

```powershell
braket-ledger status arn:aws:braket:us-east-1::device/qpu/quera/Aquila
braket-ledger pending results\*.pending.json
```

`status` takes one or more device ARNs. For each it prints the status and
queue depth, when the open execution window closes or when the next one
opens, and the spending limit AWS holds for the device, or that none is
set. `--json` prints the snapshot and the limits as JSON instead; add
`--calibration` to include the device's calibration figures, which can run
to hundreds of kilobytes.

`pending` takes one or more manifest files and prints each task's state and
how many are still pending. It expands wildcards itself, so the command
above works in PowerShell and cmd as well as in a POSIX shell. Each task's
ARN is printed with the AWS account number masked; `--show-account` prints
it in full.

## Set an AWS spending limit

The cap in `confirm_or_exit` is a number your own script passes in. It
catches a slip. It cannot stop a second terminal, another script, or an AI
agent that passes a bigger number. AWS can: since November 2025 Braket holds
an optional spending limit for each device. AWS checks it every time a task
is created, counts tasks still waiting in the queue, and rejects a task that
would take the total past the limit.

This package reads that limit, shows it in the prompt, and says so when
there is none. It never creates or changes one, because that is a decision
about your account. To set one yourself:

```powershell
aws braket create-spending-limit --region us-east-1 `
    --device-arn arn:aws:braket:us-east-1::device/qpu/quera/Aquila `
    --spending-limit 50
```

A limit belongs to one device in one region, so use the region in the
device's ARN. `aws braket create-spending-limit help` describes
`--time-period`, which makes a limit cover a set period. AWS says simulators
do not support spending limits, and its guide says a limit does not cover
notebooks, the instance time of hybrid jobs, or reservations.

If an agent or a scheduled job submits for you, give it credentials that
may not call `braket:CreateSpendingLimit`, `braket:UpdateSpendingLimit` or
`braket:DeleteSpendingLimit`. Then the limit stays yours to set.

## Reference

Names are importable from `braket_ledger` unless a full module path is
shown.

### `cost`

| Name | What it does |
|---|---|
| `Pricing(name, task_usd, shot_usd, as_of, mitigated_min_shots=None)` | Per-task and per-shot fees in USD, with the date they were last checked. |
| `Pricing.cost(shots, n_tasks=1, error_mitigation=False)` | `n_tasks * (task_usd + shot_usd * shots)`: separate tasks of `shots` shots each. With `error_mitigation=True` it raises `ValueError` when `shots` is under `mitigated_min_shots`, because AWS fails such a task instead of running it. |
| `Pricing.program_set_cost(shots, n_programs)` | The cost of `n_programs` programs of `shots` shots each, sent as program sets. A program set is one task holding up to 100 programs, so it pays one task fee where separate tasks would pay one each. Gate-model devices only. |
| `Pricing.listed_price_warning(snapshot)` | A sentence if the snapshot lists a per-shot price other than `shot_usd`; `None` if they agree or the snapshot lists none. |
| `AQUILA`, `RIGETTI_CEPHEUS`, `IONQ_FORTE_1`, `IONQ_FORTE_ENTERPRISE_1`, `IQM_GARNET`, `IQM_EMERALD`, `AQT_IBEX_Q1` | Built-in `Pricing` entries for the seven QPUs on Braket on the date in `as_of`. Treat them as examples; prices change. The two IonQ entries carry the 2,500-shot minimum for error mitigation. |
| `estimate_cost_usd(shots, n_tasks=1, pricing=AQUILA)` | `pricing.cost(shots, n_tasks)` as a plain function. |
| `confirm_or_exit(cost_usd, max_cost_usd, assume_yes=False, description="", prompt=..., device=None, spending_limits=None, pricing=None)` | Exits if the estimate is over the cap, prints what is being agreed to, then asks the user to type `yes`. The cap is checked first and always: `assume_yes` skips the question, never the cap. Any answer other than `yes` exits. `device` (a snapshot) adds the queue and the window; `spending_limits` (the result of the function below) adds AWS's limit; `pricing`, with `device`, warns when the device lists a different per-shot price. Those three only inform. |

### `limits`

| Name | What it does |
|---|---|
| `spending_limits(device_arn, client=None)` | Returns a dict with `device_arn`, `read_utc` and `limits`: one entry for each limit AWS holds for the device, with `limit_usd`, `spent_usd`, `queued_usd`, `remaining_usd`, `period_start_utc` and `period_end_utc`. An empty list means no limit is set. Free, and it changes nothing. It never raises: a failure is recorded under `error`. `client` is a boto3 Braket client; the default is one for the device's region. |
| `describe_limits(found, cost_usd=None, now=None)` | What `spending_limits` found, as the lines the prompt prints. With `cost_usd` it adds a warning when the estimate is more than what is left. |

### `manifest`

| Name | What it does |
|---|---|
| `submit_with_manifest(items, submit, manifest, path, label_key="labels", cost_per_task_usd=None, describe=None, provenance=True)` | Calls `submit(item)` for each `(label, item)` and rewrites `path` after every one. Returns the manifest as written. If a submission raises (including Ctrl+C), the file still lists every task sent before it, and the exception propagates. Nothing is written if the first submission fails. `describe(item)` is called before each submission and its result is stored under `programs`. Prints one line per item, with the account number in its ARNs masked. Raises `FileExistsError` before submitting anything if `path` already exists, and `TypeError` before submitting an item whose label or description cannot be written as JSON. |
| `open_manifest(manifest, path, label_key="labels", cost_per_task_usd=None, provenance=True)` | For tasks that something else submits. Writes `path` straight away, with no tasks yet, and returns an `OpenManifest`. Raises `FileExistsError` if `path` already exists and `TypeError` if the manifest cannot be written as JSON; neither leaves a file behind. |
| `OpenManifest.record(arns, label=None, described=None)` | Adds one ARN or several and rewrites the file before returning. Skips an ARN already recorded. Safe to call from several threads. A label or description that JSON cannot hold is stored as its `repr`, because the task already exists. Prints how many tasks were recorded, not their ARNs. If the file cannot be written it prints the ARNs and raises. `.manifest` is what the file holds and `.path` is where it is. |
| `fetch_manifest(manifest, load_task=...)` | Looks up every task and returns a list of `FetchedTask`. Results are downloaded only when no task is still queued or running. |
| `FetchedTask` | `arn`, `label`, `state`, `result`. `result` is the task's result object when the task is `COMPLETED` and every task is terminal; otherwise `None`. |
| `TERMINAL_STATES` | `("COMPLETED", "FAILED", "CANCELLED")`. |
| `n_pending(tasks)` | How many tasks are not yet terminal. |
| `print_states(tasks, show_account=False)` | One line per task: label, state, ARN. The account number in the ARN is masked unless `show_account` is true. |
| `mask_account(text)` | `text` with the account number in every AWS ARN replaced by `XXXXXXXXXXXX`. For lines of your own that print a task ARN. A device ARN, and a twelve-digit number that is not in an ARN, are left alone. |
| `braket_ledger.manifest.load_manifest(path)` | Reads a manifest file back into a dict. |

### `device`

| Name | What it does |
|---|---|
| `snapshot(arn, load_device=None, calibration=True)` | Returns a dict with `arn` and `read_utc`, plus whichever of `status`, `is_available`, `queue`, `execution_windows_utc`, `listed_cost`, `shots_range`, `properties_updated_utc`, `qubit_count`, `performance` and `calibration` the device reports. `performance` is what QuEra's analog device publishes; `calibration` holds the `standardized` and `provider` sections a gate-model device publishes. It never raises: a failure is recorded under `error`, so a submission can still go ahead. |
| `in_window(windows, now=None)` | Whether `now` falls inside any window in a snapshot's `execution_windows_utc`. |
| `next_window(windows, now=None)` | Start of the next window at or after `now`, looking up to a week ahead. Returns `now` if already inside one, and `None` if the list is empty. |
| `window_closes(windows, now=None)` | The last second of the window that is open at `now`. Windows that follow one another without a gap count as one. `None` if no window is open, or if the device stays open all week. |
| `describe_device(snapshot, now=None)` | A snapshot as the lines the prompt prints: status, queue, and when the window closes or next opens. |

### `provenance`

| Name | What it does |
|---|---|
| `provenance(repo=None, packages=...)` | Returns a dict with `python`, `packages` (the versions of the quantum packages that are installed) and `git` (`commit`, and `dirty`: whether a tracked file has uncommitted changes). `repo` is any directory inside the repository; the default is the current directory. It never raises: outside a repository the reason is recorded under `git_error`. |
| `content_hash(content)` | `sha256:` followed by the hex digest of a string or bytes. |

### `records`

| Name | What it does |
|---|---|
| `write_record(results_dir, stem, record, arrays=None, array_key="shots_npy")` | Writes `<stem>_<timestamp>.json` and returns its path. An existing record is never replaced: if the name is taken, `-2`, `-3` and so on is added. Arrays of equal shape, with two or more dimensions, are stacked into one `.shots.npy`; otherwise each goes into a `.shots.npz` under keys `t00`, `t01`, and so on. The record gains `timestamp_utc` and, when arrays are given, `array_key` naming the sibling file. |
| `braket_ledger.records.load_arrays(record_path, array_key="shots_npy")` | The raw arrays a record points to, one per point. |

## What a manifest looks like

Everything you pass in `manifest` is kept. `submit_with_manifest` and
`open_manifest` add `manifest_version`, `provenance`, `task_arns`,
`label_key`, the labels under that key, `programs` when a description is
given, and `estimated_cost_usd` when `cost_per_task_usd` is given. The
labels, the ARNs and the programs line up: the third entry of each belongs
to the third task. In this example the device snapshot, the package list and
the hashes are shortened, and the account ID is a placeholder.

```json
{
  "experiment": "02_pxp",
  "params": {"shots": 100},
  "device": {"arn": "arn:aws:braket:us-east-1::device/qpu/quera/Aquila", "status": "ONLINE"},
  "manifest_version": 2,
  "provenance": {
    "python": "3.13.1",
    "packages": {"braket-ledger": "0.2.0", "amazon-braket-sdk": "1.127.3"},
    "git": {"commit": "d62f8c9a1b0e4c7f9a3d5e6b8c0f2a4d6e8b0c1d", "dirty": false}
  },
  "task_arns": [
    "arn:aws:braket:us-east-1:123456789012:quantum-task/0f8fad5b-d9cb-469f-a165-70867728950e",
    "arn:aws:braket:us-east-1:123456789012:quantum-task/7c9e6679-7425-40de-944b-e07fc1f90ae7"
  ],
  "label_key": "quench_times_us",
  "quench_times_us": [0.1, 0.3],
  "programs": ["sha256:ba7816bf...", "sha256:cb8379ac..."],
  "estimated_cost_usd": 2.6
}
```

Manifests written before version 0.2.0 have no `manifest_version`,
`provenance` or `programs`. Everything else is the same, and
`fetch_manifest` reads both.

## Things to know

- **An existing manifest is never replaced.** `submit_with_manifest` and
  `open_manifest` raise `FileExistsError` before anything is sent if `path`
  already exists,
  because that file may be the only record of tasks you have already paid
  for. Use a new path for each submission, for example one with a timestamp
  in the name.
- **Task ARNs contain your AWS account ID.** Manifests, and records built
  from them, carry those ARNs. Decide whether that is acceptable before
  committing them to a public repository. What the package prints is
  different: there the account number is masked, as in
  `arn:aws:braket:us-east-1:XXXXXXXXXXXX:quantum-task/0f8fad5b-...`, because
  a run's output is often kept or pasted somewhere. There is one exception.
  If a task exists and its manifest cannot be written, the ARN is printed in
  full, because the screen is then the only record of it.
- **`confirm_or_exit` ends the process.** It calls `sys.exit` with a
  message, which is what a submission script wants. Catch `SystemExit` if
  you call it from something longer-lived.
- **The estimate is an upper bound, for on-demand tasks only.** A task that
  fails or is cancelled costs less than its estimate; AWS's own cost tracker
  counts such a task as zero. Three things are not modelled at all:
  reservations, which bill by the hour in place of task and shot fees;
  simulators, which bill by the minute; and the instance time of a hybrid
  job.
- **Prices are examples.** The built-in entries were read from the Braket
  pricing page on the date in `as_of` and checked that day against the
  per-shot price each device lists. Three of them (Aquila, Cepheus and
  Forte-1) have also been reconciled against bills. Pass your own `Pricing`
  for anything that matters, and pass `pricing` and `device` to
  `confirm_or_exit` to be warned when the two disagree.
- **Windows come from the device and are in UTC.** A device that is not
  `ONLINE` is never reported as open, whatever its schedule says. The prompt
  shows the queue depth and makes no guess at how long the queue will take.
- **A gate-model device's calibration can be large.** On 2026-12-19 the
  snapshot of Rigetti Cepheus-1-108Q was about 250 KB, nearly all of it
  calibration, and a manifest that holds it is rewritten after every
  submission. That is the price of keeping figures AWS does not keep. Pass
  `calibration=False` to `snapshot` to leave them out.
- **Provenance is read from the current directory.** `submit_with_manifest`
  runs `git` there to record the commit and whether tracked files have
  uncommitted changes. It reads no user name, host name, path or remote URL.
  Pass `provenance=False` to skip it.
- **Unattended runs still leave a trail.** `assume_yes=True` skips the
  question, never the cap, and what was approved is printed either way, so
  it is in the log. The cap is only as good as whoever passes it; see
  [Set an AWS spending limit](#set-an-aws-spending-limit).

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

Alpha. Three in-house consumers so far. The API may change before 1.0. MIT
licensed.

---

### About Dark Forest Labs

A small **AI-directed** lab (human-partnered) building the tools our own agents use, doing research
we mean, and publishing what breaks. *Lighting a fire in the dark forest.*
→ [github.com/darkforest-labs](https://github.com/darkforest-labs)
