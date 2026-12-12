# ADR-002: Outbound gateway

Status: Proposed

Decision:

- All outbound HTTP goes through `backend.gateway` (P-52); a test rejects HTTP client imports elsewhere.
- Connections go to the already-validated IP address, with TLS verified against the host name. One client per host.
- With `EGRESS_PROXY_URL` set, the proxy resolves names and must enforce its own allow-list; the gateway still pre-checks DNS.
- Only GET, HEAD and calls marked `retry_safe` are retried (at most 2 retries, 8 s in total). Writes are never retried or redirected.
- Rate limits are in memory, per hotel and destination host, relying on one process per hotel (C-1).
- Control-panel PMS calls use platform scope, which is refused while a session context is active.

Consequences:

- Helpers must use `{hotelId}`-style placeholders; an identifier typed literally into a URL path cannot be checked.
- The AI service calls (P-07) still need to be routed through the gateway in Phase 4.
