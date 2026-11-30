"""
PII and Cardholder data masking and sanitization.
Complies with FR-143, NFR-43, and LIM-03.
"""

import re

# Luhn algorithm validation for credit/debit card numbers
def luhn_checksum_valid(card_number_digits: str) -> bool:
    """Verifies Luhn checksum of a numeric string."""
    digits = [int(d) for d in card_number_digits]
    checksum = 0
    reverse_digits = digits[::-1]
    for i, d in enumerate(reverse_digits):
        if i % 2 == 1:
            doubled = d * 2
            checksum += doubled if doubled < 10 else doubled - 9
        else:
            checksum += d
    return checksum % 10 == 0


def contains_card_data(text: str) -> bool:
    """
    Checks if text contains candidate credit/debit card numbers (13-19 digits).
    Uses regex pattern match followed by Luhn validation to minimize false positives.
    """
    if not text:
        return False
    # Pattern matching 13 to 19 digits with optional spaces or hyphens
    card_pattern = r'\b(?:\d[ -]*?){13,19}\b'
    for match in re.finditer(card_pattern, text):
        clean_digits = re.sub(r'\D', '', match.group(0))
        if 13 <= len(clean_digits) <= 19 and luhn_checksum_valid(clean_digits):
            return True
    return False


def mask_card_numbers(text: str) -> str:
    """
    Masks credit/debit card numbers with Luhn verification,
    replacing valid card numbers with **** **** **** 1234.
    """
    if not text:
        return ""
    card_pattern = r'\b(?:\d[ -]*?){13,19}\b'

    def _replace_card(match: re.Match) -> str:
        clean_digits = re.sub(r'\D', '', match.group(0))
        if 13 <= len(clean_digits) <= 19 and luhn_checksum_valid(clean_digits):
            return f"**** **** **** {clean_digits[-4:]}"
        return match.group(0)

    return re.sub(card_pattern, _replace_card, text)


def mask_cvv(text: str) -> str:
    """Masks CVV/CVC/security codes."""
    if not text:
        return ""
    return re.sub(
        r'(?i)\b(cvv|cvc|security\s*code|cid)[:=\s]+(\d{3,4})\b',
        r'\1: ***',
        text
    )


def mask_all_sensitive(text: str) -> str:
    """Mask payment card numbers and security codes."""
    step1 = mask_card_numbers(text)
    step2 = mask_cvv(step1)
    return step2
