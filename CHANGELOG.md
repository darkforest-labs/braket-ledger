# Changelog

All notable changes to this project are recorded here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project
uses [Semantic Versioning](https://semver.org/spec/v2.0.0.html). While the
version is below 1.0, a minor release may change the API.

## [Unreleased]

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

[Unreleased]: https://github.com/darkforest-labs/braket-ledger/compare/v0.1.2...HEAD
[0.1.2]: https://github.com/darkforest-labs/braket-ledger/compare/v0.1.1...v0.1.2
[0.1.1]: https://github.com/darkforest-labs/braket-ledger/compare/46a571d...v0.1.1
[0.1.0]: https://github.com/darkforest-labs/braket-ledger/tree/46a571d
