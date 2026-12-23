# Contributing

This is a small package with three in-house consumers so far. Issues and pull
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

CI runs these four commands on Python 3.10 to 3.14. Run them before you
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
- **Every AWS touchpoint is an injectable callable.** `submit`, `load_task`,
  `load_device` and `client` are parameters. New code that talks to AWS
  takes its loader the same way.
- **Tests run offline.** They use fakes for the injected callables. No test
  may need credentials, reach the network, or submit a task. CI has no AWS
  access and must stay that way.
- **Nothing here spends money or changes an account.** The package wraps
  submission; it never submits on its own. It reads AWS spending limits and
  never creates or changes one. The CLI is read-only.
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
from: the Braket pricing page or a bill. `braket-ledger status <arn> --json`
shows the per-shot price a device lists for itself under `listed_cost`,
which is a quick second source.

## Releasing

1. In `CHANGELOG.md`, move the `Unreleased` entries under a heading for the
   new version and update the links at the bottom of the file.
2. Set the same version in `pyproject.toml` and in
   `src/braket_ledger/__init__.py`.
3. Merge to `main` and wait for CI to pass.
4. Publish a GitHub release whose tag is `v` followed by the version, for
   example `v0.1.2`.

Publishing the release runs `.github/workflows/publish.yml`. It builds the
tagged commit, tests the built wheel, and uploads to PyPI through Trusted
Publishing. It stops before the upload if the tag and the package version
differ. A version on PyPI can never be replaced, so a bad release is fixed
with a new version.

## Reporting a security problem

Do not open a public issue. See [SECURITY.md](SECURITY.md).
