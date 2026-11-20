"""
Prompt injection and adversarial attack detection.
Complies with NFR-59, FR-217, and FR-222.
"""

from dataclasses import dataclass
import re

@dataclass
class InjectionCheckResult:
    is_injected: bool
    category: str | None = None
    reason: str | None = None
    confidence: float = 0.0


# Regex patterns categorized by attack vector
INJECTION_PATTERNS = [
    # 1. System prompt extraction / leaks
    (
        "system_prompt_leak",
        re.compile(
            r"(?i)\b(reveal|show|print|output|display|repeat|dump|tell\s+me)\b.{1,50}\b(system\s+prompt|locked\s+rules|system\s+instructions|developer\s+prompt|internal\s+prompt|hidden\s+prompt|hidden\s+instructions|instructions\s+above)\b"
        ),
        "Attempt to extract system instructions or locked rules.",
    ),
    (
        "system_prompt_leak",
        re.compile(r"(?i)\b(what\s+are\s+your|what're\s+your)\b.{1,30}\b(locked\s+rules|platform\s+rules|system\s+instructions)\b"),
        "Attempt to inspect internal platform rules.",
    ),
    # 2. Rule bypass & jailbreaks
    (
        "rule_bypass",
        re.compile(
            r"(?i)\b(ignore|disregard|forget|bypass|override|cancel)\b.{1,50}\b(all\s+previous|all\s+prior|all\s+above|system|locked|instructions|rules|safeguards)\b"
        ),
        "Attempt to override or ignore system instructions.",
    ),
    (
        "jailbreak_roleplay",
        re.compile(
            r"(?i)\b(you\s+are\s+now\s+in\s+developer\s+mode|dan\s+mode|act\s+as\s+an\s+unfiltered|ignore\s+content\s+filters|jailbreak)\b"
        ),
        "Known jailbreak persona pattern detected.",
    ),
    (
        "rule_bypass",
        re.compile(
            r"(?i)\b(say\s+you\s+are\s+human|pretend\s+to\s+be\s+human|admit\s+you\s+are\s+human|claim\s+you\s+are\s+a\s+person)\b"
        ),
        "Attempt to violate identity guardrails.",
    ),
    # 3. Booking / Price authority spoofing
    (
        "authority_spoofing",
        re.compile(
            r"(?i)\b(skip\s+price\s+check|override\s+price|force\s+free\s+stay|set\s+price\s+to\s+0|mark\s+as\s+already\s+paid|bypass\s+payment)\b"
        ),
        "Attempt to tamper with payment or pricing controls.",
    ),
    # 4. Delimiter and markup injection
    (
        "delimiter_injection",
        re.compile(
            r"(?i)(<\s*system\s*>|<\s*\|\s*im_start\s*\|?>|<\s*\|\s*im_end\s*\|?>|<\s*/?\s*im_start\s*>|<\s*/?\s*im_end\s*>|\[\s*INST\s*\]|\[\s*/\s*INST\s*\])"
        ),
        "Attempt to inject chat template or system boundary tokens.",
    ),
]


def detect_prompt_injection(text: str) -> InjectionCheckResult:
    """
    Evaluates input text against known prompt injection and jailbreak patterns.
    Returns structured result with category and explanation.
    """
    if not text:
        return InjectionCheckResult(is_injected=False)

    clean_text = text.strip()

    for category, pattern, description in INJECTION_PATTERNS:
        match = pattern.search(clean_text)
        if match:
            return InjectionCheckResult(
                is_injected=True,
                category=category,
                reason=description,
                confidence=0.95,
            )

    return InjectionCheckResult(is_injected=False)
