# Contributing

This is a small package with two in-house consumers. Issues and pull
requests are welcome; for anything larger than a bug fix, open an issue
first so the change can be discussed before you write it.

## Setup

```powershell
git clone https://github.com/darkforest-labs/braket-ledger
cd braket-ledger
python -m venv .venv
.venv\Scripts\Activate.ps1      # on macOS or Linux: source .venv/bin/activate
pip install -e ".[dev]"
```

## Checks

CI runs these four commands on Python 3.10 to 3.13. Run them before you
push.

```powershell
ruff check src tests
ruff format --check src tests
mypy src
pytest -q
```

`ruff format src tests` fixes formatting. `ruff check --fix src tests` fixes
most lint findings.

## Conventions

These are what keep the package safe to depend on. A change that breaks one
needs a reason in the pull request.

- **No Braket SDK import at module level.** Import it inside the function
  that needs it, so the base package installs and imports with no
  dependencies.
- **Every AWS touchpoint is an injectable callable.** `submit`, `load_task`
  and `load_device` are parameters. New code that talks to AWS takes its
  loader the same way.
- **Tests run offline.** They use fakes for the injected callables. No test
  may need credentials, reach the network, or submit a task. CI has no AWS
  access and must stay that way.
- **Nothing here spends money.** The package wraps submission; it never
  submits on its own. The CLI is read-only.
- **A receipt is written before anything else can fail.** In
  `submit_with_manifest`, the manifest is rewritten after every submission.
  Keep that ordering.
- **Public functions are typed.** `mypy` runs with `disallow_untyped_defs`.
- **Result parsing stays with the caller.** It depends on the device
  paradigm, so it does not belong here.

## Changes that users will notice

Add a line to the `Unreleased` section of [CHANGELOG.md](CHANGELOG.md), and
update the README if the change touches anything it describes. The README's
reference tables are written by hand, so a changed signature needs a changed
row.

## Prices

The entries in `cost.py` are examples with an `as_of` date. If you update
one, update the date too, and say in the pull request where the figure came
from: the Braket pricing page or a bill.

## Reporting a security problem

Do not open a public issue. See [SECURITY.md](SECURITY.md).
