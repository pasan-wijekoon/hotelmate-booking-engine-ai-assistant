"""The single exit for outbound HTTP calls (DFD P7, P-52)."""

from backend.gateway.errors import (
    GatewayError,
    GatewayRefused,
    GatewayUnavailable,
    RefusalReason,
)
from backend.gateway.outbound import (
    GatewayLimits,
    GatewayRequest,
    GatewayResponse,
    OutboundGateway,
    Scope,
    build_gateway,
)
from backend.gateway.policy import EgressPolicy

__all__ = [
    "EgressPolicy",
    "GatewayError",
    "GatewayLimits",
    "GatewayRefused",
    "GatewayRequest",
    "GatewayResponse",
    "GatewayUnavailable",
    "OutboundGateway",
    "RefusalReason",
    "Scope",
    "build_gateway",
]
