# Changelog

All notable changes to this project are recorded here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project
uses [Semantic Versioning](https://semver.org/spec/v2.0.0.html). While the
version is below 1.0, a minor release may change the API.

## [Unreleased]

### Fixed

- `confirm_or_exit` aborts when the estimate or the cap is NaN. Before, a
  NaN on either side passed the cap, and with `assume_yes` nothing else
  stopped the submission. A negative estimate, from a task count or shot
  count below zero, aborts too.
- `load_arrays` returns more than 100 arrays of uneven shape in the order
  they were written. Before, `t100` came ahead of `t11`. The files were
  always right, so records already written now read back correctly.
- One-dimensional arrays read back one per point. Before, equal-length ones
  came back as a single two-dimensional array. New records keep them in a
  `.shots.npz`; a record already written still reads back as one array,
  with one row per point.

## [0.2.1] - 2026-12-22

### Added

- `mask_account(text)` replaces the account number in every AWS ARN in
  `text` with `XXXXXXXXXXXX`, for lines of your own that print a task ARN.
- `print_states(tasks, show_account=True)` and
  `braket-ledger pending --show-account` print task ARNs in full.

### Changed

- Task ARNs are printed with the AWS account number masked, as in
  `arn:aws:braket:us-east-1:XXXXXXXXXXXX:quantum-task/0f8fad5b-...`. This
  covers `print_states`, `braket-ledger pending`, and the line
  `submit_with_manifest` prints for each item. Manifests and return values
  still hold every ARN in full. When a task exists and its manifest cannot
  be written, the ARN is still printed in full, because the screen is then
  the only record of it.
- The package installs on Python 3.14 and later: `requires-python` no
  longer has an upper limit. CI tests Python 3.10 to 3.14.

## [0.2.0] - 2026-12-21

Prices, device listings and the spending-limit API were checked against AWS
on 2026-12-19. Two paid tasks on IQM Garnet were recorded through
`open_manifest` on 2026-12-21, before this release.

### Added

- `limits`: `spending_limits` reads the spending limit AWS itself holds for
  a device, and `describe_limits` turns it into lines for the prompt. The
  package only reads limits; the README shows how to set one.
- `confirm_or_exit` takes `device`, `spending_limits` and `pricing`. With
  them the prompt shows the queue, when the execution window closes or next
  opens, AWS's limit or the lack of one, and a warning when the device lists
  a different per-shot price from the one the estimate used.
- `window_closes` and `describe_device`.
- `snapshot` records `calibration` (the `standardized` and `provider`
  sections a gate-model device publishes), `shots_range` and
  `properties_updated_utc`. It used to record error figures for QuEra Aquila
  only. `calibration=False` leaves the calibration out.
- `Pricing.program_set_cost`, for programs sent as program sets, which pay
  one task fee for up to 100 programs.
- `Pricing.cost(..., error_mitigation=True)` raises `ValueError` under the
  device's minimum shot count for error mitigation, which is 2,500 on IonQ.
- Price entries for IonQ Forte-Enterprise-1, IQM Garnet, IQM Emerald and AQT
  IBEX-Q1.
- `provenance`, which records the git commit, a dirty flag and package
  versions, and `content_hash`.
- `submit_with_manifest` records `manifest_version` and `provenance`, and
  takes `describe` to store each program, or a hash of it, beside its tasks.
- `braket-ledger status` prints when the window closes or next opens, and
  AWS's spending limit. `--calibration` adds calibration to `--json`.
- `open_manifest`, for tasks that something else submits: the PennyLane
  plugin, a Qiskit provider, or any call that returns only once the result
  is back. It writes the manifest before anything is sent, and
  `.record(arn)` adds each task as it is created. The README shows how to
  call it from a Braket SDK tracker.

### Changed

- `confirm_or_exit` prints what is being agreed to when `assume_yes` is true
  as well, so an unattended run leaves it in its log. The estimate is
  labelled an upper bound.
- `in_window` and `next_window` treat a window whose end is earlier than its
  start as running into the next day, as the Braket SDK does, count the last
  listed second as inside the window, and convert a `now` given in another
  time zone to UTC.
- `braket-ledger status` has a new layout. `--json` gains a
  `spending_limits` entry and leaves calibration out unless `--calibration`
  is given.
- `submit_with_manifest` swaps the manifest file in one step on every
  rewrite, so an interrupted write cannot damage the receipt already on
  disk. If the swap is refused, as Windows does while another program has
  the file open, it writes in place as before.
- `write_record` never replaces an existing record. Two records with the
  same name and timestamp used to share one file; the second now gets `-2`
  added to its name.
- The built-in prices carry `as_of` 2026-12-19. None of the figures changed.
- README and docstrings no longer say a task is paid for at submission or
  that an interrupted script loses paid work. A task is committed at
  submission, AWS keeps it and its results, and what an interrupted script
  loses is the link between each task and what it was for.

### Fixed

- `submit_with_manifest` checks that the manifest and each label can be
  written as JSON before it submits. A label that could not be written used
  to raise after its task had been sent, leaving a task with no receipt.
- If the manifest cannot be written after a submission, the ARNs of the
  tasks just sent are printed before the error propagates.

## [0.1.2] - 2026-12-17

The first release on PyPI. The package's code is unchanged from 0.1.1.

### Added

- The package is on PyPI: `pip install "braket-ledger[aws]"`.
- A `publish` workflow. Publishing a GitHub release builds the tagged
  commit, tests the built wheel, and uploads it through PyPI Trusted
  Publishing, so no PyPI token is stored in the repository.
- CONTRIBUTING: the steps for making a release.

### Changed

- README: the install command uses PyPI, and the links to other files in
  the repository are absolute, so they work on the PyPI page.
- `pyproject.toml` gives the license as the SPDX expression `MIT`, and the
  build needs setuptools 77 or later. setuptools stops accepting the older
  table form on 2027-02-18.

## [0.1.1] - 2026-12-13

### Changed

- `submit_with_manifest` raises `FileExistsError` before submitting anything
  if `path` already exists. It used to replace the file, which lost the ARNs
  of tasks that were already paid for. Code that reused one path on purpose
  must now choose a new path or remove the old file first.

### Fixed

- `braket-ledger pending` expands wildcards itself. PowerShell and cmd pass
  `results\*.pending.json` through unexpanded, so the command in the README
  failed there with `OSError: Invalid argument`. A pattern that matches no
  file now exits with a one-line message.

### Added

- `CHANGELOG.md`, `CONTRIBUTING.md`, `SECURITY.md` and a Dependabot
  configuration.
- README: an API reference, the manifest file format, the install extras,
  and a list of behaviours worth knowing before relying on the package.

## [0.1.0] - 2026-10-03

First version, extracted from two in-house projects.

### Added

- `cost`: `Pricing`, three example price entries, `estimate_cost_usd`, and
  `confirm_or_exit`, which checks a cost cap before asking for confirmation.
- `manifest`: `submit_with_manifest`, which rewrites a JSON manifest after
  every submission, and `fetch_manifest`, which returns results only once
  every task is terminal. `n_pending` and `print_states` accept any object
  with `arn`, `label` and `state`.
- `device`: `snapshot`, a read-only record of a device's status, queue,
  execution windows, listed price and published performance figures, with
  `in_window` and `next_window`.
- `records`: `write_record` and `load_arrays`, for JSON records with the raw
  arrays saved beside them.
- The `braket-ledger` command with `status` and `pending`.
- `py.typed`, so consumers can type-check against the package.

[Unreleased]: https://github.com/darkforest-labs/braket-ledger/compare/v0.2.1...HEAD
[0.2.1]: https://github.com/darkforest-labs/braket-ledger/compare/v0.2.0...v0.2.1
[0.2.0]: https://github.com/darkforest-labs/braket-ledger/compare/v0.1.2...v0.2.0
[0.1.2]: https://github.com/darkforest-labs/braket-ledger/compare/v0.1.1...v0.1.2
[0.1.1]: https://github.com/darkforest-labs/braket-ledger/compare/46a571d...v0.1.1
[0.1.0]: https://github.com/darkforest-labs/braket-ledger/tree/46a571d
