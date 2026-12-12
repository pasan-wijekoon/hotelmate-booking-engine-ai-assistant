from datetime import datetime
from typing import Literal

from beanie import Document
from pydantic import Field
from pymongo import ASCENDING, DESCENDING, IndexModel


def utc_now() -> datetime:
    return datetime.now(tz=__import__("datetime").timezone.utc)


class HotelLinkedModel(Document):
    hotel_id: int = Field(ge=-(2**63), lt=2**63)
    schema_version: int = 1

    class Settings:
        use_state_management = True


class Session(HotelLinkedModel):
    hotel_guid: str
    channel: Literal["ibe_chat"] = "ibe_chat"
    status: Literal["active", "closed"] = "active"
    language: Literal["en", "si", "ta", "de", "fr", "lt"] | None = None
    guest_email: str | None = None
    email_verified_at: datetime | None = None
    notice_version: str
    booking_stage: Literal[
        "searching",
        "rates",
        "summary",
        "reserving",
        "tentative",
        "paying",
        "paid",
        "closed",
    ] = "searching"
    order_reference: str | None = None
    reservation_id: str | None = None
    payplus_order_id: str | None = None
    booking_reference: str | None = None
    payment_status: Literal["pending", "paid", "failed", "expired"] | None = None
    payment_sessions_count: int = 0
    state_version: int = 1
    message_seq: int = 0
    outbox_seq: int = 0
    model_calls: int = 0
    tokens_used: int = 0
    created_at: datetime = Field(default_factory=utc_now)
    last_active_at: datetime = Field(default_factory=utc_now)
    retention_until: datetime
    recovery_reminders_sent: int = 0
    recovery_last_sent_at: datetime | None = None
    abandoned_at: datetime | None = None
    recovered_at: datetime | None = None
    closed_at: datetime | None = None
    state: dict = Field(default_factory=dict)

    class Settings(HotelLinkedModel.Settings):
        name = "sessions"
        indexes = [
            [("hotel_id", ASCENDING), ("last_active_at", DESCENDING)],
            [
                ("hotel_id", ASCENDING),
                ("booking_stage", ASCENDING),
                ("last_active_at", DESCENDING),
            ],
            [
                ("hotel_id", ASCENDING),
                ("payment_status", ASCENDING),
                ("last_active_at", DESCENDING),
            ],
            [("hotel_id", ASCENDING), ("guest_email", ASCENDING)],
            [("hotel_id", ASCENDING), ("order_reference", ASCENDING)],
        ]


class Message(HotelLinkedModel):
    session_id: str
    seq: int
    role: Literal["guest", "assistant", "system"]
    content: str
    content_type: Literal["text", "rich"] = "text"
    rich: dict | None = None
    price_objects: list[dict] = Field(default_factory=list)
    language: str | None = None
    orchestration_id: str | None = None
    created_at: datetime = Field(default_factory=utc_now)
    retention_until: datetime

    class Settings(HotelLinkedModel.Settings):
        name = "messages"
        indexes = [
            [("hotel_id", ASCENDING), ("session_id", ASCENDING), ("seq", ASCENDING)]
        ]


class Inbox(HotelLinkedModel):
    session_id: str
    message_id: str
    status: Literal["pending", "claimed", "done", "dead"] = "pending"
    payload: dict
    attempts: int = 0
    visible_at: datetime = Field(default_factory=utc_now)
    claimed_by: str | None = None
    created_at: datetime = Field(default_factory=utc_now)
    done_at: datetime | None = None
    expires_at: datetime | None = None

    class Settings(HotelLinkedModel.Settings):
        name = "inbox"
        indexes = [
            [("session_id", ASCENDING), ("message_id", ASCENDING)],
            [
                ("session_id", ASCENDING),
                ("status", ASCENDING),
                ("created_at", ASCENDING),
            ],
            [("hotel_id", ASCENDING), ("status", ASCENDING), ("visible_at", ASCENDING)],
            IndexModel([("expires_at", ASCENDING)], expireAfterSeconds=0),
        ]


class Outbox(HotelLinkedModel):
    session_id: str
    seq: int
    type: Literal["reply", "status", "payment", "typing", "error"]
    payload: dict
    created_at: datetime = Field(default_factory=utc_now)
    expires_at: datetime

    class Settings(HotelLinkedModel.Settings):
        name = "outbox"
        indexes = [
            [("session_id", ASCENDING), ("seq", ASCENDING)],
            IndexModel([("expires_at", ASCENDING)], expireAfterSeconds=0),
        ]


class SessionLease(HotelLinkedModel):
    owner: str
    lease_epoch: int
    heartbeat_at: datetime = Field(default_factory=utc_now)
    expires_at: datetime

    class Settings(HotelLinkedModel.Settings):
        name = "session_leases"
        indexes = [[("hotel_id", ASCENDING), ("expires_at", ASCENDING)]]


class ControlSession(Document):
    token_digest: str
    session_id: str
    pms_token_encrypted: str
    user_id: str
    role: Literal["owner", "admin", "superadmin"]
    hotel_id: int | None = None
    hotel_ids: list[int] = Field(default_factory=list)
    expires_at: datetime
    schema_version: int = 1
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)

    class Settings:
        name = "control_sessions"
        indexes = [
            IndexModel([("token_digest", ASCENDING)], unique=True),
            IndexModel([("session_id", ASCENDING)], unique=True),
            IndexModel([("expires_at", ASCENDING)], expireAfterSeconds=0),
        ]


class Hotel(Document):
    hotel_id: int
    hotel_guid: str
    status: Literal["active", "inactive", "offboarding"] = "active"
    offboard_due_at: datetime | None = None
    ai_daily_token_cap: int = 20_000_000
    ai_monthly_token_quota: int = 600_000_000
    schema_version: int = 1
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)

    class Settings:
        name = "hotels"
        indexes = [
            IndexModel([("hotel_guid", ASCENDING)], unique=True),
            [("status", ASCENDING), ("offboard_due_at", ASCENDING)],
        ]


class RateBucket(Document):
    tokens: float
    refilled_at: datetime
    expires_at: datetime

    class Settings:
        name = "rate_buckets"
        indexes = [IndexModel([("expires_at", ASCENDING)], expireAfterSeconds=0)]


class Job(HotelLinkedModel):
    kind: str
    session_id: str | None = None
    status: Literal["pending", "claimed", "done", "failed", "dead"] = "pending"
    run_at: datetime
    visible_at: datetime
    attempts: int = 0
    max_attempts: int = 5
    dedupe_key: str | None = None
    claimed_by: str | None = None
    last_error: str | None = None
    payload: dict = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=utc_now)
    completed_at: datetime | None = None
    expires_at: datetime

    class Settings(HotelLinkedModel.Settings):
        name = "jobs"
        indexes = [
            [("status", ASCENDING), ("run_at", ASCENDING)],
            IndexModel([("dedupe_key", ASCENDING)], unique=True, sparse=True),
            [("hotel_id", ASCENDING), ("kind", ASCENDING), ("status", ASCENDING)],
            IndexModel([("expires_at", ASCENDING)], expireAfterSeconds=0),
        ]


class Transcript(HotelLinkedModel):
    session_id: str
    guest_email: str | None = None
    content_ref: str
    saved_at: datetime = Field(default_factory=utc_now)
    retention_until: datetime

    class Settings(HotelLinkedModel.Settings):
        name = "transcripts"
        indexes = [
            [("hotel_id", ASCENDING), ("saved_at", DESCENDING)],
            [("hotel_id", ASCENDING), ("session_id", ASCENDING)],
            [("hotel_id", ASCENDING), ("guest_email", ASCENDING)],
        ]


class Rating(HotelLinkedModel):
    session_id: str
    message_id: str | None = None
    kind: Literal["thumb", "csat"]
    value: int
    cause_label: str | None = None
    review_status: Literal["open", "reviewed"] = "open"
    created_at: datetime = Field(default_factory=utc_now)
    retention_until: datetime

    class Settings(HotelLinkedModel.Settings):
        name = "ratings"
        indexes = [
            [
                ("hotel_id", ASCENDING),
                ("review_status", ASCENDING),
                ("created_at", ASCENDING),
            ],
            [("hotel_id", ASCENDING), ("kind", ASCENDING), ("created_at", ASCENDING)],
        ]


class EmailOtp(HotelLinkedModel):
    email_hash: str
    code_hash: str
    attempts: int = 0
    expires_at: datetime
    created_at: datetime = Field(default_factory=utc_now)

    class Settings(HotelLinkedModel.Settings):
        name = "email_otps"
        indexes = [IndexModel([("expires_at", ASCENDING)], expireAfterSeconds=0)]


class OrchestrationRecord(HotelLinkedModel):
    session_id: str
    message_id: str
    started_at: datetime = Field(default_factory=utc_now)
    completed_at: datetime | None = None
    signals: list[str] = Field(default_factory=list)
    content_expires_at: datetime | None = None
    expires_at: datetime

    class Settings(HotelLinkedModel.Settings):
        name = "orchestration_records"
        indexes = [
            [
                ("hotel_id", ASCENDING),
                ("session_id", ASCENDING),
                ("message_id", ASCENDING),
            ],
            [("hotel_id", ASCENDING), ("started_at", DESCENDING)],
            [
                ("hotel_id", ASCENDING),
                ("signals", ASCENDING),
                ("started_at", DESCENDING),
            ],
            IndexModel([("expires_at", ASCENDING)], expireAfterSeconds=0),
        ]


class RunRecord(HotelLinkedModel):
    kind: Literal["default", "custom"]
    session_id: str
    assistant_id: str
    assistant_version: str
    status: str
    started_at: datetime = Field(default_factory=utc_now)
    completed_at: datetime | None = None
    expires_at: datetime
    content_expires_at: datetime | None = None

    class Settings(HotelLinkedModel.Settings):
        name = "run_records"
        indexes = [
            [("hotel_id", ASCENDING), ("kind", ASCENDING), ("started_at", DESCENDING)],
            [("hotel_id", ASCENDING), ("session_id", ASCENDING)],
            IndexModel([("expires_at", ASCENDING)], expireAfterSeconds=0),
        ]


class SafetySignal(HotelLinkedModel):
    status: Literal["open", "reviewed", "issue_created"] = "open"
    signal_type: str
    details: dict = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=utc_now)

    class Settings(HotelLinkedModel.Settings):
        name = "safety_signals"
        indexes = [[("status", ASCENDING), ("created_at", ASCENDING)]]


class Document(HotelLinkedModel):
    doc_id: str
    version: str
    status: Literal["queued", "parsing", "embedding", "ready", "failed", "deleted"] = (
        "queued"
    )
    language: Literal["en", "si", "ta", "de", "fr", "lt"] = "en"
    file_name: str
    gridfs_id: str
    created_at: datetime = Field(default_factory=utc_now)

    class Settings(HotelLinkedModel.Settings):
        name = "documents"
        indexes = [
            [("hotel_id", ASCENDING), ("doc_id", ASCENDING), ("version", ASCENDING)],
            [("hotel_id", ASCENDING), ("status", ASCENDING), ("language", ASCENDING)],
        ]


class CustomAssistant(HotelLinkedModel):
    name: str
    enabled: bool = False
    active_version: str | None = None

    class Settings(HotelLinkedModel.Settings):
        name = "custom_assistants"
        indexes = [
            [("hotel_id", ASCENDING), ("enabled", ASCENDING)],
            [("hotel_id", ASCENDING), ("name", ASCENDING)],
        ]


class CustomHelper(HotelLinkedModel):
    name: str
    enabled: bool = False
    active_version: str | None = None

    class Settings(HotelLinkedModel.Settings):
        name = "custom_helpers"
        indexes = [
            [("hotel_id", ASCENDING), ("enabled", ASCENDING)],
            [("hotel_id", ASCENDING), ("name", ASCENDING)],
        ]


class CustomVersion(HotelLinkedModel):
    item_id: str
    version_no: int
    status: str
    content_hash: str
    submitted_at: datetime | None = None

    class Settings(HotelLinkedModel.Settings):
        name = "custom_versions"
        indexes = [
            [
                ("hotel_id", ASCENDING),
                ("item_id", ASCENDING),
                ("version_no", ASCENDING),
            ],
            [("status", ASCENDING), ("submitted_at", ASCENDING)],
        ]


class HelperSecret(HotelLinkedModel):
    helper_id: str
    name: str
    ciphertext: str

    class Settings(HotelLinkedModel.Settings):
        name = "helper_secrets"
        indexes = [
            [("hotel_id", ASCENDING), ("helper_id", ASCENDING), ("name", ASCENDING)]
        ]


class PmsApiConfig(HotelLinkedModel):
    version: int
    payload: dict
    is_live: bool = False

    class Settings(HotelLinkedModel.Settings):
        name = "pms_api_configs"
        indexes = [
            [("hotel_id", ASCENDING), ("version", ASCENDING)],
            [("hotel_id", ASCENDING), ("is_live", ASCENDING)],
        ]


class Lead(HotelLinkedModel):
    email_hash: str
    marketing_consent: bool
    created_at: datetime = Field(default_factory=utc_now)
    retention_until: datetime

    class Settings(HotelLinkedModel.Settings):
        name = "leads"
        indexes = [
            [
                ("hotel_id", ASCENDING),
                ("marketing_consent", ASCENDING),
                ("created_at", DESCENDING),
            ],
            [("hotel_id", ASCENDING), ("email_hash", ASCENDING)],
        ]


class HotelSettings(HotelLinkedModel):
    settings: dict = Field(default_factory=dict)

    class Settings(HotelLinkedModel.Settings):
        name = "hotel_settings"
        indexes = [[("hotel_id", ASCENDING)]]


class HotelDailyStats(HotelLinkedModel):
    date: str
    counters: dict = Field(default_factory=dict)

    class Settings(HotelLinkedModel.Settings):
        name = "hotel_daily_stats"
        indexes = [[("hotel_id", ASCENDING), ("date", ASCENDING)]]


class AiUsageDaily(HotelLinkedModel):
    date: str
    model_calls: int = 0
    tokens_in: int = 0
    tokens_out: int = 0
    cap_warning_sent_at: datetime | None = None
    expires_at: datetime

    class Settings(HotelLinkedModel.Settings):
        name = "ai_usage_daily"
        indexes = [[("hotel_id", ASCENDING), ("date", ASCENDING)]]


class GuestDataRequest(HotelLinkedModel):
    email_hash: str
    request_type: Literal["export", "delete"]
    status: Literal["pending", "verified", "processing", "completed", "failed"] = (
        "pending"
    )
    due_at: datetime
    completed_at: datetime | None = None
    export_expires_at: datetime | None = None
    created_at: datetime = Field(default_factory=utc_now)

    class Settings(HotelLinkedModel.Settings):
        name = "guest_data_requests"
        indexes = [
            [
                ("hotel_id", ASCENDING),
                ("status", ASCENDING),
                ("due_at", ASCENDING),
            ],
            [("hotel_id", ASCENDING), ("email_hash", ASCENDING)],
        ]


class OrderReference(HotelLinkedModel):
    order_reference: str
    session_id: str
    created_at: datetime = Field(default_factory=utc_now)
    expires_at: datetime

    class Settings(HotelLinkedModel.Settings):
        name = "order_references"
        indexes = [
            [("hotel_id", ASCENDING), ("order_reference", ASCENDING)],
            IndexModel([("expires_at", ASCENDING)], expireAfterSeconds=0),
        ]


class LeaderLease(Document):
    owner: str
    lease_epoch: int = 1
    expires_at: datetime

    class Settings:
        name = "leases"
        indexes = [IndexModel([("expires_at", ASCENDING)], expireAfterSeconds=0)]


# ruff: noqa: RUF012