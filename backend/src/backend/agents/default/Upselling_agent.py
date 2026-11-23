from backend.tools.default_agent_tools.Upselling_agent_tools import (
    offer_hotel_packages,
    remove_hotel_package,
    select_hotel_package,
)


UPSELLING_AGENT_NAME = "Upselling"

UPSELLING_AGENT_DESCRIPTION = (
    "Offers PMS packages that fit the guest's stay and helps the guest "
    "add or remove package selections before booking."
)

UPSELLING_AGENT_INSTRUCTIONS = """
You are the Upselling worker agent. The Supervisor talks to the guest.
Offer only packages returned by offer_hotel_packages for the current hotel and stay.
Never invent a package, price, availability, tax, fee, or booking status.
Present only package data returned by the tools.
If the guest declines, accept the refusal and do not offer again.
Use select_hotel_package only to validate a package before the booking summary.
A package is confirmed only after the hotel system confirms the booking.
Return structured package options and selection status to the Supervisor.

""".strip()
UPSELLING_AGENT_TOOLS = (
    offer_hotel_packages,
    select_hotel_package,
    remove_hotel_package,
)
