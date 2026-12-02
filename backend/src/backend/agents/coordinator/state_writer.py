"""Map successful, tool-validated results to owner-checked shared-state updates."""

from datetime import datetime, time, timezone
from typing import Any

from backend.tools.default_agent_tools.common import parse_iso_date


def _shared_values(state: Any) -> dict[str, Any]:
    if hasattr(state, "shared"):
        shared = state.shared
        if hasattr(shared, "model_dump"):
            return shared.model_dump()
        if isinstance(shared, dict):
            return shared
    if isinstance(state, dict):
        return state.get("shared") or {}
    return {}


def _validated_datetime(value: Any, field: str) -> datetime | None:
    if not isinstance(value, str):
        return None
    parsed = parse_iso_date(value, field)
    return datetime.combine(parsed, time.min, tzinfo=timezone.utc)


def _same_date(value: datetime, current: Any) -> bool:
    if isinstance(current, datetime):
        return value.date() == current.date()
    if isinstance(current, str):
        try:
            return value.date() == parse_iso_date(current, "state date")
        except ValueError:
            return False
    return False


def shared_updates_for_tool(
    tool: str,
    args: dict[str, Any],
    result: Any,
    state: Any = None,
) -> tuple[str, dict[str, Any]] | None:
    """Return (writer, fields) only when a successful tool confirms those values."""
    if not isinstance(result, dict) or result.get("success") is not True:
        return None
    data = result.get("data")
    if not isinstance(data, dict):
        return None

    if tool in (
        "check_availability",
        "list_available_room_types",
        "get_available_room_types_with_rates",
    ):
        updates: dict[str, Any] = {}
        current_shared = _shared_values(state)
        stay_changed = False
        has_previous_stay = any(
            current_shared.get(field) is not None
            for field in ("check_in", "check_out", "adults", "children")
        )
        if tool in ("check_availability", "get_available_room_types_with_rates"):
            stay = data.get("stay")
            if not isinstance(stay, dict):
                stay = data
            if isinstance(stay, dict):
                for field in ("check_in", "check_out"):
                    parsed_date = _validated_datetime(stay.get(field), field)
                    if parsed_date is None:
                        continue
                    if _same_date(parsed_date, current_shared.get(field)):
                        continue
                    stay_changed = True
                    updates[field] = parsed_date

        party = data
        for field, validator in (
            ("adults", lambda value: isinstance(value, int) and not isinstance(value, bool) and value > 0),
            ("children", lambda value: isinstance(value, int) and not isinstance(value, bool) and value >= 0),
        ):
            value = party.get(field)
            if not validator(value):
                continue
            if current_shared.get(field) == value:
                continue
            stay_changed = True
            updates[field] = value
        if tool == "check_availability" and not (stay_changed and has_previous_stay):
            room_type_id = data.get("room_type_id")
            if isinstance(room_type_id, int) and not isinstance(room_type_id, bool):
                updates["room_type_id"] = room_type_id
            room_type = data.get("room_type")
            if isinstance(room_type, str) and room_type:
                updates["room_type"] = room_type
        return ("availability_check", updates) if updates else None

    if tool == "select_rate_plan":
        rate_plan_id = args.get("rate_plan_id")
        if not isinstance(rate_plan_id, int) or isinstance(rate_plan_id, bool) or rate_plan_id <= 0:
            return None
        updates = {"rate_plan_id": rate_plan_id}
        selected = data.get("selected")
        if isinstance(selected, dict):
            for field in ("residency", "country"):
                value = selected.get(field)
                if isinstance(value, str) and value:
                    updates[field] = value
        return "rate_plan_selection", updates

    if tool == "offer_rate_plans":
        rate_plan_ids = data.get("rate_plan_ids")
        if not isinstance(rate_plan_ids, list):
            return None
        updates = {
            "offered_rate_plan_ids": [
                value for value in rate_plan_ids
                if isinstance(value, int) and not isinstance(value, bool) and value > 0
            ]
        }
        return "rate_plan_selection", updates

    if tool == "offer_meal_plans":
        meal_plan_ids = data.get("meal_plan_ids")
        if not isinstance(meal_plan_ids, list):
            return None
        updates = {
            "offered_meal_plan_ids": [
                value for value in meal_plan_ids
                if isinstance(value, int) and not isinstance(value, bool) and value > 0
            ]
        }
        return "meal_plan_selection", updates

    if tool == "select_meal_plan":
        meal_plan_id = args.get("meal_plan_id")
        if not isinstance(meal_plan_id, int) or isinstance(meal_plan_id, bool) or meal_plan_id <= 0:
            return None
        updates = {"meal_plan_id": meal_plan_id}
        selected = data.get("selected")
        if isinstance(selected, dict):
            name = selected.get("name") or selected.get("meal_plan")
            if isinstance(name, str) and name:
                updates["meal_plan"] = name
        return "meal_plan_selection", updates

    if tool in ("select_package", "remove_package"):
        package_id = args.get("package_id")
        if not isinstance(package_id, int) or isinstance(package_id, bool) or package_id <= 0:
            return None
        selected = list(_shared_values(state).get("selected_package_ids") or [])
        if tool == "select_package" and package_id not in selected:
            selected.append(package_id)
        if tool == "remove_package":
            selected = [item for item in selected if item != package_id]
        return "upselling", {"selected_package_ids": selected}

    return None


async def apply_tool_state_update(
    state_service: Any,
    hotel_id: int,
    session_id: str,
    tool: str,
    args: dict[str, Any],
    result: Any,
    state: Any = None,
) -> bool:
    if hasattr(state_service, "get_state"):
        state = await state_service.get_state(session_id, hotel_id=hotel_id)
    update = shared_updates_for_tool(tool, args, result, state)
    if update is None:
        return False
    writer_name, fields = update
    if not fields:
        return False
    await state_service.apply_shared_updates(
        hotel_id=hotel_id,
        session_id=session_id,
        updates=fields,
        writer_name=writer_name,
    )
    return True
