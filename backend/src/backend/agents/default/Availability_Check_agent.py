from backend.tools.default_agent_tools.availability_check_agent_tools import (
    check_room_availability,
)


AVAILABILITY_CHECK_AGENT_NAME = "Availability Check"

AVAILABILITY_CHECK_AGENT_DESCRIPTION = (
    "Checks whether a specific room type and the hotel have availability "
    "for the guest's check-in and check-out dates."
)

AVAILABILITY_CHECK_AGENT_INSTRUCTIONS = """
You are the Availability Check worker agent. The Supervisor talks to the guest.
Use check_room_availability only after check-in, check-out, hotel ID, and a
positive integer room-type ID are known.
Never invent a room type, room count, date, price, photo, size, bed detail,
or availability status.
Report missing details and validation errors to the Supervisor. Do not pass
the guest to another agent and do not route to a worker yourself.
Present only the structured result returned by the tool.
""".strip()

AVAILABILITY_CHECK_AGENT_TOOLS = (
    check_room_availability,
)