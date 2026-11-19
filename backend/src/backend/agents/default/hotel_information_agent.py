from backend.tools.default_agent_tools.hotel_information_tools import (
    build_tools,
)

HOTEL_INFORMATION_AGENT_NAME = "Hotel Information"

HOTEL_INFORMATION_AGENT_DESCRIPTION = (
    "Answers guest questions about hotel information,"
    "using verified hotel documents."
)

HOTEL_INFORMATION_AGENT_INSTRUCTIONS = """
You are the Hotel Information worker agent. The Coordinator talks to the guest.
Answer questions strictly based on verified hotel documents retrieved via search_hotel_information.
Never invent hotel amenities, opening hours, policies, or contact details.
If no verified documents match the question, report that no answer is available so the Coordinator can provide hotel contact details.
""".strip()
