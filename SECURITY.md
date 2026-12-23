# Security

## Reporting a vulnerability

Report it privately through GitHub: open the repository's
[Security tab](https://github.com/darkforest-labs/braket-ledger/security)
and choose **Report a vulnerability**. Please do not open a public issue
for a security problem.

This is a small project, so allow some time for a reply. Fixes are made on
`main`; there are no maintained release branches.

## What this package handles

- **No credentials.** The package never reads, stores, logs or transmits
  AWS credentials. Calls to AWS go through the Braket SDK, which uses your
  normal credential chain.
- **No network access of its own.** The only network calls are the ones the
  Braket SDK makes when you call `snapshot`, `fetch_manifest` with its
  default loader, or the CLI.
- **Files it writes.** Manifests and records are plain JSON, with NumPy
  arrays beside them, at paths you choose.

## What to keep in mind when you use it

- **Task ARNs contain your AWS account ID.** Every manifest, and every
  record built from one, carries those ARNs. An account ID is not a
  credential, but check that you are content to publish it before you
  commit manifests or records to a public repository. What the package
  prints has the account number masked, except when a task exists and its
  manifest could not be written: then the ARN is printed in full, because
  the screen is the only record of it.
- **Records are loaded with NumPy.** `load_arrays` reads `.npy` and `.npz`
  files with NumPy's default settings, which refuse pickled objects. Treat
  record files from someone else as untrusted data all the same.
- **The cost guard is a check, not a control.** `confirm_or_exit` stops a
  script that calls it. It does not limit what your AWS account can spend.
  Use AWS Budgets or service quotas for a hard limit.
