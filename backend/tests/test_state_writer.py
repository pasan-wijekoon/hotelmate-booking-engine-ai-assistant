from datetime import datetime, timezone

from backend.agents.default.coordinator.state_writer import shared_updates_for_tool


def test_availability_writes_only_tool_validated_values():
    writer, updates = shared_updates_for_tool(
        "check_availability",
        {
            "check_in": "not-a-date",
            "adults": 999,
        },
        {
            "success": True,
            "data": {
                "stay": {
                    "check_in": "2026-12-04",
                    "check_out": "2026-12-09",
                },
                "room_type_id": 7,
                "adults": 2,
                "children": 1,
            },
        },
    )

    assert writer == "availability_check"
    assert updates == {
        "check_in": datetime(2026, 12, 4, tzinfo=timezone.utc),
        "check_out": datetime(2026, 12, 9, tzinfo=timezone.utc),
        "room_type_id": 7,
        "adults": 2,
        "children": 1,
    }


def test_selection_writes_require_successful_validation():
    assert shared_updates_for_tool(
        "select_rate_plan",
        {"rate_plan_id": 9},
        {"success": False, "error": "not available"},
    ) is None

    assert shared_updates_for_tool(
        "select_meal_plan",
        {"meal_plan_id": 3},
        {"success": True, "data": {"selected": {"name": "Breakfast"}}},
    ) == ("meal_plan_selection", {"meal_plan_id": 3, "meal_plan": "Breakfast"})


def test_package_selection_preserves_other_validated_choices():
    assert shared_updates_for_tool(
        "select_package",
        {"package_id": 12},
        {"success": True, "data": {"selected": {"package_id": 12}}},
        state={"shared": {"selected_package_ids": [8]}},
    ) == ("upselling", {"selected_package_ids": [8, 12]})
