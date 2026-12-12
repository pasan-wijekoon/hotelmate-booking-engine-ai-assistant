import asyncio
import contextvars
import logging
from types import SimpleNamespace

import httpx
import pytest
from test_action_gate import ORDER, Store

from backend.core.context import platform_context, session_context
from backend.gateway import (
    ActionGate,
    Caller,
    EgressPolicy,
    GateReason,
    GateRefused,
    GatewayRefused,
    GatewayRequest,
    GatewayUnavailable,
    Helper,
    Mode,
    ModeRegistry,
    OutboundGateway,
    RefusalReason,
    Scope,
    WriteTarget,
    build_gateway,
    check_ai_call,
    current_component,
    custom_assistant,
    custom_helper,
)
from backend.gateway.facts import EmailType
from backend.gateway.registry import DEFAULT_CALLERS

PMS = "https://pms.example"
AI = "https://ai.example"
REGISTRY = ModeRegistry()
BY_MODE = {
    mode: [c.caller_id for c in DEFAULT_CALLERS if c.mode is mode] for mode in Mode
}


@pytest.fixture(autouse=True)
def context():
    with session_context(1, "s1", "trace-1"):
        yield


def make_gateway(handler=None):
    seen: list[httpx.Request] = []

    async def record(request):
        seen.append(request)
        return handler(request) if handler else httpx.Response(200)

    async def resolve(_host, _port):
        return ["93.184.216.34"]

    gateway = OutboundGateway(
        EgressPolicy([PMS, AI]),
        ai_origins=[AI],
        resolver=resolve,
        transport=httpx.MockTransport(record),
    )
    return gateway, seen


def write(method="POST"):
    return GatewayRequest(method, f"{PMS}/api/thing")


async def refused(awaitable, reason=RefusalReason.MODE):
    with pytest.raises(GatewayRefused) as error:
        await awaitable
    assert error.value.reason is reason


# -- registration -------------------------------------------------------


def test_mode_table_is_pinned():
    """A mode change needs release sign-off (HL-12): update this on purpose."""
    assert {mode: sorted(ids) for mode, ids in BY_MODE.items()} == {
        Mode.RULES: [
            "backend",
            "booking",
            "input_check.mask",
            "payment",
            "platform_entry",
            "price_check",
            "rates_meal_plans",
            "reply_check.rules",
            "router",
            "session_manager",
            "stay_search.standard_check",
            "supervisor",
            "verifier",
        ],
        Mode.LANGUAGE: [
            "booking.phrase",
            "hotel_information.answer",
            "input_check.classifier",
            "language_detection",
            "rates_meal_plans.explain",
            "reply_check.classifier",
            "stay_search.extract",
        ],
        Mode.GOVERNED: [
            "hotel_information",
            "offers_upsell",
            "planner",
            "stay_search",
            "verifier.new_plan",
        ],
        Mode.HUMAN: ["human_checkpoint"],
    }


@pytest.mark.parametrize(
    "caller",
    [
        Caller("booking", Mode.GOVERNED, frozenset()),
        Caller("custom:x", Mode.RULES, frozenset()),
        Caller("custom_helper:x", Mode.GOVERNED, frozenset()),
        Caller("", Mode.RULES, frozenset()),
        Caller("y", "R", frozenset()),
    ],
)
def test_bad_registration_is_rejected(caller):
    with pytest.raises(ValueError):
        ModeRegistry().register(caller)


def test_unknown_component_cannot_run_and_scope_is_restored():
    with pytest.raises(GatewayRefused), REGISTRY.running("nobody"):
        pass
    with REGISTRY.running("booking"):
        with REGISTRY.running("booking.phrase"):
            assert current_component().mode is Mode.LANGUAGE
        assert current_component().caller_id == "booking"
    assert current_component() is None


# -- AI calls -----------------------------------------------------------


@pytest.mark.parametrize("caller_id", BY_MODE[Mode.RULES] + BY_MODE[Mode.HUMAN])
async def test_rules_and_human_components_cannot_call_ai(caller_id):
    gateway, seen = make_gateway()
    with REGISTRY.running(caller_id):
        await refused(gateway.send(GatewayRequest("POST", AI)))
        await refused(gateway.send(GatewayRequest("GET", AI)))
        with pytest.raises(GatewayRefused):
            check_ai_call()
    assert seen == []


@pytest.mark.parametrize("caller_id", BY_MODE[Mode.LANGUAGE] + BY_MODE[Mode.GOVERNED])
async def test_language_and_governed_components_may_call_ai(caller_id):
    gateway, seen = make_gateway()
    with REGISTRY.running(caller_id):
        await gateway.send(GatewayRequest("POST", AI))
    assert len(seen) == 1


async def test_ai_call_uses_the_innermost_component():
    gateway, seen = make_gateway()
    with REGISTRY.running("booking"), REGISTRY.running("booking.phrase"):
        await gateway.send(GatewayRequest("POST", AI))
    with REGISTRY.running("planner"), REGISTRY.running("router"):
        await refused(gateway.send(GatewayRequest("POST", AI)))
    assert len(seen) == 1


async def test_redirect_to_the_ai_service_is_checked():
    gateway, seen = make_gateway(
        lambda _: httpx.Response(302, headers={"location": AI})
    )
    with REGISTRY.running("booking"):
        await refused(gateway.send(GatewayRequest("GET", PMS)))
    assert len(seen) == 1


def test_platform_ai_call_needs_a_component():
    gateway, seen = make_gateway()

    async def job():
        with platform_context("job"):
            request = GatewayRequest("POST", AI, scope=Scope.PLATFORM)
            await refused(gateway.send(request))
            await gateway.send(GatewayRequest("POST", PMS, scope=Scope.PLATFORM))

    # A fresh context: no session is active, as in a background job.
    contextvars.Context().run(asyncio.run, job())
    assert [r.headers["host"] for r in seen] == ["pms.example"]


# -- writes at the gateway ----------------------------------------------


async def test_guest_turn_call_needs_a_component():
    gateway, seen = make_gateway()
    await refused(gateway.send(GatewayRequest("GET", PMS)))
    assert seen == []


@pytest.mark.parametrize("method", ["POST", "PUT", "PATCH", "DELETE"])
@pytest.mark.parametrize("caller_id", ["booking.phrase", "human_checkpoint"])
async def test_language_and_human_components_cannot_write(method, caller_id):
    gateway, seen = make_gateway()
    with REGISTRY.running(caller_id):
        await refused(gateway.send(write(method)))
    assert seen == []


async def test_language_component_may_read():
    gateway, _ = make_gateway()
    with REGISTRY.running("booking.phrase"):
        await gateway.send(GatewayRequest("GET", PMS))
        await gateway.send(GatewayRequest("POST", PMS, retry_safe=True))
        await refused(gateway.send(GatewayRequest("DELETE", PMS, retry_safe=True)))


@pytest.mark.parametrize("caller_id", BY_MODE[Mode.GOVERNED])
async def test_governed_write_without_approval_is_refused(caller_id):
    gateway, seen = make_gateway()
    with REGISTRY.running(caller_id):
        await refused(gateway.send(write()))
    assert seen == []


async def test_nesting_does_not_add_write_rights():
    gateway, seen = make_gateway()
    with REGISTRY.running("planner"), REGISTRY.running("booking"):
        await refused(gateway.send(write()))
    with REGISTRY.running("booking.phrase"), REGISTRY.running("booking"):
        await refused(gateway.send(write()))
    gate = ActionGate(Store())
    with REGISTRY.running("booking.phrase"), REGISTRY.running("booking"):
        await gate_refused(
            gate.authorize("booking", Helper.CREATE_RESERVATION, WriteTarget(ORDER)),
            GateReason.MODE,
        )
    assert seen == []


# -- writes through the action gate -------------------------------------


async def gate_refused(awaitable, reason):
    with pytest.raises(GateRefused) as error:
        await awaitable
    assert error.value.reason is reason


def custom_gate(store):
    gate = ActionGate(store)
    gate.register(custom_assistant("a"))
    gate.register(custom_helper("h"))
    return gate


async def test_approved_governed_write_passes_exactly_once():
    gateway, seen = make_gateway()
    gate = custom_gate(Store())

    async def call(permit):
        assert permit.approved and permit.caller_id == "custom:a"
        with gate.registry.running("custom_helper:h"):
            await gateway.send(write())
            await refused(gateway.send(write()))
            await refused(gateway.send(GatewayRequest("POST", AI)))

    await gate.run("custom:a", Helper.CREATE_RESERVATION, call, WriteTarget(ORDER))
    assert len(seen) == 1


async def test_unapproved_governed_write_is_refused_by_the_gate():
    store = Store(approval=None)
    gate = custom_gate(store)
    mail = WriteTarget(ORDER, email_type=EmailType.TRANSCRIPT)
    with gate.registry.running("custom:a"):
        await gate_refused(
            gate.authorize("custom:a", Helper.SEND_EMAIL, mail),
            GateReason.NO_APPROVAL,
        )
    assert store.claims == set()


async def test_grant_is_closed_after_run_and_bound_to_its_session():
    gateway, seen = make_gateway()
    gate = custom_gate(Store())
    release = asyncio.Event()
    late: list[asyncio.Task] = []

    async def later():
        await release.wait()
        await gateway.send(write())

    async def call(_permit):
        with session_context(2, "s1"):
            await refused(gateway.send(write()))
        late.append(asyncio.create_task(later()))

    await gate.run("custom:a", Helper.CREATE_RESERVATION, call, WriteTarget(ORDER))
    release.set()
    await refused(late[0])
    assert seen == []


async def test_component_cannot_borrow_another_caller_id():
    gate = ActionGate(Store())
    with REGISTRY.running("booking.phrase"):
        await gate_refused(
            gate.authorize("booking", Helper.CREATE_RESERVATION, WriteTarget(ORDER)),
            GateReason.NOT_ALLOWED,
        )


async def test_claim_is_kept_once_a_write_was_sent():
    gateway, _ = make_gateway()
    store = Store()
    gate = custom_gate(store)

    async def call(_permit):
        await gateway.send(write())
        await gateway.send(write())  # second use of the approval: refused

    with pytest.raises(GatewayRefused):
        await gate.run("custom:a", Helper.CREATE_RESERVATION, call, WriteTarget(ORDER))
    assert store.claims


@pytest.mark.parametrize(
    ("error", "kept"), [(httpx.ConnectError, False), (httpx.ReadError, True)]
)
async def test_claim_after_a_transport_failure(error, kept):
    def fail(request):
        raise error("x", request=request)

    gateway, _ = make_gateway(fail)
    store = Store()

    async def call(_permit):
        await gateway.send(write())

    with pytest.raises(GatewayUnavailable):
        await ActionGate(store).run(
            "booking", Helper.CREATE_RESERVATION, call, WriteTarget(ORDER)
        )
    assert bool(store.claims) is kept


# -- logs and settings --------------------------------------------------


async def test_logs_carry_caller_id_and_mode(caplog):
    gateway, _ = make_gateway()
    caplog.set_level(logging.INFO, logger="backend.gateway")
    with REGISTRY.running("router"):
        await gateway.send(GatewayRequest("GET", PMS))
        await refused(gateway.send(GatewayRequest("POST", AI)))
    assert "caller=router mode=R method=GET" in caplog.text
    assert "outbound refused trace_id=trace-1 caller=router mode=R" in caplog.text


async def test_ai_origins_come_from_settings():
    settings = SimpleNamespace(
        egress_allowed_origins=[],
        pms_login_url="",
        egress_private_origins=[],
        egress_proxy_url="",
        egress_rate_capacity=5,
        egress_rate_per_second=5.0,
        ai_service_origins=[AI],
    )
    gateway = build_gateway(settings)
    with REGISTRY.running("booking"):
        await refused(gateway.send(GatewayRequest("POST", AI)))
    await gateway.aclose()
