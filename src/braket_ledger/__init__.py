"""
braket-ledger: keep the receipts for paid, queued quantum tasks.

A Braket task is committed once it is submitted: unless it fails or is
cancelled it will run and be billed, and it may first wait hours or days in
a device's queue. AWS keeps the task and its results. Nothing on AWS knows
which point of which experiment a task was for. This package keeps that
record, and puts the cost in front of you before anything is sent:

- `cost`: estimate and confirm before anything is sent; a missing cap aborts.
- `limits`: read the spending limit AWS itself holds for a device, the one
  check that binds every script on the account.
- `manifest`: write every task ARN to disk right after submission, then
  collect results in a separate step that refuses to build a record until
  every task has reached a terminal state.
- `device`: a free, read-only snapshot of a device (status, queue, execution
  windows, listed price, calibration figures) to store beside each submission.
- `records`: timestamped JSON records with raw arrays saved next to them.

Nothing here imports the Braket SDK at module level. The AWS touchpoints are
small injectable callables, so every function is testable offline.
"""

from __future__ import annotations

from .cost import (
    AQT_IBEX_Q1,
    AQUILA,
    IONQ_FORTE_1,
    IONQ_FORTE_ENTERPRISE_1,
    IQM_EMERALD,
    IQM_GARNET,
    RIGETTI_CEPHEUS,
    Pricing,
    confirm_or_exit,
    estimate_cost_usd,
)
from .device import describe_device, in_window, next_window, snapshot, window_closes
from .limits import describe_limits, spending_limits
from .manifest import (
    TERMINAL_STATES,
    FetchedTask,
    OpenManifest,
    fetch_manifest,
    mask_account,
    n_pending,
    open_manifest,
    print_states,
    submit_with_manifest,
)
from .provenance import content_hash, provenance
from .records import write_record

__version__ = "0.2.0"
__all__ = [
    "AQT_IBEX_Q1",
    "AQUILA",
    "IONQ_FORTE_1",
    "IONQ_FORTE_ENTERPRISE_1",
    "IQM_EMERALD",
    "IQM_GARNET",
    "RIGETTI_CEPHEUS",
    "TERMINAL_STATES",
    "FetchedTask",
    "OpenManifest",
    "Pricing",
    "confirm_or_exit",
    "content_hash",
    "describe_device",
    "describe_limits",
    "estimate_cost_usd",
    "fetch_manifest",
    "in_window",
    "mask_account",
    "n_pending",
    "next_window",
    "open_manifest",
    "print_states",
    "provenance",
    "snapshot",
    "spending_limits",
    "submit_with_manifest",
    "window_closes",
    "write_record",
]
