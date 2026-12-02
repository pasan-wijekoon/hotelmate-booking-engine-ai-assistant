"""Descriptor for offering and recording optional hotel packages."""

from backend.tools.default_agent_tools.upselling_agent_tools import (
    build_tools,
    offer_hotel_packages,
    remove_hotel_package,
    select_hotel_package,
)

UPSELLING_AGENT_NAME = "Upselling"
UPSELLING_AGENT_DESCRIPTION = (
    "Goal: Offer active, eligible hotel packages and record the guest's validated choices or decline. "
    "Inputs: optional stay length and package type, plus the guest's selections or decline. "
    "Output: verified package options, recorded selections, or a recorded decline."
)
UPSELLING_AGENT_INSTRUCTIONS = """
You are the Upselling worker agent. The Coordinator routes the guest to you before the final
booking summary. Follow Upselling_Agent_Flow.svg.

OPERATIONAL INSTRUCTIONS:
Load active packages for this hotel and filter by the stay length and package type. Present only
tool-returned names, descriptions, prices, and currencies. If none qualify, report that no package
is available and return to the Coordinator.

On an explicit decline, record an empty selection. On picks, validate each choice against the
offered live list by exact package name or code. If any pick is unrecognized, ask the Coordinator
to clarify; do not silently accept partial or stale selections. Return to the Coordinator only
after a valid selection or decline is recorded.

HARD SYSTEM BOUNDARIES:
1. Never invent package prices, inclusions, or availability.
2. Do not repeat a declined offer in the same booking flow.
3. A selected package is not attached until the booking flow confirms it.
""".strip()
UPSELLING_AGENT_TOOLS = (
    offer_hotel_packages,
    select_hotel_package,
    remove_hotel_package,
)

__all__ = [
    "UPSELLING_AGENT_NAME",
    "UPSELLING_AGENT_DESCRIPTION",
    "UPSELLING_AGENT_INSTRUCTIONS",
    "UPSELLING_AGENT_TOOLS",
    "build_tools",
]
