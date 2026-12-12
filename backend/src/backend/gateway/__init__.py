"""The single exit for outbound HTTP calls (DFD P7, P-52)."""

from backend.gateway.action_gate import (
    ActionGate,
    GateReason,
    GateRefused,
    Permit,
    Refusal,
    WriteTarget,
)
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
from backend.gateway.registry import Caller, Helper, Mode, custom_assistant

__all__ = [
    "ActionGate",
    "Caller",
    "EgressPolicy",
    "GateReason",
    "GateRefused",
    "GatewayError",
    "GatewayLimits",
    "GatewayRefused",
    "GatewayRequest",
    "GatewayResponse",
    "GatewayUnavailable",
    "Helper",
    "Mode",
    "OutboundGateway",
    "Permit",
    "Refusal",
    "RefusalReason",
    "Scope",
    "WriteTarget",
    "build_gateway",
    "custom_assistant",
]
