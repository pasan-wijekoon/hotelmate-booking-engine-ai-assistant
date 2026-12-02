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


def test_offer_writes_use_offer_owner():
    assert shared_updates_for_tool(
        "offer_rate_plans",
        {},
        {"success": True, "data": {"rate_plan_ids": [170, 398]}},
    ) == ("rate_plan_selection", {"offered_rate_plan_ids": [170, 398]})

    assert shared_updates_for_tool(
        "offer_meal_plans",
        {},
        {"success": True, "data": {"meal_plan_ids": [1, 2]}},
    ) == ("meal_plan_selection", {"offered_meal_plan_ids": [1, 2]})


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


def test_rooms_with_rates_result_persists_stay_and_party():
    from backend.agents.coordinator.state_writer import shared_updates_for_tool

    result = {"success": True, "data": {"room_types": [], "count": 0, "check_in": "2099-12-05",
                                        "check_out": "2099-12-08", "adults": 2, "children": 1}}
    writer, fields = shared_updates_for_tool("get_available_room_types_with_rates", {}, result, None)
    assert writer == "availability_check"
    assert fields["adults"] == 2 and fields["children"] == 1
    assert fields["check_in"].date().isoformat() == "2099-12-05"
    assert fields["check_out"].date().isoformat() == "2099-12-08"


def test_child_policy_does_not_change_guest_party():
    from backend.agents.coordinator.state_writer import shared_updates_for_tool

    result = {"success": True, "data": {"child_defined": False, "option_a_adults": 3, "option_a_children": 0}}
    assert shared_updates_for_tool("check_child_policy", {}, result, None) is None