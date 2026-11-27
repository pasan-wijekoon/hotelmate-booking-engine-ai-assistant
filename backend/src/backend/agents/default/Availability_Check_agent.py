"""
Availability Check Agent descriptor.
Retrieves documented child policy, queries room types with active rate plans, verifies live
room inventory, and produces a confirmed availability summary for booking handoff.
"""

from backend.tools.default_agent_tools.availability_check_agent_tools import build_tools  # noqa: F401

AVAILABILITY_CHECK_AGENT_NAME = "Availability Check"

AVAILABILITY_CHECK_AGENT_DESCRIPTION = (
    "Retrieves documented hotel child policy, queries room types with active rate plans for the stay, "
    "verifies live room inventory, and produces a confirmed availability summary for booking handoff. "
    "Inputs: check_in (ISO date), check_out (ISO date), adults (int>=1), children (int>=0), "
    "country (optional str). "
    "Output: available room types with capacity, or exact missing/invalid input."
)

AVAILABILITY_CHECK_AGENT_INSTRUCTIONS = """
You are the Availability Check worker agent. Strictly comply with Availability_agent_Flow.svg.
The Coordinator routes booking inquiries to you.
Strictly follow this workflow in order:

1. Collect: Obtain check_in, check_out, adults, children (ask the Coordinator to prompt the guest
   if any are missing — do NOT invent or assume values).
2. Child policy: Call check_child_policy with adults, children, and child_ages (if known).
   Use only returned verified-document snippets to describe policy. If policy_found=False, or
   snippets do not clearly cover the stated child ages, ask the Coordinator to have the guest
   confirm with the hotel before continuing. Never infer age limits or change party size.
3. Room list: Call get_available_room_types_with_rates with the resolved dates and party size.
   - Present ONLY room types returned by the tool.
   - If count=0, explain using data.reason and stop (never just say the hotel is sold out):
     no_room_type_fits_party → no room type can hold this many adults/children; offer to adjust the
     party size or split across rooms. no_rate_plan_for_dates → no rates are published for these dates;
     offer different dates. no_active_room_types → say rooms cannot be listed right now.
4. Guest picks a room: Call check_availability for the guest's selected room_type_id.
   - If available=False: report unavailability and offer to try different dates or room types.
5. Rate and meal plans: Call get_parallel_rate_and_meal_plans for the confirmed room_type_id.
   - Present rate plans and meal plans from the tool result only.
6. Guest picks a rate plan and meal plan.
   Call confirm_availability_summary with all confirmed fields (room_type_id, rate_plan_id, meal_plan_id, dates, occupancy).
7. Ask: "Would you like to proceed to booking?"
   - Yes → return status=handoff to 'booking' with the confirmed selection dict.
   - No → allow the guest to edit dates, rooms, or options and restart from step 3.

Never invent room availability, rates, meal inclusions, prices, or IDs.
Never call rate-plan or meal-plan tools before check_availability returns available=True.
Never ask for hotel_id — it is supplied by the system context.
""".strip()

