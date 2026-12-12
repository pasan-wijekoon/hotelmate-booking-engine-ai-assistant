import asyncio
import gzip
import ssl
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID

from backend.core.context import platform_context, session_context
from backend.gateway import (
    EgressPolicy,
    GatewayLimits,
    GatewayRefused,
    GatewayRequest,
    GatewayUnavailable,
    OutboundGateway,
    RefusalReason,
    Scope,
    build_gateway,
)
from backend.gateway.http_guard import scan_for_http_clients
from backend.gateway.limits import TokenBuckets
from backend.gateway.policy import is_public_address

PMS = "https://pms.example"
PUBLIC_IP = "93.184.216.34"


def _resolver(*addresses):
    async def resolve(_host, _port):
        return list(addresses or [PUBLIC_IP])

    return resolve


def _gateway(handler=None, *, origins=(PMS,), resolver=None, **options):
    seen: list[httpx.Request] = []

    async def record(request):
        seen.append(request)
        if handler is None:
            return httpx.Response(200, json={"ok": True})
        result = handler(request)
        return await result if asyncio.iscoroutine(result) else result

    gateway = OutboundGateway(
        EgressPolicy(origins),
        transport=httpx.MockTransport(record),
        resolver=resolver or _resolver(),
        **options,
    )
    return gateway, seen


async def _refused(gateway, request, reason):
    with pytest.raises(GatewayRefused) as error:
        await gateway.send(request)
    assert error.value.reason is reason


def _get(url=f"{PMS}/api/rooms", **kwargs):
    return GatewayRequest("GET", url, **kwargs)


@pytest.fixture
def hotel():
    with session_context(
        42, "sess-a", "trace-a", hotel_guid="guid-a", hotel_code="CODE-A"
    ) as context:
        yield context


@pytest.mark.parametrize(
    "address",
    [
        "127.0.0.1",
        "10.0.0.5",
        "172.16.0.1",
        "192.168.1.1",
        "169.254.169.254",
        "100.64.0.1",
        "168.63.129.16",
        "0.0.0.0",
        "224.0.0.1",
        "::1",
        "fc00::1",
        "fe80::1%eth0",
        "::ffff:127.0.0.1",
        "64:ff9b::a9fe:a9fe",
        "2002:7f00:1::",
    ],
)
def test_non_public_addresses_are_rejected(address):
    assert not is_public_address(address)


async def test_blocks_name_resolving_to_any_private_address(hotel):
    gateway, seen = _gateway(resolver=_resolver(PUBLIC_IP, "10.0.0.1"))
    await _refused(gateway, _get(), RefusalReason.BLOCKED_ADDRESS)
    assert seen == []


@pytest.mark.parametrize(
    "url",
    [
        "https://evil.example/x",
        "http://pms.example/x",
        "https://pms.example:8443/x",
        "https://pms.example.evil.example/x",
        "https://169.254.169.254/latest/meta-data",
    ],
)
async def test_only_allow_listed_origins(hotel, url):
    gateway, seen = _gateway()
    await _refused(gateway, _get(url), RefusalReason.NOT_ALLOWED)
    assert seen == []


@pytest.mark.parametrize(
    "url", ["file:///etc/passwd", "https://u:p@pms.example/x", "/relative"]
)
async def test_malformed_urls_are_refused(hotel, url):
    gateway, _ = _gateway()
    await _refused(gateway, _get(url), RefusalReason.BAD_REQUEST)


async def test_connects_to_validated_ip_with_original_host_and_sni(hotel):
    gateway, seen = _gateway()
    response = await gateway.send(_get())
    assert seen[0].url.host == PUBLIC_IP
    assert seen[0].headers["host"] == "pms.example"
    assert seen[0].extensions["sni_hostname"] == "pms.example"
    assert seen[0].headers["x-trace-id"] == response.trace_id == "trace-a"


async def test_context_identifiers_are_injected(hotel):
    gateway, seen = _gateway()
    await gateway.send(
        GatewayRequest(
            "POST",
            f"{PMS}/api/hotel/{{hotelId}}/guid/{{hotelGuid}}",
            inject_query=("hotelCode",),
            inject_body=("hotelId", "sessionId"),
        )
    )
    assert seen[0].url.path == "/api/hotel/42/guid/guid-a"
    assert seen[0].url.params["hotelCode"] == "CODE-A"
    assert seen[0].read() == b'{"hotelId":42,"sessionId":"sess-a"}'


@pytest.mark.parametrize(
    "request_",
    [
        _get(params={"hotelId": 43}),
        _get(params={"HotelCode": "CODE-B"}),
        _get(f"{PMS}/api/rooms?hotel_id=43"),
        _get(f"{PMS}/api/{{hotelId}}", path_params={"hotelId": 43}),
        _get(params={"hotelId": 43}, inject_query=("hotelId",)),
        GatewayRequest("POST", PMS, json={"rows": [{"hotelID": 43}]}),
        GatewayRequest("POST", PMS, json={"sessionId": "sess-b"}),
    ],
)
async def test_cross_hotel_calls_are_refused(hotel, request_):
    gateway, seen = _gateway()
    await _refused(gateway, request_, RefusalReason.IDENTITY_MISMATCH)
    assert seen == []


async def test_identifier_missing_from_context_is_refused():
    gateway, _ = _gateway()
    with session_context(1, "s"):
        await _refused(gateway, _get(params={"hotelGuid": "x"}), RefusalReason.CONTEXT)


@pytest.mark.parametrize("value", ["..", ".", ""])
async def test_path_parameters_cannot_traverse(hotel, value):
    gateway, _ = _gateway()
    await _refused(
        gateway,
        _get(f"{PMS}/api/r/{{id}}", path_params={"id": value}),
        RefusalReason.BAD_REQUEST,
    )


async def test_scope_rules():
    gateway, _ = _gateway()
    await _refused(gateway, _get(), RefusalReason.CONTEXT)
    await _refused(gateway, _get(scope=Scope.PLATFORM), RefusalReason.CONTEXT)
    with platform_context("jobs"):
        assert (await gateway.send(_get(scope=Scope.PLATFORM))).status_code == 200
        with session_context(1, "s"):
            await _refused(gateway, _get(scope=Scope.PLATFORM), RefusalReason.CONTEXT)


@pytest.mark.parametrize("target", ["https://evil.example/", "http://169.254.169.254/"])
async def test_redirect_to_unlisted_target_is_blocked(hotel, target):
    gateway, seen = _gateway(
        lambda _r: httpx.Response(302, headers={"location": target})
    )
    await _refused(gateway, _get(), RefusalReason.NOT_ALLOWED)
    assert len(seen) == 1


async def test_redirect_target_address_is_rechecked(hotel):
    async def resolver(host, _port):
        return ["127.0.0.1" if host == "cdn.example" else PUBLIC_IP]

    gateway, seen = _gateway(
        lambda _r: httpx.Response(302, headers={"location": "https://cdn.example/"}),
        origins=(PMS, "https://cdn.example"),
        resolver=resolver,
    )
    await _refused(gateway, _get(), RefusalReason.BLOCKED_ADDRESS)
    assert len(seen) == 1


async def test_cross_origin_redirect_drops_credentials_and_cookies(hotel):
    def handler(request):
        if request.headers["host"] == "pms.example":
            return httpx.Response(
                302,
                headers={"location": "https://cdn.example/a", "set-cookie": "s=1"},
            )
        return httpx.Response(200)

    gateway, seen = _gateway(handler, origins=(PMS, "https://cdn.example"))
    await gateway.send(_get(headers={"Authorization": "Bearer t"}))
    await gateway.send(_get())
    assert "authorization" not in seen[1].headers
    assert all("cookie" not in request.headers for request in seen)


async def test_writes_do_not_follow_redirects(hotel):
    gateway, seen = _gateway(
        lambda _r: httpx.Response(307, headers={"location": f"{PMS}/other"})
    )
    await _refused(gateway, GatewayRequest("POST", PMS), RefusalReason.REDIRECT)
    assert len(seen) == 1


async def test_get_is_retried_twice_and_post_is_not(hotel):
    limits = GatewayLimits(backoff=0)
    gateway, seen = _gateway(lambda _r: httpx.Response(503), limits=limits)
    assert (await gateway.send(_get())).attempts == 3
    seen.clear()
    assert (await gateway.send(GatewayRequest("POST", PMS))).status_code == 503
    assert len(seen) == 1
    seen.clear()
    await gateway.send(GatewayRequest("POST", PMS, retry_safe=True))
    assert len(seen) == 3


async def test_transport_error_on_write_reports_maybe_sent(hotel):
    def fail(request):
        raise httpx.ReadError("boom", request=request)

    gateway, seen = _gateway(fail)
    with pytest.raises(GatewayUnavailable) as error:
        await gateway.send(GatewayRequest("POST", PMS))
    assert error.value.maybe_sent and len(seen) == 1


async def test_total_time_limit_covers_all_attempts(hotel):
    async def slow(_request):
        await asyncio.sleep(1)
        return httpx.Response(200)

    limits = GatewayLimits(total_timeout=0.15, attempt_timeout=0.05, backoff=0)
    gateway, seen = _gateway(slow, limits=limits)
    with pytest.raises(GatewayUnavailable):
        await asyncio.wait_for(gateway.send(_get()), 0.5)
    assert 2 <= len(seen) <= 3


async def test_rate_limit_is_per_hotel():
    gateway, _ = _gateway(rate_limiter=TokenBuckets(1, 0.0001))
    with session_context(1, "a"):
        await gateway.send(_get())
        await _refused(gateway, _get(), RefusalReason.RATE_LIMIT)
    with session_context(2, "b"):
        await gateway.send(_get())


async def test_size_limits(hotel):
    limits = GatewayLimits(max_request_bytes=20, max_response_bytes=20)
    gateway, seen = _gateway(
        lambda _r: httpx.Response(200, content=b"x" * 21), limits=limits
    )
    await _refused(
        gateway,
        GatewayRequest("POST", PMS, json={"a": "x" * 30}),
        RefusalReason.SIZE_LIMIT,
    )
    assert seen == []
    await _refused(gateway, _get(), RefusalReason.SIZE_LIMIT)


async def test_compressed_response_cannot_exceed_limit(hotel):
    class Stream(httpx.AsyncByteStream):
        async def __aiter__(self):
            yield gzip.compress(b"0" * 10_000)

    gateway, _ = _gateway(
        lambda _r: httpx.Response(
            200, headers={"content-encoding": "gzip"}, stream=Stream()
        ),
        limits=GatewayLimits(max_response_bytes=1_000),
    )
    await _refused(gateway, _get(), RefusalReason.SIZE_LIMIT)


async def test_lost_lease_stops_dispatch(hotel):
    async def lost(_context):
        return False

    gateway, seen = _gateway(lease_guard=lost)
    await _refused(gateway, _get(), RefusalReason.LEASE)
    assert seen == []


async def test_log_line_omits_query_and_secrets(hotel, caplog):
    gateway, _ = _gateway()
    with caplog.at_level("INFO", logger="backend.gateway.outbound"):
        await gateway.send(
            _get(
                params={"searchTerm": "guest@example.com"},
                headers={"Authorization": "Bearer top-secret"},
            )
        )
    assert "trace-a" in caplog.text
    assert "guest@example.com" not in caplog.text
    assert "top-secret" not in caplog.text


async def test_private_origins_are_honoured_only_in_development(hotel):
    settings = {
        "environment": "development",
        "pms_login_url": "http://localhost:9000/api",
        "egress_allowed_origins": [],
        "egress_private_origins": ["http://localhost:9000"],
        "egress_proxy_url": "",
        "egress_rate_capacity": 5,
        "egress_rate_per_second": 1.0,
    }
    gateway = build_gateway(
        SimpleNamespace(**settings),
        resolver=_resolver("127.0.0.1"),
        transport=httpx.MockTransport(lambda _r: httpx.Response(200)),
    )
    assert (await gateway.send(_get("http://localhost:9000/x"))).status_code == 200
    with pytest.raises(ValueError):
        build_gateway(SimpleNamespace(**{**settings, "environment": "production"}))


def _certificate(tmp_path, host):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, host)])
    now = datetime.now(tz=UTC)
    certificate = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=1))
        .not_valid_after(now + timedelta(hours=1))
        .add_extension(x509.SubjectAlternativeName([x509.DNSName(host)]), False)
        .sign(key, hashes.SHA256())
    )
    cert_file, key_file = tmp_path / "cert.pem", tmp_path / "key.pem"
    cert_file.write_bytes(certificate.public_bytes(serialization.Encoding.PEM))
    key_file.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    return cert_file, key_file


@pytest.mark.parametrize("certified", ["pms.test", "other.test"])
async def test_real_tls_is_verified_against_host_name(hotel, tmp_path, certified):
    """Real socket: connect to the pinned IP, verify the certificate by name."""
    cert_file, key_file = _certificate(tmp_path, certified)
    server_tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    server_tls.load_cert_chain(cert_file, key_file)

    async def serve(reader, writer):
        await reader.readuntil(b"\r\n\r\n")
        body = gzip.compress(b'{"ok":true}')
        writer.write(
            b"HTTP/1.1 200 OK\r\nContent-Encoding: gzip\r\n"
            b"Connection: close\r\nContent-Length: %d\r\n\r\n" % len(body) + body
        )
        await writer.drain()
        writer.close()

    server = await asyncio.start_server(serve, "127.0.0.1", 0, ssl=server_tls)
    port = server.sockets[0].getsockname()[1]
    origin = f"https://pms.test:{port}"
    client_tls = ssl.create_default_context(cafile=str(cert_file))
    gateway = OutboundGateway(
        EgressPolicy([], [origin]),
        resolver=_resolver("127.0.0.1"),
        transport=httpx.AsyncHTTPTransport(verify=client_tls),
        limits=GatewayLimits(max_retries=0),
    )
    async with server:
        if certified == "pms.test":
            assert (await gateway.send(_get(origin))).json() == {"ok": True}
        else:
            with pytest.raises(GatewayUnavailable):
                await gateway.send(_get(origin))
    await gateway.aclose()


async def test_next_validated_address_is_tried_when_connect_fails(hotel):
    def handler(request):
        if request.url.host == PUBLIC_IP:
            raise httpx.ConnectError("down", request=request)
        return httpx.Response(200)

    gateway, seen = _gateway(handler, resolver=_resolver(PUBLIC_IP, "93.184.216.35"))
    assert (await gateway.send(GatewayRequest("POST", PMS))).status_code == 200
    assert len(seen) == 2


def test_no_http_client_outside_gateway():
    source = Path(__file__).resolve().parents[1] / "src"
    assert scan_for_http_clients(str(source)) == []
