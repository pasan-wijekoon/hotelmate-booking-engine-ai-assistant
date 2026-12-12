"""Tests for per-hotel PMS API overrides (E11-T01..T08, D-137)."""

import json
from dataclasses import dataclass, field
from datetime import UTC, datetime

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.api.control import get_control_principal
from backend.api.pms_overrides import router as overrides_router
from backend.authentication import PmsAuthenticator
from backend.core.context import session_context
from backend.data.models import ControlSession, PmsApiConfig
from backend.gateway import (
    ActionGate,
    EgressPolicy,
    Helper,
    OutboundGateway,
)
from backend.helpers import (
    PmsApiOverride,
    PmsHelperClient,
    RepositoryOverrideResolver,
    get_hotel_profile,
)
from backend.helpers.overrides import PmsOverrideService, render_template
from tests.test_action_gate import Store


async def _public_dns(_host: str, _port: int) -> list[str]:
    return ["93.184.216.34"]


class InMemoryOverrideResolver:
    def __init__(self, mapping: dict[tuple[int, Helper], PmsApiOverride]):
        self._mapping = mapping

    async def resolve(self, hotel_id: int, helper: Helper) -> PmsApiOverride | None:
        return self._mapping.get((hotel_id, helper))


def _make_client(
    handler,
    overrides=None,
) -> PmsHelperClient:
    transport = httpx.MockTransport(handler)
    gateway = OutboundGateway(
        EgressPolicy(["https://pms.example"]),
        resolver=_public_dns,
        transport=transport,
    )
    auth = PmsAuthenticator(gateway, "https://pms.example", "svc", "secret")
    auth._token = "tok"
    gate = ActionGate(Store())
    return PmsHelperClient(auth, gate, "https://pms.example", overrides=overrides)


@pytest.mark.asyncio
async def test_override_applies_method_path_query_and_body_tokens() -> None:
    seen: list[tuple[str, str, dict[str, str], bytes | None]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(
            (
                request.method,
                request.url.path,
                dict(request.url.params),
                request.content,
            )
        )
        if request.url.path == "/v2/custom-hotel":
            return httpx.Response(
                200,
                json={
                    "hotelID": 1,
                    "hotelGUID": "g-1",
                    "hotelName": "Override Hotel",
                    "currencyCode": "LKR",
                },
            )
        return httpx.Response(404, json={"error": "not found"})

    override = PmsApiOverride(
        helper=Helper.HOTEL_PROFILE,
        enabled=True,
        method="POST",
        path="/v2/custom-hotel",
        query_template={"hid": "{hotelId}", "guid": "{{hotelGuid}}"},
        body_template={"hotelCode": "{hotelCode}", "hotelId": "{hotelId}"},
        version=2,
    )
    client = _make_client(
        handler,
        overrides=InMemoryOverrideResolver({(1, Helper.HOTEL_PROFILE): override}),
    )

    with session_context(1, "s1", "t1", hotel_guid="g-1", hotel_code="HC1"):
        res = await get_hotel_profile(client, "backend")

    assert res.data.name == "Override Hotel"
    assert len(seen) == 1
    method, path, params, content = seen[0]
    assert method == "POST"
    assert path == "/v2/custom-hotel"
    assert params == {"hid": "1", "guid": "g-1"}
    body = json.loads(content.decode())
    assert body == {"hotelCode": "HC1", "hotelId": 1}


@pytest.mark.asyncio
async def test_disabled_override_falls_back_to_platform_default() -> None:
    seen_paths: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_paths.append(request.url.path)
        return httpx.Response(
            200,
            json={"hotelID": 1, "hotelGUID": "g-1", "hotelName": "Default Hotel"},
        )

    override = PmsApiOverride(
        helper=Helper.HOTEL_PROFILE,
        enabled=False,
        method="POST",
        path="/v2/should-not-hit",
    )
    client = _make_client(
        handler,
        overrides=InMemoryOverrideResolver({(1, Helper.HOTEL_PROFILE): override}),
    )

    with session_context(1, "s1", "t1", hotel_guid="g-1"):
        res = await get_hotel_profile(client, "backend")

    assert res.data.name == "Default Hotel"
    assert seen_paths == ["/api/ibe/hotels/by-guid/g-1"]


@pytest.mark.asyncio
async def test_override_is_isolated_per_hotel() -> None:
    seen: list[tuple[int | None, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((None, request.url.path))
        return httpx.Response(
            200,
            json={"hotelID": 2, "hotelGUID": "g-2", "hotelName": "Hotel 2"},
        )

    override = PmsApiOverride(
        helper=Helper.HOTEL_PROFILE,
        enabled=True,
        path="/v2/hotel-1-only",
    )
    client = _make_client(
        handler,
        overrides=InMemoryOverrideResolver({(1, Helper.HOTEL_PROFILE): override}),
    )

    with session_context(2, "s2", "t2", hotel_guid="g-2"):
        res = await get_hotel_profile(client, "backend")

    assert res.data.name == "Hotel 2"
    assert seen[-1][1] == "/api/ibe/hotels/by-guid/g-2"


def test_render_template_preserves_scalar_type_on_exact_token() -> None:
    rendered = render_template(
        {"id": "{hotelId}", "label": "Hotel-{hotelId}", "nested": ["{hotelGuid}"]},
        {"hotelId": 42, "hotelGuid": "abc"},
    )
    assert rendered == {"id": 42, "label": "Hotel-42", "nested": ["abc"]}


@dataclass
class _FakeConfig:
    hotel_id: int
    version: int
    payload: dict
    is_live: bool = False
    created_at: datetime = field(default_factory=lambda: datetime.now(tz=UTC))


class _FakeRepo:
    def __init__(self, hotel_id: int):
        self.hotel_id = hotel_id
        self.docs: list[_FakeConfig] = []

    async def find_many(self, _model, **_filters):
        return [d for d in self.docs if d.hotel_id == self.hotel_id]

    async def find_one(self, _model, **filters):
        for d in self.docs:
            if d.hotel_id != self.hotel_id:
                continue
            if all(getattr(d, k) == v for k, v in filters.items()):
                return d
        return None

    async def insert(self, doc):
        cfg = _FakeConfig(
            hotel_id=doc.hotel_id,
            version=doc.version,
            payload=dict(doc.payload),
            is_live=doc.is_live,
        )
        self.docs.append(cfg)
        return cfg

    async def save(self, doc):
        return doc


@pytest.mark.asyncio
async def test_override_service_versioning_activate_rollback_and_reset() -> None:
    repo = _FakeRepo(hotel_id=10)
    service = PmsOverrideService(repo)  # type: ignore[arg-type]

    v1 = await service.save_config(
        {"1": {"enabled": True, "path": "/v1/profile"}}, activate=True
    )
    assert v1.version == 1
    assert v1.is_live is True

    v2 = await service.save_config(
        {"1": {"enabled": True, "path": "/v2/profile"}}, activate=True
    )
    assert v2.version == 2
    assert v2.is_live is True
    assert v1.is_live is False

    rolled = await service.rollback_version(1)
    assert rolled is not None and rolled.version == 1
    assert v1.is_live is True
    assert v2.is_live is False

    v3 = await service.reset_helper(Helper.HOTEL_PROFILE)
    assert v3.version == 3
    assert v3.is_live is True
    assert v3.payload["helpers"] == {}


def test_pms_override_routes_deny_owner_and_admin_allow_superadmin() -> None:
    app = FastAPI()
    app.include_router(overrides_router)

    def _principal(role: str):
        return ControlSession(
            token_digest="d",
            session_id="s",
            pms_token_encrypted="e",
            user_id="u1",
            role=role,
            hotel_id=1,
            hotel_ids=[1],
            expires_at=datetime.now(tz=UTC),
        )

    for forbidden_role in ("owner", "admin"):
        app.dependency_overrides[get_control_principal] = lambda r=forbidden_role: _principal(r)
        client = TestClient(app)
        resp = client.get("/control/pms-overrides/1")
        assert resp.status_code == 403

    app.dependency_overrides[get_control_principal] = lambda: _principal("superadmin")
    client = TestClient(app)
    resp = client.post(
        "/control/pms-overrides/1/test/1",
        json={
            "override": {
                "enabled": True,
                "method": "GET",
                "path": "/v2/hotels/{hotelId}",
                "query_template": {"code": "{hotelId}"},
            }
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["resolved_path"] == "/v2/hotels/{hotelId}"
    assert body["resolved_query"] == {"code": 1}
    assert body["sandbox_scoped"] is True
