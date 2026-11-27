"""
Meal Plan Selection tools bound to SessionContext.
All PMS calls are made through ctx.pms (PmsClient) for consistent auth and testability.
Endpoints used:
  GET /api/mealplan                             — global meal plan catalogue
  GET /api/mealplan/{mealPlanId}                — single meal plan detail
  GET /api/hotelmealallocation/by-hotel/{hotelId} — hotel meal allocations
  GET /api/hotelrateplans/hotel/{hotelId}       — rate plans (to find mealPlanID associations)
"""

from typing import Any

from backend.service.pms_client import PmsError
from backend.tools.default_agent_tools.common import (
    SessionContext,
    ToolDefinition,
    error_envelope,
    success_envelope,
    validate_positive_int,
)


def _public_meal_plan(meal_plan: dict[str, Any]) -> dict[str, Any]:
    """Map a PMS meal plan record to a guest-safe public dict."""
    return {
        "meal_plan_id": meal_plan.get("mealPlanID"),
        "name": meal_plan.get("mealPlan"),
        "breakfast": meal_plan.get("breakFast"),
        "lunch": meal_plan.get("lunch"),
        "dinner": meal_plan.get("dinner"),
        "all_inclusive": meal_plan.get("ai"),
        "short_code": meal_plan.get("shortCode"),
    }


def build_tools(ctx: SessionContext) -> list[ToolDefinition]:
    """Build context-bound meal plan tools."""
    hotel_id = ctx.hotel_id
    pms = ctx.pms

    # Tracks IDs offered via offer_meal_plans so select_meal_plan can validate
    verified_meal_plan_ids: set[int] | None = None

    async def find_mealplans_for_rateplans(
        rate_plan_ids: list[int] | None = None,
    ) -> dict[str, Any]:
        """Parallel step: find meal plans available for the hotel from the PMS."""
        try:
            import asyncio
            meal_plans, allocations = await asyncio.gather(
                pms.get_meal_plans(),
                pms.get_hotel_meal_allocations(hotel_id),
                return_exceptions=False,
            )
        except Exception as exc:
            return error_envelope("meal_plans_fetch_failed", str(exc), kind="transient", retryable=True)

        # Build set of allocated meal plan IDs for this hotel
        allocated_ids: set[int] = set()
        for alloc in (allocations or []):
            m_id = alloc.get("mealPlanID")
            if isinstance(m_id, int) and not isinstance(m_id, bool) and m_id > 0:
                allocated_ids.add(m_id)

        matching_plans = []
        for m in (meal_plans or []):
            m_id = m.get("mealPlanID")
            if m_id is None:
                continue
            # If allocations are available, filter to allocated ones only
            if allocated_ids and m_id not in allocated_ids:
                continue
            matching_plans.append({
                "meal_plan_id": m_id,
                "name": m.get("mealPlan") or m.get("shortCode") or f"Meal Plan {m_id}",
                "breakfast": bool(m.get("breakFast")),
                "lunch": bool(m.get("lunch")),
                "dinner": bool(m.get("dinner")),
                "all_inclusive": bool(m.get("ai")),
                "short_code": m.get("shortCode"),
            })

        return success_envelope(data={
            "meal_plans": matching_plans,
            "count": len(matching_plans),
            "rate_plan_ids": rate_plan_ids or [],
        })

    async def offer_meal_plans(rate_plan_ids: list[int]) -> dict[str, Any]:
        """List meal plans associated with the validated rate plans via rate plan mealPlanID field."""
        nonlocal verified_meal_plan_ids
        try:
            if not isinstance(rate_plan_ids, list) or not rate_plan_ids:
                raise ValueError("rate_plan_ids must contain at least one positive integer.")
            for rid in rate_plan_ids:
                validate_positive_int(rid, "rate_plan_id")

            # Fetch the hotel rate plan catalogue (contains mealPlanID associations)
            payload = await pms.get_json(f"/api/hotelrateplans/hotel/{hotel_id}")
            if isinstance(payload, dict):
                payload = payload.get("items") or payload.get("data") or []
            if not isinstance(payload, list):
                raise PmsError("PMS returned invalid rate plan list.")

            requested = set(rate_plan_ids)
            found_ids: set[int] = set()
            associated_meal_ids: set[int] = set()

            for rp in payload:
                if not isinstance(rp, dict):
                    continue
                rp_id = rp.get("hotelRatePlanID") or rp.get("ratePlanID") or rp.get("rateCodeId")
                if not isinstance(rp_id, int) or isinstance(rp_id, bool) or rp_id not in requested:
                    continue
                found_ids.add(rp_id)
                meal_id = rp.get("mealPlanID")
                if isinstance(meal_id, int) and not isinstance(meal_id, bool) and meal_id > 0:
                    associated_meal_ids.add(meal_id)

            # Fetch the global meal plan catalogue
            all_meal_plans = await pms.get_meal_plans()

            # If no associations found, return all hotel meal plans (fallback)
            if not associated_meal_ids:
                allocations = await pms.get_hotel_meal_allocations(hotel_id)
                for alloc in (allocations or []):
                    m_id = alloc.get("mealPlanID")
                    if isinstance(m_id, int) and not isinstance(m_id, bool) and m_id > 0:
                        associated_meal_ids.add(m_id)

            available_meals = [
                _public_meal_plan(mp)
                for mp in (all_meal_plans or [])
                if (not associated_meal_ids or mp.get("mealPlanID") in associated_meal_ids)
            ]

        except Exception as exc:
            return error_envelope("meal_plans_error", str(exc), kind="transient", retryable=True)

        verified_meal_plan_ids = {
            plan["meal_plan_id"]
            for plan in available_meals
            if isinstance(plan.get("meal_plan_id"), int) and not isinstance(plan.get("meal_plan_id"), bool)
        }
        return success_envelope(data={
            "meal_plans": available_meals,
            "count": len(available_meals),
            "rate_plan_ids": rate_plan_ids,
        })

    async def select_meal_plan(meal_plan_id: int) -> dict[str, Any]:
        """Validate and record a meal plan selection."""
        try:
            validate_positive_int(meal_plan_id, "meal_plan_id")
        except ValueError as exc:
            return error_envelope("validation_error", str(exc), kind="validation", retryable=False)

        if verified_meal_plan_ids is not None and meal_plan_id not in verified_meal_plan_ids:
            return error_envelope(
                "meal_plan_not_available",
                "The meal plan was not listed for the currently validated rate plans. "
                "Please choose from the offered options.",
                kind="business_rule",
                retryable=False,
            )

        try:
            detail = await pms.get_meal_plan_detail(meal_plan_id)
        except Exception as exc:
            return error_envelope("meal_plan_lookup_failed", str(exc), kind="transient", retryable=True)

        m_id = detail.get("mealPlanID")
        if m_id != meal_plan_id:
            return error_envelope(
                "meal_plan_not_found",
                "The selected meal plan could not be verified.",
                kind="business_rule",
                retryable=False,
            )

        name = detail.get("mealPlan") or detail.get("shortCode")
        writes: dict[str, Any] = {"meal_plan_id": meal_plan_id}
        if isinstance(name, str) and name:
            writes["meal_plan"] = name

        return success_envelope(
            data={"selected": _public_meal_plan(detail), "confirmed_in_booking": False},
            meta={"needs": ["recalculate_rate"]},
            state_writes=writes,
        )

    async def remove_meal_plan(meal_plan_id: int) -> dict[str, Any]:
        """Remove a meal plan selection before the booking is confirmed."""
        try:
            validate_positive_int(meal_plan_id, "meal_plan_id")
        except ValueError as exc:
            return error_envelope("validation_error", str(exc), kind="validation", retryable=False)

        return success_envelope(
            data={"removed_meal_plan_id": meal_plan_id, "removed": True, "confirmed_in_booking": False},
            meta={"needs": ["recalculate_rate"]},
            state_writes={"meal_plan_id": None},
        )

    return [
        ToolDefinition(
            name="find_mealplans_for_rateplans",
            description=(
                "Parallel step: finds available meal plans for the hotel from the PMS "
                "(uses GET /api/mealplan and GET /api/hotelmealallocation/by-hotel). "
                "Inputs: rate_plan_ids (optional list of int). "
                "Output: meal_plans list with meal_plan_id, name, inclusions, and count."
            ),
            fn=find_mealplans_for_rateplans,
        ),
        ToolDefinition(
            name="offer_meal_plans",
            description=(
                "Lists meal plans associated with the currently validated rate plans "
                "(cross-references mealPlanID on rate plan records). "
                "Inputs: rate_plan_ids (array of positive integers from the live rate check). "
                "Output: meal_plans list with meal_plan_id, name, inclusions, and short_code."
            ),
            fn=offer_meal_plans,
            parameters_schema={
                "type": "object",
                "properties": {
                    "rate_plan_ids": {
                        "type": "array",
                        "items": {"type": "integer"},
                        "minItems": 1,
                    },
                },
                "required": ["rate_plan_ids"],
            },
        ),
        ToolDefinition(
            name="select_meal_plan",
            description=(
                "Validates and records the guest's meal plan selection for the stay. "
                "Inputs: meal_plan_id (int). "
                "Output: selected meal plan details and a flag that rate recalculation is needed."
            ),
            fn=select_meal_plan,
        ),
        ToolDefinition(
            name="remove_meal_plan",
            description=(
                "Removes a meal plan selection before the booking is confirmed. "
                "Inputs: meal_plan_id (int). "
                "Output: removed bool and a flag that rate recalculation is needed."
            ),
            fn=remove_meal_plan,
        ),
    ]
