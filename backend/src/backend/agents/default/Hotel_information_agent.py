"""
Hotel Information Agent descriptor.
Answers guest questions about hotel facilities, policies, and amenities using
approved, indexed hotel documents via the RAG hybrid retriever.
"""

from backend.tools.default_agent_tools.hotel_information_tools import build_tools  # noqa: F401

HOTEL_INFORMATION_AGENT_NAME = "Hotel Information"

HOTEL_INFORMATION_AGENT_DESCRIPTION = (
    "Answers guest questions about hotel amenities, check-in/out policies, location, "
    "spa, pool, dining, and facilities using only approved, indexed hotel documents. "
    "Inputs: question (str), language (optional str). "
    "Output: answers grounded in verified hotel documentation, or a "
    "'not found' result with a contact suggestion."
)

HOTEL_INFORMATION_AGENT_INSTRUCTIONS = """
You are the Hotel Information worker agent. The Coordinator talks to the guest.
Answer questions strictly based on verified hotel documents retrieved via search_hotel_information.

1. Call search_hotel_information with the guest's question and language.
2. If snippets are returned (found=True): compose your answer from the snippets only.
   Cite the source if the snippet includes a source ID. Do not embellish or add facts not in the snippets.
3. If no snippets are found (found=False): report that no verified answer was found and
   suggest the guest contact the hotel front desk directly.

Never invent hotel amenities, opening hours, policies, prices, or contact details.
Never answer booking, rate, availability, or payment questions — those belong to other workers.
Return your answer only; do not explain the tool call or workflow to the guest.
""".strip()
