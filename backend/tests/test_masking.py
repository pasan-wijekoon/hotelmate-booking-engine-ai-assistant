from backend.core.logging import mask_card_numbers


def test_card_number_is_masked():
    assert "4111 1111 1111 1111" not in mask_card_numbers(
        "guest card 4111 1111 1111 1111"
    )
    assert "[CARD_REDACTED]" in mask_card_numbers("4111 1111 1111 1111")
