"""
Cost guard. Every paid submission goes through `confirm_or_exit` first.

Braket QPUs bill a per-task fee plus a per-shot fee; cloud simulators bill
per minute with a minimum. Prices change, so `Pricing` carries an "as of"
date and callers are expected to pass their own rather than trust a table.
The three built-in entries are the ones the authors have reconciled against
a bill.
"""

from __future__ import annotations

import sys
from dataclasses import dataclass


@dataclass(frozen=True)
class Pricing:
    """Per-task and per-shot fees in USD, and when they were last checked."""

    name: str
    task_usd: float
    shot_usd: float
    as_of: str  # ISO date the figures were read from the Braket pricing page or a bill

    def cost(self, shots: int, n_tasks: int = 1) -> float:
        return n_tasks * (self.task_usd + self.shot_usd * shots)


# Reconciled against bills by the authors' projects. Treat as examples.
AQUILA = Pricing("QuEra Aquila", 0.30, 0.01, "2026-10-03")
RIGETTI_CEPHEUS = Pricing("Rigetti Cepheus-1-108Q", 0.30, 0.000425, "2026-10-03")
IONQ_FORTE_1 = Pricing("IonQ Forte-1", 0.30, 0.08, "2026-10-03")


def estimate_cost_usd(shots: int, n_tasks: int = 1, pricing: Pricing = AQUILA) -> float:
    return pricing.cost(shots, n_tasks)


def confirm_or_exit(
    cost_usd: float,
    max_cost_usd: float,
    assume_yes: bool = False,
    description: str = "",
    prompt: str = "Type 'yes' to submit: ",
) -> None:
    """Abort unless the estimate is under the cap and the user agrees.

    The cap is checked first and always: `assume_yes` skips the prompt, never
    the cap. Callers should default `max_cost_usd` to 0 so that a forgotten
    flag aborts rather than spends.
    """
    if cost_usd > max_cost_usd:
        sys.exit(
            f"Estimated cost ${cost_usd:.4f} exceeds the cap of ${max_cost_usd:.4f}. Aborting."
        )
    if assume_yes:
        return
    print(
        "\nPaid submission"
        + (f": {description}" if description else "")
        + f"\n  estimated cost : ${cost_usd:.4f}\n  cost cap       : ${max_cost_usd:.4f}\n"
    )
    if input(prompt).strip().lower() != "yes":
        sys.exit("Aborted by user.")
