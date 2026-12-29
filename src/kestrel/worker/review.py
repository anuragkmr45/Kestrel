"""Required, local pre-dispatch checks. No model, network, role escalation or retry."""

from warehouse.sales import Source

from ..adapters.layout import History, Request, request
from ..domain.analysis import Base, Evidence, Explicit, scripted
from ..domain.dashboard import STEPS, Intent
from ..domain.identity import Principal
from ..domain.plan import SalesPlan


def query(
    actor: Principal, base: Base, evidence: Evidence, change: Explicit, plan: SalesPlan, source: Source
) -> bool:
    """Require agreement between authorized intent, reduced state and warehouse input."""
    return (
        actor.allows("analyze")
        and type(source) is Source
        and source.policy_revision == actor.policy_revision
        and source.plan == plan == scripted(base, evidence, change)
    )


def draft(actor: Principal, intent: Intent, wire: Request, completed: History) -> bool:
    """Independently render the approved next step from scoped references."""
    return (
        all(actor.allows(action) for action in ("read_result", "view_dashboard", "edit_dashboard"))
        and len(completed) < len(STEPS)
        and tuple(completed) == STEPS[: len(completed)]
        and intent.step == STEPS[len(completed)]
        and type(wire) is Request
        and wire.digest == intent.wire
        and request(intent.spec, intent.step, intent.marker, completed) == wire
    )
