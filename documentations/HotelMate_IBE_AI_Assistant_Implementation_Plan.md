# HotelMate IBE AI Assistant – Implementation Plan

| Item | Value |
|---|---|
| Plan version | 1.0 |
| Date | 2026-12-11 |
| Based on | SRS 1.12, DFD and Design Specification 2.47, Database Design 1.4 (MongoDB + Weaviate), `hotelmate_ibe_chat_widget.html` and `hotelmate_ibe_ai_assistant_control_panel.html` prototypes |
| Audience | Engineering lead, product owner, QA, DevOps |
| Planning assumption | Team of about 8 (2 backend, 1 AI/agent engineer, 1 platform/DevOps, 2 frontend, 1 QA, 1 lead/PM). Estimated duration 26 weeks to production launch with one pilot hotel. Re-estimate after Phase 0. |

---

## 1. What we are building

A rules-first, governed-agent booking assistant embedded in each hotel's IBE, plus a hotel control panel and a SuperAdmin console.

| Part | Description | Prototype today |
|---|---|---|
| Chat widget | React widget, SSE streaming, A2UI rich elements, consent + email OTP gate, booking, PayPlus payment, ratings, transcripts, data requests | Vanilla-JS mock with simulated availability, OTP, payment and `localStorage` state |
| Backend | FastAPI (`api`, `worker`, `jobs` roles), Microsoft Agent Framework workflow per turn, gateway/action gate, 18 default nano helpers, 6 default micro assistants | Not present |
| Data | MongoDB Atlas (sessions, queue, lease, records, audit) + Weaviate Cloud (hotel document vectors) | Not present (in-memory arrays) |
| Control panel | Owner/Admin hotel panel + SuperAdmin console | Static mock with in-memory data and a fake role switch |
| AI | AWS Bedrock: Gemma 4 31B (main), Cohere Embed v4 (embeddings); Langfuse Cloud (JP) for traces | Not present |

**Guiding rules from the spec that shape every phase**

1. Rules decide what is allowed; agents decide how. Money, state, eligibility and isolation are never a model decision (DFD 3.9, no-agent zone).
2. Every tenant row carries `hotel_id`; one scoped data-access layer; no raw collection handles elsewhere (DB 7).
3. Every write passes the action gate with a recorded human approval bound to an object and version (DFD 6.3).
4. Prices are always live, never cached, and every price in a reply is re-fetched and checked (D-32, D-37).
5. No card data anywhere; masking happens at API intake before the `inbox` insert (DB-01).
6. Payment is never marked Paid from a browser return alone (D-141, O-54).

---

## 2. Decisions and conflicts to resolve before build (Phase 0 inputs)

The documents are mostly consistent, but the following need an owner and a decision. Do not start the dependent work until each is closed.

### 2.1 Release-gate open items (block features, not the whole project)

| ID | Item | Blocks | Owner | Needed by |
|---|---|---|---|---|
| O-54 | Authoritative payment proof (authenticated status API or signed server callback) from HotelMate/PayPlus | Any Paid write (BL-12/13) | HotelMate | Start of Phase 5 |
| O-55 | PayPlus `orderId` = numeric `reservationID` contract test in sandbox | Payment session (helper 12) | HotelMate + QA | Phase 5 |
| O-56 | `PATCH /api/reservation/{id}/status` with `Paid` updates master and all details (read-after-write) | Helper 18 | HotelMate + QA | Phase 5 |
| O-57 | PMS login JWT trust (signature, issuer, audience) | Production control-panel auth | HotelMate + Security | Phase 7 |
| O-58 | PMS hotel claim type (string) vs canonical `int64` `hotel_id` | Hotel-scoped control APIs | Backend lead | Phase 1 |
| O-02 | Tentative reservation actually reduces availability (`sold` / `available-rooms`) | D-70 reserve-first design (D-130 test order) | HotelMate + QA | Phase 5 |
| O-49 | Atlas tier/region/PITR/pool, Weaviate plan/tenant limits, GridFS size cap | Sizing, cost, deployment | DevOps | Phase 1 |

### 2.2 Document and prototype inconsistencies

| # | Conflict | Proposed resolution |
|---|---|---|
| C-1 | DFD D-89 says shared async workers with lease; DFD 3.10.3 text and DCU quota describe 1 OS process per hotel with a bounded thread pool | Decide one. Recommended: shared async workers with lease and data-access-layer isolation for v1 (matches D-89, lower cost); keep Daily Compute Units as a metering feature only. Update DFD wording. |
| C-2 | SRS E8-T03: default language fixed to English, Owner cannot change. DFD 11 and DB `hotel_settings.default_language`: Owner sets it. Prototype widget has `defaultLanguage` setting | Follow SRS (fixed English default, adapt to guest). Remove Owner setting from panel and schema or mark read-only. |
| C-3 | DFD D-149: default micro assistants/helpers are code-level. Prototype SuperAdmin "Default Catalog" lists them with editable overrides | Catalog page becomes read-only listing (name, version, helpers) plus PMS API override editor only (E11). |
| C-4 | Prototype shows "Hotel Token Caps" with 1.2M monthly / 50k daily; DFD 12.5 starting guard is 20M tokens/day | Make caps data-driven from `hotels.ai_monthly_token_quota` / `ai_daily_token_cap`; confirm real model prices to set defaults. |
| C-5 | Prototype currency mix: widget uses LKR with USD→LKR upsell conversion; panel mock uses USD | Single hotel currency per hotel from PMS (D-12); demo data only. |
| C-6 | Prototype Custom Helper form keeps `mapping`/legacy response variable fields in seed data; SRS E4-T12 removes Response Variable Mapping | Drop mapping from schema and UI; helper returns code-defined output. |
| C-7 | DFD 3.10.3 says `ThreadPoolExecutor` per hotel process; DB doc and API design assume async/await throughout | Async I/O; thread pool only for blocking work (PDF parsing runs in `jobs`). |
| C-8 | Prototype widget UI states use per-session "Rate this chat" and per-message thumbs (matches DB `ratings.kind`) | Keep; ensure stored in `ratings` with `thumb`/`csat`. |
| C-9 | Widget file shows `PMS` demo OTP code displayed in UI | Production: OTP only by email via helper 15; remove demo display behind a dev flag. |
| C-10 | DB doc `hotels.ai_daily_token_cap` default 20M vs DFD per-session caps 60 calls/200k tokens | Both apply: session cap and hotel daily/monthly cap. |

Record each resolution as an ADR in `/docs/adr/` (see section 4).

---

## 3. Target architecture (summary)

```
Guest browser (React widget) ──SSE/HTTPS──► api (FastAPI)
                                              │ inbox insert (masked), outbox stream
Control panel (React) ───────────────────────►│
                                              ▼
                              MongoDB Atlas (HotelMate_IBE_AI_ASSISTANT + audit DB + GridFS)
                                              ▲
 worker (turn pipeline) ◄── lease/claim ──────┘
   Input check → Router → (Planner → Verifier) → Supervisor
   → micro assistants / rule workflows → Action gate + Gateway
   → Price check → Reply check → outbox
 jobs (emails, recovery, purge, ingestion, offboarding, export/delete)
 Gateway/egress proxy ─► HotelMate API (PMS), PayPlus (via PMS), Email, Bedrock, Weaviate, Langfuse
```

Three roles from one image: `api`, `worker`, `jobs` (DFD 3.10.2). Process-level isolation per DFD 3.10.3 (after C-1).

---

## 4. Repository and engineering setup

### 4.1 Project layout

```
hotelmate-booking-engine-ai-assistant/
├─ backend/                      # Python modular monolith (api, worker, jobs)
│  ├─ src/backend/
│  │  ├─ agents/                 # router, planner, verifier, supervisor, plan library, checks
│  │  ├─ api/                    # FastAPI routers: widget, control, platform, internal
│  │  ├─ assistants/             # 6 default micro assistants + rule workflows
│  │  ├─ authentication/         # control login, JWT, role dependencies
│  │  ├─ core/                   # config, context (contextvars), errors, logging
│  │  ├─ custom/                 # custom registry, versions, sandbox runner
│  │  ├─ data/                   # Beanie models, scoped data-access layer, migrations
│  │  ├─ gateway/                # outbound gateway, action gate, mode registry, egress client
│  │  ├─ helpers/                # 18 default nano helpers (+ helper 17 code-only)
│  │  ├─ jobs/                   # job handlers, sweeps, leases
│  │  ├─ rag/                    # ingestion, embeddings, weaviate wrapper, search
│  │  └─ workflows/              # BL-01..BL-15 pure-rules modules, state machine
│  ├─ tests/                     # unit, rules, replay, isolation, contract, e2e
│  └─ pyproject.toml
├─ frontend/                     # React + Vite + TypeScript frontend
│  ├─ src/
│  │  ├─ features/
│  │  │  ├─ chatwidget/          # React widget (build budget < 150 KB compressed)
│  │  │  └─ control-panel/       # Hotel panel + SuperAdmin console
│  │  ├─ App.tsx
│  │  └─ main.tsx
│  ├─ public/
│  ├─ package.json
│  ├─ vite.config.ts
│  └─ tsconfig.json
├─ documentations/               # SRS, DFD, Database Design, Implementation Plan
└─ market-research/              # Market research artifacts
```

### 4.2 Standards (set in Week 1)

- Python current 3.x, `asyncio` throughout, Pydantic v2, Beanie + PyMongo async (P-44, P-46).
- Lint rules enforced in CI: no raw collection handle outside the data-access layer; no HTTP client outside gateway; no AI-service call from components registered R (P-41); build fails if a tenant collection lacks a `hotel_id`-led index.
- Branching: trunk-based, protected `main`, mandatory PR review, 30-minute regression gate (NF5-T02).
- Environments: dev (local MongoDB + Docker), staging and production (Atlas). Every release passes staging with a documented 15-minute rollback.
- Secrets: secret manager only; secret scan and dependency scan on every build (NF3-T01, NF3-T04).
- ADRs for C-1…C-10 and for each Open item decision.

---

## 5. Phased plan

Timeline is indicative; phases overlap. Each phase lists deliverables and **exit criteria** that must pass before the phase is closed.

### Phase 0 – Foundations and decisions (Weeks 1–2)

**Deliverables**
- ADRs for C-1…C-10; owners and dates for O-49, O-54…O-58, O-02.
- Repo, CI/CD, environments, secret manager, egress proxy skeleton, Atlas dev cluster, Weaviate dev tenant.
- Access to HotelMate sandbox: Swagger, a test hotel, test PayPlus, `auth/login` credentials.
- Test-data design: 2 test hotels (resident/non-resident plans, children ages, packages, multi-room cases).
- Capture real PMS responses (rate plans with `finAct`, packages with `salesAccId`, availability rows, `status-codes`) as contract fixtures (D-117, D-124).
- Prototype audit: extract UX flows, copy, field lists, error states from the two HTML prototypes into a UI spec (section 7).
- Bedrock access (Gemma 4 31B, Cohere Embed v4), Langfuse Cloud JP project, rate-limit headroom confirmed (D-145, D-103).

**Exit criteria:** CI green on a hello-world of all three roles; sandbox PMS calls succeed from the gateway through the egress proxy; ADRs signed.

### Phase 1 – Platform core: data, tenancy, auth, queue (Weeks 2–5)

| Work item | Details | Spec refs |
|---|---|---|
| Config and context | `SessionContext` (immutable, contextvars), request-scoped `hotel_id`/`session_id`/`trace_id` | DFD 3.10.3 |
| Data models | Beanie models and JSON-Schema validators for all collections in DB 3.2 (`sessions`, `messages`, `inbox`, `outbox`, `session_leases`, `control_sessions`, `transcripts`, `ratings`, `email_otps`, `orchestration_records`, `run_records`, `safety_signals`, `documents`, `custom_*`, `helper_secrets`, `pms_api_configs`, `audit_log_YYYY_MM`, `leads`, `hotels`, `hotel_settings`, `hotel_daily_stats`, `guest_data_requests`, `order_references`, `jobs`, `rate_buckets`, `leases`, `ai_usage_daily`) | DB 5 |
| Indexes and TTL | All indexes from DB 6; TTL on `outbox`, `inbox`, `email_otps`, `jobs`, `rate_buckets`, `leases`, `order_references`, `orchestration_records`, `run_records`, `control_sessions`; monthly audit collection creation job | DB 6 |
| Scoped data-access layer | Adds `hotel_id` to every read/update/delete, asserts returned docs match context, refuses queries with no hotel, explicit logged `platform_scope` for SuperAdmin/jobs | DB 7.1 |
| Atlas roles | Application / platform / maintenance users; audit DB insert+find only | DB 7.2 |
| Migrations | Versioned scripts, `schema_version`, add-then-remove policy | DB 12 |
| Intake pipeline | `POST /messages` → card mask → `inbox` insert (unique `session_id`+`message_id`) → 202; idempotent retry returns first answer | DB-01, DB 9.1 |
| Worker loop | Change-stream wake + poll backup; atomic lease take with `lease_epoch`; heartbeat (batched `updateMany`), 20 s dead lease, 45 s visibility; atomic claim; single-transaction save with `state_version` fence | DB 9, DFD 3.10.3, 12.5 |
| Outbox + SSE | `outbox` per-session `seq`, change-stream fan-out, `Last-Event-ID` replay, 15 s heartbeat, signed short-lived session token, origin allow-list | DFD 3.10.6 |
| Platform entry | `hotelGuid` → `hotelId` mapping (helper 1) once per session; `hotels` record; origin check | D-31, E3-T01 |
| Control auth | `/control/auth/login` (PMS login), role mapping, HS256 control JWT, `control_sessions` digest + Fernet-encrypted PMS token, `/me`, role dependencies applied to every protected route | D-98, D-148, DB 5.17 |
| Rate limits | Wire `RateLimitService` into chat, visitor, booking routes and add login attempt limiting (currently not wired) | NF3-T02, DB 5.16 |
| Observability base | OpenTelemetry, structured masked logs, trace ID per message | P-50 |

**Required tests (must exist this phase, run in CI forever)**
- Query without hotel in context is refused; wrong-`hotel_id` document returned is rejected.
- Build fails on raw collection access or missing `hotel_id` index.
- Hotel A cannot read/update/delete hotel B in any collection/GridFS.
- Two sessions of different hotels interleaved on one loop keep identifiers, state, logs, traces apart.
- Application user cannot update/delete audit entries or change schema.
- Killed worker mid-turn: no duplicate reply, no lost message; duplicate message returns first answer.
- Card number typed into chat is masked before `inbox` (scan collection).
- Expired control session rejected before TTL cleanup; JWT with bad signature/issuer/audience/role rejected.

**Exit criteria:** an echo workflow flows widget-less (test client) through `api → inbox → worker → outbox → SSE` with lease and fencing proven under fault injection.

### Phase 2 – Gateway, action gate and PMS helpers (Weeks 4–8)

| Work item | Details |
|---|---|
| Outbound gateway | Single `httpx` client factory; egress allow-list; block private/loopback/metadata addresses after DNS resolution and on redirects; time/rate/size limits; 8 s total with ≤2 retries; injects `hotelId`/`sessionId` from context; trace IDs |
| Action gate | Allow-list per assistant; state and approval checks per write action (payment session, reservation, set Paid, post charge, send email); `NO_APPROVAL`, `BUDGET`, `MODE` refusal reasons; search budget counters |
| Mode registry | R/M/G/H registration; refuse AI calls from R, writes from M, writes from G without recorded approval |
| 18 default nano helpers | Helpers 1–12, 14, 15, 16 (callback handler), 17 (code-only candidate check), 18, 19; helper 13 retired. Normalised output (data, source, fetched-at, price objects) |
| Per-hotel PMS overrides | Resolve live `pms_api_configs` override else platform default (E11); versioned and tested |
| Helper correctness rules | Rate plans parse list-or-single, skip `finAct==true` using only top-level flag, drop `hotelMaster` before any model/log (D-117); child pricing per D-121; `status-codes` read at startup, block booking if Tentative/Paid name missing (D-115); country list cached (429) |
| Static prefetch | Hotel profile, room types, images, meal plans, countries cached per session only (D-32, D-44) |
| Contract tests | Saved real responses as fixtures; schema drift detection |

**Exit criteria:** every helper callable in sandbox through the gateway with refusal cases covered; contract tests green; gateway proven to block SSRF and cross-hotel calls.

### Phase 3 – Booking logic as pure rules (Weeks 6–10)

Implement BL-01…BL-15 as deterministic, model-free modules with 100% rule-path unit tests (P-40).

| Module | Contents |
|---|---|
| `booking/dates` | Valid dates, `cutoffDays` (D-110), min stay (BL-03) |
| `booking/residency` | Sri Lanka = resident; publish flags; fallback message (BL-02) |
| `booking/capacity` | Free rooms `noOfRooms − sold` min over nights; room capacity with child age classes (free / child / adult), `markedAdult` (BL-04, D-95, D-114) |
| `booking/rates` | Title-format parser (resident/non-resident), eligibility (BL-05), meal-plan grouping and two linked views (BL-06), pricing via `calculate-rate` (BL-07, D-121) |
| `booking/alternatives` | Helper 17 enforcing all hard rules; search budget (8 steps, 3 checks, 5 per call, 12/message, 30/session, 4 s deadline, ≤3 shown, room cap 5); never-allowed list; stop reasons; preferred-combination 14-day search (BL-08, BL-09, D-84) |
| `booking/summary` | Summary, re-check (BL-11), confirm event binding, typed-"yes" matcher in six languages (D-64) |
| `booking/state` | State machine BL-15 with idempotent transitions, written to orchestration record |
| `booking/payment` | Payment session logic, 3-session cap, expiry → new session only (D-93), alerts (D-78) |

**Exit criteria:** oracle tests (brute-force enumeration) show ≥95% recall for alternatives; 0 shown alternatives with forbidden levers; all rule tests deterministic on replay.

### Phase 4 – Agent runtime and guardrails (Weeks 6–11)

| Work item | Details |
|---|---|
| Turn workflow | One Agent Framework workflow per turn built from hotel config and discarded; executors for input check, Router, Planner, Verifier, Supervisor, assistants, output checks |
| Input check | Pattern/checksum card mask (R) + classifier (M) for manipulation/unsafe/off-topic; block as rule on score; language detection |
| Router | State- and button-event routing with no model; free text to Planner |
| Plan library | Typed plan templates for ready-made workflows; Planner picks one or builds a typed plan (D-99, D-107); Pydantic schema validation; Verifier = code check for library plans, CoT agent for new plans |
| Supervisor | Executes plan, replans ≤2 per message, goal tracking, checkpoint states, no automatic retry of writes |
| 6 default micro assistants | Stay Search (R standard check + M extraction + G alternatives), Rates & Meal Plans (R), Offers & Upsell (G one round), Booking (R), Payment (R), Hotel Information (G, 3-step cap, M answer) |
| Fixed templates | Localised money/exception templates for six languages with persona slots only (P-36); translations reviewed by HotelMate team (P-42) |
| Price placeholders | `{price:…}` placeholders filled by code from price objects; reply check rejects raw amounts (D-43) |
| Price check | Re-fetch every price; mismatch → rebuild ≤2 → safe reply (D-37, D-51, P-13) |
| Reply check | Rules (placeholders, allowed candidate IDs) + classifier (grounding, safety) |
| Human checkpoints | HL-01..HL-05 as states; decisions as recorded events bound to object ID/version; silence is never consent |
| Safety signals | Write `orchestration_records.signals` and `safety_signals` for HL-14 queue |
| Langfuse | OTel spans → Langfuse JP after masking; scores for ratings and guardrail results |
| Language | Detect from first message, reply in guest language, English default (C-2) |
| Cost caps | Per-session (60 calls/200k tokens) and per-hotel daily/monthly via `ai_usage_daily` with 80% warning |

**Exit criteria:** end-to-end test client completes search → rates → summary → confirm without payment; button events cause 0 model calls; mode-isolation CI check passes; deterministic replay of D2 reproduces rule results byte-for-byte.

### Phase 5 – Booking, payment and confirmation (Weeks 10–14)

Blocked until O-54, O-55, O-56, O-02 are closed.

| Work item | Details |
|---|---|
| Tentative reservation | `booking-feed` payload per Appendix D (P-53), order reference committed to `order_references` before any write (E1-T08) |
| Payment session | Helper 12 with `orderId = reservationID`, full amount only, 30 min validity, retry same amount (D-82, D-125, D-146) |
| Return callback | Widget forwards return event; backend binds to session/reservation, dedupes via inbox idempotency; callback never proves payment (D-141) |
| Trusted result | Implement whichever mechanism closes O-54; match check on order, currency, amount, still Tentative |
| Paid write | Helper 18 gated by match check; read before retry and after write; stays disabled until read-after-write test passes (D-147, O-56) |
| Post-charge upsells | Helper 19 after Paid, per package, `accountId` from `salesAccId`, tax fields 0; failed charge → keep Paid + hotel alert (D-122, D-123) |
| Confirmation | In chat and email within 1 minute (E1-T07) |
| Hotel alerts | Unpaid after window, paid-but-not-booked, unverified payment; once per order+reason via `jobs.dedupe_key`; plain text, no transcript (D-78) |
| Resume / recovery | Reopen same session by link with live re-check (E1-T09, E10-T02) |

**Exit criteria (all must pass):** no duplicate reservation/payment under worker kill and double-tap; Paid never written without trusted proof (negative tests); unverified payment yields hotel alert and guest template; PMS final state verified on both master and details.

### Phase 6 – Hotel knowledge (RAG) (Weeks 11–15)

| Work item | Details |
|---|---|
| Document upload | PDF/MD with language tag, GridFS storage, size cap (O-49), `documents` version rows |
| Ingestion job | Parse (no scanned PDFs v1), clean, heading-aware chunk (~400–800 tokens, 10–15% overlap), Cohere Embed v4 via gateway, deterministic UUID IDs, batch write, verify, switch `active`, remove old version |
| Replace/delete | Order of steps per Vector Design 7.2/7.3; search drops chunks not `active` in MongoDB |
| Cleanup | Daily orphan-chunk cleanup job under leader lease |
| Weaviate | `DocumentChunk` collection, multi-tenancy, no auto-tenant creation, read-only key for worker / write key for jobs, cold tenants for inactive hotels |
| Search (helper 14) | Hybrid alpha 0.5, fetch 12, filter language and embedding_model, drop stale hits, top 5 with min score; empty → "I don't know" + contact details; Sinhala/Tamil keyword test → vector-only if poor |
| Safety | Retrieved text passed as marked data (prompt-injection tests) |

**Exit criteria:** isolation test (no cross-tenant chunk), stale-version test, outage fallback, recall@5 target per language on evaluation set.

### Phase 7 – Widget (React) (Weeks 8–16, parallel from Phase 1 API stubs)

See section 7.1 for the prototype-to-production mapping.

| Work item | Details |
|---|---|
| Shell | Launcher, panel, header menu (chats, rate, export, email transcript, data requests, delete chat), responsive (full-screen under 480 px), theming from 12 branding tokens |
| Onboarding gate | Consent notice, email + OTP, optional unticked marketing checkbox |
| Session handling | Multi-session list, rename/delete, server-restored history, per-session retention |
| Streaming | SSE client with `Last-Event-ID` reconnect, typing/status line, stop-response, retry/error states |
| A2UI renderer | 8 fixed elements (quick replies, room/offer carousel, date range picker, guest count selector, rate & meal plan selector, booking summary card, Pay now, confirmation card) + schema-driven `in_chat_form` with allowlisted sub-components only; server-validated submissions; no booking/payment actions inside `in_chat_form` (D-140) |
| Payment | Pay now opens PayPlus (popup with new-tab fallback), return forwards callback, status display, "Get a new payment link" button (max 3) |
| Feedback | Per-message thumbs, "Rate this chat" modal (1–5 + ≤500 chars) |
| Data requests | Export / delete request modal (OTP-verified) |
| Accessibility and size | Keyboard/aria parity with prototype, reduced-motion; **< 150 KB compressed**; if over, move widget to Preact-compat (D-116) and fail CI over budget |
| Security | Origin checks, no secrets, CSP, no card entry fields (scan) |

**Exit criteria:** Playwright e2e of the whole guest journey in all six languages (including Sinhala/Tamil fonts), mobile and desktop; compressed bundle report in CI; throttled-mobile load overhead < 1 s.

### Phase 8 – Hotel control panel (Weeks 12–19)

See section 7.2 for mapping. Page-by-page backend work:

| Page | Backend deliverables |
|---|---|
| Login | `/control/auth/*`, role guards (O-57 contract before go-live) |
| Dashboard | Recent bookings from `sessions`, config snapshot (E13-T06) |
| Bookings & Payments | `sessions` list filters by `payment_status`/`booking_stage`; add-on charge status; detail modal |
| Chats & Reviews | Conversation list, thumbs/CSAT, cause labels (`ratings.cause_label`), "Save as transcript", Upload-doc shortcut (HL-09) |
| Saved Transcripts | `transcripts` list/view/download |
| Hotel Knowledge | Upload/replace/delete/reindex, status (queued/parsing/embedding/ready/failed), no-policy-document warning |
| Widget & Branding | 12 tokens, logo/avatar to GridFS, welcome message, quick buttons, position, launcher; persona; apply to widget at runtime |
| Channels | IBE chat active; others "Future" |
| Abandoned-Booking Recovery | `hotel_settings.recovery_*`, marketing-consent gate |
| Leads | List, search, CSV export (logged), consented only |
| Privacy & Requests | Consent notice, retention 30–365 (recalculate `retention_until`), guest data request ledger + completion confirm (HL-10) |
| Token Caps / Compute | Read-only for hotel; edit by SuperAdmin only; usage from `ai_usage_daily` |
| System Audit Logs | Filter by date, user, area, event type; < 3 s for 30 days |
| AI Run Logs | Default vs custom tabs, filters (assistant, topic, channel, status, version, date), run detail modal, trace link for SuperAdmin only |

Every change writes the audit log (`audit_log_YYYY_MM`) with before/after; secrets never included.

**Exit criteria:** role matrix tests (Owner vs Admin vs SuperAdmin); every protected route has an explicit role dependency (verified by a route-coverage test); audit completeness test.

### Phase 9 – Custom assistants/helpers and SuperAdmin console (Weeks 15–21)

| Work item | Details |
|---|---|
| Custom registry | `custom_assistants`, `custom_helpers`, `custom_versions` lifecycle (draft → submitted → checks → in review → approved/rejected/changes requested/superseded); `content_hash` bound approval (HL-11); one active approved version; rollback |
| Helper authoring | Name regex, access class, params, description, Python code, multiple Gateway Allowed APIs with auth; secrets to `helper_secrets` (envelope encryption, rotation ≤90 days, never returned) |
| Sandbox | Isolated ephemeral runtime, no direct network/filesystem/raw secrets; only injected gateway client; allow-listed HTTPS endpoints; CPU/memory/time/size limits; import blocklist; **sandbox technology decision (e.g., container/gVisor/Firecracker vs restricted interpreter) recorded as ADR with a threat model before build** |
| Automated checks | Guardrails, no raw card data, no unapproved endpoint, permitted imports, sandbox rules, test success (E4-T25) |
| Test consoles | Assistant and helper test consoles; write helpers simulated (dry run) |
| Custom micro assistants runtime | ReAct ≤8 steps, 15 s limit, takeover/return to default (E4-T07/T08), picks up new approved helper versions, run records with verified versions |
| SuperAdmin console | Approvals queue, review screen with full definition + source + endpoints, approve/reject/request changes with comments, enable/disable (HL-11/13), email outcome to Admin (E4-T26) |
| Default catalog | Read-only list of code-level default assistants/helpers (D-149) |
| PMS API customisation (E11) | Per-hotel override editor, JSON payload validation, test endpoint, reset, activate live, version history and rollback, per-hotel isolation |
| Safety & releases | Safety-signal queue (mark reviewed, add to eval set, create issue), release sign-off checklist (HL-12) |
| Quotas | Edit monthly quota and daily limit per hotel with audit |

**Exit criteria:** malicious-helper test suite (SSRF, secret exfiltration, infinite loop, huge response, import abuse, cross-hotel call) all contained; unapproved/disabled item never runs; edits create new version while last approved keeps running.

### Phase 10 – Conversion, privacy and background jobs (Weeks 14–20)

| Work item | Details |
|---|---|
| Recovery sweep | Detect `booking_stage` abandoned > threshold (default 4 h), max reminders, optional offer code, marketing consent + unsubscribe within 24 h (E10-T01..T05) |
| Payment reminder | Service email, no marketing consent needed (E10-T04) |
| Transcript email | To verified email only, hotel branding, hotel-side copy (E3-T08..T10) |
| Daily purge | Retention for sessions/messages/inbox/outbox/transcripts/ratings/order references/leads; content blanking in run/orchestration records; export file expiry (7 days); Langfuse trace deletion |
| Guest data requests | OTP-verified export (readable file) and deletion across collections + Langfuse; internal 7-day overdue marking; 35-day backup purge; **post-restore re-application of completed deletions** |
| Hotel offboarding | Deactivate → 30 days → delete tenant data, GridFS, Weaviate tenant, traces; keep audit 24 months |
| Daily stats | `hotel_daily_stats` counters |
| Job framework | Durable `jobs` with attempts (5; 10 s/1 m/5 m/15 m), `dedupe_key`, leader leases for sweeps |

**Exit criteria:** "0 records past limit after a run" test; deletion completeness test; restore drill including deletion re-application.

### Phase 11 – Quality, security, performance, launch (Weeks 18–26)

| Stream | Activities |
|---|---|
| Evaluation | ≥300 cases (100 FAQ, 60 availability, 60 rates, 50 booking, 30 guardrail), ≥25 per language, six languages; targets: price accuracy 100%, hallucination ≤2%, FAQ ≥90%, intent ≥95%, manipulation blocked ≥98%, booking flow ≥95% |
| Automated regression | < 30 min; gates: NF5-T03 targets, cross-hotel test, no open critical/high security finding |
| Load test | Per DFD 12.1d: 500 concurrent chats, 30-minute hold, mixed traffic (FAQ 45/avail 30/alt 10/booking 15), end-to-end run and stubbed-PMS run, fault runs (PMS delayed, AI delayed, both); pass: p95 within targets, errors < 1%, no duplicates, queue wait p95 < 1 s |
| Security | Pen test and security review before launch (NF3-T03), secrets scan, dependency scan, card-number scan across DB/logs/prompts, SSRF review of gateway and sandbox |
| Reliability | Monitoring and on-call alerts (error rate > 5%, PMS/AI failures > 10% over 5 min), backups (RPO 24 h/RTO 4 h) and quarterly restore, graceful shutdown tests |
| Release | Staging checklist, 15-minute rollback rehearsal, runbooks |
| Pilot | One pilot hotel, limited traffic, daily review of safety signals, thumbs, CSAT; fix; then widen |

**Go-live checklist (all must be true)**
- O-54, O-55, O-56, O-57, O-58, O-02, O-49 closed with evidence.
- Widget < 150 KB compressed; p95 targets met; hotel isolation tests pass.
- Security review: 0 critical/high open.
- Payment: negative-path tests (forged callback, replay, amount mismatch, expired link) pass.
- Backups restore-tested; deletion re-apply verified.
- Fixed templates in all six languages signed off.

---

## 6. Workstream breakdown and ownership

| Workstream | Lead role | Main phases |
|---|---|---|
| Platform/data | Backend A | 1, 10 |
| Gateway, helpers, PMS integration | Backend B | 2, 5 |
| Booking rules + alternatives | Backend B / AI | 3 |
| Agent runtime, guardrails, evals | AI engineer | 4, 11 |
| RAG / ingestion | AI engineer + Backend A | 6 |
| Widget | Frontend A | 7 |
| Control panel + SuperAdmin | Frontend B + Backend A | 8, 9 |
| DevOps, security, observability | Platform engineer | 0, 1, 11 |
| QA / contract and e2e | QA | all |
| HotelMate coordination (open items, sandbox) | Lead/PM | 0–5 |

---

## 7. Prototype to production mapping

### 7.1 Chat widget (`hotelmate_ibe_chat_widget.html`)

| Prototype feature | Production implementation | Notes |
|---|---|---|
| Launcher, panel, header menu | Same UX in React; theming from branding tokens served via settings API | Port CSS variables to design tokens |
| `config` (hotel name, contacts, chips, greeting) | Loaded from `hotel_settings` + `hotels` by `hotelGuid` | Remove hardcoded hotel |
| Onboarding gate with demo OTP shown | Real OTP email via helper 15; `email_otps` hashed, 10 min TTL, 5 attempts, 5 sends/h | Remove demo code display |
| localStorage sessions (`hm_ibe_*`) | Server-side sessions; localStorage only for non-sensitive prefs (selected tab, drafts) | Never store tokens/PII beyond session token |
| `resolveHotelAnswer` keyword matching | Agent runtime + RAG | Entire mock removed |
| `hotelDocs` canned answers | Hotel Knowledge (Weaviate) | |
| Calendar / guests / residency / rooms / rates / upsells / summary / guestForm / payment / confirmation widgets | A2UI components rendered from SSE events | Server controls content; client validates inputs |
| `fetchAvailability`, `calculateAlternatives` mocks | Helper 17 and BL-08/BL-09 | Server-side only |
| Simulated PayPlus modal | Real Pay now → PayPlus page + callback | Keep test-mode simulator in dev only |
| Card masking regex in client | Server-side mask at intake (authoritative); client mask is cosmetic | |
| `detectLanguage` regex | Server-side detection (M) | |
| Stop response button | Cancel active turn (client abort + server `aborted` marker) | |
| Thumbs, rating modal | `ratings` (`thumb` / `csat`) | |
| Email transcript, Export transcript | Backend `transcript_email` job; export from server messages | |
| Data requests modal | `guest_data_requests` with OTP | |
| Delete chat / sessions list | Server deletes session data subject to retention rules | |
| Alternatives widget | Candidates with IDs only from helper 17 | |
| Currency conversion USD→LKR for upsells | Exchange-rate helper 10 | |

### 7.2 Control panel (`hotelmate_ibe_ai_assistant_control_panel.html`)

| Prototype page | Production notes |
|---|---|
| Login (role selector) | Real PMS login; remove role dropdown and top-bar role switch; role from persisted session |
| Hotel selector in top bar | Owner/Admin fixed to own hotel; SuperAdmin selector writes a `Platform Access` audit entry on switch |
| Dashboard | Live aggregates |
| Bookings | Server-side pagination, filters, search; booking detail from `sessions`/PMS |
| Chats & Reviews | Real conversation store; cause labels persisted and audited |
| Saved Transcripts | `transcripts` collection |
| Hotel Knowledge | Real upload + ingestion status polling |
| Widget & Branding | Persisted to `hotel_settings.settings.branding`; widget reads at load; asset upload to GridFS |
| Channels | Static for v1 |
| Abandoned Recovery / Leads | Real settings and consent-filtered leads; CSV export audited |
| Custom Assistants | Version-aware editor, history, rollback, submit |
| Custom Helpers | Python editor, gateway-APIs editor, sandbox test, history; enforce validation server-side (client checks are advisory) |
| Privacy & Requests | Consent notice, retention, request ledger |
| System Audit Logs / AI Run Logs | Server filters with indexes; run detail with helper calls |
| Token Caps / Compute Units | Quotas from real usage; edit SuperAdmin only |
| Approvals Queue, Safety & Releases | Real queues, version-bound decisions |
| Default Catalog | Read-only + PMS override editor |
| Client-side validation (e.g., helper Python safety regex) | Re-implement in the sandbox/gateway on the server; regex is not a security boundary |
| Hardcoded dates/timestamps | Server timestamps (UTC) |

---

## 8. API surface (to design in Phase 1, freeze by Phase 4)

| Group | Examples |
|---|---|
| Widget | `POST /widget/session`, `POST /widget/otp/send|verify`, `POST /widget/messages`, `GET /widget/stream` (SSE), `POST /widget/events` (button/decision), `POST /widget/rating`, `POST /widget/transcript`, `POST /widget/data-request`, `POST /widget/payment/return` |
| Control | `/control/auth/*`, `/control/bookings`, `/control/conversations`, `/control/transcripts`, `/control/documents`, `/control/settings`, `/control/leads`, `/control/privacy`, `/control/audit`, `/control/runs`, `/control/custom/assistants|helpers`, `/control/quotas` |
| Platform (SuperAdmin) | `/platform/approvals`, `/platform/custom/review`, `/platform/pms-config`, `/platform/safety`, `/platform/release`, `/platform/hotels`, `/platform/quotas` |
| Internal | Health/readiness, metrics, job triggers |

Publish OpenAPI; generate TS clients; contract tests between widget/panel and API in CI. SSE event schema versioned in `packages/ui-contracts`.

---

## 9. Testing strategy (maps to NF5 and DFD 12.4)

| Layer | Content | Gate |
|---|---|---|
| Unit | Pure booking rules, parsers, masking, state machine | 100% of rule paths |
| Contract | PMS fixtures (real captured responses), PayPlus sandbox, email, Bedrock stubs | Every build |
| Isolation | Cross-hotel across Mongo, GridFS, Weaviate, helpers, custom items, logs/traces | Every release (E12-T06) |
| Concurrency/fault | Worker kill, lease split-brain, duplicate message, duplicate callback, PMS timeout, AI timeout | Every release |
| Replay | Re-run D2 records through R workflows for byte-identical results | Nightly |
| Agent evaluation | ≥300 cases, six languages, recorded-model tests + live runs | Every release |
| Alternatives | Invariants (all shown passed helper 17), oracle recall ≥95%, budget compliance, honest-range wording | Every release |
| HITL | Write without approval refused; approval void after summary change; one alert per order+reason; alert isolation; disable takes effect next message | Every release |
| Security | Prompt injection in documents/helper output, SSRF, secret leakage scans, card scans, pen test | Pre-launch + yearly |
| E2E | Playwright guest journey and control-panel journeys | Every release |
| Load | DFD 12.1d profile | Before major release; smoke (50 chats) every release |
| Widget budget | Compressed size, load overhead | Every build |

---

## 10. Risks and mitigations

| # | Risk | Impact | Mitigation |
|---|---|---|---|
| R-1 | HotelMate cannot supply trusted payment proof (O-54) | Cannot confirm Paid automatically | Escalate in Phase 0; fallback: payments land in Needs-hotel with alert, manual staff confirmation; do not ship auto-Paid |
| R-2 | Tentative reservations do not hold inventory (O-02) | Overbooking window | Run D-130 test early; if failed, redesign hold before Phase 5 |
| R-3 | Availability path misses 6 s p95 (live calls + price re-check) | SLA miss | Parallel PMS calls, prefetch statics, fast reply check; measure in Phase 4 not Phase 11 |
| R-4 | Gemma 4 31B quality in Sinhala/Tamil | Weak multilingual answers and routing | Early language benchmarks; stronger fixed templates; vector-only retrieval for those languages; escalate model decision early |
| R-5 | Widget bundle > 150 KB | Violates NF4-T01 | CI size gate from day 1; Preact-compat fallback (D-116) |
| R-6 | Sandbox escape or abuse by custom helpers | Cross-tenant breach | Threat model + ADR, independent pen test of sandbox, egress proxy, strict limits |
| R-7 | MongoDB single point (state, queue, lease, audit) | Outage stops all chat | Multi-node Atlas with failover; interfaces for Lease/Queue/RateLimiter to move later |
| R-8 | Data-access layer bug leaks across hotels (no row-level security) | Severe | Layer-level assertions, mandatory tests, lint/build checks, code review checklist |
| R-9 | Guest typed-"yes" misinterpretation | Unintended booking | Strict phrase matcher, only after current summary card, button preferred, tested in six languages |
| R-10 | Cost overrun from AI | Budget | Per-session and per-hotel caps, router avoids model for button events, metrics on cost per booking |
| R-11 | Scope creep from Future items (channels, CRM, voice) | Delay | Keep Future items out of backlog; channel adapter interface only (E9-T02) |
| R-12 | Prototype logic copied into production | Insecure client-side trust | Treat prototypes as UX references only; all rules server-side |

---

## 11. Traceability: epics to phases

| Epic | Phase(s) |
|---|---|
| E1 Booking and payment | 3, 5 |
| E2 Availability, rates, alternatives | 2, 3, 4 |
| E3 Rich chat | 7 (+ 1 for SSE/onboarding backend) |
| E4 Micro assistants/helpers | 2, 4, 9 |
| E5 Branding | 8 (+ 7 consumption) |
| E6 AI core and grounding | 4, 6 |
| E7 Hotel information | 6, 8 |
| E8 Multilingual | 4, 7, 11 |
| E9 Channels (foundation) | 1, 4 (adapter interface) |
| E10 Conversion tools | 10 |
| E11 PMS API customisation | 2, 9 |
| E12 Tenant isolation | 1, continuous |
| E13 Control panel | 8, 9 |
| NF1 Privacy | 1, 10 |
| NF2 Audit logs | 1, 8 |
| NF3 Security | 1, 9, 11 |
| NF4 Performance/reliability | 4, 11 |
| NF5 AI quality/release | 4, 11 |

---

## 12. Definition of done (per feature)

1. Requirement IDs referenced in the PR; acceptance criteria demonstrated in staging.
2. Unit + contract + isolation tests added; rule paths at 100%.
3. `hotel_id` scoping and role guard verified; audit entry written where required.
4. No raw card data, no unmasked PII in logs; scans green.
5. Observability: trace, metrics, error handling, fallback message tested.
6. Documentation: API schema, runbook entry, ADR if a decision was made.
7. Performance: within budget or measured with an explicit exception.

---

## 13. Immediate next actions (first 10 working days)

1. Schedule the HotelMate working session for O-54, O-55, O-56, O-02, O-57, O-58; obtain sandbox credentials and Swagger.
2. Confirm C-1 (process model) and C-2 (default language) and publish ADRs.
3. Stand up repo, CI, Atlas dev, Weaviate dev, Bedrock access, Langfuse project, egress proxy.
4. Build the intake → inbox → worker → outbox → SSE vertical slice with lease and fencing tests.
5. Capture PMS contract fixtures from the test hotels.
6. Start Gemma 4 31B multilingual benchmark (six languages) and embedding recall test for Sinhala/Tamil.
7. Create the UI contract package (SSE events, A2UI schemas) so widget and backend can proceed in parallel.
8. Draft the custom-helper sandbox threat model and technology options paper.
