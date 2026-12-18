"""
braket-ledger: keep the receipts for paid, queued quantum tasks.

A Braket task is paid for once it is submitted and may wait hours or days in
a device's queue. This package makes the bookkeeping around that safe:

- `cost`: estimate and confirm before anything is sent; a missing cap aborts.
- `manifest`: write every task ARN to disk right after submission, then
  collect results in a separate step that refuses to build a record until
  every task has reached a terminal state.
- `device`: a free, read-only snapshot of a device (status, queue, execution
  windows, published performance figures) to store beside each submission.
- `records`: timestamped JSON records with raw arrays saved next to them.

Nothing here imports the Braket SDK at module level. The AWS touchpoints are
small injectable callables, so every function is testable offline.
"""

from __future__ import annotations

from .cost import AQUILA, IONQ_FORTE_1, RIGETTI_CEPHEUS, Pricing, confirm_or_exit, estimate_cost_usd
from .device import in_window, next_window, snapshot
from .manifest import (
    TERMINAL_STATES,
    FetchedTask,
    fetch_manifest,
    n_pending,
    print_states,
    submit_with_manifest,
)
from .records import write_record

__version__ = "0.1.2"
__all__ = [
    "AQUILA",
    "IONQ_FORTE_1",
    "RIGETTI_CEPHEUS",
    "TERMINAL_STATES",
    "FetchedTask",
    "Pricing",
    "confirm_or_exit",
    "estimate_cost_usd",
    "fetch_manifest",
    "in_window",
    "n_pending",
    "next_window",
    "print_states",
    "snapshot",
    "submit_with_manifest",
    "write_record",
]
