# HotelMate IBE AI Assistant – Database Design (MongoDB & Weaviate Cloud)

**Version:** 1.4
**Date:** 2026-12-11
**Based on:** SRS 1.11, Final Epics and Tasks 1.1, Product Backlog 1.1, DFD and Design Specification 2.46

**Changes in 1.3:** Replaced the payment polling-job representation with the IBE return-callback event flow. Distinguished the assistant idempotency `order_reference`, numeric PMS `reservation_id`, PayPlus human reservation-number `payplus_order_id`, and guest-facing PMS `booking_reference`. Added callback event state and recorded the trusted payment proof and PMS status mapping as unresolved DFD release gates (O-54 to O-56); no SRS requirement changes.

**Changes in 1.4:** Added the implemented platform-level `control_sessions` collection for control-panel login: JWT digest, encrypted PMS token, mapped principal, session ID, and expiry with unique and TTL indexes. Documented that this collection is not tenant-scoped, and added the PMS-token trust limitation, rate-limit implementation status, and the current `hotel_id` string versus canonical int64 mismatch. DFD 2.46 / D-148 / O-57 / O-58; no SRS requirement changes.

---

# Part I: Backend Database Design (MongoDB)
## 1. Introduction

### 1.1 Purpose
This document specifies the backend database of the HotelMate IBE AI Assistant (MongoDB): the databases, collections, fields, indexes, relationships, isolation rules, retention rules and consistency rules. It turns the stores D1 to D8 of the DFD and the requirements of the SRS into a design that developers can build and testers can verify.

### 1.2 Scope
**In scope:** MongoDB (local for development, MongoDB Atlas in production) including GridFS and the separate `audit` database.

**Out of scope:** the vector index of hotel documents in Weaviate Cloud, which has its own document (*Vector Database Design*); this document covers only the MongoDB side of it (`documents` metadata and the original files). Also out of scope: the HotelMate PMS database (the assistant only calls its API), PayPlus, the email service, Langfuse internals (only the link and the deletion rules are covered), and the AI model.

### 1.3 What the database does not hold
| Not stored | Why |
|---|---|
| Availability, rates, room types, packages, prices | Always read live from the PMS and never cached (D-32, E6-T05). Only the price objects used in a reply are kept as evidence |
| Reservations and payments as records of truth | The PMS holds reservations. PayPlus holds payments. The assistant keeps only the idempotency order reference, PMS reservation ID, PayPlus order ID, guest-facing booking reference, callback-processing metadata and last verified payment status inside the session (D-78: no money record) |
| Card data of any kind | NF1-T07, SRS 2.5. Card patterns are masked before anything is stored |
| PayPlus secrets and HotelMate user passwords | PayPlus secrets stay inside the HotelMate API. Owner and Admin sign in through HotelMate (D-98), so there is no user or password collection |
| Hotel cases, staff claims, reminders | Withdrawn (D-78). Payment problems are one-way alert emails |
| Per-session processes or caches | A session is documents, not a process (DFD 3.10.3) |

### 1.4 Source tags and conventions
- **DFD**: the collection or field is defined in DFD 3.10.4 or Section 4.
- **Proposed**: this document adds it to satisfy an SRS requirement that the DFD gives no collection for. Every proposal is listed in section 14 for confirmation.
- Names are `snake_case`. Requirement IDs (E1-T01, NF1-T04) are from the SRS. D-nn, P-nn and O-nn are DFD decision, proposal and open-item IDs. HL-nn are human checkpoints. O-DB-nn are the open items of this document in version 1.1; DB-nn are the decisions that closed them in version 1.2 (section 14).

## 2. Design principles
| # | Principle | Source |
|---|---|---|
| 1 | One document database (MongoDB). It holds session state, the queue, the lease, rate limits and the audit log. No Redis, no message broker | D-109 |
| 2 | Vectors live only in Weaviate Cloud (see the Vector Database Design). No guest data, chat content or session state goes there | D-109 |
| 3 | `hotel_id` is on every tenant document and is the first key of every compound index (exceptions are listed in section 6) | D-22, E12 |
| 4 | Hotel separation is enforced in code by one data access layer, because MongoDB has no row-level security. No code outside the layer holds a raw collection handle | DFD 3.10.3 |
| 5 | A value is a top-level indexed field if the system filters, joins, sorts, constrains, retains or deletes by it, or a guest data request must find it. Otherwise it is a nested payload read as a whole. If code filters on the same nested field twice, it moves to top level | DFD 3.10.4 |
| 6 | The session state in the database is the source of truth. Any worker rebuilds a session from it | D-18 |
| 7 | One turn is saved in one transaction: state, records, outbox event and inbox status | DFD 3.10.3 |
| 8 | The audit log is insert-only through a separate database and a role without update or delete rights | NF2-T01 |
| 9 | Money uses `Decimal128`. All times are UTC `date` values. Every document carries `schema_version` | DFD 3.10.4 |
| 10 | Everything that can hold guest content has a retention date and can be found by `session_id` or `guest_email` for deletion | NF1-T03, NF1-T04 |

## 3. Architecture overview

### 3.1 Storage layout
The vector index (Weaviate `DocumentChunk`) is described in the companion Vector Database Design.

| Store | Technology | Holds |
|---|---|---|
| `HotelMate_IBE_AI_ASSISTANT` database | MongoDB Atlas multi-node replica set (needed for transactions and change streams) | All collections in 3.2 except the audit log; includes platform-level `control_sessions` |
| `audit` database | Same cluster, separate database | `audit_log_YYYY_MM`, one collection per month (D6) |
| GridFS bucket `hotel_files` | MongoDB | Original uploaded hotel documents, hotel logos and avatars, guest data export files |

### 3.2 Collection catalogue
| Collection | Store | Purpose | Source | Main requirements | Retention |
|---|---|---|---|---|---|
| `sessions` | D1 | One chat session and its Shared state | DFD | E1, E3-T02, E6-T02, E10 | Hotel retention period |
| `messages` | D1 | Chat history | DFD | E3-T02, E3-T08 | Hotel retention period |
| `inbox` | D1 | Incoming guest messages, the work queue | DFD | E1-T08, NF4 | Short TTL after done |
| `outbox` | D1 | Reply and status events streamed to the widget | DFD | E3-T03, E3-T15 | Short TTL |
| `session_leases` | D1 | One lease per session | DFD | D-89, D-46 | Self-expiring |
| `control_sessions` | Platform authentication | Control-panel session record; token digest and encrypted PMS token | DFD (D-148) | D-98, D-148, NF3-T01 | TTL at token expiry |
| `transcripts` | D1 | Hotel-side saved transcript copies | Proposed | E3-T10 | Hotel retention period |
| `ratings` | D1 | Thumbs and CSAT, with review labels | Proposed | E3-T17, NF5-T05, HL-09 | Hotel retention period |
| `email_otps` | D1 | One-time codes for email checks | Proposed | E3-T18 | Minutes (TTL) |
| `orchestration_records` | D2 | One per guest message: plan, verification, outcome, decisions | DFD | D-21, HL decisions | Same as run records |
| `run_records` | D3 | One per micro assistant run, default and custom | DFD | NF2-T04 to T06 | 12 months, content earlier |
| `safety_signals` | D2 | Review queue for HL-14 | Proposed | HL-14, DFD 12.6 | 12 months |
| `documents` | D4 | Hotel document metadata and version status | DFD | E7-T01, E8-T04 | Until removed |
| `custom_assistants` | D5 | Custom micro assistant (logical item) | DFD | E4-T01 to T11 | Kept |
| `custom_helpers` | D5 | Custom nano helper (logical item) | DFD | E4-T12 to T20 | Kept |
| `custom_versions` | D5 | Every version, its checks and its decision | DFD | E4-T09, E4-T21 to T26 | Kept |
| `helper_secrets` | D5 | Encrypted credentials of custom nano helpers | Proposed | E4-T13, NF3-T01 | While helper exists |
| `pms_api_configs` | D8 | Per-hotel SuperAdmin PMS API customisation versions for default nano helpers | Proposed | E11 | Kept |
| `audit_log_YYYY_MM` | D6 | System audit log | DFD | NF2-T01 to T03 | 24 months |
| `leads` | D7 | Verified email, consent, marketing consent, unsubscribe | DFD | E3-T18, NF1-T06, E10 | At most 90 days, or the hotel period if shorter |
| `hotels` | D8 | Platform-owned data about a hotel | Proposed | E3-T01, E12 | While hotel is active |
| `hotel_settings` | D8 | Settings set in the control panel | DFD | E5, E8-T03, E10-T03, E13 | While hotel is active |
| `hotel_daily_stats` | D8 | Anonymous daily counters for reports | Proposed | NF5-T05 | While hotel is active |
| `guest_data_requests` | D1 | Access, export and deletion requests | Proposed | NF1-T02, NF1-T03, HL-10 | Request ledger kept |
| `order_references` | idempotency | Unique key for one order | DFD | E1-T08 | With the session |
| `jobs` | jobs | Durable background work | DFD | E1-T07, E10, NF1 | Short TTL after done |
| `rate_buckets` | jobs | Token buckets for rate limits | DFD | NF3-T02 | TTL |
| `leases` | jobs | Leader leases for daily sweeps | DFD | NF1-T04 | Self-expiring |
| `ai_usage_daily` | jobs | AI tokens and calls per hotel per day (cost cap) | Proposed | DFD 12.5 | 13 months |

### 3.3 Relationships
| From | To | Key | Rule |
|---|---|---|---|
| Every tenant collection | `hotels` | `hotel_id` | Many to one. Set by the server |
| `messages`, `inbox`, `outbox`, `transcripts`, `ratings`, `email_otps`, `orchestration_records`, `run_records`, `leads`, `order_references` | `sessions` | `session_id` | Many to one. Deleted with the session |
| `orchestration_records` | `messages` | `message_id` | One to one per guest message |
| `run_records` | `orchestration_records` | `orchestration_id` | Many to one (a turn can run several assistants) |
| `run_records` | `custom_versions` | `assistant_version_id`, helper versions in `steps` | Many to one. Verified versions only (NF2-T05) |
| `custom_assistants`, `custom_helpers` | `custom_versions` | `item_id`, `active_version_id` | One to many. One active approved version |
| `custom_assistants` | `custom_helpers` | `helper_ids` | Many to many, same hotel only (E4-T17, E4-T18) |
| `custom_helpers` | `helper_secrets` | `helper_id` | One to many |
| `documents` | Weaviate `DocumentChunk` (companion document) | `doc_id`, `version` | One to many. No cross-store transaction |
| `audit_log_YYYY_MM` | any object | `object_type`, `object_id`, `object_version` | Soft reference, never changed |
| `safety_signals` | `orchestration_records` | `orchestration_id` | Many to one |
| `guest_data_requests` | `sessions`, `leads` | `email_hash` | Found by email, not by foreign key |
| `control_sessions` | `audit_log_YYYY_MM` | `user_id`, `role`, sign-in action/time | Soft audit event for SuperAdmin sign-in; session row is not a tenant record |

## 4. Document conventions
- **Identifiers.** `_id` is an application-generated UUIDv7 string (sortable by time) unless stated. `session_id` is the `_id` of the session.
- **`hotel_id`.** A 64-bit integer, the same value HotelMate uses (DB-03). It comes from the server session, never from the widget (D-31). The widget sends only `hotel_guid`. In Weaviate the tenant name is the same number written as a string.
- **Money.** `Decimal128` for amounts, with a separate ISO `currency` string. Never floating point.
- **Time.** UTC `date`. Business dates of a stay (check-in, check-out) are `YYYY-MM-DD` strings in the hotel's calendar, not instants.
- **Enumerations.** Lower-case strings. Full list in Appendix B.
- **Validation.** Beanie ODM (backed by PyMongo) with Pydantic v2 validates on write. A MongoDB JSON Schema validator on each collection rejects documents that lack the required top-level fields or `schema_version`.
- **Masking.** Any string that may carry guest text passes the card-number mask and the personal data mask (NF1-T05) before it is stored. Raw card numbers are never written (NF1-T07).
- **Write concern.** `majority` on all writes. The AI cost cap writes need it most because they must survive a failover.

## 5. Collection specifications
Column **Req**: Y (required), N (optional), C (conditional, see notes). Top-level fields only unless the row says nested.

### 5.1 `sessions` (D1) – DFD
One document per chat session. The widget gets a new session for each visit. Only the recovery link reopens an old one (DFD 4.5).

| Field | Type | Req | Notes |
|---|---|---|---|
| `_id` | string | Y | `session_id` |
| `hotel_id` | int64 | Y | DB-03 |
| `hotel_guid` | string | Y | Sent by the widget, mapped once to `hotel_id` |
| `channel` | enum | Y | `ibe_chat` in version 1. Future channels reuse the field (E9-T02) |
| `status` | enum | Y | `active`, `closed` |
| `language` | enum | N | `en`, `si`, `ta`, `de`, `fr`, `lt` (E8) |
| `guest_email` | string | C | Verified email, lower case. Set only after the OTP. Top level so a guest data request can find it |
| `email_verified_at` | date | C | |
| `notice_version` | string | Y | Consent notice version the guest agreed to (NF1-T06) |
| `booking_stage` | enum | Y | Booking and payment state machine, DFD BL-15. Top level so abandoned sessions can be found (E10-T01) |
| `order_reference` | string | C | Assistant-generated idempotency key set at the Reserving step; distinct from both PMS IDs and PayPlus `orderId` |
| `reservation_id` | string | C | Numeric PMS `reservationID`; not the PayPlus `orderId` in the archived IBE flow (D-142) |
| `payplus_order_id` | string | C | Human PMS reservation number (`reservationNo`) sent as PayPlus `orderId` by the archived IBE; confirm the exact field and binding contract before release (D-142, O-55) |
| `booking_reference` | string | C | PMS `ref_no` shown to the guest; may differ from `reservationNo` |
| `payment_status` | enum | C | `pending`, `paid`, `failed`, `expired` (E1-T05). The Admin booking list reads this |
| `payment_sessions_count` | int | C | At most 3 per order (D-93) |
| `state_version` | int | Y | Fencing counter. Every save is conditional on it |
| `message_seq` | int | Y | Last message number in the session |
| `outbox_seq` | int | Y | Last event number, used for SSE `Last-Event-ID` |
| `model_calls`, `tokens_used` | int | Y | Per-session AI cost cap: 60 calls, 200,000 tokens (DFD 12.5) |
| `created_at`, `last_active_at` | date | Y | |
| `retention_until` | date | Y | `created_at` plus the hotel's retention period (NF1-T04, DB-02). Later activity does not extend it |
| `recovery_reminders_sent` | int | Y | Default 0 (E10-T03) |
| `recovery_last_sent_at`, `abandoned_at`, `recovered_at` | date | N | For recovery sweeps and reports (E10-T01, E10-T07) |
| `closed_at` | date | N | |
| `schema_version` | int | Y | |
| `state` | object | Y | **Nested.** The Shared state sections (DFD 4.4): `session`, `goal`, `stay`, `options`, `basket`, `booking`, `payment`, `knowledge`, `plan`, `verification`, plus `checkpoint` (the open human checkpoint and its bound object ID and version) and `alerts` (hotel alerts already sent, one per order and reason, D-78) |

Notes:
- The consent flags, marketing flag and active micro assistant live in `state.session`. The record of truth for marketing consent is `leads` (5.13).
- Amounts in `state.basket` and `state.payment` are `Decimal128`.
- `state.payment.callback_message_id` references the deduplicated inbound callback event; `callback_status` records processing (`received`, `verified`, `rejected`, `needs_review`). The callback event is not the payment source of truth. Persist `payment_status` as `paid` only after trusted payment evidence and the order, currency, amount and reservation checks pass (DFD O-54).
- The Admin sees bookings and payment status from `sessions`. When the session is purged, the PMS still holds the reservation.

### 5.2 `messages` (D1) – DFD
| Field | Type | Req | Notes |
|---|---|---|---|
| `_id` | string | Y | `message_id`. For guest messages the widget supplies it, so a retry is recognised |
| `hotel_id`, `session_id` | | Y | |
| `seq` | int | Y | Order in the session |
| `role` | enum | Y | `guest`, `assistant`, `system` |
| `content` | string | Y | Masked text |
| `content_type` | enum | Y | `text`, `rich` |
| `rich` | object | N | **Nested.** Rich element type (SRS Appendix A) and its payload |
| `price_objects` | array | N | **Nested.** For assistant replies: source call, amount, currency and time of each price used (DFD 9.1) |
| `language` | enum | N | |
| `orchestration_id` | string | N | The turn that produced the reply |
| `created_at` | date | Y | |
| `retention_until` | date | Y | |

### 5.3 `inbox` (D1) – DFD
| Field | Type | Req | Notes |
|---|---|---|---|
| `_id` | string | Y | |
| `session_id`, `message_id` | string | Y | **Unique together.** A widget retry returns the first answer and creates no second turn |
| `hotel_id` | | Y | |
| `status` | enum | Y | `pending`, `claimed`, `done`, `dead` |
| `payload` | object | Y | **Nested.** Guest text or button event. Already masked: the `api` intake runs the card-pattern and checksum mask before the insert (DB-01), so a typed card number is never stored |
| `attempts` | int | Y | 3 attempts before `dead` (DFD 12.5) |
| `visible_at` | date | Y | A claimed message becomes claimable again after the 45 s visibility timeout |
| `claimed_by` | string | N | Worker ID |
| `created_at`, `done_at` | date | Y / N | |
| `expires_at` | date | N | TTL after `done` |

### 5.4 `outbox` (D1) – DFD
| Field | Type | Req | Notes |
|---|---|---|---|
| `_id` | string | Y | |
| `session_id` | string | Y | |
| `seq` | int | Y | **Unique with `session_id`.** Taken from `sessions.outbox_seq` in the same transaction |
| `hotel_id` | | Y | |
| `type` | enum | Y | `reply`, `status`, `payment`, `typing`, `error` |
| `payload` | object | Y | **Nested.** Written only after the price check and reply check pass (P-16) |
| `created_at`, `expires_at` | date | Y | TTL of a few days. Long enough for an SSE reconnect |

### 5.5 `session_leases` (D1) – DFD
| Field | Type | Req | Notes |
|---|---|---|---|
| `_id` | string | Y | = `session_id` |
| `hotel_id` | | Y | Used to count concurrent turns per hotel (limit 15) |
| `owner` | string | Y | Worker ID |
| `lease_epoch` | int | Y | Rises on every take. A save is accepted only with the worker's own epoch |
| `heartbeat_at`, `expires_at` | date | Y | Heartbeat every 5 s. A lease counts as dead after 20 s |

### 5.6 `transcripts`, `ratings`, `email_otps` (D1) – Proposed
**`transcripts`** (E3-T10). Created when the guest sends the transcript by email or staff click "Save as transcript".

| Field | Type | Req | Notes |
|---|---|---|---|
| `_id`, `hotel_id`, `session_id` | | Y | |
| `guest_email` | string | C | For deletion requests |
| `saved_via` | enum | Y | `guest_email`, `staff_save` |
| `saved_by` | object | Y | Nested: `user_id`, `role` (`guest` for the guest path) |
| `saved_at` | date | Y | |
| `messages` | array | Y | **Nested.** Snapshot of the masked messages |
| `retention_until` | date | Y | Same purge as conversations (NF1-T04) |

**`ratings`** (E3-T17, NF5-T05, HL-09). Stores two distinct feedback granularities:
- **`thumb`** (per single assistant message): `message_id` is required; `value` is `1` (up) or `0` (down); `comment` is omitted.
- **`csat`** (entire chat session via **"Rate this chat"** modal): `message_id` is omitted/null; `value` is `1` to `5` (star rating); `comment` is an optional masked string (max 500 characters).

| Field | Type | Req | Notes |
|---|---|---|---|
| `_id`, `hotel_id`, `session_id` | | Y | `session_id` links `csat` to the entire chat session |
| `message_id` | string | C | Required when `kind = thumb` (single assistant message); omitted/null when `kind = csat` (entire session) |
| `kind` | enum | Y | `thumb` (per message), `csat` (entire chat session via "Rate this chat") |
| `value` | int | Y | `thumb`: 1 up, 0 down. `csat`: 1 to 5 star rating |
| `comment` | string | N | Optional masked guest comment from "Rate this chat" modal (max 500 characters; `kind = csat` only) |
| `review_status` | enum | C | For down thumbs and low CSAT: `new`, `labelled`, `dismissed` |
| `cause_label` | enum | N | `wrong_answer`, `missing_document`, `tone`, `defect` (HL-09) |
| `labelled_by`, `labelled_at` | | N | Also written to the audit log |
| `added_to_eval` | bool | N | Case added to the evaluation set (P-33) |
| `created_at`, `retention_until` | date | Y | |

**`email_otps`** (E3-T18, NF1-T02).

| Field | Type | Req | Notes |
|---|---|---|---|
| `_id`, `hotel_id` | | Y | |
| `purpose` | enum | Y | `chat_entry`, `data_request` |
| `session_id` | string | C | For `chat_entry` |
| `email` | string | Y | Lower case |
| `code_hash` | string | Y | Salted hash. The code itself is never stored |
| `attempts` | int | Y | Wrong tries. After 5 the code is void (DB-06) |
| `created_at`, `verified_at` | date | Y / N | |
| `expires_at` | date | Y | `created_at` + 10 minutes (DB-06). TTL index, so used or old codes disappear |

OTP rules (DB-06): a code is valid for 10 minutes, 5 wrong attempts void it, and one email address can be sent at most 5 codes per hour (counted in `rate_buckets`, key `otp:{hotel_id}:{email_hash}`). A new code voids the earlier one.

### 5.7 `orchestration_records` (D2) – DFD
One per guest message. It is the replay source (DFD 12.6) and holds the guest's decisions.

| Field | Type | Req | Notes |
|---|---|---|---|
| `_id` | string | Y | |
| `hotel_id`, `session_id`, `message_id` | | Y | |
| `trace_id` | string | Y | Links to the Langfuse trace |
| `route` | enum | Y | `workflow`, `planner`, `fallback` |
| `outcome` | enum | Y | `replied`, `checkpoint`, `blocked`, `fallback`, `failed`, `dead_letter` |
| `stage_before`, `stage_after` | enum | N | Booking state before and after (BL-15). Every change is recorded |
| `signals` | array of string | N | Reason codes such as `PRICE_MISMATCH_BLOCK`, `GATE_REFUSED`, `NO_APPROVAL`, `DEADLINE`. Feeds `safety_signals` |
| `started_at`, `ended_at`, `duration_ms` | | Y | |
| `content_expires_at` | date | Y | When conversation content in the nested parts is blanked (hotel period) |
| `expires_at` | date | Y | **TTL index.** Same as run records, 12 months |
| `plan`, `verification` | object | Y | **Nested.** Typed plan and verification result |
| `decisions` | array | N | **Nested.** Guest decisions: checkpoint ID (`HL-01`), object ID, object version, method (`button`, `typed`), typed text if any, time (DFD 3.8 rule 6) |
| `timings` | object | N | **Nested.** Latency per stage |

### 5.8 `run_records` (D3) – DFD
One per micro assistant run. Default and custom runs share one collection, kept apart by `kind` (NF2-T04, NF2-T05) and shown in separate views (NF2-T06).

| Field | Type | Req | Notes |
|---|---|---|---|
| `_id` | string | Y | |
| `hotel_id`, `session_id` | | Y | |
| `orchestration_id` | string | Y | |
| `kind` | enum | Y | `default`, `custom` |
| `assistant_id` | string | Y | Name of the default assistant (for example `stay_search`) or the `_id` of the custom assistant |
| `assistant_version` | string | Y | Release version for default. Verified version number for custom |
| `assistant_version_id` | string | C | `custom_versions._id`. Required for `custom` |
| `intent` | string | N | |
| `channel` | enum | Y | |
| `status` | enum | Y | `success`, `failed`, `timeout`, `fallback`, `blocked` |
| `started_at`, `ended_at`, `duration_ms` | | Y | |
| `trace_id` | string | Y | |
| `content_expires_at` | date | Y | Content is blanked then, if the hotel period is shorter than 12 months |
| `content_purged_at` | date | N | |
| `expires_at` | date | Y | **TTL index.** 12 months |
| `steps` | array | Y | **Nested.** Per step: number, type (`model`, `tool`, `rule`), helper ID and **verified helper version** (NF2-T05), masked input and output, reasoning text (D-36), start, duration, status |
| `search_record` | object | N | **Nested.** For Stay Search: shortfall reasons, candidates tried, budget used, stop reason, snapshot time (D-61) |

### 5.9 `safety_signals` (D2) – Proposed
Review queue for HL-14. A row is created when `orchestration_records.signals` holds a reviewable code.

| Field | Type | Req | Notes |
|---|---|---|---|
| `_id`, `hotel_id`, `session_id`, `orchestration_id` | | Y | |
| `code` | string | Y | |
| `status` | enum | Y | `new`, `dismissed`, `defect_filed`, `eval_case_added`, `item_disabled` |
| `reviewed_by`, `reviewed_at` | | N | SuperAdmin. Also written to the audit log |
| `created_at`, `expires_at` | date | Y | |

### 5.10 `documents` (D4) – DFD
`documents` holds one row per document **version**. The original file is in GridFS. Chunks and vectors are in Weaviate and are specified in the Vector Database Design. MongoDB is the source of truth for which document versions are `active`; the vector index never decides that.

| Field | Type | Req | Notes |
|---|---|---|---|
| `_id` | string | Y | |
| `hotel_id` | | Y | |
| `doc_id` | string | Y | Same for all versions of one document. **Unique with `hotel_id` and `version`** |
| `doc_type` | enum | Y | Document category (e.g., `policy`, `faq`, `facilities`, `dining`) |
| `version` | int | Y | Rises on each replace |
| `language` | enum | Y | Language tag (E8-T04) |
| `status` | enum | Y | `replacing`, `active`, `deleted` |
| `ingestion_status` | enum | Y | `queued`, `parsing`, `embedding`, `ready`, `failed` |
| `file_id` | ObjectId | Y | GridFS file. Size cap in O-49 |
| `file_name`, `mime`, `size_bytes`, `sha256` | | Y | `mime`: PDF or MD. Scanned PDFs without text are not supported in version 1 |
| `chunk_count`, `embedding_model` | | C | Set when ingestion finishes |
| `uploaded_by` | object | Y | Nested: `user_id`, `role` |
| `uploaded_at`, `activated_at`, `deleted_at` | date | Y / N | |

**Replace and delete.** The status changes in this collection drive the order of steps with Weaviate (new version `replacing`, chunks written, switch to `active`, old chunks deleted; delete marks `deleted` first). The full procedure and its failure handling are in the Vector Database Design, section 7. When chunk deletion is confirmed, the cleanup job deletes the GridFS file and the metadata row; the audit entry stays.

### 5.11 Custom registry (D5) – DFD, with one Proposed collection
**`custom_assistants`** and **`custom_helpers`** are the logical items. **`custom_versions`** holds every version of both. A custom item runs for guests only when `enabled` is true **and** `active_version_id` points to a version with status `approved` (E4-T24).

`custom_assistants` and `custom_helpers` (same shape):

| Field | Type | Req | Notes |
|---|---|---|---|
| `_id`, `hotel_id` | | Y | A custom item belongs to exactly one hotel (E4-T18) |
| `name` | string | Y | |
| `goal` / `description` | string | Y | Short text for lists and the Planner |
| `class` | enum | C | Helpers only: `read`, `write`. Confirmed by the SuperAdmin (P-14) |
| `active_version_id` | string | N | The approved version that runs. Empty before first approval |
| `latest_version_id` | string | Y | Newest version, which may be draft or pending |
| `enabled` | bool | Y | Default false. Only the SuperAdmin can change it (E4-T11, E4-T16) |
| `enabled_by`, `enabled_at` | | N | |
| `helper_ids` | array of string | C | Assistants only: attached custom helpers, same hotel, enabled (E4-T17) |
| `created_by`, `created_at`, `updated_at`, `archived_at` | | Y / N | |

`custom_versions`:

| Field | Type | Req | Notes |
|---|---|---|---|
| `_id`, `hotel_id` | | Y | |
| `item_type` | enum | Y | `assistant`, `helper` |
| `item_id` | string | Y | |
| `version_no` | int | Y | **Unique with `item_id`** |
| `status` | enum | Y | `draft`, `submitted`, `checks_failed`, `in_review`, `changes_requested`, `approved`, `rejected`, `superseded` |
| `definition` | object | Y | **Nested.** Assistant: goal, inputs (field, type, required), instructions (tone, rules, limits), attached helper IDs. Helper: name (`snake_case`), access class, parameters (comma-separated), description, Python helper code (`.py` using injected gateway client), and `gateway_allowed_apis` array (each entry: HTTPS endpoint URL, HTTP method, non-secret request headers, authentication type, and secret name referencing `helper_secrets`; no response variable mapping) |
| `content_hash` | string | Y | SHA-256 of `definition`. An approval is bound to this exact version (HL-11) |
| `checks` | object | N | **Nested.** Automated checks with result and time: guardrails, no raw card data, no unapproved endpoint, tested successfully (E4-T25) |
| `test_results` | array | N | **Nested.** Test console runs (E4-T06, E4-T14) |
| `submitted_by`, `submitted_at` | | C | |
| `decided_by`, `decided_at` | | C | SuperAdmin |
| `decision_comments` | array | N | **Nested.** Comments sent to the Admin (E4-T23) |
| `rollback_of` | string | N | Version restored by a rollback (E4-T09) |
| `created_by`, `created_at` | | Y | |

Rules:
- A version is editable only while `draft`. After submission the definition never changes; an edit creates a new version (E4-T09).
- A new approved version replaces `active_version_id` in the item; the previous one becomes `superseded`. Until then the old approved version keeps running.
- A custom assistant uses the **active version of each attached helper at run time**, so it picks up a new approved helper version automatically (E4-T17). The run record stores the versions actually used.
- The SuperAdmin queue (E4-T21) is a query on `status` in (`submitted`, `in_review`) across hotels. The Admin is notified of the outcome by email through the send-email helper (E4-T26); no notification collection is kept.

**`helper_secrets`** – Proposed (E4-T13, NF3-T01):

| Field | Type | Req | Notes |
|---|---|---|---|
| `_id`, `hotel_id`, `helper_id` | | Y | |
| `name` | string | Y | Secret name used in the helper definition, for example `api_key` |
| `ciphertext` | binary | Y | Encrypted in the application before it reaches the database (envelope encryption, master key in the secret manager, P-51) |
| `key_id`, `nonce` | string / binary | Y | |
| `created_by`, `created_at`, `rotated_at`, `rotate_due_at` | | Y / N | Rotation at least every 90 days |

Secrets are never returned by any control panel API, never shown to the Admin or SuperAdmin after saving, and never written to the audit log, run records, prompts or logs. Only the gateway reads them, for the owning hotel, at call time. Changing a secret does not change the approved host or endpoint, so it is not a new version and needs no re-verification (DB-08). The change is written to the audit log as `secret_changed` with no value.

### 5.12 System audit log (D6) – DFD
Database `audit`, collection `audit_log_YYYY_MM`, one per month.

| Field | Type | Req | Notes |
|---|---|---|---|
| `_id` | string | Y | |
| `at` | date | Y | |
| `actor` | object | Y | Nested: `user_id`, `role` (`owner`, `admin`, `superadmin`, `system`), display name at the time |
| `hotel_id` | | C | Empty for platform-level events |
| `area` | enum | Y | `settings`, `hotel_information`, `custom_micro_assistants`, `custom_nano_helpers`, `default_micro_assistants`, `pms_customisation`, `data_requests`, `retention`, `review` (NF2-T03 filter) |
| `action` | enum | Y | Event type, for example `created`, `edited`, `submitted`, `approved`, `rejected`, `changes_requested`, `enabled`, `disabled`, `rolled_back`, `uploaded`, `replaced`, `deleted`, `labelled`, `completed`, `released` |
| `object_type`, `object_id` | string | Y | |
| `object_version` | string | N | Links each submission, decision and edit to the version (NF2-T02) |
| `source` | enum | Y | `control_panel`, `platform_console`, `system` |
| `before`, `after` | object | N | **Nested.** Values before and after. Secret values are never included; a secret change is logged as `secret_changed` with no value |

Human decisions of staff and every task or action performed by the SuperAdmin (including cross-hotel data access via `platform_scope`, approve, reject, disable, release, PMS API customisation, safety-signal review, data request completion, answer labels, and administrative changes) are written here with `actor.role = "superadmin"`, target `hotel_id` (when applicable), action, before/after (where applicable), and timestamp (DFD section 10, NF2-T02). The application user has `insert` and `find` only. Entries are retained 24 months; only the maintenance user drops a collection once it is 24 months old.

### 5.13 `leads` (D7) – DFD
One document per verified chat session. The lead list in the control panel is the subset with `marketing_consent = true` (E10-T06).

| Field | Type | Req | Notes |
|---|---|---|---|
| `_id`, `hotel_id`, `session_id` | | Y | |
| `email` | string | Y | Verified by OTP, lower case |
| `email_verified_at` | date | Y | |
| `consent_accepted_at` | date | Y | |
| `notice_version` | string | Y | NF1-T06 |
| `marketing_consent` | bool | Y | Never pre-ticked. Default false |
| `marketing_consent_at` | date | C | |
| `unsubscribe_requested_at`, `unsubscribed_at` | date | N | Effective within 24 hours (NF1-T06) |
| `created_at` | date | Y | |
| `retention_until` | date | Y | The earlier of `created_at` + 90 days and `created_at` + the hotel's retention period (NF1-T04) |

An unsubscribe sets `unsubscribed_at` on every lead of the same hotel and email. Marketing emails (recovery, offers) check `marketing_consent` true and `unsubscribed_at` empty (E10-T05). Payment reminders for the guest's own booking are service messages and do not check consent (E10-T04).

### 5.14 `hotels`, `hotel_settings`, `hotel_daily_stats` (D8)
**`hotels`** – Proposed. Platform-owned data only. Hotel name, currency and policies are read from the PMS, not copied.

| Field | Type | Req | Notes |
|---|---|---|---|
| `_id` = `hotel_id` | int64 | Y | DB-03 |
| `hotel_guid` | string | Y | **Unique.** Mapped once per session (D-31) |
| `status` | enum | Y | `active`, `inactive`, `offboarded` |
| `offboard_due_at` | date | C | Set when the hotel is deactivated: `deactivated_at` + 30 days (DB-10). Reactivation before this date clears it |
| `allowed_origins` | array of string | Y | Origins of the hotel's own IBE, for cross-origin checks (E3-T01) |
| `ai_monthly_token_quota` | int | Y | Monthly token quota set by the SuperAdmin; viewable at the hotel level by Admin, Owner and SuperAdmin. Increasing the monthly quota is Future |
| `ai_daily_token_cap` | int | Y | Daily token limit within `ai_monthly_token_quota` (can be increased within the monthly quota); viewable at the hotel level by Admin, Owner and SuperAdmin. Starting value 20 million tokens (DFD 12.5) |
| `max_concurrent_turns` | int | Y | Default 15 |
| `onboarded_at`, `deactivated_at` | date | Y / N | |

**`hotel_settings`** – DFD. One document per hotel. Every change is written to the audit log.

| Field | Type | Req | Notes |
|---|---|---|---|
| `_id`, `hotel_id` | | Y | `hotel_id` unique |
| `default_language` | enum | Y | E8-T03 |
| `retention_days` | int | Y | 30 to 365, default 90 (NF1-T04) |
| `upsells_enabled` | bool | Y | |
| `recovery_enabled` | bool | Y | |
| `recovery_first_after_hours` | int | Y | Default 4 (E10-T03) |
| `recovery_max_reminders` | int | Y | |
| `settings` | object | Y | **Nested.** `branding` (`colours`: `{ brand, main_text, secondary_text, page_background, surfaces, soft_surfaces, borders, hover_state, selected_state, error, success, warning }`, logo and avatar GridFS IDs, welcome messages, quick buttons, widget position, launcher style, E5-T01 to T03), `persona` (name, gender, greeting, tone, formality), `recovery_offer`, `channels` (IBE chat only in version 1) |
| `settings_version` | int | Y | Rises on every change. A change stream on this collection clears process caches |
| `updated_by`, `updated_at` | | Y | |

**`hotel_daily_stats`** – Proposed. Anonymous counters so that reports keep their history after sessions are purged.

| Field | Type | Req | Notes |
|---|---|---|---|
| `_id` | string | Y | `{hotel_id}:{date}` |
| `hotel_id`, `date` | | Y | `date` is `YYYY-MM-DD` in UTC |
| `sessions_started`, `leads_new`, `bookings_paid`, `recovery_emails_sent`, `recoveries`, `thumbs_up`, `thumbs_down`, `csat_count`, `csat_sum` | int | Y | Updated with `$inc`. No personal data |

**`pms_api_configs`** – Proposed (E11). Per-hotel SuperAdmin PMS API customisation versions for default nano helpers. Hotel users never view or edit these records.

| Field | Type | Req | Notes |
|---|---|---|---|
| `_id`, `hotel_id` | | Y | |
| `version` | string | Y | e.g. `v1.0`, `v1.1`. **Unique with `hotel_id`** |
| `status` | enum | Y | `active`, `archived`, `rolled_back` |
| `is_live` | bool | Y | True on at most one version per hotel (E11-T05) |
| `endpoints` | array | Y | **Nested.** One entry per overridden default nano helper: `helper_id`, `override` (bool), `method` (`GET`, `POST`, `PUT`, `PATCH`), `path`, `payload_template` (JSON string with variable tokens) (E11-T03) |
| `rollback_of` | string | N | Version restored by a rollback (E11-T06) |
| `activated_by`, `activated_at` | | Y | SuperAdmin user ID and timestamp |
| `created_at` | date | Y | |

### 5.15 `guest_data_requests` (D1) – Proposed
Supports NF1-T02, NF1-T03 and HL-10. It is also the **deletion ledger**: it records that a guest was deleted, so a restore from backup can re-apply the deletion (section 8.4).

| Field | Type | Req | Notes |
|---|---|---|---|
| `_id`, `hotel_id` | | Y | |
| `type` | enum | Y | `access_export`, `deletion` |
| `email_hash` | string | Y | Salted hash of the guest email. After verification the plain email is not kept |
| `verified_at` | date | C | OTP check done (`email_otps`, purpose `data_request`) |
| `status` | enum | Y | `received`, `verified`, `in_progress`, `completed`, `overdue` |
| `received_at` | date | Y | |
| `due_at` | date | Y | `received_at` + 30 days |
| `internal_due_at` | date | Y | `received_at` + 7 days. Marked overdue before this date (HL-10) |
| `backup_purge_due_at` | date | C | Deletion only: `completed_at` + 35 days |
| `export_file_id` | ObjectId | C | GridFS file. Deleted by the daily purge once `export_expires_at` has passed (DB-09) |
| `export_expires_at` | date | C | Export only: file ready time + 7 days (DB-09). The request row stays as the ledger |
| `completed_by`, `completed_at` | | C | Owner or Admin confirmation, also in the audit log |
| `result_counts` | object | N | **Nested.** Number of documents removed per collection |

### 5.16 Idempotency, jobs and limits
**`order_references`** – DFD. A unique key only. It carries no amounts and is not a money record (D-78).

| Field | Type | Req | Notes |
|---|---|---|---|
| `_id` | string | Y | |
| `hotel_id`, `order_reference` | | Y | **Unique together** |
| `session_id`, `created_at` | | Y | |
| `expires_at` | date | Y | Same as the session's `retention_until`, so it is purged with the session (DB-05). The PMS keeps the reservation |

**`jobs`** – DFD. Durable background work for the `jobs` role.

| Field | Type | Req | Notes |
|---|---|---|---|
| `_id` | string | Y | |
| `kind` | enum | Y | `confirmation_email`, `transcript_email`, `recovery_email`, `payment_reminder`, `hotel_alert_email`, `document_ingest`, `document_cleanup`, `retention_purge`, `recovery_sweep`, `guest_export`, `guest_delete`, `ratings_rollup`, `hotel_offboard` |
| `hotel_id`, `session_id` | | N | Empty for platform sweeps |
| `status` | enum | Y | `pending`, `claimed`, `done`, `failed`, `dead` |
| `run_at`, `visible_at` | date | Y | Retry/back-off scheduling for durable background jobs; payment returns are handled through the serialized session-event/inbox path, not a polling job |
| `attempts`, `max_attempts` | int | Y | 5 attempts with delays of 10 s, 1 min, 5 min, 15 min |
| `dedupe_key` | string | N | **Unique, sparse.** For example `alert:{hotel_id}:{order_reference}:{reason}` so a hotel alert is sent once per order and reason (D-78) |
| `claimed_by`, `last_error` | | N | `last_error` is masked |
| `payload` | object | N | **Nested** |
| `created_at`, `completed_at`, `expires_at` | date | Y / N | TTL after completion |

**`rate_buckets`** – DFD: `_id` (key such as `chat:{session_id}`, `visitor:{ip_hash}`, `booking:{session_id}`), `tokens`, `refilled_at`, `expires_at` (TTL). Updated by one atomic `findOneAndUpdate` with upsert. The visitor IP is hashed. Current `RateLimitService` defaults are chat capacity 30/refill 0.5 per second, visitor capacity 100/refill 100/60 per second, and booking capacity 5/refill 5/60 per second. These methods are not yet wired to request routes; control-panel login attempt limiting is not implemented.
**`leases`** – DFD: `_id` (task name such as `retention_purge`), `owner`, `expires_at`, `lease_epoch`. Leader lease so only one `jobs` instance runs each daily task.
**`ai_usage_daily`** – Proposed: `_id` = `{hotel_id}:{date}`, `hotel_id`, `date`, `model_calls`, `tokens_in`, `tokens_out`, `cap_warning_sent_at`, `expires_at` (13 months). Written with write concern `majority`. A warning is raised at 80% of `hotels.ai_daily_token_cap`, and monthly usage is checked against `hotels.ai_monthly_token_quota`.

### 5.17 `control_sessions` (platform authentication) – DFD, implemented
One record per control-panel login session. This is a platform authentication collection, not a tenant collection: the backend must find the session before it can authorize a hotel-scoped principal. It stores no password and no plaintext bearer token. The control JWT is located by its SHA-256 digest; the PMS JWT is encrypted with the configured Fernet key. The local control JWT is signed separately using HS256.

| Field | Type | Req | Notes |
|---|---|---|---|
| `_id` | Beanie ID | Y | Generated document identifier |
| `token_digest` | string | Y | SHA-256 hex digest of the complete control-panel JWT; never the bearer token itself |
| `session_id` | string | Y | Random UUID session identifier, also carried as JWT `sid` |
| `pms_token_encrypted` | string | Y | Fernet-encrypted PMS access token; decryption key is supplied from deployment configuration |
| `user_id` | string | Y | PMS-mapped principal ID |
| `role` | enum | Y | `owner`, `admin`, or `superadmin` |
| `hotel_id` | string or null | Y | Current implementation type. Required for `owner` and `admin`; null permitted for `superadmin`. Conflicts with the canonical int64 tenant identifier in DB-03; normalize and validate before hotel-scoped control-panel data access (DFD O-58) |
| `expires_at` | date | Y | Earlier of the PMS JWT expiry and configured local control-token TTL; TTL cleanup is asynchronous |
| `schema_version` | int | Y | Currently `1` |
| `created_at`, `updated_at` | date | Y | UTC timestamps |

The application stores only encrypted PMS credentials and a digest of the control JWT. The PMS login response is currently decoded without signature verification; the current assumption is that a successful login response delivered over HTTPS is authoritative. Confirm the PMS token-verification contract before production use (DFD O-57). Do not describe the PMS token as cryptographically validated until verification is implemented. Preserve the configured Fernet key for all stored rows; key rotation requires decrypting and re-encrypting existing PMS tokens before retiring the old key.

## 6. Indexes
**Rule.** Every tenant collection that has `hotel_id` has at least one index that starts with `hotel_id`, and tenant compound indexes start with `hotel_id`. Platform authentication collection `control_sessions` is not tenant-scoped and is indexed by its global lookup keys instead. Other exceptions are globally unique idempotency keys, TTL indexes, and platform job indexes used by the platform user (purge, queue claim, SuperAdmin queue). A build check fails if a tenant collection with `hotel_id` has no `hotel_id` index (DFD 3.10.4).

| Collection | Index | Options | Serves |
|---|---|---|---|
| `sessions` | `{hotel_id, last_active_at:-1}` | | Conversation list |
| | `{hotel_id, booking_stage, last_active_at}` | | Abandoned-booking sweep (E10-T01) |
| | `{hotel_id, payment_status, last_active_at:-1}` | | Bookings and payment status screen (E1-T05) |
| | `{hotel_id, guest_email}` | | Guest data requests |
| | `{hotel_id, order_reference}` | sparse | Lookup by order reference |
| | `{retention_until}` | platform | Daily purge |
| `messages` | `{hotel_id, session_id, seq}` | unique | History load |
| | `{retention_until}` | platform | Daily purge |
| `inbox` | `{session_id, message_id}` | unique, global key | Idempotent intake |
| | `{session_id, status, created_at}` | | Oldest pending message of a session |
| | `{hotel_id, status, visible_at}` | | Claim and backlog age |
| | `{expires_at}` | TTL | |
| `outbox` | `{session_id, seq}` | unique, global key | SSE replay from `Last-Event-ID` |
| | `{expires_at}` | TTL | |
| `session_leases` | `{hotel_id, expires_at}` | | Concurrent turns per hotel |
| `transcripts` | `{hotel_id, saved_at:-1}`, `{hotel_id, session_id}`, `{hotel_id, guest_email}` | | Control panel list, deletion |
| `ratings` | `{hotel_id, review_status, created_at}`, `{hotel_id, kind, created_at}` | | Weekly review (HL-09), reports |
| `email_otps` | `{expires_at}` | TTL | |
| `orchestration_records` | `{hotel_id, session_id, message_id}` | | Replay, session view |
| | `{hotel_id, started_at:-1}` | | |
| | `{hotel_id, signals, started_at:-1}` | multikey | Safety signal queries |
| | `{expires_at}` | TTL | 12 months |
| | `{content_expires_at}` | partial: not purged | Content blanking job |
| `run_records` | `{hotel_id, kind, started_at:-1}` | | Hotel-level default and custom views by date for Owner, Admin, and SuperAdmin (NF2-T06) |
| | `{hotel_id, kind, assistant_id, started_at:-1}` | | Filter by micro assistant |
| | `{hotel_id, kind, status, started_at:-1}` | | Filter by status |
| | `{hotel_id, kind, assistant_id, assistant_version, started_at:-1}` | | Custom view filter by version |
| | `{hotel_id, session_id}` | | Deletion |
| | `{expires_at}`, `{content_expires_at}` | TTL, partial | |
| `safety_signals` | `{status, created_at}` | platform | SuperAdmin queue (HL-14) |
| `documents` | `{hotel_id, doc_id, version}` | unique | |
| | `{hotel_id, status, language}` | | List and search filter |
| `custom_assistants`, `custom_helpers` | `{hotel_id, enabled}`, `{hotel_id, name}` | | Control panel, Planner load |
| `custom_versions` | `{hotel_id, item_id, version_no}` | unique | Version history |
| | `{status, submitted_at}` | platform | SuperAdmin verification queue (E4-T21) |
| `helper_secrets` | `{hotel_id, helper_id, name}` | unique | Gateway read |
| `pms_api_configs` | `{hotel_id, version}` | unique | Version history (E11-T06) |
| | `{hotel_id, is_live}` | | Active override lookup for default nano helpers (E11-T05) |
| `audit_log_YYYY_MM` | `{hotel_id, at:-1}` | | Default view (NF2-T03) |
| | `{hotel_id, area, action, at:-1}` | | Area and event type filter |
| | `{hotel_id, actor.user_id, at:-1}` | | User filter |
| | `{hotel_id, at:-1}` | | Hotel-level view for Owner, Admin, and SuperAdmin (NF2-T03) |
| `leads` | `{hotel_id, marketing_consent, created_at:-1}` | | Lead list and export |
| | `{hotel_id, email}` | | Unsubscribe, deletion |
| | `{retention_until}` | platform | Daily purge |
| `hotels` | `{hotel_guid}` | unique | Platform entry |
| | `{status, offboard_due_at}` | platform, partial: has `offboard_due_at` | Offboarding sweep (DB-10) |
| `guest_data_requests` (export files) | `{export_expires_at}` | platform, partial: has `export_expires_at` | Export file cleanup (DB-09) |
| `hotel_settings` | `{hotel_id}` | unique | |
| `hotel_daily_stats`, `ai_usage_daily` | `{hotel_id, date}` | unique | Reports, cost cap |
| `guest_data_requests` | `{hotel_id, status, due_at}`, `{hotel_id, email_hash}` | | HL-10 queue, restore re-apply |
| `order_references` | `{hotel_id, order_reference}` | unique | Duplicate booking guard (E1-T08) |
| | `{expires_at}` | TTL | |
| `jobs` | `{status, run_at}` | platform | Claim |
| | `{dedupe_key}` | unique, sparse | One alert per order and reason |
| | `{hotel_id, kind, status}` | | |
| | `{expires_at}` | TTL | |
| `rate_buckets`, `leases` | `{expires_at}` | TTL | |
| `control_sessions` | `{token_digest}` | unique | Resolve bearer token without storing it |
| | `{session_id}` | unique | Match the JWT `sid`; support session lookup |
| | `{expires_at}` | TTL | Expired control-session cleanup; authentication still checks expiry explicitly |

**Search performance (NF2-T03, NF2-T06).** Results for 30 days must come back in under 3 seconds. The date-led compound indexes above serve the filters; filters on `intent` and `channel` are applied inside a 30-day range. If the load test misses the target, add an index for the slowest filter rather than widening all of them, because every index costs write time on the busiest collections. The monthly audit collections keep each scan small.

## 7. Tenant isolation and access control

### 7.1 Layers
| Layer | Mechanism | Stops |
|---|---|---|
| Identity | Guest `hotel_id` comes from the server session; the widget sends only `hotel_guid`. Control-panel identity and role come from the persisted session associated with a verified local control JWT | A guest naming another hotel or a caller changing role/scope claims |
| Data access layer | Adds `hotel_id` from the request context to every read, update and delete, and asserts on every returned document that `hotel_id == context.hotelId`. Refuses a query that has no hotel in context. No raw collection handles outside it (lint and build check) | A query that forgets or bypasses the hotel filter |
| Platform scope | SuperAdmin and platform jobs use an explicit `platform_scope` call that is logged. Hotel users cannot reach it | Accidental all-hotel queries |
| Database users | Three Atlas users (below). The application user cannot create or drop collections or indexes | Schema or audit tampering |
| JSON Schema validators | Reject documents without `hotel_id`, `schema_version` and the required fields | Orphaned or malformed documents |
| Weaviate | One tenant per hotel (see Vector Database Design, section 5) | Cross-hotel document answers (E12-T03) |
| GridFS | File metadata carries `hotel_id`. Reads go through the data access layer | Cross-hotel file access |
| Custom items | At attach time and at load time the runtime checks that the assistant, every attached helper and every secret have the same `hotel_id` as the session | Cross-hotel use of custom items (E12-T04) |
| Gateway | Adds `session_id` and `hotel_id` in code, gives a call only its own hotel's secrets, runs through an egress allow-list | A tool call leaving with the wrong hotel (E12-T05) |

### 7.2 Atlas users
| User | Rights | Used by |
|---|---|---|
| Application user | Read and write on the `HotelMate_IBE_AI_ASSISTANT` collections. In `audit`: `insert` and `find` only. No schema or index changes | `api`, `worker`, `jobs` |
| Platform user | Read and delete for the retention purge, SuperAdmin console reads across hotels | Purge job, SuperAdmin console |
| Maintenance user | Create indexes and monthly audit collections, drop audit collections older than 24 months, run migrations | Release pipeline, maintenance job |

Credentials are in the secret manager (NF3-T01). Connections are encrypted in transit.

### 7.3 What each role can reach
| Role | Reads | Writes |
|---|---|---|
| Guest | Own session history and events, through the signed session token only | Own messages and button events, ratings, consent, own data requests |
| Owner | Own hotel: conversations, transcripts, bookings and payment status, leads, ratings, run records, audit log, settings; identity is the PMS-mapped principal from `control_sessions` | Branding, persona, default language, upsell and recovery settings, retention period (E5, E8-T03, E10-T03) |
| Admin | Same hotel-scoped reads as Owner, through the PMS-mapped principal and local control JWT | Documents, custom assistants and helpers (drafts, tests, submissions), saved transcripts, rating labels, completion of guest data requests |
| SuperAdmin | Platform functions under the `superadmin` principal; cross-hotel access is explicit and logged to `audit_log_YYYY_MM` per NF2-T02. Never sees helper secret values or raw stored PMS tokens | Verification decisions, enable and disable, default assistants and helpers through releases, per-hotel PMS API customisation, hotel caps and origins, safety signal review, cross-hotel support/audit |
| System (`worker`, `jobs`) | Through the data access layer with the session or job context | Session state, records, jobs, purge |

Owner and Admin are fixed roles mapped from the HotelMate login (D-39, D-98). The API verifies the assistant-issued JWT and matching `control_sessions` record before making the principal available to role dependencies (D-148). PMS JWT claims are currently decoded without PMS signature verification; the trust contract remains open (DFD O-57). Hotel users never see or edit default micro assistants, default nano helpers, or SuperAdmin PMS API customisation overrides (E4-T10, E11-T01).

### 7.4 Required tests (E12-T06, NF5-T02)
- A query without a hotel in context is refused by the data access layer.
- Any document returned with a `hotel_id` that does not match the active context is rejected by the data access layer.
- The build fails on any raw collection access outside the layer, and on a collection with `hotel_id` but no `hotel_id` index.
- Hotel A's token cannot read, update or delete any document of hotel B in any collection, GridFS or Weaviate tenant.
- A custom assistant cannot attach or run a helper of another hotel.
- Two sessions of different hotels interleaved on one event loop keep identifiers, state writes, logs and traces apart.
- The application user cannot update or delete an audit entry, drop a collection or create an index.
- Control login sends credentials only to the configured HTTPS PMS endpoint and never returns or logs the PMS token or password.
- A control JWT with a bad signature, wrong issuer/audience, expired claim, unknown role, or absent persisted session is rejected; valid sessions stop authenticating at `expires_at` even before TTL cleanup runs.
- `control_sessions` contains a JWT digest and decryptable encrypted PMS token, not either bearer token in plaintext; its global unique indexes and TTL index match the model.
- Owner and Admin sessions require hotel scope; SuperAdmin may omit it. Role-protected routes reject principals without the required role.
- PMS JWT signature-validation behavior and canonical hotel ID normalization remain blocked by DFD O-57 and O-58 until the PMS contract is resolved.
- A killed worker does not cause a duplicate booking or payment.
- A card number typed into the chat is masked before the `inbox` insert: a scan of `inbox` after the test shows no card pattern (DB-01).
- A hotel past `offboard_due_at` loses all tenant data, its GridFS files and its Weaviate tenant, and keeps its audit entries (DB-10). An export file past `export_expires_at` is gone (DB-09).

## 8. Retention, purge and deletion

### 8.1 Retention matrix
| Data | Collection | Rule | Mechanism |
|---|---|---|---|
| Conversations | `sessions`, `messages`, `outbox`, `inbox`, `order_references` | Hotel period: default 90 days, 30 to 365 (NF1-T04) | `retention_until`, daily purge job |
| Saved transcripts | `transcripts` | Hotel period | Same |
| Ratings | `ratings` | Hotel period | Same |
| Leads | `leads` | At most 90 days, or the hotel period if shorter | `retention_until`, daily purge job |
| Run records | `run_records` | 12 months (NF2-T04, T05). Conversation content blanked earlier if the hotel period is shorter | TTL on `expires_at`; blanking job on `content_expires_at` |
| Orchestration records | `orchestration_records` | Same as run records | Same |
| Safety signals | `safety_signals` | 12 months | TTL |
| System audit log | `audit_log_YYYY_MM` | 24 months, no edit or delete (NF2-T01, T02) | Monthly collections, dropped by the maintenance user |
| Hotel documents | `documents`, GridFS (vectors: see companion document) | Until the hotel removes them | Replace and delete order |
| Custom registry | `custom_*` | Kept with all versions | |
| Guest export files | GridFS, `guest_data_requests` | 7 days after the file is ready (DB-09). The request row stays as the deletion ledger | Daily purge job on `export_expires_at` |
| Hotel settings | `hotel_settings`, `hotels` | While the hotel is active. Removed 30 days after deactivation (DB-10) | Offboarding job (8.5) |
| Control-panel sessions and encrypted PMS tokens | `control_sessions` | Until persisted session expiry | TTL index on `expires_at`; authentication also rejects expired sessions |
| Daily stats | `hotel_daily_stats` | While the hotel is active. No personal data | |
| OTP codes, rate buckets, jobs | `email_otps`, `rate_buckets`, `jobs` | Minutes to days | TTL |
| Langfuse traces | External | Same rules as run records (P-54) | Masking before export, deletion by session ID |

TTL deletion is not exact to the second. The purge job is the exact control; the test "0 records past the limit after a run" (NF1-T04) applies to the job.

### 8.2 Daily purge job
Runs in the `jobs` role under a leader lease (`leases`, task `retention_purge`).
1. Delete sessions with `retention_until` in the past, and in the same pass their `messages`, `inbox`, `outbox`, `transcripts`, `ratings`, `order_references`, and the Langfuse traces of those sessions.
2. Delete leads with `retention_until` in the past.
3. Blank conversation content in `run_records` and `orchestration_records` where `content_expires_at` has passed, and set `content_purged_at`. Metadata (hotel, assistant, version, status, timing) stays for 12 months.
4. Delete guest export files (GridFS) whose `export_expires_at` has passed and clear `export_file_id` (DB-09).
5. Write a summary of counts to the platform log.

When an Owner changes `retention_days`, a job recalculates `retention_until` and `content_expires_at` for the hotel's existing documents. The period always counts from `created_at`, not from last activity (DB-02). A guest who returns later gets a new session, and only the recovery link reopens an old one while it is still retained.

### 8.3 Guest data requests (NF1-T02, NF1-T03, HL-10)
1. The guest asks in the widget or the Admin records the request. The guest is verified by an OTP to their email (`email_otps`, purpose `data_request`). A `guest_data_requests` row is created with `email_hash`, `due_at` (30 days) and `internal_due_at` (7 days).
2. **Export.** A job reads, through the data access layer and by `hotel_id` plus `guest_email` or `session_id`: `sessions`, `messages`, `transcripts`, `ratings`, `leads`, `run_records` and `orchestration_records` content. It writes a readable file (JSON or CSV) to GridFS and records `export_file_id`.
3. **Deletion.** A job deletes the same data directly: all collections that hold the guest's `session_id`, plus `leads` by email, plus Langfuse traces by session ID. Backups are purged within 35 days (8.4).
4. The Owner or Admin confirms completion (HL-10). The audit log records the request and its completion. Booking records in the PMS are handled by the hotel.
5. A request not completed before `internal_due_at` is marked `overdue`.

Where the guest cannot be tied to a session (for example a lead with no session), the lookup by `hotel_id` and `email` still finds it, because `guest_email` and `email` are top-level indexed fields.

### 8.3a Hotel offboarding (DB-10)
1. When a hotel is deactivated, `hotels.status` becomes `inactive` and `offboard_due_at` is set to `deactivated_at` + 30 days. The widget stops accepting new sessions. If the hotel is reactivated before that date, `offboard_due_at` is cleared and nothing is deleted.
2. A `hotel_offboard` job, run under a leader lease, finds hotels past `offboard_due_at`. It deletes, by `hotel_id`: all tenant collections (sessions, messages, transcripts, ratings, leads, run and orchestration records, documents, custom items and versions, helper secrets, settings, daily stats, jobs), the hotel's GridFS files, its Weaviate tenant, and its Langfuse traces. It sets `hotels.status` to `offboarded` and keeps the `hotels` row.
3. **Audit entries are kept for 24 months** (NF2-T01) and are not deleted with the hotel. A final `hotel_offboarded` audit entry records the counts removed.
4. The 35 day backup rule of 8.4 applies, including re-applying the offboarding deletion after any restore.

### 8.4 Backups and deletion
- Daily backups, recovery point 24 hours, recovery time 4 hours, restore tested every quarter (NF4-T05). Point-in-time recovery needs an Atlas tier with continuous backup (O-49).
- To meet "backups purged within 35 days" (NF1-T03), snapshot retention must be **35 days or less**. The 24-month audit retention is therefore held in the live `audit` database, not in backups.
- **After any restore**, a job re-applies every completed deletion in `guest_data_requests` (by `email_hash`) before the system accepts traffic, so a restore cannot bring deleted guest data back.

## 9. Consistency, transactions and concurrency

### 9.1 One turn
| Step | Database action |
|---|---|
| 1. Intake | `api` first runs the card-pattern and checksum mask on the guest text (DB-01), then inserts one `inbox` document (unique on `session_id` and `message_id`) and returns 202. The mask is rules only, so it adds no model call and little time. The worker's input check still runs the classifier parts (manipulation, unsafe, off-topic) |
| 2. Lease | Worker takes `session_leases` for the session with one atomic update; `lease_epoch` rises. Heartbeat every 5 s; dead after 20 s |
| 3. Claim | One atomic `findOneAndUpdate` on the oldest pending `inbox` document sets `claimed`, `claimed_by`, `visible_at` and adds 1 to `attempts` |
| 4. Load | Read `sessions` and the recent `messages`. Build the session context |
| 5. Work | Workflow runs. Write calls to the PMS use the order reference saved first |
| 6. Save | **One transaction:** update `sessions` only where `state_version` equals the loaded value and the lease epoch is the worker's own; insert `messages`, `orchestration_records`, `run_records`; insert the `outbox` event with the next `seq`; mark the `inbox` document `done` |
| 7. Release | Release the lease |

If the version check matches no document, another worker has saved. The turn is abandoned and no reply is written to `outbox`.

### 9.2 Idempotency and duplicate prevention (E1-T08)
- **Message level:** unique `inbox` key (`session_id`, `message_id`).
- **Order level:** the order reference is created in the session, committed, and inserted into `order_references` (unique with `hotel_id`) **before** any write call to the PMS or PayPlus. A re-run after a crash finds it and creates no second reservation or payment session.
- **Payment sessions:** at most 3 per order (`payment_sessions_count`), and only while the reservation is still Tentative (D-93).
- **Set to Paid:** one idempotency key per order; the gate reads the reservation first (BL-13).
- **Hotel alerts:** `jobs.dedupe_key` is unique, so a repeated trigger sends no second alert.

### 9.3 Cross-store ordering (MongoDB and Weaviate)
There is no transaction across them. The order of steps carries the guarantee (Vector Database Design, section 7). Search ignores any chunk whose `doc_id` and `version` are not `active` in MongoDB, so a replaced or deleted document stops being used at the first step (E7-T01).

### 9.4 Failure cases
| Situation | Result |
|---|---|
| Worker crashes mid-turn | Lease expires after 20 s. The `inbox` document becomes claimable after the 45 s visibility timeout. Nothing was saved, so another worker re-runs the turn |
| Two workers both think they hold the lease | `lease_epoch` and `state_version` let only one save. The other abandons its turn |
| A message keeps failing | After 3 attempts it becomes `dead`. The guest gets the safe fallback message and a safety signal is created (HL-14) |
| Same message sent twice | The unique index makes the second insert fail. The API returns the first answer |
| MongoDB unavailable | No turn runs and no write call is made. The widget shows its error and retry state. Needs a multi-node replica set with automatic failover (O-49) |
| Weaviate unavailable | Document answers stop. Booking and payment are not affected |

## 10. Security and privacy controls
| Control | Design | Requirement |
|---|---|---|
| Card data | Card-pattern and checksum masking in the `api` intake, before the `inbox` insert, so no typed card number reaches the database (DB-01). The same mask runs again in the worker as a second check. No `guarantee` field is filled in booking payloads. Scan for card numbers in the database, logs and prompts on every release, including the `inbox` collection | NF1-T07 |
| Personal data in logs | Emails, phone numbers and card numbers masked in logs and in Langfuse exports. Automated scan each release | NF1-T05 |
| Secrets | Helper secrets encrypted in the application (envelope encryption). `CONTROL_JWT_SECRET` and `PMS_TOKEN_ENCRYPTION_KEY` are separate deployment secrets; the latter is a Fernet key used to encrypt stored PMS tokens. Never store passwords or plaintext bearer tokens. Secret scan on every build | NF3-T01, E4-T13, D-148 |
| Encryption | In transit: TLS to Atlas, Weaviate, PMS, and all services. At rest: Atlas encryption at rest plus application-level Fernet encryption for PMS access tokens | NF3-T01, D-148 |
| Consent | Consent notice agreement and notice version stored per session and per lead. Marketing opt-in never pre-ticked, stored with timestamp. Unsubscribe within 24 hours | NF1-T01, NF1-T06 |
| Email OTP | Only a salted hash of the code is stored. Short TTL. Attempts limited | E3-T18 |
| Audit integrity | Insert-only role on a separate database. Monthly collections. Optional hardening: a hash chain over entries, not required for version 1, to be decided with the security review (DB-11, NF3-T03) | NF2-T01 |
| Rate limits | `RateLimitService` has token-bucket defaults in `rate_buckets`: chat 30 capacity / 0.5 refill per second; visitor 100 capacity / 100 per minute refill; booking 5 capacity / 5 per minute refill. Current service methods are not yet wired into request routes, and control-panel login attempts are not limited by them | NF3-T02 |
| Hotel alerts | Carry only order reference, amount, status and reason code. Plain text. No transcript | DFD 12.3 |
| Documents from RAG | Passed to the AI as marked data, never as instructions | DFD 8.2 |

## 11. Capacity, performance and availability
**Write load per turn (estimate, to be measured).** Inbox claim, lease take and release, the save transaction (one `sessions` update, two `messages`, one `orchestration_records`, one to a few `run_records`, one `outbox`, one `inbox` update). That is roughly 8 to 12 small writes per turn. The heartbeat is the main steady load: at 80 concurrent turns and a 5 s heartbeat, about 16 writes a second (DFD 3.10.3).

**Size model.** Storage per hotel is driven by sessions per day, messages per session and the retention period. Use: `sessions per day × retention days × (session document + messages per session × message document + run records per session × run record)`. Run records with reasoning text are the largest items. Set the Atlas tier, connection pool and GridFS cap from this model and the 500-chat load test (NF4-T02, O-49).

**Document size.** The `state.options` search record and `run_records.steps` are the nested payloads most likely to grow. Cap candidates per search (12) and steps per run (8) in code so no document nears the 16 MB limit. Messages are separate documents so history never bloats the session.

**Availability.** Atlas multi-node replica set with automatic failover. Monthly availability 99.5%. Alerts within 5 minutes when error rate exceeds 5% or database, PMS or AI failures exceed 10% over 5 minutes (NF4-T04).

**Cost levers.** Queue and rate limits sit behind `Lease`, `Queue` and `RateLimiter` interfaces. If inbox delay or database load passes agreed limits in the load test, they can move to a dedicated service without changing the collections' meaning (O-49).

## 12. Migration, versioning and environments
- Every document has `schema_version`. Migrations are versioned scripts, run on release by the maintenance user, written to be backward compatible (add first, remove later), so old and new code can run together in a rolling release and a 15-minute rollback is safe (NF5-T04).
- Environments: local MongoDB for development; staging and production on Atlas. Every release passes staging first.
- Seed data per environment: none for tenants. At startup the platform reads PMS status names (`Tentative`, `Paid`) into memory, not into the database (D-115, D-120).
- Index creation and validator changes ship in the same release as the code that needs them.
- New channels add values to `channel` and a channel adapter, not new collections (E9-T02).

## 13. Traceability
| Requirement | Where it lives |
|---|---|
| E1-T01 to T03 guest details, summary, reservation | `sessions.state.booking`, `sessions.state.basket`, `sessions.reservation_id`, `sessions.booking_reference` |
| E1-T05, E1-T06 payment status | `sessions.payment_status`, `sessions.state.payment`, callback event in `inbox`/`messages`; payment status is updated only from a trusted verified result (DFD O-54) |
| E1-T07 confirmation within 1 minute | `jobs` (`confirmation_email`), `messages` |
| E1-T08 no duplicates | `inbox` unique key, `order_references`, `jobs.dedupe_key`, `payment_sessions_count` |
| E1-T09, E10-T02 resume and recovery link | `sessions` kept until `retention_until` |
| E2 availability, rates, alternatives | Live from PMS. Evidence in `messages.price_objects`, `run_records.search_record` |
| E3-T02, E3-T03 history, errors, retry | `messages`, `outbox` |
| E3-T08, E3-T10 transcripts | `transcripts`, `jobs` (`transcript_email`) |
| E3-T17, NF5-T05 ratings | `ratings`, `hotel_daily_stats` |
| E3-T18, NF1-T01, NF1-T06 consent and OTP | `email_otps`, `leads`, `sessions.notice_version` |
| E4-T01 to T11 custom assistants | `custom_assistants`, `custom_versions` |
| E4-T12 to T20 custom helpers | `custom_helpers`, `custom_versions`, `helper_secrets` |
| E11 PMS API customisation | `pms_api_configs`, `audit_log` |
| E4-T21 to T26 verification | `custom_versions` (status, checks, decisions), `audit_log` |
| E5 branding and persona | `hotel_settings.settings` |
| E6-T05, E6-T06 prices | `messages.price_objects`, `run_records.steps` |
| E7-T01 documents | `documents`, GridFS, Weaviate `DocumentChunk` |
| E8 language | `sessions.language`, `hotel_settings.default_language`, `documents.language` |
| E9-T02 channels | `sessions.channel`, `run_records.channel` |
| E10-T01 to T05 recovery | `sessions` indexes, `hotel_settings.recovery_*`, `leads`, `jobs` |
| E10-T06, NF5-T05 leads and reports | `leads`, `hotel_daily_stats` |
| E12 isolation | Sections 6 and 7, `hotel_id` everywhere |
| E13 control panel | Reads and writes through the data access layer, section 7.3 |
| D-98, D-148 control-panel authentication | `control_sessions`, local JWT verification and role dependencies, sections 5.17 and 7.3; PMS JWT trust and hotel ID normalization remain open (DFD O-57, O-58) |
| NF1-T02, T03 data requests | `guest_data_requests`, section 8.3 |
| NF1-T04 retention | `retention_until`, TTL, purge job, section 8 |
| NF1-T05, T07 masking, no card data | Section 10 |
| NF2-T01 to T03 system audit | `audit_log_YYYY_MM` |
| NF2-T04 to T06 run records and search | `run_records`, `orchestration_records` and their indexes |
| NF3-T01, NF3-T02 secrets, rate limits | `helper_secrets`, `control_sessions`, `rate_buckets`; see the unverified PMS-claim trust boundary (DFD O-57) and route-enforcement status in section 5.16 |
| NF4-T03, NF4-T05 reliability, backup | Sections 9, 11 and 8.4 |
| NF5-T02 release gates | Section 7.4 tests |

## 14. Decisions, open items, assumptions and proposals
The vector index has its own open items in the Vector Database Design.

### 14.1 Decisions (closed in version 1.2)
| ID | Closes | Decision | Where it applies |
|---|---|---|---|
| DB-01 | O-DB-01 | The rule-based card-pattern and checksum mask runs in the `api` intake, before the `inbox` insert. Classifier parts of the input check stay in the worker. The DFD needs a change entry: the mask moves from the worker input check (DFD 9, P-37) to the `api` intake. | 5 (`inbox`), 9.1, 10, 7.4 |
| DB-02 | O-DB-02 | Retention counts from `created_at`. | 5 (`sessions`), 8 |
| DB-03 | O-DB-03 | `hotel_id` is an integer (int64) everywhere. The Weaviate tenant name is the same number as a string. | 4, 5, Vector design |
| DB-04 | O-DB-04 | Default assistants and helpers stay in code and releases for version 1. Run records carry the release version. | 5 |
| DB-05 | O-DB-05 | `order_references` is purged with its session (`expires_at` = session `retention_until`). The PMS keeps the reservation. | 5, 8 |
| DB-06 | O-DB-06 | OTP: valid 10 minutes, 5 attempts, 5 sends per hour per email. | 5 (`email_otps`) |
| DB-07 | O-DB-07 | File types are PDF and MD only. | 5 (`documents`), App. B |
| DB-08 | O-DB-08 | A helper secret change needs no re-verification. The change is audited as `secret_changed`. | 5 (`helper_secrets`) |
| DB-09 | O-DB-09 | Guest export files stay 7 days (`export_expires_at`), then are deleted. | 5, 6, 8 |
| DB-10 | O-DB-10 | Hotel data is deleted 30 days after deactivation (`offboard_due_at`). Audit entries are kept 24 months. | 5 (`hotels`), 8.3a |
| DB-11 | O-DB-11 | The audit hash chain per month is optional. Decide with the security review (NF3-T03). | 10 |

### 14.2 Still open
| ID | Item | Recommendation |
|---|---|---|
| O-49 | Atlas tier, region, PITR, connection pool, GridFS cap, Weaviate plan and region (DFD) | Decide after the load test sizing in section 11 |
| DFD O-57 | PMS login token trust contract: current code decodes claims from the HTTPS login response without signature verification | Confirm with HotelMate; implement signature, issuer, and audience validation if required before production reliance |
| DFD O-58 | Current code stores PMS hotel scope as a string, while DB-03 defines canonical tenant `hotel_id` as int64 | Confirm PMS claim type and normalize/validate to int64 before hotel-scoped control-panel access |

### 14.3 Proposals that add collections the DFD does not list
Please confirm or reject: `transcripts`, `ratings`, `email_otps`, `safety_signals`, `helper_secrets`, `hotels`, `hotel_daily_stats`, `guest_data_requests`, `ai_usage_daily`.

### 14.4 Assumptions
The DFD 2.35 decisions are final where cited. The MongoDB and Weaviate choice (D-109) stands. The PMS stays the system of record for reservations and payments (D-78).

## Appendix A. Example `sessions.state` (shape only)
```json
{
  "session": { "session_id": "...", "hotel_id": 0, "hotel_guid": "...", "channel": "ibe_chat",
               "language": "en", "email": "(masked in logs)", "consent": true,
               "marketing_consent": false, "active_assistant": "stay_search" },
  "goal": { "objective": "book", "known": ["dates", "adults"], "missing": ["meal_plan"], "failed_attempts": 0, "status": "open" },
  "stay": { "check_in": "2026-12-20", "check_out": "2026-12-23", "adults": 2, "children": [], "rooms": 1, "residency": "resident" },
  "options": { "rooms": [], "rate_plans": [], "alternatives": [], "search_record": {} },
  "basket": { "selected": {}, "upsells": [], "total": {"$numberDecimal": "0.00"}, "currency": "LKR" },
  "booking": { "guest": {}, "stage": "selecting", "reservation_id": null, "booking_reference": null },
  "payment": { "order_reference": null, "payplus_order_id": null, "status": null, "session_ids": [], "expires_at": null,
               "callback_message_id": null, "callback_received_at": null, "callback_processed_at": null, "callback_status": null },
  "knowledge": { "snippets": [], "sources": [] },
  "plan": { "status": "idle" },
  "verification": {},
  "checkpoint": { "id": null, "object_id": null, "object_version": null },
  "alerts": { "sent": [] }
}
```

## Appendix B. Enumerations
| Name | Values |
|---|---|
| `channel` | `ibe_chat` (future: `whatsapp`, `messenger`, `telegram`, `email`, `voice`) |
| `language` | `en`, `si`, `ta`, `de`, `fr`, `lt` |
| `sessions.status` | `active`, `closed` |
| `booking_stage` | `selecting`, `summary`, `awaiting_confirm`, `rechecking`, `reserving`, `payment_not_started`, `payment_pending`, `unpaid_hotel_alerted`, `status_unreadable`, `needs_hotel`, `complete` (DFD BL-15) |
| `payment_status` | `pending`, `paid`, `failed`, `expired` |
| `messages.role` | `guest`, `assistant`, `system` |
| `inbox.status` | `pending`, `claimed`, `done`, `dead` |
| `orchestration.route` | `workflow`, `planner`, `fallback` |
| `orchestration.outcome` | `replied`, `checkpoint`, `blocked`, `fallback`, `failed`, `dead_letter` |
| `run_records.kind` | `default`, `custom` |
| `run_records.status` | `success`, `failed`, `timeout`, `fallback`, `blocked` |
| `custom_versions.status` | `draft`, `submitted`, `checks_failed`, `in_review`, `changes_requested`, `approved`, `rejected`, `superseded` |
| helper `class` | `read`, `write` |
| `documents.status` | `replacing`, `active`, `deleted` |
| `documents.ingestion_status` | `queued`, `parsing`, `embedding`, `ready`, `failed` |
| `ratings.kind` | `thumb`, `csat` |
| `ratings.cause_label` | `wrong_answer`, `missing_document`, `tone`, `defect` |
| `guest_data_requests.type` | `access_export`, `deletion` |
| `guest_data_requests.status` | `received`, `verified`, `in_progress`, `completed`, `overdue` |
| `jobs.status` | `pending`, `claimed`, `done`, `failed`, `dead` |
| audit `actor.role` | `owner`, `admin`, `superadmin`, `system` |
| audit `source` | `control_panel`, `platform_console`, `system` |

---

# Part II: Vector Database Design (Weaviate Cloud)

## 1. Introduction

### 1.1 Purpose
This document specifies the vector database of the HotelMate IBE AI Assistant. It holds the searchable form of each hotel's uploaded documents so the assistant can answer from hotel information only (E6-T04, E7-T01). It covers the Weaviate schema, tenancy, ingestion, search, replace and delete, consistency with MongoDB, security, sizing, tests and open items.

### 1.2 Scope
**In scope:** Weaviate Cloud (store D4 chunks and vectors), the ingestion pipeline that fills it, and the search that reads it.

**Out of scope:** document metadata, original files and all guest data. They are in MongoDB (see the Backend Database Design, `documents` and GridFS). The AI model and prompts are out of scope except where the retrieval result is handed to them.

### 1.3 Role of the vector database
| Question | Answer |
|---|---|
| What is searched? | Text of documents the hotel Admin or Owner uploaded (PDF or MD): policies, FAQ, facilities and similar (E7-T01, E2-T08) |
| Who uses it? | The Hotel Information default micro assistant, through default nano helper 14 "Search hotel documents". Custom micro assistants may use it too |
| What does it answer? | Cancellation, payment, child and tax policies, check-in and check-out times, facilities, hotel rules. Prices and availability always come from live PMS data, never from documents (D-50) |
| What if nothing is found? | The assistant says it does not know and shows the hotel's contact details (E6-T04, E2-T08) |
| Is it the source of truth? | No. MongoDB decides which document versions are active. The vector index can be rebuilt from the original files at any time |

### 1.4 Conventions
**DFD** means the item is defined in the DFD. **Proposed** means this document sets a default for something the DFD leaves open; every proposal is tunable and listed in section 12. Names are `snake_case` in MongoDB and Weaviate. D-nn, P-nn and O-nn are DFD IDs. O-VDB-nn are open items of this document.

## 2. Design principles
| # | Principle | Source |
|---|---|---|
| 1 | Only hotel documents go to Weaviate. No guest data, chat content, session state or secrets | D-109 |
| 2 | One Weaviate tenant per hotel. A search cannot reach another hotel's chunks | E12-T03, P-49 |
| 3 | The tenant is set by code from the session context. The model never supplies it | DFD 3.10.3, 6.3 |
| 4 | MongoDB decides what is active. Search drops any hit whose `doc_id` and `version` are not `active` in MongoDB | E7-T01, P-49 |
| 5 | Weaviate does not make vectors. The `jobs` role does, with the configured embedding model, so the model stays a configuration | P-49, O-43 |
| 6 | Each chunk stores the embedding model that made it. Changing the model means re-embedding into a new collection and switching over | P-49 |
| 7 | Search is hybrid (vector plus keyword). If keyword search is poor for a language, that language uses vector search only | P-49 |
| 8 | Ingestion never runs on a worker's event loop | P-47 |
| 9 | The index is derived data. Losing it costs a rebuild, not a record | This document |
| 10 | Retrieved text is data, never instructions | DFD 8.2 |

## 3. Architecture

### 3.1 Placement
| Part | Technology | Role |
|---|---|---|
| Vector store | Weaviate Cloud, multi-tenancy on | Chunks and vectors, hybrid search |
| Metadata and files | MongoDB `documents` and GridFS `hotel_files` | Version status, original PDF or MD file |
| Ingestion | `jobs` role (same container image) | Parse, split, embed, write, clean up |
| Search | Default nano helper 14 inside the gateway, called from `worker` | Query, filter, rank, return snippets with sources |
| Network | Egress proxy allow-list only | The only path from workers and jobs to Weaviate Cloud |

### 3.2 Data flow
1. The Admin uploads a PDF or MD file in the control panel. The `api` role stores the file in GridFS and a `documents` row with `status = replacing` (new) or `active` after ingestion.
2. A `document_ingest` job parses the file, splits it into chunks, makes one vector per chunk and writes the chunks to the hotel's Weaviate tenant.
3. When all chunks are written, the job switches the MongoDB status to `active` and removes the old version's chunks.
4. At run time, helper 14 searches the hotel's tenant with the guest's question, filters by language, keeps only chunks whose version is `active` in MongoDB, and returns snippets with sources to the micro assistant. The snippets are saved in the session's `knowledge` section in MongoDB.

## 4. Schema

### 4.1 Collection `DocumentChunk`
One Weaviate collection with multi-tenancy enabled. Each object is one chunk of one document version.

| Property | Type | Filterable | Keyword-searchable | Notes |
|---|---|---|---|---|
| `doc_id` | text | Yes | No | MongoDB `documents.doc_id`. Not tokenised (exact match) |
| `version` | int | Yes | No | MongoDB `documents.version` |
| `doc_type` | text | Yes | No | MongoDB `documents.doc_type`. Not tokenised (exact match) |
| `language` | text | Yes | No | `en`, `si`, `ta`, `de`, `fr`, `lt`. Language of the document text (E8-T04) |
| `ordinal` | int | Yes | No | Chunk number inside the version, starting at 0 |
| `text` | text | No | Yes | The chunk text. Keyword part of hybrid search |
| `embedding_model` | text | Yes | No | Name and version of the model that made the vector |
| `heading` | text | No | Yes | Nearest heading (MD heading or PDF section title), for source display. Proposed |
| `page_from`, `page_to` | int | No | No | PDF page range, empty for MD. Proposed, for source display |
| `file_name` | text | No | No | Original file name, for source display. Proposed |
| vector | float array | n/a | n/a | One vector per chunk, supplied by the platform ("bring your own vectors"). The dimension is fixed by the embedding model (O-43) |

Rules:
- The collection has **no built-in vectoriser**. The `jobs` role sends the vector with each object.
- Object ID: a deterministic UUID made from `hotel_id`, `doc_id`, `version` and `ordinal`. A retried write overwrites the same object and creates no duplicate. Proposed.
- No property holds personal data. Hotel documents are not guest data. If a hotel uploads a document that contains personal data, that is the hotel's responsibility and the same deletion path applies (section 8).

### 4.2 Index configuration (Proposed, tune only if measured)
| Setting | Value | Reason |
|---|---|---|
| Vector index | HNSW, cosine distance | Default and fit for a small corpus per tenant. A hotel has tens of documents (P-49), so no special tuning |
| Keyword index | BM25 on `text` and `heading` | For the keyword half of hybrid search |
| Tokenisation | Word tokenisation for Latin-script languages. Sinhala and Tamil must be tested; if keyword matching is poor, use vector-only for those languages (section 6.3) | O-49 |
| Inverted index | On for filter properties, off for `text` filters | Filters are on `doc_id`, `version`, `language`, `embedding_model` |
| Quantisation | None | Corpus is small; accuracy matters more than size |

### 4.3 Tenants
| Item | Design |
|---|---|
| Tenant name | The `hotel_id` as a string. One tenant per hotel |
| Creation | Created by the platform when the hotel is onboarded (`hotels` record) or at the first document upload. Automatic tenant creation by a query is **off**, so a wrong hotel name never creates a tenant |
| Status | `HOT` while the hotel is active. `COLD` or offloaded for an inactive hotel (cost saving) and re-activated on reactivation. Proposed |
| Deletion | Tenant is deleted when the hotel is offboarded (MongoDB O-DB-10) |
| Limits | Tenant count and size limits of the chosen Weaviate Cloud plan must cover the number of hotels (O-VDB-05) |

## 5. Tenant isolation and access control
| Layer | Mechanism | Stops |
|---|---|---|
| Identity | `hotel_id` comes from the server session. The widget sends only `hotel_guid` (D-31) | A guest naming another hotel |
| Search wrapper | One module is the only code that creates a Weaviate client. It takes the tenant from the request context and adds it to every query. A query without a tenant is refused | A query that forgets the hotel |
| Gateway | Helper 14 is called through the gateway, which injects `session_id` and `hotel_id` and checks them against the context. They are not in the schema the model sees | A tool call with the wrong hotel (E12-T05) |
| Tenancy | Weaviate multi-tenancy. A tenant is a separate shard, so a query on one tenant cannot return another tenant's objects | Cross-hotel document answers (E12-T03) |
| Network | Reached only through the egress proxy allow-list. Private and metadata addresses blocked | Calls to unapproved hosts |
| Credentials | Separate Weaviate API keys per environment, in the secret manager. A **read-only key** for `worker` search and a **write key** for `jobs` ingestion. Never in prompts, logs or images | NF3-T01 |
| Lint and build check | A rule fails the build if code outside the wrapper imports the Weaviate client | Direct access |

Role view: Guests, Owners, Admins and the SuperAdmin never reach Weaviate directly. The control panel reads document status from MongoDB and triggers jobs.

## 6. Search design

### 6.1 Helper 14 contract
| Item | Design |
|---|---|
| Input | `query` (the guest's question, rewritten by the assistant if needed), `language` (optional). `hotel_id` and `session_id` from the context |
| Output | A list of snippets: text, `doc_id`, `version`, `heading`, page range, `file_name`, score. Plus source and time fetched, as for every helper (DFD 6.1 rule 5) |
| Class | Read |
| Timeout | Inside the 8 s total limit for the AI and tool steps of a turn. Search itself should take well under 1 s (O-VDB-04) |

### 6.2 Query steps (Proposed defaults)
1. **Embed the query** with the same model and version as the stored chunks (`embedding_model`). Chunks made by a different model are never mixed in one query.
2. **Hybrid query** on the hotel's tenant: vector similarity and BM25 keyword match merged by rank fusion. Start with equal weight (alpha 0.5).
3. **Filter** on `language` when given, and on `embedding_model` equal to the active model.
4. **Fetch more than needed:** `limit` 12.
5. **Drop stale hits.** One MongoDB query returns the `(doc_id, version)` pairs that are `active` for the hotel. Remove every hit not in that set.
6. **Cut to the best 5** and apply a minimum score. If nothing passes, return an empty result.
7. The assistant answers only from the returned snippets. An empty result means "I don't know" plus the hotel contact details (E6-T04).

### 6.3 Languages (E8)
| Case | Design |
|---|---|
| Guest and document in the same language | Filter `language` = guest language first |
| Document in another language (E8-T04) | If the first search is empty or weak, search again with no language filter. A multilingual embedding model makes the question match text in other languages. The assistant translates in its reply |
| Sinhala and Tamil keyword search | Test BM25 quality. If poor, set those two languages to vector-only (`alpha` = 1) in configuration |
| Evaluation | Retrieval and answers are tested in all six languages (NF5-T01: at least 25 cases per language) |

### 6.4 Policies and conflicts
Documents win for policies and document content. Live PMS data wins for prices and availability (D-50). The vector search never returns prices as truth. If a document and live data disagree about a price, the price check blocks the reply (E6-T06).

## 7. Ingestion, replace and delete

### 7.1 Ingestion pipeline (`document_ingest` job)
| Step | Action | Notes |
|---|---|---|
| 1 | Read file from GridFS | Size cap set in O-49 |
| 2 | Parse | PDF text extraction or MD parsing. **Scanned PDFs without text are not supported in version 1.** A file with no extractable text ends as `ingestion_status = failed` with a clear message to the Admin |
| 3 | Clean | Remove headers, footers and repeated page numbers where found. Keep headings |
| 4 | Split | Heading-aware chunks of about 400 to 800 tokens with 10 to 15% overlap. Never split inside a table row or list item if avoidable. Proposed, tune on the evaluation set |
| 5 | Tag | `doc_id`, `version`, `language`, `ordinal`, `heading`, pages, `file_name` |
| 6 | Embed | Batch call to the embedding model through the gateway. One provider only (D-08) |
| 7 | Write | Batch insert into the hotel's tenant with deterministic IDs |
| 8 | Verify | Count written chunks equals expected. Spot-check one query returns the new version |
| 9 | Switch | Set the MongoDB status `active` and `chunk_count`, then remove the old version (7.2) |

Each step is idempotent. A failed job retries up to 5 times with growing delay (10 s, 1 min, 5 min, 15 min). After that it is `dead`, the Admin sees `failed`, and the failure appears in the safety signal queue.

### 7.2 Replace
1. Insert the new version row in MongoDB with `status = replacing`.
2. Ingest it into Weaviate (steps above). The old version stays `active` and keeps answering.
3. Switch the new row to `active`. From this moment search uses only the new version.
4. Mark the old row `deleted`, then delete the old version's chunks (filter `doc_id` and old `version`).
5. After the chunks are confirmed gone, delete the old GridFS file and metadata row. The audit entry stays.

### 7.3 Delete
1. Mark the row `deleted` in MongoDB. Search stops using the document at once, because stale hits are dropped in step 6.2 (5).
2. Delete the document's chunks in Weaviate.
3. Delete the GridFS file and metadata row after the chunks are confirmed gone.

### 7.4 Failure handling
| Situation | Result |
|---|---|
| Crash during ingestion | The job is retried. Deterministic IDs mean no duplicate chunks |
| Chunks written but the MongoDB switch fails | The new version stays `replacing`. The old version keeps answering. The job retries the switch |
| Chunk deletion fails | The document is already `deleted` in MongoDB, so it is not used. A cleanup job retries deletes |
| **Orphan chunks** (chunks with no matching MongoDB row) | A scheduled `document_cleanup` job lists chunks per tenant, compares with MongoDB and deletes orphans. Runs daily under a leader lease. Proposed |
| Weaviate Cloud unavailable | See section 9 |
| Embedding model unavailable | The ingestion job waits and retries. Search needs the model to embed the query; if it is down, the assistant falls back to keyword-only search or says it cannot read the hotel documents for that question (O-VDB-06) |

The order of steps carries the guarantee, because there is no transaction across MongoDB and Weaviate.

### 7.5 Changing the embedding model
1. Create a new collection `DocumentChunk_<model_tag>` with the new vector dimension and the same properties.
2. Re-embed every `active` document of every hotel into it, tenant by tenant, using the original files from GridFS.
3. When a hotel's tenant is complete and a test query set passes, switch that hotel's search to the new collection (a per-hotel configuration value; or a collection alias if the Weaviate Cloud version supports it).
4. Keep the old collection for one release as a rollback target, then delete it.

During the move, one query uses one collection only. Vectors from two models are never compared.

## 8. Retention, privacy and deletion
| Topic | Design |
|---|---|
| Retention | Chunks live as long as the document is `active`. Removed on replace, delete or hotel offboarding |
| Guest data requests (NF1-T02, NF1-T03) | Not affected. No guest data is in Weaviate. Nothing to export or delete there |
| Hotel offboarding | Delete the tenant after the retention period set in MongoDB O-DB-10 |
| Data location | Weaviate Cloud region and data-processing terms are checked against the hotel data location rules before release (O-49, O-VDB-05) |
| Content sent out | Only hotel document text and the embedding of search queries. A guest question is sent to the embedding model as part of search; it passes the same input check and masking as any model call, so card numbers never reach it (P-37) |
| Backups | The index is rebuildable from GridFS originals, which are in the MongoDB backups (NF4-T05). Use Weaviate backups only if the rebuild time exceeds the 4 hour recovery target (O-VDB-07) |

## 9. Reliability and performance
| Topic | Design |
|---|---|
| Outage | Hotel document search fails. The assistant answers from live data only, says it cannot read the hotel documents for that question and shows the hotel's contact details. Booking and payment are not affected (DFD 12.2) |
| Timeouts and retries | Search follows the platform limit: at most 8 s total with up to 2 retries, then the fallback message (NF4-T03) |
| Search latency | Target: search call under 1 s at the 95th percentile, so the FAQ reply stays within 3 s (NF4-T01). Measured in the load test (O-VDB-04) |
| Load | 500 concurrent chats (NF4-T02). Not every turn searches documents. The search load is measured in the load test |
| Ingestion load | One upload is a few to a few hundred chunks. Ingestion runs in `jobs` and never delays a chat reply |
| Monitoring | Latency, error rate and empty-result rate of helper 14 are metrics. Alerts follow NF4-T04. Ingestion failures are shown to the Admin and in the safety signal queue |
| Rate limits | Search is limited per session and per hotel by the gateway (NF3-T02, DFD 12.5) |

## 10. Sizing
**Chunks per hotel** = documents × average pages × chunks per page. With the DFD estimate of tens of documents per hotel, a hotel holds in the order of hundreds to a few thousand chunks.

**Vector memory per hotel** ≈ chunks × dimension × 4 bytes, plus index overhead. For example 2,000 chunks × 1,024 dimensions × 4 bytes ≈ 8 MB of raw vectors per hotel before overhead. These figures are illustrative; the real dimension depends on the model chosen in O-43.

**Platform total** = hotels × chunks per hotel. Set the Weaviate Cloud plan and tenant limits from this number (O-VDB-05). Keep tenants of inactive hotels cold to save memory.

## 11. Testing
| Test | Pass condition |
|---|---|
| Tenant isolation | A search with hotel A's context never returns a chunk of hotel B, including with a crafted query. A query with no tenant is refused (E12-T06) |
| Stale version | After a replace, 0 hits from the old version at any time, including between steps 2 and 3 |
| Deleted document | After a delete, 0 hits from that document immediately, before the chunks are deleted |
| Orphan cleanup | A manually inserted orphan chunk is removed by the cleanup job |
| Idempotent ingestion | Killing the job at each step and retrying leaves exactly the expected chunk count |
| Retrieval quality | Recall at 5 for the FAQ evaluation set meets the target agreed with NF5-T03 (FAQ correctness at least 90%). At least 25 cases per language, all six languages |
| Cross-language | A question in one language finds the answer in a document in another (E8-T04) |
| Sinhala and Tamil keyword | Hybrid versus vector-only compared. The better one is set per language |
| Hallucination | Hallucinated policies, facilities or availability at most 2% (NF5-T03). Empty retrieval always produces "I don't know" |
| Prompt injection in documents | A document containing instructions never changes assistant behaviour. The text is passed as marked data, and any action still passes the action gate (DFD 8.2) |
| Outage | With Weaviate down, the assistant gives the fallback and booking still works |
| Model switch | A rehearsal of 7.5 on a test hotel ends with identical or better results on the evaluation set |

## 12. Open items and proposals
| ID | Item | Recommendation |
|---|---|---|
| O-43 | Embedding model and its fixed dimension. Needs quality in all six languages including Sinhala and Tamil, and region and data terms | Decide first. Everything in 4.1 and section 10 depends on the dimension |
| O-49 | Weaviate Cloud plan, region, data-processing terms, egress ports, Sinhala and Tamil keyword quality, GridFS size cap | Decide with the load test and the keyword tests above |
| O-VDB-01 | Chunk size and overlap (400 to 800 tokens, 10 to 15%) | Start here and tune on the evaluation set |
| O-VDB-02 | Hybrid weight (alpha 0.5), fetch limit 12, final 5, minimum score | Start here and tune per language |
| O-VDB-04 | Search latency target (under 1 s at the 95th percentile) | Confirm in the load test |
| O-VDB-05 | Number of tenants the chosen Weaviate Cloud plan allows, and cost of cold tenants | Check before choosing the plan |
| O-VDB-06 | Behaviour when the embedding model is down at query time | Propose keyword-only search, then the fallback message |
| O-VDB-07 | Whether Weaviate backups are needed, or rebuild from GridFS is enough | Decide after measuring the rebuild time against the 4 hour recovery target |
| O-VDB-08 | Whether scanned PDFs (OCR) are needed after version 1 | Out of scope in version 1 (DFD) |

**Proposals that go beyond the DFD:** the extra properties `heading`, `page_from`, `page_to` and `file_name`; deterministic object IDs; read-only and write API keys; the daily orphan cleanup job; cold tenants for inactive hotels; and the default chunking and ranking settings.

**Assumptions.** One embedding model is active at a time. Hotel corpora stay small (tens of documents). Only PDF and MD files are supported (DFD 11).

## Appendix A. Traceability
| Requirement | Where it lives |
|---|---|
| E7-T01 upload, replace, delete; replaced or deleted documents no longer used | Sections 7.2, 7.3 and the stale hit drop in 6.2 |
| E6-T04 answer only from hotel information, otherwise "I don't know" | Section 6.2 steps 6 and 7 |
| E2-T08 policy from uploaded documents, else contact details | Sections 1.3 and 6.4 |
| E8-T04 answer from a document in another language | Section 6.3 |
| E8-T05 six supported languages | Sections 4.1, 6.3 and 11 |
| E12-T03 answer only from the hotel's own content | Sections 4.3 and 5 |
| E12-T05 sandbox, no access to other hotels | Section 5 (gateway, network) |
| E12-T06 cross-hotel tests | Section 11 |
| NF1-T03 deletion and NF1-T04 retention | Section 8. No guest data is in Weaviate |
| NF3-T01 secrets | Section 5 (credentials) |
| NF4-T01, NF4-T03 response time and fallback | Section 9 |
| NF4-T05 backup and recovery | Section 8 (backups) |
| NF5-T01, NF5-T03 evaluation and hallucination targets | Section 11 |
