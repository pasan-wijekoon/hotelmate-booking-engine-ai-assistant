"""
State management service with optimistic locking and governance ownership checks.
"""

from datetime import datetime, timezone
import logging
from typing import Any, Mapping

from pymongo.errors import DuplicateKeyError
from pymongo import ReturnDocument

from backend.database.database import db_manager
from backend.models.agent_state import AgentState, SharedState, BookingFlow, BookingFlowStep
from backend.models.documents import AgentStateDocument, document_dict
from beanie.odm.queries.update import UpdateResponse

logger = logging.getLogger(__name__)

# Ownership table for state fields (Rule 23 in architecture plan)
FIELD_OWNERS: dict[str, set[str]] = {
    # Coordinator owns language and meta
    "language": {"coordinator", "system"},
    # Availability check agent owns stay dates and party size, room selection
    "check_in": {"availability_check", "availability_suggestion", "booking", "system"},
    "check_out": {"availability_check", "availability_suggestion", "booking", "system"},
    "adults": {"availability_check", "availability_suggestion", "booking", "system"},
    "children": {"availability_check", "availability_suggestion", "booking", "system"},
    "room_type_id": {"availability_check", "availability_suggestion", "booking", "system"},
    "room_type": {"availability_check", "availability_suggestion", "booking", "system"},
    "availability_suggestion_round": {"availability_suggestion", "system"},
    "verified_availability": {"availability_check", "coordinator", "system"},
    # Rate plan selection validates plans; Availability Check records the guest's country-based residency.
    "rate_plan_id": {"rate_plan_selection", "booking", "system"},
    "residency": {"availability_check", "rate_plan_selection", "booking", "system"},
    "country": {"availability_check", "rate_plan_selection", "booking", "system"},
    # Meal plan selection agent owns meal plan choice
    "meal_plan_id": {"meal_plan_selection", "booking", "system"},
    "meal_plan": {"meal_plan_selection", "booking", "system"},
    "offered_rate_plan_ids": {"rate_plan_selection", "system"},
    "offered_meal_plan_ids": {"meal_plan_selection", "system"},
    # Upselling agent owns package selections
    "selected_package_ids": {"upselling", "coordinator", "system"},
    # Personal details come through secure form / system intake
    "guest_name": {"booking", "system"},
    "guest_email": {"booking", "system"},
    "guest_phone": {"booking", "system"},
}

BOOKING_FLOW_STEPS = (
    "summary_shown",
    "confirmed",
    "rechecked",
    "tentative_booked",
    "paid",
    "booked",
)

_BOOKING_FLOW_NEXT = {
    None: {"summary_shown"},
    "summary_shown": {"summary_shown", "confirmed"},
    "confirmed": {"summary_shown", "rechecked"},
    "rechecked": {"summary_shown", "tentative_booked", "booked"},
    "tentative_booked": {"paid", "booked"},
    "paid": {"booked"},
    "booked": set(),
}


class StateConflictError(RuntimeError):
    """Raised when an optimistic locking check fails."""
    pass


class FieldOwnershipError(PermissionError):
    """Raised when an agent tries to modify a field it does not own."""
    pass


class StateMachineError(RuntimeError):
    """Raised when a booking state transition is illegal."""
    pass


class StateService:
    def __init__(self, db_client: Any = None):
        self._db_client = db_client

    @property
    def collection(self):
        db = self._db_client if self._db_client is not None else db_manager.db
        if db is None:
            raise RuntimeError("Database connection not initialized.")
        if isinstance(db, Mapping):
            collection = db.get("agent_states")
            if collection is None:
                raise RuntimeError("Agent state collection is not configured.")
            return collection
        return AgentStateDocument

    async def get_state(
        self,
        session_id: str,
        hotel_id: int | None = None,
    ) -> AgentState | None:
        """Return the parsed state for a session, if one exists."""
        query: dict[str, Any] = {"session_id": session_id}
        if hotel_id is not None:
            query["hotel_id"] = hotel_id
        doc = await self.collection.find_one(query)
        return AgentState.model_validate(document_dict(doc)) if doc is not None else None

    async def get_or_create(self, hotel_id: int, session_id: str) -> dict[str, Any]:
        """Fetch the session's state document, creating a default one if it does not exist.

        Never returns None: it either returns a document or raises.
        """
        query = {"hotel_id": hotel_id, "session_id": session_id}
        doc = await self.collection.find_one(query)
        if doc is not None:
            return document_dict(doc)

        new_state = AgentState(
            hotel_id=hotel_id,
            session_id=session_id,
            shared=SharedState(),
            booking_flow=BookingFlow(),
            version=1,
        )
        # Never send "_id": null. MongoDB allows only one document with a null _id,
        # so every session after the first would fail with a duplicate-key error.
        try:
            if self.collection is not AgentStateDocument:
                await self.collection.insert_one(new_state.model_dump(exclude={"id"}))
                return new_state.model_dump(mode="python", exclude={"id"})
            saved = await AgentStateDocument(**new_state.model_dump(exclude={"id"})).insert()
            return document_dict(saved)
        except DuplicateKeyError:
            # Concurrent insert for the same session: the document exists now.
            doc = await self.collection.find_one(query)
            if doc is None:
                logger.error("Could not create agent state for session %s.", session_id)
                raise
            return document_dict(doc)

    async def update_shared_state(
        self,
        hotel_id: int,
        session_id: str,
        expected_version: int,
        updates: Mapping[str, Any],
        writer_name: str,
    ) -> dict[str, Any]:
        """
        Update shared state fields with optimistic locking and field ownership verification.
        """
        # Verify ownership
        for field in updates.keys():
            allowed_writers = FIELD_OWNERS.get(field)
            if allowed_writers and writer_name not in allowed_writers:
                raise FieldOwnershipError(
                    f"Agent '{writer_name}' is not authorized to write to shared field '{field}'."
                )

        set_fields: dict[str, Any] = {
            f"shared.{k}": v for k, v in updates.items()
        }
        set_fields["updated_by"] = writer_name
        set_fields["updated_at"] = datetime.now(timezone.utc)

        # Clear dependent selections only when a stay or party field actually changed.
        # Explicit dependent writes in this same update remain in set_fields and win.
        stay_keys = {"check_in", "check_out", "adults", "children", "room_type_id"}
        if stay_keys.intersection(updates.keys()):
            current_doc = await self.collection.find_one({
                "hotel_id": hotel_id,
                "session_id": session_id,
            })
            current_document = document_dict(current_doc) if current_doc is not None else {}
            current = current_document.get("shared", {})
            if not isinstance(current, dict):
                current = {}

            def normalized(value: Any) -> Any:
                if isinstance(value, datetime):
                    return value.date().isoformat()
                if isinstance(value, str):
                    return value[:10]
                return value

            stay_changed = any(
                normalized(updates[key]) != normalized(current.get(key))
                for key in stay_keys.intersection(updates.keys())
            )
            if stay_changed:
                booking_flow = current_document.get("booking_flow") or {}
                if not isinstance(booking_flow, dict):
                    booking_flow = {}
                current_step = booking_flow.get("step")
                if isinstance(current_step, BookingFlowStep):
                    current_step = current_step.value
                if current_step not in ("tentative_booked", "paid", "booked"):
                    set_fields["booking_flow.step"] = None
                for dependent in (
                    "room_type_id",
                    "room_type",
                    "rate_plan_id",
                    "meal_plan_id",
                    "meal_plan",
                    "selected_package_ids",
                    "offered_rate_plan_ids",
                    "offered_meal_plan_ids",
                ):
                    if dependent not in updates:
                        set_fields[f"shared.{dependent}"] = (
                            []
                            if dependent in {
                                "selected_package_ids",
                                "offered_rate_plan_ids",
                                "offered_meal_plan_ids",
                            }
                            else None
                        )

        query = {
            "hotel_id": hotel_id,
            "session_id": session_id,
            "version": expected_version,
        }
        update = {"$set": set_fields, "$inc": {"version": 1}}
        if self.collection is not AgentStateDocument:
            result = await self.collection.find_one_and_update(
                query, update, return_document=ReturnDocument.AFTER
            )
        else:
            result = await self.collection.find_one(query).update(
                update, response_type=UpdateResponse.NEW_DOCUMENT
            )

        if result is None:
            raise StateConflictError(
                f"State update conflict for session {session_id} (version {expected_version} mismatch)."
            )
        return document_dict(result if self.collection is not AgentStateDocument else AgentStateDocument.model_validate(result))

    async def apply_shared_updates(
        self,
        hotel_id: int,
        session_id: str,
        updates: Mapping[str, Any],
        writer_name: str,
        max_retries: int = 3,
    ) -> dict[str, Any]:
        """Apply an owner-checked shared-state update, retrying version conflicts."""
        if max_retries < 1:
            raise ValueError("max_retries must be at least 1.")

        for attempt in range(max_retries):
            doc = await self.get_or_create(hotel_id, session_id)
            try:
                return await self.update_shared_state(
                    hotel_id=hotel_id,
                    session_id=session_id,
                    expected_version=doc["version"],
                    updates=updates,
                    writer_name=writer_name,
                )
            except FieldOwnershipError:
                logger.exception(
                    "Shared state ownership violation for session %s by %s",
                    session_id,
                    writer_name,
                )
                raise
            except StateConflictError:
                if attempt + 1 == max_retries:
                    raise
                logger.info(
                    "Retrying shared state update for session %s after version conflict (%s/%s)",
                    session_id,
                    attempt + 1,
                    max_retries,
                )

        raise RuntimeError("Shared state update retry loop exited unexpectedly.")

    async def append_trace_entries(
        self,
        hotel_id: int,
        session_id: str,
        entries: list[Mapping[str, Any]],
        max_entries: int = 20,
        max_retries: int = 3,
    ) -> None:
        """Append compact run observations while retaining only the newest entries."""
        if not entries:
            return
        if max_entries < 1 or max_retries < 1:
            raise ValueError("max_entries and max_retries must be at least 1.")

        for attempt in range(max_retries):
            doc = await self.get_or_create(hotel_id, session_id)
            query = {
                "hotel_id": hotel_id,
                "session_id": session_id,
                "version": doc["version"],
            }
            update = {
                "$push": {"trace": {"$each": list(entries), "$slice": -max_entries}},
                "$set": {"updated_by": "coordinator", "updated_at": datetime.now(timezone.utc)},
                "$inc": {"version": 1},
            }
            if self.collection is not AgentStateDocument:
                result = await self.collection.find_one_and_update(
                    query, update, return_document=ReturnDocument.AFTER
                )
            else:
                result = await self.collection.find_one(query).update(
                    update, response_type=UpdateResponse.NEW_DOCUMENT
                )
            if result is not None:
                return
            if attempt + 1 == max_retries:
                raise StateConflictError(
                    f"Trace update conflict for session {session_id}."
                )
            logger.info(
                "Retrying trace update for session %s after version conflict (%s/%s)",
                session_id,
                attempt + 1,
                max_retries,
            )


    async def update_booking_flow(
        self,
        hotel_id: int,
        session_id: str,
        expected_version: int,
        updates: Mapping[str, Any],
        writer_name: str,
    ) -> dict[str, Any]:
        """
        Update booking_flow fields with optimistic concurrency locking and step validation.
        Written only by authorized system/booking writers.
        """
        allowed_writers = {"booking", "payment", "system"}
        if writer_name not in allowed_writers:
            raise FieldOwnershipError(
                f"Agent '{writer_name}' is not authorized to write to booking_flow."
            )

        current = await self.collection.find_one(
            {"hotel_id": hotel_id, "session_id": session_id, "version": expected_version}
        )
        if current is None:
            raise StateConflictError(
                f"Booking flow update conflict for session {session_id} (version {expected_version} mismatch)."
            )
        next_step = updates.get("step")
        if next_step is not None:
            if isinstance(next_step, BookingFlowStep):
                next_step = next_step.value
            current_step = current.booking_flow.step if isinstance(current, AgentStateDocument) else (current.get("booking_flow") or {}).get("step")
            if isinstance(current_step, BookingFlowStep):
                current_step = current_step.value
            if next_step != current_step and next_step not in _BOOKING_FLOW_NEXT.get(current_step, set()):
                raise StateMachineError(
                    f"Illegal booking flow transition '{current_step or 'none'}' -> '{next_step}'."
                )

        set_fields: dict[str, Any] = {
            f"booking_flow.{k}": v for k, v in updates.items()
        }
        set_fields["updated_by"] = writer_name
        set_fields["updated_at"] = datetime.now(timezone.utc)

        query = {
            "hotel_id": hotel_id,
            "session_id": session_id,
            "version": expected_version,
        }
        update = {"$set": set_fields, "$inc": {"version": 1}}
        if self.collection is not AgentStateDocument:
            result = await self.collection.find_one_and_update(
                query, update, return_document=ReturnDocument.AFTER
            )
        else:
            result = await self.collection.find_one(query).update(
                update, response_type=UpdateResponse.NEW_DOCUMENT
            )

        if result is None:
            raise StateConflictError(
                f"Booking flow update conflict for session {session_id} (version {expected_version} mismatch)."
            )
        return document_dict(result if self.collection is not AgentStateDocument else AgentStateDocument.model_validate(result))

    async def apply_booking_updates(
        self,
        hotel_id: int,
        session_id: str,
        updates: Mapping[str, Any],
        writer_name: str,
        max_retries: int = 3,
    ) -> dict[str, Any]:
        """Apply a booking-flow update with optimistic-lock conflict retries."""
        if max_retries < 1:
            raise ValueError("max_retries must be at least 1.")
        for attempt in range(max_retries):
            doc = await self.get_or_create(hotel_id, session_id)
            try:
                return await self.update_booking_flow(
                    hotel_id=hotel_id,
                    session_id=session_id,
                    expected_version=doc["version"],
                    updates=updates,
                    writer_name=writer_name,
                )
            except StateConflictError:
                if attempt + 1 == max_retries:
                    raise
                logger.info(
                    "Retrying booking state update for session %s after conflict (%s/%s)",
                    session_id,
                    attempt + 1,
                    max_retries,
                )
        raise RuntimeError("Booking state update retry loop exited unexpectedly.")

    @staticmethod
    def calculate_idempotency_key(hotel_id: int, session_id: str, summary_hash: str) -> str:
        """Calculate canonical idempotency key for booking flow."""
        import hashlib
        raw = f"{hotel_id}|{session_id}|{summary_hash}"
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()


# Global default instance
default_state_service = StateService()