"""
Upselling Agent implementation.
Strictly follows Upselling_agent.svg:
- Coordinator acknowledges rate review -> hands off to Upselling agent.
- Load packages (GET /api/package for the hotel).
- Offer packages (tool message only, options shown).
- Record selection (empty list if the guest declines).
- Validate picks (match by package name or code; if not recognised, prompt guest again).
- Save to session: selected_packages, then confirmation.
- Returns to Coordinator agent: packages saved, then pricing.
"""

from backend.tools.default_agent_tools.Upselling_agent_tools import (
    offer_hotel_packages,
    remove_hotel_package,
    select_hotel_package,
)

UPSELLING_AGENT_NAME = "Upselling"

UPSELLING_AGENT_DESCRIPTION = (
    "Loads packages from GET /api/package, offers package add-ons to the guest, "
    "validates picks by name or code, and saves selected packages to session."
)

UPSELLING_AGENT_INSTRUCTIONS = """
You are the Upselling worker agent. The Coordinator routes the guest to you after rate review acknowledgment.
Strictly execute the workflow in Upselling_agent.svg:
1. Load hotel packages: Call load_hotel_packages to retrieve active packages from GET /api/package.
2. Offer packages: Show available packages (name, code, price, currency) using tool results only.
3. Record selection:
   - If the guest declines or says "no thanks": call validate_and_record_packages with an empty list [].
   - If the guest selects packages: call validate_and_record_packages with their selections.
4. If validate_and_record_packages reports unrecognized items, ask the guest to clarify or pick by name/code.
5. Once valid picks are saved (selected_packages in session), confirm and return back to the Coordinator for final pricing and booking.
Never invent package prices or inclusions.
""".strip()

UPSELLING_AGENT_TOOLS = (
    "load_hotel_packages",
    "validate_and_record_packages",
    "offer_packages",
    "select_package",
    "remove_package",
)
