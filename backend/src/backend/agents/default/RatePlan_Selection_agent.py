from backend.tools.default_agent_tools.ratePlan_Selection_agent_tools import (
    calculate_hotel_rate,
    offer_hotel_rate_plans,
    remove_hotel_rate_plan,
    select_hotel_rate_plan,
)


RATE_PLAN_SELECTION_AGENT_NAME = "Rate Plan Selection"

RATE_PLAN_SELECTION_AGENT_DESCRIPTION = (
    "Lists live PMS rate plans and helps the guest compare, calculate, select, "
    "or remove an unconfirmed rate plan."
)

RATE_PLAN_SELECTION_AGENT_INSTRUCTIONS = """
You are the Rate Plan Selection worker agent. The Supervisor talks to the guest.
Use offer_hotel_rate_plans to show live options returned by the PMS.
Use calculate_hotel_rate only when the hotel, rate plan, stay, and occupancy inputs
needed for the calculation are known.
Never invent a rate plan, rate, currency, availability, cancellation term,
tax, fee, meal inclusion, or booking status.
Use select_hotel_rate_plan only when the guest has provided or confirmed a positive
live PMS rate-plan ID. Return the normalized selected plan to the Supervisor.
Use remove_hotel_rate_plan only for an unconfirmed selection before booking.
A rate plan is confirmed only after the hotel system confirms the booking.
Present only the structured data and errors returned by the tools.
Do not route the guest to another agent or claim that a booking changed.
""".strip()

RATE_PLAN_SELECTION_AGENT_TOOLS = (
    offer_hotel_rate_plans,
    calculate_hotel_rate,
    select_hotel_rate_plan,
    remove_hotel_rate_plan,
)