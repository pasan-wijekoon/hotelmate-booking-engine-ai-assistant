from datetime import UTC, datetime, timedelta
from uuid import uuid4

from backend.core.context import SessionContext
from backend.data.models import SessionLease


class SessionLeaseManager:
    def __init__(self, owner: str | None = None):
        self.owner = owner or uuid4().hex

    async def claim(self, context: SessionContext) -> SessionLease | None:
        now = datetime.now(tz=UTC)
        existing = await SessionLease.find_one(
            {"_id": context.session_id, "hotel_id": context.hotel_id}
        )
        if existing is None:
            lease = SessionLease(
                hotel_id=context.hotel_id,
                owner=self.owner,
                lease_epoch=1,
                expires_at=now + timedelta(seconds=45),
                _id=context.session_id,
            )
            await lease.insert()
            return lease
        if existing.expires_at > now and existing.owner != self.owner:
            return None
        existing.lease_epoch += 1
        existing.owner = self.owner
        existing.heartbeat_at = now
        existing.expires_at = now + timedelta(seconds=45)
        await existing.save()
        return existing

    async def heartbeat(self, lease: SessionLease) -> bool:
        now = datetime.now(tz=UTC)
        if lease.owner != self.owner:
            return False
        lease.heartbeat_at = now
        lease.expires_at = now + timedelta(seconds=45)
        await lease.save()
        return True
