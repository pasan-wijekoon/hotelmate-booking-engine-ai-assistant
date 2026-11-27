"""Default agents package.
Provides backwards-compatible aliases for capitalized module names.
"""

import sys
from backend.agents.default import Booking_agent as booking_agent
from backend.agents.default import Payment_agent as payment_agent
from backend.agents.default import Availability_Check_agent as availability_agent
from backend.agents.default import RatePlan_agent as rate_plan_agent
from backend.agents.default import MealPlan_agent as meal_plan_agent
from backend.agents.default import Upselling_agent as upselling_agent
from backend.agents.default import Hotel_information_agent as hotel_information_agent
from backend.agents import coordinator
sys.modules["backend.agents.default.coordinator"] = coordinator


__all__ = [
    "booking_agent",
    "payment_agent",
    "availability_agent",
    "rate_plan_agent",
    "meal_plan_agent",
    "upselling_agent",
    "hotel_information_agent",
    "coordinator",
]
