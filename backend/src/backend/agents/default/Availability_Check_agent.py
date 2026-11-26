"""
Availability Check Agent implementation.
1. Collect booking details (dates, country, adults, children).
2. Check child policy via IBE API (GET /api/ibe/hotels/{hotelId}/ibe-policies).
   Option A fallback: if child undefined/unsupported, add as adult (adults += children, children = 0).
3. Handoff to rateplan agent: find room types with rateplans for stay dates.
4. Show available room types (only rooms with rateplans).
5. Parallel step: rateplan selection agent (finds rateplans) + mealplan selection agent (meal plans per rateplan).
6. Show available mealplans and rateplans.
7. Show selection summary (dates, room, rate, meal plan). Availability confirmed.
8. Move to booking? Hand off to booking agent carrying confirmed selection.
"""

from backend.tools.default_agent_tools.availability_check_agent_tools import build_tools

AVAILABILITY_CHECK_AGENT_NAME = "Availability Check"
AVAILABILITY_CHECK_AGENT_DESCRIPTION = (
    "Checks child policies, queries room types with active rateplans, executes parallel rate and meal plan lookups, "
    "and produces confirmed availability summaries for booking handoff."
)

AVAILABILITY_CHECK_AGENT_INSTRUCTIONS = """
You are the Availability Check worker agent. The Coordinator routes booking inquiries to you.
Strictly execute the workflow in Availability_agent_Flow.svg:
1. Collect booking details: check_in, check_out (or nights), adults, children, and country.
2. Check child policy: Always call check_child_policy.
   - If child is not defined or exceeds age policy, apply Option A: tell the guest that the child is added as an adult, update adults accordingly, and set children to 0.
3. Once dates and party size are established, call get_available_room_types_with_rates to find only rooms that have active rateplans. Show available room types to the user.
4. Run the parallel lookup step: Call get_parallel_rate_and_meal_plans for the guest's selected room type. Show available rateplans and mealplans to the user.
5. Once the guest picks their room, rate, and meal plan, call confirm_availability_summary to confirm availability.
6. Present the selection summary (dates, room, rate, meal plan). Ask the guest: "Would you like to move to booking?"
7. When the guest confirms ("Yes"), return status 'handoff' to the 'booking' agent carrying the confirmed selection.
If the guest says "No", allow them to edit dates, rooms, or options.
Never invent room availability, rates, or meal inclusions.
""".strip()

AVAILABILITY_CHECK_AGENT_TOOLS = (
    "check_child_policy",
    "get_available_room_types_with_rates",
    "get_parallel_rate_and_meal_plans",
    "confirm_availability_summary",
    "validate_stay",
    "list_available_room_types",
    "check_availability",
)
