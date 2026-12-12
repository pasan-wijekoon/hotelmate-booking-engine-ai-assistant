"""The only place in the backend that creates HTTP clients (P-52)."""

from http.cookiejar import CookieJar, DefaultCookiePolicy

import httpx


def create_http_client(
    *,
    transport: httpx.AsyncBaseTransport | None = None,
    proxy: str | None = None,
) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        transport=transport,
        proxy=proxy,
        # Redirects are followed by the gateway so every hop is re-checked.
        follow_redirects=False,
        # Ignore HTTP(S)_PROXY / netrc: only the configured egress proxy is used.
        trust_env=False,
        # Never store cookies: a shared jar would leak state between users.
        cookies=CookieJar(DefaultCookiePolicy(allowed_domains=[])),
    )
