"""
Cost guard. Every paid submission goes through `confirm_or_exit` first.

Braket QPUs bill a per-task fee plus a per-shot fee. Prices change, so
`Pricing` carries an "as of" date and callers are expected to pass their own
rather than trust a table.

The estimate is an upper bound for on-demand tasks: a task that fails or is
cancelled costs less than its estimate. Three things are not modelled at
all: Braket Direct reservations, which bill by the hour in place of task and
shot fees; cloud simulators, which bill by the minute; and the classical
instance time of a hybrid job.
"""

from __future__ import annotations

import math
import sys
from dataclasses import dataclass
from typing import Any

from ._text import row
from .device import describe_device
from .limits import describe_limits

PROGRAM_SET_MAX = 100  # programs one program set can hold


@dataclass(frozen=True)
class Pricing:
    """Per-task and per-shot fees in USD, and when they were last checked."""

    name: str
    task_usd: float
    shot_usd: float
    as_of: str  # ISO date the figures were read from the Braket pricing page or a bill
    mitigated_min_shots: int | None = None  # fewest shots a task may have with error mitigation

    def cost(self, shots: int, n_tasks: int = 1, error_mitigation: bool = False) -> float:
        """`n_tasks` separate tasks of `shots` shots each.

        Raises `ValueError` if `error_mitigation` is set and `shots` is under
        the device's minimum for it: AWS fails such a task instead of running it.
        """
        low = self.mitigated_min_shots
        if error_mitigation and low is not None and shots < low:
            raise ValueError(
                f"{self.name} needs at least {low} shots per task with error mitigation; "
                f"a task of {shots} would fail. {low} shots cost "
                f"${self.task_usd + self.shot_usd * low:.2f} per task."
            )
        return n_tasks * (self.task_usd + self.shot_usd * shots)

    def program_set_cost(self, shots: int, n_programs: int) -> float:
        """`n_programs` programs of `shots` shots each, sent as program sets.

        A program set is one task holding up to 100 programs, so it pays one
        task fee where separate tasks would pay one each. Gate-model devices
        only; check that yours supports them.
        """
        n_sets = math.ceil(n_programs / PROGRAM_SET_MAX)
        return n_sets * self.task_usd + self.shot_usd * shots * n_programs

    def listed_price_warning(self, snap: dict[str, Any]) -> str | None:
        """A sentence if a device snapshot lists a per-shot price other than this one.

        None when they agree or when the snapshot has no per-shot price. The
        device lists no per-task fee, so that half of the price is not checked.
        """
        listed = snap.get("listed_cost") or {}
        if listed.get("unit") != "shot" or math.isclose(listed["price"], self.shot_usd):
            return None
        return (
            f"the device lists ${listed['price']:g} per shot, but this estimate uses "
            f"${self.shot_usd:g} (the {self.name} price as of {self.as_of}); "
            "the estimate may be out of date"
        )


# Read from the Braket pricing page on the date given, and checked that day
# against the per-shot price each device lists in its own properties. The
# first three have also been reconciled against bills by the authors'
# projects; the other four have not. Treat them all as examples.
AQUILA = Pricing("QuEra Aquila", 0.30, 0.01, "2026-12-19")
RIGETTI_CEPHEUS = Pricing("Rigetti Cepheus-1-108Q", 0.30, 0.000425, "2026-12-19")
IONQ_FORTE_1 = Pricing("IonQ Forte-1", 0.30, 0.08, "2026-12-19", mitigated_min_shots=2500)
IONQ_FORTE_ENTERPRISE_1 = Pricing(
    "IonQ Forte-Enterprise-1", 0.30, 0.08, "2026-12-19", mitigated_min_shots=2500
)
IQM_GARNET = Pricing("IQM Garnet", 0.30, 0.00145, "2026-12-19")
IQM_EMERALD = Pricing("IQM Emerald", 0.30, 0.0016, "2026-12-19")
AQT_IBEX_Q1 = Pricing("AQT IBEX-Q1", 0.30, 0.0235, "2026-12-19")


def estimate_cost_usd(shots: int, n_tasks: int = 1, pricing: Pricing = AQUILA) -> float:
    return pricing.cost(shots, n_tasks)


def confirm_or_exit(
    cost_usd: float,
    max_cost_usd: float,
    assume_yes: bool = False,
    description: str = "",
    prompt: str = "Type 'yes' to submit: ",
    device: dict[str, Any] | None = None,
    spending_limits: dict[str, Any] | None = None,
    pricing: Pricing | None = None,
) -> None:
    """Abort unless the estimate is under the cap and the user agrees.

    The cap is checked first and always: `assume_yes` skips the prompt, never
    the cap. A negative estimate aborts, and so does a NaN on either side.
    Callers should default `max_cost_usd` to 0 so that a forgotten flag
    aborts rather than spends.

    What is being agreed to is printed either way, so an unattended run
    leaves it in its log. Three optional arguments add to it: `device`, a
    `snapshot`, adds the queue and whether the execution window is open;
    `spending_limits`, the result of the function of that name, adds AWS's
    own limit or says that none is set; `pricing`, given with `device`,
    warns when the device lists a different per-shot price. These only
    inform. Nothing but the cap and the answer stops a submission.
    """
    if cost_usd < 0:
        sys.exit(f"Estimated cost ${cost_usd:.4f} is below zero. Check the counts. Aborting.")
    if not cost_usd <= max_cost_usd:  # not `>`: every comparison with NaN is false
        sys.exit(
            f"Estimated cost ${cost_usd:.4f} exceeds the cap of ${max_cost_usd:.4f}. Aborting."
        )
    lines = [
        row("estimated cost", f"${cost_usd:.4f} (upper bound)"),
        row("cost cap", f"${max_cost_usd:.4f}"),
    ]
    if device is not None:
        lines += describe_device(device)
        warning = pricing.listed_price_warning(device) if pricing is not None else None
        if warning:
            lines.append(row("WARNING", warning))
    if spending_limits is not None:
        lines += describe_limits(spending_limits, cost_usd)
    print(
        "\nPaid submission" + (f": {description}" if description else "") + "\n" + "\n".join(lines)
    )
    if assume_yes:
        return
    print()
    if input(prompt).strip().lower() != "yes":
        sys.exit("Aborted by user.")
