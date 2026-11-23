"""
State management service with optimistic locking and governance ownership checks.
"""

from datetime import datetime, timezone
from typing import Any, Mapping

from backend.db.database import db_manager
from backend.models.agent_state import AgentState, SharedState, BookingFlow

# Ownership table for state fields (Rule 23 in architecture plan)
FIELD_OWNERS: dict[str, set[str]] = {
    # Coordinator owns language and meta
    "language": {"coordinator", "system"},
    # Availability check agent owns stay dates and party size, room selection
    "check_in": {"availability_check", "coordinator", "system"},
    "check_out": {"availability_check", "coordinator", "system"},
    "adults": {"availability_check", "coordinator", "system"},
    "children": {"availability_check", "coordinator", "system"},
    "room_type_id": {"availability_check", "coordinator", "system"},
    "room_type": {"availability_check", "coordinator", "system"},
    # Rate plan selection agent owns rate plan and residency
    "rate_plan_id": {"rate_plan_selection", "coordinator", "system"},
    "residency": {"rate_plan_selection", "booking", "coordinator", "system"},
    "country": {"rate_plan_selection", "booking", "coordinator", "system"},
    # Meal plan selection agent owns meal plan choice
    "meal_plan_id": {"meal_plan_selection", "coordinator", "system"},
    "meal_plan": {"meal_plan_selection", "coordinator", "system"},
    # Upselling agent owns package selections
    "selected_package_ids": {"upselling", "coordinator", "system"},
    # Personal details come through secure form / system intake
    "guest_name": {"booking", "system"},
    "guest_email": {"booking", "system"},
    "guest_phone": {"booking", "system"},
}


class StateConflictError(RuntimeError):
    """Raised when an optimistic locking check fails."""
    pass


class FieldOwnershipError(PermissionError):
    """Raised when an agent tries to modify a field it does not own."""
    pass


class StateService:
    def __init__(self, db_client: Any = None):
        self._db_client = db_client

    @property
    def collection(self):
        db = self._db_client if self._db_client is not None else db_manager.db
        if db is None:
            raise RuntimeError("Database connection not initialized.")
        return db["agent_states"]

    async def get_or_create(self, hotel_id: int, session_id: str) -> dict[str, Any]:
        """Fetch current agent state doc or create default if not found."""
        doc = await self.collection.find_one({"hotel_id": hotel_id, "session_id": session_id})
        if doc is None:
            new_state = AgentState(
                hotel_id=hotel_id,
                session_id=session_id,
                shared=SharedState(),
                booking_flow=BookingFlow(),
                version=1,
            )
            doc_data = new_state.model_dump(by_alias=True)
            try:
                await self.collection.insert_one(doc_data)
                return doc_data
            except Exception:
                # In case of concurrent insert, re-query
                doc = await self.collection.find_one({"hotel_id": hotel_id, "session_id": session_id})
        return doc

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

        # Clear dependent selections if stay or party size changed
        stay_keys = {"check_in", "check_out", "adults", "children"}
        if stay_keys.intersection(updates.keys()):
            set_fields["shared.room_type_id"] = None
            set_fields["shared.room_type"] = None
            set_fields["shared.rate_plan_id"] = None
            set_fields["shared.meal_plan_id"] = None
            set_fields["shared.meal_plan"] = None
            set_fields["shared.selected_package_ids"] = []

        result = await self.collection.find_one_and_update(
            {
                "hotel_id": hotel_id,
                "session_id": session_id,
                "version": expected_version,
            },
            {
                "$set": set_fields,
                "$inc": {"version": 1},
            },
            return_document=True,
        )

        if result is None:
            raise StateConflictError(
                f"State update conflict for session {session_id} (version {expected_version} mismatch)."
            )
        return result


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
        Written only by authorized system/booking/payment writers.
        """
        allowed_writers = {"booking", "payment", "system"}
        if writer_name not in allowed_writers:
            raise FieldOwnershipError(
                f"Agent '{writer_name}' is not authorized to write to booking_flow."
            )

        set_fields: dict[str, Any] = {
            f"booking_flow.{k}": v for k, v in updates.items()
        }
        set_fields["updated_by"] = writer_name
        set_fields["updated_at"] = datetime.now(timezone.utc)

        result = await self.collection.find_one_and_update(
            {
                "hotel_id": hotel_id,
                "session_id": session_id,
                "version": expected_version,
            },
            {
                "$set": set_fields,
                "$inc": {"version": 1},
            },
            return_document=True,
        )

        if result is None:
            raise StateConflictError(
                f"Booking flow update conflict for session {session_id} (version {expected_version} mismatch)."
            )
        return result

    @staticmethod
    def calculate_idempotency_key(hotel_id: int, session_id: str, summary_hash: str) -> str:
        """Calculate canonical idempotency key for booking flow."""
        import hashlib
        raw = f"{hotel_id}|{session_id}|{summary_hash}"
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()


# Global default instance
default_state_service = StateService()
