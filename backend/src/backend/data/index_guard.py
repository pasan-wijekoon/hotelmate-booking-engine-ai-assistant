import re
from pathlib import Path

TENANT_COLLECTION_NAMES = {
    "sessions",
    "messages",
    "inbox",
    "outbox",
    "session_leases",
    "transcripts",
    "ratings",
    "email_otps",
    "orchestration_records",
    "run_records",
    "safety_signals",
    "documents",
    "custom_assistants",
    "custom_helpers",
    "custom_versions",
    "helper_secrets",
    "pms_api_configs",
    "leads",
    "hotels",
    "hotel_settings",
    "hotel_daily_stats",
    "guest_data_requests",
    "order_references",
    "jobs",
    "ai_usage_daily",
}


def scan_for_raw_collection_access(root: str) -> list[str]:
    violations: list[str] = []
    for path in Path(root).rglob("*.py"):
        if "backend/data/" in str(path).replace("\\", "/"):
            continue
        text = path.read_text(encoding="utf-8")
        if re.search(r"\b(?:get_collection|db\[[^\]]+\])\b", text):
            violations.append(str(path))
    return violations
