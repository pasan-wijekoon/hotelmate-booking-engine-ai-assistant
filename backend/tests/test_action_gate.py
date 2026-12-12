import asyncio
from dataclasses import replace
from decimal import Decimal

import pytest

from backend.core.context import session_context
from backend.gateway import (
    ActionGate,
    GateReason,
    GateRefused,
    GatewayRefused,
    GatewayUnavailable,
    Helper,
    Mode,
    ModeRegistry,
    RefusalReason,
    WriteTarget,
    custom_assistant,
)
from backend.gateway.facts import (
    AlertTrigger,
    Approval,
    ApprovalSource,
    EmailFacts,
    EmailType,
    OrderFacts,
    PaymentResult,
    Reservation,
    ReservationStatus,
    Summary,
    Upsell,
)
from backend.gateway.registry import Caller
from backend.gateway.search_budget import (
    SearchBudget,
    SearchLimits,
    StopReason,
    candidate_id,
)

ORDER = "ord-1"
UPSELL = Upsell("spa", Decimal("20.00"), "USD", 7, "Package: Spa (Qty: 1)")
SUMMARY = Summary(
    "sum-1",
    2,
    Decimal("150.00"),
    "USD",
    {"rooms": ["DLX"]},
    (UPSELL,),
    rechecked_version=2,
)
APPROVAL = Approval("sum-1", 2, ApprovalSource.WIDGET_BUTTON, 1, "s1", "evt-1")
TENTATIVE = Reservation(900, ReservationStatus.TENTATIVE)
PAID = Reservation(900, ReservationStatus.PAID, 1, 2, 3, "H1")
RESULT = PaymentResult(True, 900, Decimal("150.00"), "USD", "s1")


class Store:
    """In-memory GateStore holding data for hotel 1, session s1."""

    def __init__(self, **changes):
        self.facts = OrderFacts(
            ORDER,
            SUMMARY,
            APPROVAL,
            customer_info={"email": "g@example.com"},
            redirect_url="https://ibe.example/return",
        )
        self.facts = replace(self.facts, **changes)
        self.emails = EmailFacts("g@example.com", "new@example.com", False, "h@x.com")
        self.claims: set[tuple[int, str]] = set()
        self.candidates = 0

    async def order(self, hotel_id, session_id, order_reference):
        if (hotel_id, session_id, order_reference) != (1, "s1", ORDER):
            return None
        return self.facts

    async def email(self, _hotel_id, _session_id):
        return self.emails

    async def claim(self, hotel_id, key):
        await asyncio.sleep(0)
        if (hotel_id, key) in self.claims:
            return False
        self.claims.add((hotel_id, key))
        return True

    async def release(self, hotel_id, key):
        self.claims.discard((hotel_id, key))

    async def reserve_candidates(self, _hotel_id, _session_id, count, limit):
        if self.candidates + count > limit:
            return False
        self.candidates += count
        return True


@pytest.fixture(autouse=True)
def context():
    with session_context(1, "s1", "trace-1"):
        yield


def target(**kwargs):
    return WriteTarget(ORDER, **kwargs)


async def refused(awaitable, reason):
    with pytest.raises(GateRefused) as error:
        await awaitable
    assert error.value.reason is reason
    return error.value


# -- allow-list and mode ------------------------------------------------


@pytest.mark.parametrize(
    ("caller", "helper"),
    [
        ("stay_search", Helper.CREATE_RESERVATION),
        ("offers_upsell", Helper.SEND_EMAIL),
        ("hotel_information", Helper.ROOM_AVAILABILITY),
        ("payment", Helper.SET_RESERVATION_PAID),
        ("nobody", Helper.HOTEL_PROFILE),
    ],
)
async def test_allow_list(caller, helper):
    gate = ActionGate(Store())
    await refused(gate.authorize(caller, helper, target()), GateReason.NOT_ALLOWED)


async def test_read_helper_is_allowed():
    permit = await ActionGate(Store()).authorize("stay_search", Helper.ROOM_TYPES)
    assert permit.hotel_id == 1 and permit.claim_key is None


@pytest.mark.parametrize("mode", [Mode.LANGUAGE, Mode.HUMAN])
async def test_language_and_human_components_cannot_write(mode):
    caller = Caller("x", mode, frozenset(Helper))
    gate = ActionGate(Store(), registry=ModeRegistry([caller]))
    await refused(
        gate.authorize("x", Helper.CREATE_RESERVATION, target()), GateReason.MODE
    )


async def test_context_is_required_and_other_hotels_see_nothing():
    gate = ActionGate(Store())
    with session_context(2, "s1"):
        await refused(
            gate.authorize("booking", Helper.CREATE_RESERVATION, target()),
            GateReason.STATE,
        )


# -- approvals ----------------------------------------------------------


@pytest.mark.parametrize(
    "approval",
    [
        None,
        replace(APPROVAL, version=1),
        replace(APPROVAL, object_id="other"),
        replace(APPROVAL, hotel_id=2),
        replace(APPROVAL, session_id="s2"),
        replace(APPROVAL, source=ApprovalSource.CONTROL_PANEL),
    ],
)
@pytest.mark.parametrize(
    "helper",
    [Helper.CREATE_RESERVATION, Helper.SET_RESERVATION_PAID, Helper.POST_CHARGE],
)
async def test_write_without_matching_approval(approval, helper):
    gate = ActionGate(Store(approval=approval))
    await refused(gate.authorize("booking", helper, target()), GateReason.NO_APPROVAL)


# -- each write ---------------------------------------------------------


async def test_reservation_is_filled_by_code_and_claimed_once():
    gate = ActionGate(Store())
    results = await asyncio.gather(
        *(
            gate.authorize("booking", Helper.CREATE_RESERVATION, target())
            for _ in range(2)
        ),
        return_exceptions=True,
    )
    permit, error = results
    assert permit.arguments["status"] == "Tentative"
    assert permit.arguments["total"] == Decimal("150.00")
    assert error.reason is GateReason.DUPLICATE


@pytest.mark.parametrize(
    "changes",
    [
        {"summary": replace(SUMMARY, rechecked_version=1)},
        {"reservation": TENTATIVE},
    ],
)
async def test_reservation_preconditions(changes):
    gate = ActionGate(Store(**changes))
    await refused(
        gate.authorize("booking", Helper.CREATE_RESERVATION, target()),
        GateReason.STATE,
    )


async def test_payment_session_amount_and_order_id():
    gate = ActionGate(Store(reservation=TENTATIVE))
    permit = await gate.authorize("payment", Helper.CREATE_PAYMENT_SESSION, target())
    assert permit.arguments["orderId"] == 900
    assert permit.arguments["amount"] == Decimal("150.00")


@pytest.mark.parametrize(
    "changes",
    [
        {"reservation": None},
        {"reservation": PAID},
        {"payment_sessions": 3, "last_session_expired": True},
        {"payment_sessions": 1},
        {"redirect_url": None},
    ],
)
async def test_payment_session_preconditions(changes):
    gate = ActionGate(Store(**{"reservation": TENTATIVE, **changes}))
    await refused(
        gate.authorize("payment", Helper.CREATE_PAYMENT_SESSION, target()),
        GateReason.STATE,
    )


async def test_set_paid_is_disabled_by_default():
    gate = ActionGate(Store(reservation=TENTATIVE, payment_result=RESULT))
    await refused(
        gate.authorize("booking", Helper.SET_RESERVATION_PAID, target()),
        GateReason.DISABLED,
    )


@pytest.mark.parametrize(
    "result",
    [
        None,
        replace(RESULT, verified=False),
        replace(RESULT, amount=Decimal("1.00")),
        replace(RESULT, currency="LKR"),
        replace(RESULT, order_id=1),
        replace(RESULT, session_id="s2"),
    ],
)
async def test_set_paid_needs_matching_verified_payment(result):
    store = Store(reservation=TENTATIVE, payment_result=result)
    gate = ActionGate(store, paid_write_enabled=True)
    await refused(
        gate.authorize("booking", Helper.SET_RESERVATION_PAID, target()),
        GateReason.STATE,
    )


async def test_set_paid_allowed_when_everything_matches():
    store = Store(reservation=TENTATIVE, payment_result=RESULT)
    gate = ActionGate(store, paid_write_enabled=True)
    permit = await gate.authorize("booking", Helper.SET_RESERVATION_PAID, target())
    assert permit.arguments == {"reservationId": 900, "status": "Paid"}


async def test_post_charge_rules():
    gate = ActionGate(Store(reservation=PAID))
    charge = target(package_id="spa")
    permit = await gate.authorize("booking", Helper.POST_CHARGE, charge)
    assert permit.arguments["amount"] == Decimal("20.00")
    await refused(
        gate.authorize("booking", Helper.POST_CHARGE, charge), GateReason.DUPLICATE
    )
    await refused(
        gate.authorize("booking", Helper.POST_CHARGE, target(package_id="golf")),
        GateReason.STATE,
    )
    already = replace(PAID, charged_packages=frozenset({"spa"}))
    await refused(
        ActionGate(Store(reservation=already)).authorize(
            "booking", Helper.POST_CHARGE, charge
        ),
        GateReason.DUPLICATE,
    )


# -- email --------------------------------------------------------------


@pytest.mark.parametrize(
    ("kind", "recipient"),
    [
        (EmailType.OTP, "new@example.com"),
        (EmailType.TRANSCRIPT, "g@example.com"),
    ],
)
async def test_email_recipient_comes_from_records(kind, recipient):
    permit = await ActionGate(Store()).authorize(
        "backend", Helper.SEND_EMAIL, WriteTarget(email_type=kind)
    )
    assert permit.arguments["recipient"] == recipient


async def test_recovery_needs_consent():
    store = Store()
    gate = ActionGate(store)
    recovery = WriteTarget(email_type=EmailType.RECOVERY)
    await refused(
        gate.authorize("backend", Helper.SEND_EMAIL, recovery), GateReason.STATE
    )
    store.emails = replace(store.emails, marketing_consent=True)
    await gate.authorize("backend", Helper.SEND_EMAIL, recovery)


async def test_hotel_alert_needs_trigger_and_is_sent_once():
    trigger = AlertTrigger.PAID_NOT_BOOKED
    alert = target(email_type=EmailType.HOTEL_ALERT, alert_trigger=trigger)
    await refused(
        ActionGate(Store()).authorize("backend", Helper.SEND_EMAIL, alert),
        GateReason.STATE,
    )
    gate = ActionGate(Store(alert_triggers=frozenset({trigger})))
    permit = await gate.authorize("backend", Helper.SEND_EMAIL, alert)
    assert permit.arguments["recipient"] == "h@x.com"
    await refused(
        gate.authorize("backend", Helper.SEND_EMAIL, alert), GateReason.DUPLICATE
    )


async def test_confirmation_needs_paid_reservation():
    mail = target(email_type=EmailType.CONFIRMATION)
    await refused(
        ActionGate(Store(reservation=TENTATIVE)).authorize(
            "booking", Helper.SEND_EMAIL, mail
        ),
        GateReason.STATE,
    )
    await ActionGate(Store(reservation=PAID)).authorize(
        "booking", Helper.SEND_EMAIL, mail
    )


async def test_governed_component_needs_approval_even_for_email():
    gate = ActionGate(Store(approval=None))
    gate.register(custom_assistant("abc"))
    await refused(
        gate.authorize(
            "custom:abc",
            Helper.SEND_EMAIL,
            target(email_type=EmailType.TRANSCRIPT),
        ),
        GateReason.NO_APPROVAL,
    )
    with pytest.raises(ValueError):
        gate.register(custom_assistant("abc"))


# -- run() and claims ---------------------------------------------------


@pytest.mark.parametrize(
    ("error", "kept"),
    [
        (GatewayRefused(RefusalReason.RATE_LIMIT, "x"), False),
        (GatewayRefused(RefusalReason.SIZE_LIMIT, "x"), True),
        (GatewayUnavailable("x", maybe_sent=False), False),
        (GatewayUnavailable("x", maybe_sent=True), True),
        (RuntimeError("unknown outcome"), True),
    ],
)
async def test_claim_is_freed_only_when_nothing_was_sent(error, kept):
    store = Store()
    gate = ActionGate(store)

    async def fail(_permit):
        raise error

    with pytest.raises(type(error)):
        await gate.run("booking", Helper.CREATE_RESERVATION, fail, target())
    assert bool(store.claims) is kept


async def test_refusals_reach_the_recorder():
    seen = []

    async def record(refusal):
        seen.append(refusal)

    gate = ActionGate(Store(approval=None), recorder=record)
    await refused(
        gate.authorize("booking", Helper.CREATE_RESERVATION, target()),
        GateReason.NO_APPROVAL,
    )
    assert (seen[0].hotel_id, seen[0].trace_id) == (1, "trace-1")


# -- search budget ------------------------------------------------------


def stays(start, count):
    return [
        {
            "rooms": [{"roomTypeId": 1, "adults": 2}],
            "checkIn": f"d{n}",
            "checkOut": "z",
        }
        for n in range(start, start + count)
    ]


async def search(gate, batch, message="m1"):
    return await gate.authorize_search("stay_search", message, batch)


async def test_twelve_candidates_and_three_calls_per_message():
    gate = ActionGate(Store())
    await search(gate, stays(0, 5))
    await search(gate, stays(5, 5))
    error = await refused(search(gate, stays(10, 3)), GateReason.BUDGET)
    assert error.stop_reason is StopReason.BUDGET_CANDIDATES
    await search(gate, stays(10, 2))
    error = await refused(search(gate, stays(20, 1)), GateReason.BUDGET)
    assert error.stop_reason is StopReason.BUDGET_CHECKS


async def test_batch_over_five_is_refused_and_costs_nothing():
    gate = ActionGate(Store())
    await refused(search(gate, stays(0, 6)), GateReason.BUDGET)
    assert gate.budget("m1").check_calls == 0


async def test_duplicates_are_not_counted_again():
    store = Store()
    gate = ActionGate(store)
    await search(gate, stays(0, 2) + stays(0, 2))
    assert await search(gate, stays(0, 2)) == {}
    assert store.candidates == 2


async def test_session_limit_spans_messages():
    gate = ActionGate(Store(), limits=SearchLimits(candidates_per_session=6))
    await search(gate, stays(0, 5), "m1")
    await refused(search(gate, stays(5, 2), "m2"), GateReason.BUDGET)


def test_deadline_and_step_limits():
    now = [0.0]
    budget = SearchBudget(clock=lambda: now[0])
    budget.charge(["a"])
    now[0] = 4.0
    assert budget.problem(1, 1) is StopReason.DEADLINE
    assert SearchBudget(steps=8).problem(1, 1) is StopReason.BUDGET_STEPS


async def test_helper_17_cannot_skip_the_budget():
    gate = ActionGate(Store())
    await refused(
        gate.authorize("stay_search", Helper.CHECK_STAY_CANDIDATE), GateReason.BUDGET
    )


def test_candidate_id_ignores_order():
    a = {"roomTypeId": 1, "adults": 2, "children": [4, 9]}
    b = {"roomTypeId": 2, "adults": 1}
    first = {"rooms": [a, b], "checkIn": "1", "checkOut": "2"}
    second = {
        "rooms": [b, {**a, "children": [9, 4]}],
        "checkIn": "1",
        "checkOut": "2",
    }
    assert candidate_id(first) == candidate_id(second)
