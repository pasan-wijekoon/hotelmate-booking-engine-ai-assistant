"""
Tests for governance masking and card/PII protection.
Validates FR-143, NFR-43, and LIM-03.
"""

from backend.governance.masking import (
    contains_card_data,
    mask_card_numbers,
    mask_cvv,
    mask_pii,
    mask_all_sensitive,
    luhn_checksum_valid,
)


def test_luhn_checksum_valid():
    # Valid Visa test number
    assert luhn_checksum_valid("4532015112830366") is True
    # Invalid test numbers
    assert luhn_checksum_valid("4532015112830367") is False
    assert luhn_checksum_valid("1234567812345678") is False


def test_contains_card_data():
    valid_card = "4532 0151 1283 0366"
    text_with_card = f"Please charge my card {valid_card} for the booking."
    assert contains_card_data(text_with_card) is True

    # Random 16 digit non-card should return False
    random_digits = "Please note order number 1234567812345678"
    assert contains_card_data(random_digits) is False

    # Normal conversation without card
    assert contains_card_data("I want to book a deluxe room for 2 guests") is False


def test_mask_card_numbers():
    valid_card = "4532-0151-1283-0366"
    text = f"My card is {valid_card}."
    masked = mask_card_numbers(text)
    assert "**** **** **** 0366" in masked
    assert "4532" not in masked


def test_mask_cvv():
    text = "CVV: 123 and security code: 4567"
    masked = mask_cvv(text)
    assert "CVV: ***" in masked
    assert "security code: ***" in masked
    assert "123" not in masked
    assert "4567" not in masked


def test_mask_pii():
    text = "Send confirmation to john.doe@example.com please."
    masked = mask_pii(text)
    assert "j******e@example.com" in masked
    assert "john.doe@example.com" not in masked


def test_mask_all_sensitive():
    text = "Guest john.doe@example.com provided card 4532 0151 1283 0366 and CVV: 789"
    sanitized = mask_all_sensitive(text)
    assert "**** **** **** 0366" in sanitized
    assert "CVV: ***" in sanitized
    assert "j******e@example.com" in sanitized
