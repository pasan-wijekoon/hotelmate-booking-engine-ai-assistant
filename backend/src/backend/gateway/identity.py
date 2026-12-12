"""Tenant identifiers come from the context, never from the caller (DFD 3.10.3)."""

import re
from collections.abc import Mapping
from urllib.parse import parse_qsl, quote, unquote, urlencode, urlsplit, urlunsplit

from backend.core.context import SessionContext
from backend.gateway.errors import GatewayRefused, RefusalReason

# normalised spelling -> SessionContext attribute
_IDENTIFIERS = {
    "hotelid": "hotel_id",
    "hotelguid": "hotel_guid",
    "hotelcode": "hotel_code",
    "sessionid": "session_id",
}
_PLACEHOLDER = re.compile(r"\{([A-Za-z_][A-Za-z0-9_]*)\}")


def _attribute(name: object) -> str | None:
    return _IDENTIFIERS.get(str(name).replace("_", "").replace("-", "").lower())


def context_value(name: str, context: SessionContext | None) -> str:
    """The context's value for an identifier name such as `hotelId`."""
    attribute = _attribute(name)
    if attribute is None:
        raise GatewayRefused(
            RefusalReason.BAD_REQUEST, f"{name} is not a context identifier"
        )
    value = getattr(context, attribute, None) if context else None
    if value is None:
        raise GatewayRefused(RefusalReason.CONTEXT, f"context has no {attribute}")
    return str(value)


def assert_identifiers(data: object, context: SessionContext) -> None:
    """Refuse any hotel or session identifier that differs from the context."""
    if isinstance(data, Mapping):
        for key, value in data.items():
            if _attribute(key) is None:
                assert_identifiers(value, context)
                continue
            expected = context_value(str(key), context)
            if str(value).strip().casefold() != expected.casefold():
                raise GatewayRefused(
                    RefusalReason.IDENTITY_MISMATCH,
                    f"{key} differs from the active context",
                )
    elif isinstance(data, (list, tuple)):
        for item in data:
            assert_identifiers(item, context)


def _segment(value: str) -> str:
    if value in ("", ".", ".."):
        raise GatewayRefused(RefusalReason.BAD_REQUEST, "invalid path parameter")
    return quote(value, safe="")


def build_url(
    template: str,
    path_params: Mapping[str, object],
    params: Mapping[str, object],
    context: SessionContext | None,
) -> str:
    """Fill path placeholders, merge the query and check identifiers.

    `context` is None only for platform-scope calls.
    """
    try:
        parts = urlsplit(template)
    except ValueError as exc:
        raise GatewayRefused(RefusalReason.BAD_REQUEST, "malformed URL") from exc
    if "{" in parts.netloc:
        raise GatewayRefused(RefusalReason.BAD_REQUEST, "placeholder in host")

    def fill(match: re.Match[str]) -> str:
        name = match.group(1)
        if context is not None and _attribute(name) is not None:
            expected = context_value(name, context)
            if name in path_params:
                assert_identifiers({name: path_params[name]}, context)
            return _segment(expected)
        if name not in path_params:
            raise GatewayRefused(
                RefusalReason.BAD_REQUEST, f"missing path parameter {name}"
            )
        return _segment(str(path_params[name]))

    path = _PLACEHOLDER.sub(fill, parts.path)
    if any(unquote(piece) in (".", "..") for piece in path.split("/")):
        raise GatewayRefused(RefusalReason.BAD_REQUEST, "dot segment in path")

    query = parse_qsl(parts.query, keep_blank_values=True)
    for key, value in params.items():
        values = value if isinstance(value, (list, tuple)) else [value]
        query.extend((key, str(item)) for item in values if item is not None)
    if context is not None:
        for key, value in query:
            assert_identifiers({key: value}, context)
    return urlunsplit((parts.scheme, parts.netloc, path, urlencode(query), ""))
