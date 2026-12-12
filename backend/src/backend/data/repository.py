from datetime import datetime, timedelta
from typing import TypeVar

from beanie import Document

from backend.core.context import PlatformContext, SessionContext, get_session_context
from backend.data.models import (
    ControlSession,
    Hotel,
    Inbox,
    Outbox,
    Session,
)

T = TypeVar("T", bound=Document)


def _assert_hotel_document(document: Document, hotel_id: int) -> None:
    value = getattr(document, "hotel_id", None)
    if value is None or int(value) != hotel_id:
        raise RuntimeError("document returned outside active hotel context")


class ScopedRepository:
    def __init__(self, context: SessionContext):
        self.context = context

    async def insert(self, document: Document) -> Document:
        if getattr(document, "hotel_id", None) != self.context.hotel_id:
            raise PermissionError("tenant document hotel_id must match session context")
        await document.insert()
        return document

    async def find_one(self, document_type: type[T], **filters: object) -> T | None:
        if issubclass(document_type, Hotel) or issubclass(
            document_type, ControlSession
        ):
            raise PermissionError("tenant repository cannot query platform collection")
        document = await document_type.find_one(
            {"hotel_id": self.context.hotel_id, **filters}
        )
        if document is not None:
            _assert_hotel_document(document, self.context.hotel_id)
        return document

    async def find_many(self, document_type: type[T], **filters: object) -> list[T]:
        if issubclass(document_type, Hotel) or issubclass(
            document_type, ControlSession
        ):
            raise PermissionError("tenant repository cannot query platform collection")
        documents = await document_type.find(
            {"hotel_id": self.context.hotel_id, **filters}
        ).to_list()
        for document in documents:
            _assert_hotel_document(document, self.context.hotel_id)
        return documents

    async def update(self, document: Document, **changes: object) -> Document:
        _assert_hotel_document(document, self.context.hotel_id)
        await document.set(changes)
        return document

    async def delete(self, document: Document) -> None:
        _assert_hotel_document(document, self.context.hotel_id)
        await document.delete()

    async def insert_inbox(
        self, session_id: str, message_id: str, payload: dict
    ) -> tuple[Inbox, bool]:
        existing = await Inbox.find_one(
            {
                "hotel_id": self.context.hotel_id,
                "session_id": session_id,
                "message_id": message_id,
            }
        )
        if existing is not None:
            _assert_hotel_document(existing, self.context.hotel_id)
            return existing, False
        inbox = Inbox(
            hotel_id=self.context.hotel_id,
            session_id=session_id,
            message_id=message_id,
            payload=payload,
            visible_at=datetime.now(tz=__import__("datetime").timezone.utc),
        )
        await inbox.insert()
        return inbox, True

    async def append_outbox(
        self, session: Session, event_type: str, payload: dict
    ) -> Outbox:
        if session.hotel_id != self.context.hotel_id:
            raise PermissionError("session belongs to another hotel")
        next_seq = session.outbox_seq + 1
        expires_at = datetime.now(tz=__import__("datetime").timezone.utc) + timedelta(
            days=3
        )
        outbox = Outbox(
            hotel_id=self.context.hotel_id,
            session_id=session.id,
            seq=next_seq,
            type=event_type,
            payload=payload,
            expires_at=expires_at,
        )
        await outbox.insert()
        session.outbox_seq = next_seq
        session.last_active_at = datetime.now(tz=__import__("datetime").timezone.utc)
        await session.save_changes()
        return outbox


class PlatformRepository:
    def __init__(self, context: PlatformContext):
        self.context = context

    async def insert(self, document: Document) -> Document:
        await document.insert()
        return document


def scoped_repository() -> ScopedRepository:
    return ScopedRepository(get_session_context())
