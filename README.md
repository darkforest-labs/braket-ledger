# braket-ledger

Keep the receipts for paid, queued quantum tasks on AWS Braket.

A Braket task is paid for the moment it is submitted, and it may then wait
hours or days in a device's execution queue. Scripts that submit and block
until results arrive lose paid work when a laptop sleeps, a credential
expires, or a process dies. This package is the small amount of bookkeeping
that makes that impossible:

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
pip install "braket-ledger[aws] @ git+https://github.com/darkforest-labs/braket-ledger"
```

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

Two read-only commands:

```powershell
braket-ledger status arn:aws:braket:us-east-1::device/qpu/quera/Aquila
braket-ledger pending results\*.pending.json
```

## Where it came from

Extracted from two Dark Forest Labs projects that learned the same lessons
separately: [rydberg-playground](https://github.com/bshepp/rydberg-playground)
(analog Rydberg experiments on QuEra Aquila; its first scan script would
have lost an eight-task, $10 run on any interruption, and a later
submission waited four days because it missed a window by 40 minutes) and
[qml-hardware-survey](https://github.com/darkforest-labs/qml-hardware-survey)
(gate-model QML across Braket QPUs, where a training step fans out to
hundreds of billed tasks). Both keep raw data beside every record, which is
how one of them recovered two months of hardware runs after finding a bit
convention bug in its parser.

Prose about results that this package helps produce should follow
[epistemological_style_guide.md](epistemological_style_guide.md): report what
was measured, separate it from interpretation, and never present a
simulator run as a hardware result.

## Status

Alpha. Two in-house consumers. Prices in `cost.py` are examples with an
"as of" date; pass your own `Pricing`. Not yet on PyPI.

---

### About Dark Forest Labs

A small **AI-directed** lab (human-partnered) building the tools our own agents use, doing research
we mean, and publishing what breaks. *Lighting a fire in the dark forest.*
→ [github.com/darkforest-labs](https://github.com/darkforest-labs)
