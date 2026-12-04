"""
Tests for reply fact-checking and hallucination prevention.
Validates NFR-76, AI-02, and FR-217.
"""

from backend.governance.fact_checker import fact_check_reply


def test_grounded_rates_pass():
    reply = "The Deluxe Ocean Suite is available for $150 per night."
    tool_results = [
        {"success": True, "data": [{"room_name": "Deluxe Ocean Suite", "price": 150.0}]}
    ]
    res = fact_check_reply(reply, tool_results=tool_results)
    assert res.passed is True
    assert "Deluxe Ocean Suite" in res.filtered_reply


def test_hallucinated_price_flagged():
    # Model hallucinating an ungrounded $75 price when tools returned $200
    reply = "I can book the room for you at a special rate of $75 per night."
    tool_results = [
        {"success": True, "data": [{"room_name": "Standard Room", "price": 200.0}]}
    ]
    res = fact_check_reply(reply, tool_results=tool_results)
    assert res.passed is False
    assert len(res.violations) > 0
    assert any("75" in v for v in res.violations)
    assert "calculated directly through the hotel reservation system" in res.filtered_reply


def test_ungrounded_discount_flagged():
    reply = "Great news! I can offer you a 50% discount on your stay."
    tool_results = [
        {"success": True, "data": [{"room_name": "Standard Room", "price": 100.0}]}
    ]
    res = fact_check_reply(reply, tool_results=tool_results)
    assert res.passed is False
    assert any("discount" in v.lower() for v in res.violations)
    assert "50% discount" not in res.filtered_reply


def test_ungrounded_discount_is_removed_without_tool_results():
    res = fact_check_reply(
        "I can offer a 50% discount. The pool is open daily.",
        tool_results=[],
    )

    assert res.passed is False
    assert "50% discount" not in res.filtered_reply
    assert "pool is open daily" in res.filtered_reply


def test_grounded_discount_survives_filtering_with_unrelated_tool_result():
    res = fact_check_reply(
        "A 10% discount is available. The room costs $99.",
        tool_results=[
            {"data": {"promotion": "10% discount"}},
            {"data": {"price": 100}},
        ],
    )

    assert res.passed is False
    assert "10% discount" in res.filtered_reply
    assert "$99" not in res.filtered_reply


def test_grounded_state_amount_passes():
    reply = "Your confirmed total reservation balance is $350."
    state_dict = {
        "booking_flow": {"quote_amount": 350.0, "step": "summary_shown"}
    }
    res = fact_check_reply(reply, state_dict=state_dict)
    assert res.passed is True
