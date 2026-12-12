"""Egress allow-list and SSRF address checks."""

import asyncio
import ipaddress
import socket
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass
from urllib.parse import urlsplit

from backend.gateway.errors import GatewayRefused, RefusalReason

Resolver = Callable[[str, int], Awaitable[list[str]]]

_DEFAULT_PORTS = {"http": 80, "https": 443}
_NAT64 = ipaddress.ip_network("64:ff9b::/96")
# Cloud platform endpoints that sit in otherwise public address space.
_BLOCKED_PUBLIC = {ipaddress.ip_address("168.63.129.16")}


@dataclass(frozen=True, slots=True)
class Origin:
    scheme: str
    host: str
    port: int


def parse_origin(url: str) -> Origin:
    """Return the normalised origin of a URL, or refuse it."""
    try:
        parts = urlsplit(url)
        port = parts.port
        host = (parts.hostname or "").rstrip(".")
        host = host.encode("idna").decode("ascii") if host else ""
    except (ValueError, UnicodeError) as exc:
        raise GatewayRefused(RefusalReason.BAD_REQUEST, "malformed URL") from exc
    scheme = parts.scheme.lower()
    if scheme not in _DEFAULT_PORTS or not host:
        raise GatewayRefused(
            RefusalReason.BAD_REQUEST, "an absolute http(s) URL is required"
        )
    if parts.username is not None or parts.password is not None:
        raise GatewayRefused(RefusalReason.BAD_REQUEST, "credentials in URL")
    return Origin(scheme, host, port if port is not None else _DEFAULT_PORTS[scheme])


def _embedded_ipv4(
    address: ipaddress.IPv6Address,
) -> ipaddress.IPv4Address | None:
    if address.ipv4_mapped is not None:
        return address.ipv4_mapped
    if address.sixtofour is not None:
        return address.sixtofour
    if address in _NAT64:
        return ipaddress.IPv4Address(int(address) & 0xFFFFFFFF)
    return None


def _unwrap(value: str) -> ipaddress.IPv4Address | ipaddress.IPv6Address:
    address = ipaddress.ip_address(value.split("%", 1)[0])
    if isinstance(address, ipaddress.IPv6Address):
        return _embedded_ipv4(address) or address
    return address


def is_public_address(value: str) -> bool:
    address = _unwrap(value)
    return (
        address.is_global
        and not address.is_multicast
        and address not in _BLOCKED_PUBLIC
    )


def _is_never_allowed(value: str) -> bool:
    """Blocked even for development private origins (includes cloud metadata)."""
    address = _unwrap(value)
    return (
        address.is_link_local
        or address.is_multicast
        or address.is_unspecified
        or address in _BLOCKED_PUBLIC
        or str(address) == "fd00:ec2::254"
    )


async def system_resolver(host: str, port: int) -> list[str]:
    infos = await asyncio.get_running_loop().getaddrinfo(
        host, port, type=socket.SOCK_STREAM
    )
    return list(dict.fromkeys(str(info[4][0]) for info in infos))


class EgressPolicy:
    def __init__(
        self,
        allowed_origins: Iterable[str],
        private_origins: Iterable[str] = (),
    ):
        """`private_origins` may use http and private addresses (development only)."""
        self._private = frozenset(parse_origin(url) for url in private_origins)
        public = frozenset(parse_origin(url) for url in allowed_origins)
        insecure = [o for o in public - self._private if o.scheme != "https"]
        if insecure:
            raise ValueError(
                f"egress origins must use https: {sorted(o.host for o in insecure)}"
            )
        self._allowed = public | self._private

    def check_url(self, url: str) -> Origin:
        origin = parse_origin(url)
        if origin not in self._allowed:
            raise GatewayRefused(
                RefusalReason.NOT_ALLOWED,
                f"{origin.scheme}://{origin.host}:{origin.port} is not allow-listed",
            )
        return origin

    async def resolve(self, origin: Origin, resolver: Resolver) -> list[str]:
        """Resolve the host; every returned address is safe to connect to."""
        try:
            addresses = await resolver(origin.host, origin.port)
        except OSError as exc:
            raise GatewayRefused(
                RefusalReason.BLOCKED_ADDRESS, f"cannot resolve {origin.host}"
            ) from exc
        if not addresses:
            raise GatewayRefused(
                RefusalReason.BLOCKED_ADDRESS, f"cannot resolve {origin.host}"
            )
        private_ok = origin in self._private
        for address in addresses:
            # One bad answer rejects the whole name (split-horizon / rebinding).
            blocked = (
                _is_never_allowed(address)
                if private_ok
                else not is_public_address(address)
            )
            if blocked:
                raise GatewayRefused(
                    RefusalReason.BLOCKED_ADDRESS,
                    f"{origin.host} resolves to a blocked address",
                )
        return addresses
