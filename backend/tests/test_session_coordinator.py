from unittest.mock import AsyncMock

import pytest

from backend.service import session_coordinator


@pytest.mark.asyncio
async def test_model_uses_openrouter_service(monkeypatch):
    generate_reply = AsyncMock(return_value="Hello!")
    monkeypatch.setattr(session_coordinator, "generate_openrouter_reply", generate_reply)
    messages = [{"role": "user", "content": "Hi"}]

    assert await session_coordinator._model(messages) == "Hello!"
    generate_reply.assert_awaited_once_with(messages)
