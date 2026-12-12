from enum import StrEnum


class RefusalReason(StrEnum):
    CONTEXT = "CONTEXT"
    IDENTITY_MISMATCH = "IDENTITY_MISMATCH"
    NOT_ALLOWED = "NOT_ALLOWED"
    BLOCKED_ADDRESS = "BLOCKED_ADDRESS"
    BAD_REQUEST = "BAD_REQUEST"
    REDIRECT = "REDIRECT"
    RATE_LIMIT = "RATE_LIMIT"
    SIZE_LIMIT = "SIZE_LIMIT"
    LEASE = "LEASE"
    MODE = "MODE"


class GatewayError(Exception):
    """Base class. Messages never contain URLs' query strings, headers or bodies."""


class GatewayRefused(GatewayError):
    """The gateway's own rules stopped the call (or discarded its response)."""

    def __init__(self, reason: RefusalReason, detail: str):
        super().__init__(f"{reason.value}: {detail}")
        self.reason = reason
        self.detail = detail


class GatewayUnavailable(GatewayError):
    """Timeout or transport failure. A write may or may not have taken effect."""

    def __init__(self, detail: str, *, maybe_sent: bool):
        super().__init__(detail)
        self.maybe_sent = maybe_sent
