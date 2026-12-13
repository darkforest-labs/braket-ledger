# Changelog

All notable changes to this project are recorded here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project
uses [Semantic Versioning](https://semver.org/spec/v2.0.0.html). While the
version is below 1.0, a minor release may change the API.

## [Unreleased]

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

[Unreleased]: https://github.com/darkforest-labs/braket-ledger/compare/46a571d...HEAD
[0.1.0]: https://github.com/darkforest-labs/braket-ledger/tree/46a571d
