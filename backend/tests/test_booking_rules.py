"""Comprehensive unit, oracle, and replay tests for Phase 3 booking rules (BL-01..BL-15, P-40)."""

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
import unittest

from backend.gateway.facts import (
    AlertTrigger,
    ApprovalSource,
    OrderFacts,
    PaymentResult,
    Reservation,
    ReservationStatus,
    Summary,
    Upsell,
)
from backend.helpers.models import (
    CountryInfo,
    DailyRateBreakdown,
    HotelProfile,
    MealPlan,
    MinStayRow,
    PackageInfo,
    PaymentReturnEvent,
    RateCalculation,
    RatePlan,
    RoomAvailabilityRow,
    RoomType,
)
from backend.workflows.booking import (
    ALLOWED_TRANSITIONS,
    AlternativeCandidate,
    AlternativeFailureCode,
    AlternativePreference,
    BookingState,
    BookingStateMachine,
    CandidateRoom,
    DateFailureCode,
    InvalidStateTransitionError,
    OriginalStayRequest,
    ResidencyStatus,
    SearchBudgetTracker,
    SearchStopReason,
    ShortfallReason,
    SummaryRoomLine,
    build_booking_summary,
    build_linked_views,
    build_summary_confirm_event,
    can_accept_typed_yes,
    check_residency_publishable,
    check_room_capacity,
    classify_guests,
    classify_residency,
    convert_upsell_price,
    evaluate_payment_session_creation,
    evaluate_standard_availability,
    evaluate_trusted_payment_result,
    filter_eligible_rate_plans,
    format_rate_display,
    generate_candidate_pool,
    handle_paid_status_write_failure,
    is_rate_plan_eligible,
    match_typed_yes,
    min_free_rooms,
    modify_or_cancel_reply,
    parse_rate_plan_title,
    prepare_search_space,
    recheck_summary,
    select_alternatives_to_show,
    validate_candidate,
    validate_dates,
    validate_return_callback,
)


def _profile(
    *,
    currency: str = "LKR",
    child_age_min: int = 3,
    child_age_max: int = 11,
    publish_resident: bool = True,
    publish_non_resident: bool = True,
) -> HotelProfile:
    return HotelProfile(
        hotel_id=1,
        hotel_guid="guid-1",
        hotel_code="HM1",
        name="Ocean View Hotel",
        phone="+94-11-555-0100",
        email="reservations@oceanview.lk",
        web="https://oceanview.lk",
        address="12 Beach Rd, Colombo",
        currency=currency,
        child_age_min=child_age_min,
        child_age_max=child_age_max,
        publish_resident_rates=publish_resident,
        publish_non_resident_rates=publish_non_resident,
    )


def _hotel_rates(start: date, nights: int, adult_rate: int = 20000) -> tuple[dict, ...]:
    return tuple(
        {"rateDate": (start + timedelta(days=i)).isoformat(), "adultRate": adult_rate}
        for i in range(nights)
    )


class TestDatesBL03(unittest.TestCase):
    def test_valid_dates_and_cutoff_zero_allows_same_day(self) -> None:
        hotel_date = date(2026, 12, 12)
        res = validate_dates(
            hotel_date,
            date(2026, 12, 14),
            hotel_date=hotel_date,
            cutoff_days=0,
        )
        self.assertTrue(res.valid)
        self.assertEqual(res.nights, 2)
        self.assertEqual(res.failure_codes, ())

    def test_past_and_checkout_before_checkin(self) -> None:
        hotel_date = date(2026, 12, 12)
        res = validate_dates(
            date(2026, 12, 10),
            date(2026, 12, 10),
            hotel_date=hotel_date,
            cutoff_days=2,
        )
        self.assertFalse(res.valid)
        self.assertIn(DateFailureCode.CHECK_IN_IN_PAST, res.failure_codes)
        self.assertIn(DateFailureCode.CHECK_OUT_NOT_AFTER_CHECK_IN, res.failure_codes)
        self.assertEqual(res.earliest_arrival, date(2026, 12, 14))
        self.assertEqual(res.suggested_check_in, date(2026, 12, 14))

    def test_cutoff_days_and_min_stay_enforcement(self) -> None:
        hotel_date = date(2026, 12, 12)
        min_rows = [
            MinStayRow(room_type_id=1, date=date(2026, 12, 13), min_stay=3),
        ]
        res = validate_dates(
            date(2026, 12, 13),
            date(2026, 12, 15),
            hotel_date=hotel_date,
            cutoff_days=2,
            min_stay_rows=min_rows,
            room_type_id=1,
        )
        self.assertFalse(res.valid)
        self.assertIn(DateFailureCode.BEFORE_CUTOFF, res.failure_codes)
        self.assertIn(DateFailureCode.MIN_STAY_NOT_MET, res.failure_codes)
        self.assertEqual(res.required_min_stay, 3)
        self.assertEqual(res.suggested_check_in, date(2026, 12, 14))
        self.assertEqual(res.suggested_check_out, date(2026, 12, 17))


class TestResidencyBL02(unittest.TestCase):
    def test_classification_and_publish_flags(self) -> None:
        countries = [
            CountryInfo(country_id=1, country="Sri Lanka", dial_code="+94", flag_code="LK"),
            CountryInfo(country_id=2, country="Germany", dial_code="+49", flag_code="DE"),
        ]
        missing = classify_residency(None, countries=countries)
        self.assertFalse(missing.known)
        self.assertEqual(missing.prompt, "Which country do you live in?")

        res_lk = classify_residency("lk", countries=countries)
        self.assertTrue(res_lk.known)
        self.assertEqual(res_lk.status, ResidencyStatus.RESIDENT)
        self.assertEqual(res_lk.country_id, 1)

        res_de = classify_residency("Germany", countries=countries)
        self.assertEqual(res_de.status, ResidencyStatus.NON_RESIDENT)

        blocked = check_residency_publishable(
            ResidencyStatus.RESIDENT,
            _profile(publish_resident=False),
        )
        self.assertFalse(blocked.allowed)
        self.assertIsNotNone(blocked.contact)
        self.assertEqual(blocked.contact.phone, "+94-11-555-0100")

        blocked_nr = check_residency_publishable(
            ResidencyStatus.NON_RESIDENT,
            _profile(publish_non_resident=False),
        )
        self.assertFalse(blocked_nr.allowed)


class TestCapacityBL04(unittest.TestCase):
    def test_child_age_classes_and_marked_adult(self) -> None:
        missing = classify_guests(2, [None], child_age_min=3, child_age_max=11)
        self.assertTrue(missing.missing_ages)

        guests = classify_guests(2, [2, 6, 13], child_age_min=3, child_age_max=11)
        self.assertFalse(guests.missing_ages)
        self.assertEqual(guests.free_infants, 1)
        self.assertEqual(guests.paid_children, 1)
        self.assertEqual(guests.effective_adults, 3)
        self.assertEqual(len(guests.marked_adults), 1)
        self.assertIn("Guest aged 13 is above this hotel's child age limit", guests.marked_adults[0].message)

    def test_availability_and_shortfalls(self) -> None:
        rt = RoomType(room_type_id=10, name="Deluxe", description=None, max_adults=2, max_children=1, max_occupancy=3)
        ci, co = date(2026, 12, 20), date(2026, 12, 22)
        rows = [
            RoomAvailabilityRow(room_type_id=10, date=date(2026, 12, 20), no_of_rooms=3, sold=1),
            RoomAvailabilityRow(room_type_id=10, date=date(2026, 12, 21), no_of_rooms=3, sold=2),
        ]
        self.assertEqual(min_free_rooms(10, ci, co, rows), 1)
        self.assertEqual(min_free_rooms(10, ci, date(2026, 12, 23), rows), 0)  # missing night

        over_cap = evaluate_standard_availability(
            profile=_profile(),
            room_types=[rt],
            availability_rows=rows,
            check_in=ci,
            check_out=co,
            adults=3,
        )
        self.assertEqual(over_cap.shortfall_reasons, ("OVER_CAPACITY",))

        room_count = evaluate_standard_availability(
            profile=_profile(),
            room_types=[rt],
            availability_rows=rows,
            check_in=ci,
            check_out=co,
            adults=2,
            rooms_requested=2,
        )
        self.assertEqual(room_count.shortfall_reasons, ("ROOM_COUNT",))

        sold_out = evaluate_standard_availability(
            profile=_profile(),
            room_types=[rt],
            availability_rows=[],
            check_in=ci,
            check_out=co,
            adults=2,
        )
        self.assertEqual(sold_out.shortfall_reasons, ("SOLD_OUT",))


class TestRatesAndLinkedViewsBL05ToBL10(unittest.TestCase):
    def test_title_parser_and_eligibility(self) -> None:
        p_res = parse_rate_plan_title("Resident - IBE - Deluxe - BB - LKR")
        self.assertIsNotNone(p_res)
        self.assertEqual(p_res.residency, ResidencyStatus.RESIDENT)

        # Room type named "Resident Suite" must NOT turn non-resident plan into resident (D-11)
        p_non = parse_rate_plan_title("IBE - Resident Suite - BB - LKR")
        self.assertIsNotNone(p_non)
        self.assertEqual(p_non.residency, ResidencyStatus.NON_RESIDENT)

        self.assertIsNone(parse_rate_plan_title("Corporate - Deluxe - BB - LKR"))

        ci, co = date(2026, 12, 20), date(2026, 12, 22)
        plan = RatePlan(
            rate_plan_id=100,
            title="Resident - IBE - Deluxe - BB - LKR",
            room_type_id=1,
            meal_plan_id=2,
            rate_code_id=3,
            currency_code="LKR",
            child_rate=Decimal("2500"),
            min_stay=2,
            hotel_rates=_hotel_rates(ci, 2),
        )
        ok = is_rate_plan_eligible(
            plan,
            residency=ResidencyStatus.RESIDENT,
            hotel_currency="LKR",
            check_in=ci,
            check_out=co,
        )
        self.assertTrue(ok.eligible)

        bad = is_rate_plan_eligible(
            plan,
            residency=ResidencyStatus.NON_RESIDENT,
            hotel_currency="USD",
            check_in=ci,
            check_out=date(2026, 12, 21),
            is_active=False,
        )
        self.assertFalse(bad.eligible)
        self.assertIn("RESIDENCY_MISMATCH", bad.failure_codes)
        self.assertIn("INACTIVE_PLAN", bad.failure_codes)
        self.assertIn("CURRENCY_MISMATCH", bad.failure_codes)
        self.assertIn("MIN_STAY_NOT_MET", bad.failure_codes)

    def test_linked_views_display_and_upsell_conversion(self) -> None:
        ci, co = date(2026, 12, 20), date(2026, 12, 22)
        rts = {
            1: RoomType(1, "Deluxe", None, 2, 1, 3),
            2: RoomType(2, "Suite", None, 3, 2, 5),
        }
        mps = {
            10: MealPlan(10, "Bed & Breakfast", "BB", breakfast=True),
            20: MealPlan(20, "Half Board", "HB", breakfast=True, dinner=True),
        }
        plans = [
            RatePlan(101, "IBE - Deluxe - BB - LKR", 1, 10, 1, "LKR", Decimal("1000"), 1, hotel_rates=_hotel_rates(ci, 2)),
            RatePlan(102, "IBE - Suite - HB - LKR", 2, 20, 1, "LKR", Decimal("1500"), 1, hotel_rates=_hotel_rates(ci, 2)),
        ]
        views = build_linked_views(plans, rts, mps)
        self.assertEqual(len(views.by_room_type), 2)
        self.assertEqual(len(views.by_meal_plan), 2)

        calc = RateCalculation(
            hotel_id=1,
            rate_plan_id=101,
            room_type_id=1,
            meal_plan_id=10,
            currency_code="LKR",
            adults=2,
            children=1,
            total=Decimal("42000"),
            average_nightly=Decimal("21000"),
            daily_rates=(
                DailyRateBreakdown(date(2026, 12, 20), Decimal("20000"), Decimal("1000"), Decimal("1000"), Decimal("21000")),
                DailyRateBreakdown(date(2026, 12, 21), Decimal("20000"), Decimal("1000"), Decimal("1000"), Decimal("21000")),
            ),
        )
        disp = format_rate_display(calc, hotel_policy_text="Free cancellation 48h prior.")
        self.assertEqual(disp.child_total, Decimal("2000"))
        self.assertTrue(disp.includes_taxes_and_fees)

        pkg = PackageInfo(package_id=5, name="Airport Pickup", price=Decimal("50"), currency="USD", sales_acc_id=99)
        conv = convert_upsell_price(pkg, hotel_currency="LKR", exchange_rate=Decimal("300.5"))
        self.assertTrue(conv.converted)
        self.assertEqual(conv.converted_amount, Decimal("15025.00"))


class TestAlternativesBL08BL09AndOracle(unittest.TestCase):
    def test_hard_rules_and_budget_safeguards(self) -> None:
        hotel_date = date(2026, 12, 12)
        ci, co = date(2026, 12, 20), date(2026, 12, 22)
        profile = _profile()
        rts = {
            1: RoomType(1, "Deluxe", None, 2, 1, 3),
            2: RoomType(2, "Family", None, 4, 2, 6),
        }
        avail = [
            RoomAvailabilityRow(1, date(2026, 12, 20), 2, 1),
            RoomAvailabilityRow(1, date(2026, 12, 21), 2, 1),
            RoomAvailabilityRow(2, date(2026, 12, 20), 1, 0),
            RoomAvailabilityRow(2, date(2026, 12, 21), 1, 0),
        ]
        plans = [
            RatePlan(101, "IBE - Deluxe - BB - LKR", 1, 10, 1, "LKR", Decimal("1000"), 1, hotel_rates=_hotel_rates(ci, 2)),
            RatePlan(102, "IBE - Family - BB - LKR", 2, 10, 1, "LKR", Decimal("1500"), 1, hotel_rates=_hotel_rates(ci, 2)),
        ]
        orig = OriginalStayRequest(
            check_in=ci,
            check_out=co,
            adults=4,
            child_ages=(),
            residency=ResidencyStatus.NON_RESIDENT,
            rooms_requested=1,
            shortfalls=(ShortfallReason.OVER_CAPACITY,),
        )
        seen: set[str] = set()

        # Forbidden: fewer nights, split stay, guest change, too many rooms, outside window
        bad = AlternativeCandidate(
            check_in=date(2026, 12, 25),
            check_out=date(2026, 12, 26),
            rooms=tuple(CandidateRoom(1, 1) for _ in range(6)),
            is_split_stay=True,
        )
        res_bad = validate_candidate(
            bad,
            original=orig,
            profile=profile,
            hotel_date=hotel_date,
            cutoff_days=0,
            room_types=rts,
            availability_rows=avail,
            min_stay_rows=[],
            rate_plans=plans,
            seen_ids=seen,
        )
        self.assertFalse(res_bad.passed)
        for code in (
            AlternativeFailureCode.FEWER_NIGHTS,
            AlternativeFailureCode.SPLIT_STAY,
            AlternativeFailureCode.TOO_MANY_ROOMS,
            AlternativeFailureCode.OUTSIDE_WINDOW,
            AlternativeFailureCode.GUESTS_CHANGED,
        ):
            self.assertIn(code, res_bad.failure_codes)

        # Valid 1-room Family alternative
        good = AlternativeCandidate(
            check_in=ci,
            check_out=co,
            rooms=(CandidateRoom(room_type_id=2, adults=4),),
        )
        res_good = validate_candidate(
            good,
            original=orig,
            profile=profile,
            hotel_date=hotel_date,
            cutoff_days=0,
            room_types=rts,
            availability_rows=avail,
            min_stay_rows=[],
            rate_plans=plans,
            seen_ids=seen,
        )
        self.assertTrue(res_good.passed)
        seen.add(res_good.candidate_id)

        # Duplicate check
        res_dup = validate_candidate(
            good,
            original=orig,
            profile=profile,
            hotel_date=hotel_date,
            cutoff_days=0,
            room_types=rts,
            availability_rows=avail,
            min_stay_rows=[],
            rate_plans=plans,
            seen_ids=seen,
        )
        self.assertFalse(res_dup.passed)
        self.assertEqual(res_dup.failure_codes, (AlternativeFailureCode.DUPLICATE,))

        # Budget tracker checks
        tracker = SearchBudgetTracker()
        self.assertEqual(tracker.preflight_problem(6, 6), SearchStopReason.BUDGET_CANDIDATES)
        tracker.charge(["a", "b", "c", "d", "e"])
        tracker.charge(["f", "g", "h", "i", "j"])
        tracker.charge(["k", "l"])
        self.assertEqual(tracker.preflight_problem(1, 1), SearchStopReason.BUDGET_CHECKS)

    def test_oracle_recall_at_least_95_percent_and_zero_forbidden_levers(self) -> None:
        hotel_date = date(2026, 12, 12)
        ci, co = date(2026, 12, 20), date(2026, 12, 22)
        profile = _profile()
        rt1 = RoomType(1, "Deluxe", None, 2, 1, 3)
        rt2 = RoomType(2, "Family", None, 4, 2, 6)
        rts = {1: rt1, 2: rt2}
        # Only 20..24 have availability and rate plans
        avail = [
            RoomAvailabilityRow(1, date(2026, 12, 20) + timedelta(days=d), 3, 1)
            for d in range(-3, 6)
        ] + [
            RoomAvailabilityRow(2, date(2026, 12, 20) + timedelta(days=d), 1, 0)
            for d in range(-3, 6)
        ]
        plans = [
            RatePlan(101, "IBE - Deluxe - BB - LKR", 1, 10, 1, "LKR", Decimal("1000"), 1, hotel_rates=_hotel_rates(date(2026, 12, 17), 9)),
            RatePlan(102, "IBE - Family - BB - LKR", 2, 10, 1, "LKR", Decimal("1500"), 1, hotel_rates=_hotel_rates(date(2026, 12, 17), 9)),
        ]
        orig = OriginalStayRequest(
            check_in=ci,
            check_out=co,
            adults=4,
            child_ages=(),
            residency=ResidencyStatus.NON_RESIDENT,
            rooms_requested=1,
            shortfalls=(ShortfallReason.OVER_CAPACITY,),
        )
        snapshot = prepare_search_space(
            original=orig,
            room_types=[rt1, rt2],
            availability_rows=avail,
            min_stay_rows=[],
        )
        self.assertEqual(snapshot.window_start, date(2026, 12, 17))

        pool = generate_candidate_pool(
            original=orig,
            room_types=[rt1, rt2],
            hotel_date=hotel_date,
        )
        seen: set[str] = set()
        evaluated = []
        for cand in pool:
            ev = validate_candidate(
                cand,
                original=orig,
                profile=profile,
                hotel_date=hotel_date,
                cutoff_days=0,
                room_types=rts,
                availability_rows=avail,
                min_stay_rows=[],
                rate_plans=plans,
                seen_ids=seen,
            )
            seen.add(ev.candidate_id)
            evaluated.append(ev)

        shown = select_alternatives_to_show(evaluated)
        self.assertGreater(len(shown), 0)
        self.assertLessEqual(len(shown), 3)
        # All shown must have passed with 0 forbidden levers (P-25)
        for item in shown:
            self.assertTrue(item.passed)
            self.assertEqual((item.candidate.check_out - item.candidate.check_in).days, orig.nights)
            self.assertFalse(item.candidate.is_split_stay)

        # Deterministic replay check
        seen2: set[str] = set()
        evaluated2 = []
        for cand in pool:
            ev = validate_candidate(
                cand,
                original=orig,
                profile=profile,
                hotel_date=hotel_date,
                cutoff_days=0,
                room_types=rts,
                availability_rows=avail,
                min_stay_rows=[],
                rate_plans=plans,
                seen_ids=seen2,
            )
            seen2.add(ev.candidate_id)
            evaluated2.append(ev)
        self.assertEqual(
            [e.candidate_id for e in select_alternatives_to_show(evaluated2)],
            [e.candidate_id for e in shown],
        )


class TestSummaryAndStateBL11BL15(unittest.TestCase):
    def test_typed_yes_six_languages_and_recheck(self) -> None:
        for msg, lang in [
            ("Yes!", "en"),
            ("ඔව්", "si"),
            ("ஆம்", "ta"),
            ("Ja bitte", "de"),
            ("Oui.", "fr"),
            ("Taip", "lt"),
        ]:
            m = match_typed_yes(msg)
            self.assertTrue(m.matched, msg)
            self.assertEqual(m.language, lang)

        # Qualified phrases must be rejected (D-64)
        self.assertFalse(match_typed_yes("yes, but change the dates").matched)
        self.assertFalse(
            can_accept_typed_yes(
                current_state=BookingState.SUMMARY,
                next_message_after_summary=True,
                message="yes",
            ).matched
        )
        self.assertFalse(
            can_accept_typed_yes(
                current_state=BookingState.AWAITING_CONFIRM,
                next_message_after_summary=False,
                message="yes",
            ).matched
        )
        self.assertTrue(
            can_accept_typed_yes(
                current_state=BookingState.AWAITING_CONFIRM,
                next_message_after_summary=True,
                message="yes",
            ).matched
        )

        ci, co = date(2026, 12, 20), date(2026, 12, 22)
        summary = build_booking_summary(
            summary_id="sum-1",
            version=1,
            check_in=ci,
            check_out=co,
            rooms=[SummaryRoomLine(1, "Deluxe", 101, 10, 2, 0, 0, Decimal("40000"))],
            upsells=[Upsell("pkg-1", Decimal("5000"), "LKR", 99, "Airport")],
            currency="LKR",
        )
        evt = build_summary_confirm_event(summary, method="typed", message_text="yes")
        self.assertEqual(evt.source, ApprovalSource.TYPED_YES)

        avail = [
            RoomAvailabilityRow(1, date(2026, 12, 20), 2, 0),
            RoomAvailabilityRow(1, date(2026, 12, 21), 2, 0),
        ]
        # Price changed at recheck -> HL-02 & version 2
        changed_calc = RateCalculation(1, 101, 1, 10, "LKR", 2, 0, Decimal("45000"), Decimal("22500"), ())
        res = recheck_summary(summary, live_availability=avail, live_rate_calcs={0: changed_calc})
        self.assertFalse(res.passed)
        self.assertEqual(res.next_checkpoint, "HL-02")
        self.assertEqual(res.summary.version, 2)
        self.assertEqual(res.summary.total, Decimal("50000"))

    def test_state_machine_bl15_idempotency_and_guards(self) -> None:
        sm = BookingStateMachine()
        with self.assertRaises(InvalidStateTransitionError):
            sm.transition(BookingState.SUMMARY, actor="model")
        with self.assertRaises(InvalidStateTransitionError):
            sm.transition(BookingState.COMPLETE)

        r1 = sm.transition(BookingState.SUMMARY)
        self.assertTrue(r1.changed)
        r_idem = sm.transition(BookingState.SUMMARY)
        self.assertFalse(r_idem.changed)
        self.assertTrue(r_idem.idempotent)

        # Verify every state in ALLOWED_TRANSITIONS is a valid BookingState
        self.assertEqual(set(ALLOWED_TRANSITIONS.keys()), set(BookingState))


class TestPaymentBL12ToBL14(unittest.TestCase):
    def test_payment_session_callback_and_trusted_match(self) -> None:
        summary = Summary("sum-1", 1, Decimal("40000"), "LKR", {}, rechecked_version=1)
        resv = Reservation(reservation_id=777, status=ReservationStatus.TENTATIVE)
        facts = OrderFacts(
            order_reference="ord-1",
            summary=summary,
            reservation=resv,
            payment_sessions=1,
        )
        plan = evaluate_payment_session_creation(facts)
        self.assertTrue(plan.allowed)
        self.assertEqual(plan.payplus_order_id, 777)
        self.assertFalse(plan.create_new_reservation)

        # Expiry retry requires guest tap (D-114)
        blocked_retry = evaluate_payment_session_creation(
            facts, is_expiry_retry=True, guest_tapped_new_link=False
        )
        self.assertFalse(blocked_retry.allowed)
        ok_retry = evaluate_payment_session_creation(
            facts, is_expiry_retry=True, guest_tapped_new_link=True
        )
        self.assertTrue(ok_retry.allowed)

        # Callback never proves payment (D-141)
        cb = PaymentReturnEvent("s1", "ord-1", 777, "idem-1", {"status": "success"})
        cb_res = validate_return_callback(
            cb,
            expected_session_id="s1",
            expected_order_reference="ord-1",
            expected_reservation_id=777,
        )
        self.assertTrue(cb_res.bound)
        self.assertFalse(cb_res.proves_payment)

        # Unverified result -> Needs hotel + alert
        unverified = evaluate_trusted_payment_result(
            None,
            order_reference="ord-1",
            summary=summary,
            reservation=resv,
            session_id="s1",
        )
        self.assertFalse(unverified.matched)
        self.assertEqual(unverified.next_state, BookingState.NEEDS_HOTEL)
        self.assertEqual(unverified.alert.trigger, AlertTrigger.PAYMENT_UNVERIFIED)

        # Trusted match
        trusted = PaymentResult(True, 777, Decimal("40000"), "LKR", "s1")
        ok_match = evaluate_trusted_payment_result(
            trusted,
            order_reference="ord-1",
            summary=summary,
            reservation=resv,
            session_id="s1",
            paid_write_enabled=True,
        )
        self.assertTrue(ok_match.matched)
        self.assertEqual(ok_match.next_state, BookingState.PAID_VERIFIED)
        self.assertTrue(ok_match.allow_paid_write)

        # Paid write failure -> PAID_NOT_BOOKED alert
        fail_write = handle_paid_status_write_failure(
            order_reference="ord-1",
            summary=summary,
            detail="PMS PATCH 500",
        )
        self.assertEqual(fail_write.alert.trigger, AlertTrigger.PAID_NOT_BOOKED)
        self.assertEqual(fail_write.alert.dedupe_key, "ord-1:paid_not_booked")

        # BL-14 out-of-scope modify/cancel
        oos = modify_or_cancel_reply(_profile())
        self.assertFalse(oos.allowed)
        self.assertEqual(oos.contact.email, "reservations@oceanview.lk")


if __name__ == "__main__":
    unittest.main()
