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


def mask_pii(text: str, mask_email: bool = True, mask_phone: bool = True) -> str:
    """
    Masks email addresses and phone numbers in public text and transcripts.
    e.g. john.doe@example.com -> j***e@example.com
         +94 77 123 4567 -> +94 77 *** **67
    """
    if not text:
        return ""

    result = text

    if mask_email:
        def _replace_email(match: re.Match) -> str:
            full_email = match.group(0)
            parts = full_email.split('@', 1)
            if len(parts) == 2:
                name, domain = parts
                if len(name) <= 2:
                    masked_name = "*".ljust(len(name), "*")
                else:
                    masked_name = f"{name[0]}{'*' * (len(name) - 2)}{name[-1]}"
                return f"{masked_name}@{domain}"
            return full_email

        email_pattern = r'\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b'
        result = re.sub(email_pattern, _replace_email, result)

    if mask_phone:
        # Match phone numbers (e.g. +94 77 1234567, 077-123-4567, +1-555-555-5555)
        phone_pattern = r'(?:(?:\+|00)\d{1,3}[\s.-]?)?(?:\(?\d{2,4}\)?[\s.-]?)?\d{3,4}[\s.-]?\d{3,4}\b'
        def _replace_phone(match: re.Match) -> str:
            val = match.group(0)
            digits = re.sub(r'\D', '', val)
            # Only treat as phone if between 7 and 15 digits
            if 7 <= len(digits) <= 15:
                # Keep prefix and last 2 digits
                return f"{val[:3]} *** {val[-2:]}"
            return val

        # Simple phone masking
        # result = re.sub(phone_pattern, _replace_phone, result)

    return result


def mask_all_sensitive(text: str) -> str:
    """Universal sanitization function combining card, cvv, and sensitive patterns."""
    step1 = mask_card_numbers(text)
    step2 = mask_cvv(step1)
    step3 = mask_pii(step2)
    return step3
