# HotelMate Agentic AI Platform: Database Design 

This document describes the NoSQL database design for the HotelMate Agentic AI Platform. 

**Updated:** 19 November 2026. Changes follow ADR-028 to ADR-033 in the ADR log: new `shared.language`, `shared.residency` and `shared.country`; new `booking_flow` steps and recovery values for the tentative booking (ADR-029); ChromaDB confirmed as the vector database (ADR-026); metadata and hybrid search notes (ADR-032).

---

## 1. Overview

The platform uses **MongoDB** for six collections, grouped into the three stores named in the DFD, and a **vector database** for the Hotel Policy Index used by RAG. That makes four stores and seven collections in all. MongoDB holds the hotel information sources (what the hotel uploaded, its status and its indexing state). The vector database holds only the searchable chunks built from them.

| Store | Collections |
|---|---|
| Config Store | `chatwidget_config`, `agents`, `hotel_information` |
| Chat Session Store | `chat_sessions`, `agent_states` |
| Audit Store | `audit_logs` |
| Hotel Policy Index (vector database) | `hotel_policy_index` |

**Authentication.** The platform does **not** store users or credentials. All control-panel authentication is delegated to the HotelMate PMS via its `/api/auth/login` endpoint. The PMS issues the access token that every protected API call carries. The platform reads `hotel_id` and role claims from that token; it never manages passwords or sessions locally.

Not stored in this database: users and credentials (managed by the HotelMate PMS), the uploaded files themselves (they stay in file storage), rooms, rates and bookings (they stay in the HotelMate PMS), payments (they stay in PayPlus, the platform keeps only the status), and agent, LLM and tool traces (they go to Langfuse). The coordinator agent and the default agents are not stored either: they are part of the code and ship with each platform release. Only specialized agents are stored. No card data is stored.

## 2. Design rules

1. **Multi-tenant by `hotel_id`.** Every document carries `hotel_id`, the HotelMate hotel ID. It is set by the system from the login token or widget key, never from guest text. Every query filters by it and every index starts with it. There is no `hotels` collection, so `hotel_id` is a plain field.
2. **The Hotel Policy Index follows the same tenant rule.** Every chunk carries `hotel_id` and `language`, and every search filters by both before any result comes back.
3. **Embed what is read together and always small.** Theme colors, chips, tools and chat messages live inside their parent document.
4. **Keep separate what is written by a different process or queried across parents.** `agent_states` and `audit_logs` are their own collections.
5. **Composite keys become unique compound indexes.** For example, a chat session is unique by `{ hotel_id, session_id }`. The `_id` field is a normal ObjectId.
6. **Types.** `Int32`, `String`, `Bool`, `Date`, `Decimal128`, `ObjectId`, `Object` and `Array`. A vector is an `Array of Float`. A field written `Int32 | null` may be null.

## 3. Collections

### 3.1 `chatwidget_config` (Config Store)

One document per hotel. It holds the widget look and the recommendation chips.

| Field | Type | Notes |
|---|---|---|
| `_id` | ObjectId | |
| `hotel_id` | Int32 \| null | Unique. Null marks the platform default document |
| `logo_url` | String \| null | |
| `widget_position` | String | `left` or `right`; defaults to `right` and controls which side the launcher and chat panel use |
| `launcher_style` | String | `icon` or `icon_text`; defaults to `icon` and controls whether the launcher shows only the logo or the logo with the hotel name |
| `theme` | Object (embedded) | Twenty-one reusable colors, see below |
| `theme.brand_color` | String | `#RRGGBB`, default `#00aeef`, CSS `--brand` |
| `theme.text_color` | String | default `#0d2b3b`, CSS `--ink` |
| `theme.muted_text_color` | String | default `#566b78`, CSS `--muted` |
| `theme.soft_surface_color` | String | default `#eef3f6`, CSS `--mist` |
| `theme.border_color` | String | default `#d8e2e8`, CSS `--line` |
| `theme.link_color` | String | default `#00709f`, CSS `--link` |
| `theme.surface_color` | String | default `#ffffff`, CSS `--surface-color`. Main surface, such as the widget and message backgrounds |
| `theme.input_border_color` | String | default `#b9c8d2`, CSS `--input-border-color`. Border of the message input |
| `theme.placeholder_color` | String | default `#74868f`, CSS `--placeholder-color`. Placeholder text in the message input |
| `theme.hover_surface_color` | String | default `#e6f7fe`, CSS `--hover-surface-color`. Background of an item on hover |
| `theme.selected_surface_color` | String | default `#eaf8fe`, CSS `--selected-surface-color`. Background of the selected item |
| `theme.selected_border_color` | String | default `#bfe9fa`, CSS `--selected-border-color`. Border of the selected item |
| `theme.scrollbar_color` | String | default `#b7c7d1`, CSS `--scrollbar-color`. Scrollbar thumb |
| `theme.scrollbar_hover_color` | String | default `#93aab8`, CSS `--scrollbar-hover-color`. Scrollbar thumb on hover |
| `theme.scrollbar_active_color` | String | default `#6f8a99`, CSS `--scrollbar-active-color`. Scrollbar thumb while dragged |
| `theme.danger_color` | String | default `#b3261e`, CSS `--danger-color`. Error text and icons |
| `theme.danger_surface_color` | String | default `#fdf2f2`, CSS `--danger-surface-color`. Error message background |
| `theme.send_button_text_color` | String | default `#ffffff`, CSS `--send-button-text-color`. Text and icon on the send button |
| `theme.send_button_hover_color` | String | default `#008ec3`, CSS `--send-button-hover-color`. Send button on hover |
| `theme.shadow_color` | String | default `#0d2b3b`, CSS `--shadow-color`. Base color of shadows. CSS sets the opacity |
| `theme.overlay_color` | String | default `#0d2b3b`, CSS `--overlay-color`. Base color of overlays. CSS sets the opacity |
| `chips` | Array of Object (embedded) | Recommendation chips |
| `chips[].chip_text` | String | Text shown on the chip |
| `chips[].sort_order` | Int32 | Chips are shown in this order. Unique within the array (checked by the app) |
| `chips[].is_active` | Bool | |

**Indexes**
- Unique `{ hotel_id }`

**Reusable colors.** One platform default document (`hotel_id` is null) holds the default colors above. A hotel document stores only the colors it overrides, and the app merges them over the default. A new theme color is a new key in `theme`, not a schema change.

**Not stored.** Colors that CSS derives from these values stay in CSS, for example the opacity of shadows and overlays. Add fields only if hotels need to customize more.

### 3.2 `agents` (Config Store)

One document per specialized agent. A specialized agent is built by an Owner for one hotel. The coordinator agent and the default agents are **not** stored here. They are part of the codebase and ship with each platform release.

| Field | Type | Notes |
|---|---|---|
| `_id` | ObjectId | |
| `hotel_id` | Int32 | Required. Every agent in this collection belongs to one hotel |
| `agent_type` | String | Always `specialized`. Kept so the code can filter on it (`agent_type` = `specialized`) and so a new type can be added later |
| `name` | String | Unique within the hotel |
| `description` | String | Maximum 500 characters. Says what kind of problem the agent solves. The coordinator reads it to choose which agent to call |
| `instructions` | String | The agent's system prompt |
| `status` | String | Suggested values: `draft` \| `live` \| `off` |
| `tools` | Array of Object (embedded) | The tools this agent may call |
| `tools[].tool_name` | String | The Python function name. Unique within the agent (checked by the model validator) |
| `tools[].tool_description` | String | Required. Says which inputs the tool takes and which output it returns. The agent reads it to decide whether to use the tool |
| `tools[].function_location` | String | Module path of the function, for example `tools.pms.check_availability` |
| `tools[].approval_status` | String | `draft` \| `tested` \| `approved`. Only approved tools run |

**Indexes**
- Unique `{ hotel_id, name }`
- `{ hotel_id, agent_type, status }` (the coordinator loads the live specialized agents of its hotel)

**Notes**
- **Where each agent comes from.** The coordinator agent is built from the code when a chat session process starts. The default agents (availability check, rate plan selection, meal plan selection, hotel information, upselling, booking, payment) are also loaded from the code and work the same for every hotel. The coordinator reads only the `live` specialized agents of its own `hotel_id` from this collection.
- A tool is a Python function found through `function_location`. Its type hints and docstring give the agent its inputs. The function source is not stored in the database, so every tool must point to code that ships with the platform.
- Only specialized agents can be changed in the control panel. The coordinator, the default agents and their tools change only with a platform release.
- **Migration.** Existing documents with `agent_type` = `supervisor` or `default` are removed once, because those agents now live in the code.

### 3.3 `chat_sessions` (Chat Session Store)

One document per chat. It holds the chat history, the state of the chat's coordinator process and the guest's rating of the chat. The backend creates the document and starts the process when the guest sends the first message of a chat. The same process then answers every later message of that chat.

| Field | Type | Notes |
|---|---|---|
| `_id` | ObjectId | |
| `session_id` | String | UUID |
| `hotel_id` | Int32 | |
| `email` | String \| null | Guest contact email for this chat. Required when a new chat is created; null is retained for legacy sessions until the guest supplies an address. |
| `started_at` | Date | |
| `coordinator_pid` | Int32 \| null | OS process ID of this chat's coordinator process. Set when the process starts, cleared when it stops |
| `coordinator_status` | String | Suggested values: `starting` \| `running` \| `idle` \| `stopped` \| `failed` |
| `last_active_at` | Date | Updated on every guest message. Used to stop idle processes |
| `rating` | Int32 \| null | 1 to 5. Set once, when the guest rates the chat. Null until then |
| `rating_comment` | String \| null | Optional free text from the guest. Masked like chat messages |
| `rated_at` | Date \| null | When the guest rated |
| `messages` | Array of Object (embedded) | Chat history only |
| `messages[].role` | String | `guest` \| `assistant` |
| `messages[].content` | String | Masked text |
| `messages[].created_at` | Date | |

**Indexes**
- Unique `{ hotel_id, session_id }` (the composite key)
- `{ hotel_id, coordinator_status, last_active_at }` (a cleanup job finds idle and failed processes)
- `{ hotel_id, rating, started_at }` (the control panel filters low-rated chats)

**Notes**
- Every guest message goes to the coordinator agent of the chat. The coordinator may call default or specialized agents, but it always writes the final answer. Agents never write to `messages[]`.
- The coordinator process appends the guest message when it arrives and the final answer after the coordinator replies. It keeps the history in memory while the process lives and reloads it from this document if the process is restarted.
- The rating belongs to the whole chat, so it is stored on the session document and not on a message. The guest can rate once. The value is written by the rating API, never by an agent.
- `email` is guest-provided contact data associated with the session. The guest may update it; it is not included in chat messages or sent to the coordinator as prompt content. Existing documents may omit it until the guest supplies an address.
- `coordinator_pid` is valid only on the server that started the process. If the backend runs on more than one server, add a `coordinator_host` field next to it.
- `messages[]` is bounded by the run limits and the chat retention period. If chats could grow close to the 16 MB document limit, move messages to their own collection.

### 3.4 `agent_states` (Chat Session Store)

One document per chat session. It is the **shared state** of the chat. The coordinator and every agent it calls read the same document, so what one agent learns (dates, guests, room, meal plan, rate plan) is available to the next without the guest repeating it. It also holds the system's own record of the money and booking steps. The platform allows one booking per chat session. A guest who wants another booking starts a new chat.

| Field | Type | Notes |
|---|---|---|
| `_id` | ObjectId | |
| `session_id` | String | Reference to `chat_sessions` |
| `hotel_id` | Int32 | Reference to `chat_sessions` |
| `shared` | Object (embedded) | What the guest has chosen so far. Written by the coordinator and by agents, through tools only |
| `shared.check_in` | Date \| null | |
| `shared.check_out` | Date \| null | |
| `shared.adults` | Int32 \| null | |
| `shared.children` | Int32 \| null | |
| `shared.room_type` | String \| null | |
| `shared.meal_plan` | String \| null | |
| `shared.rate_plan_id` | String \| null | The rate plan chosen from the PMS |
| `shared.language` | String \| null | Language of the guest's latest message, for example `en`, `si`, `ta`. Written by the coordinator. The reply and the hotel information search use it (ADR-031) |
| `shared.residency` | String \| null | `local` \| `foreign`. Written by the rate plan selection agent or the booking agent |
| `shared.country` | String \| null | Country of a foreign guest. Null for a local guest |
| `shared.guest_name` | String \| null | |
| `shared.guest_email` | String \| null | |
| `booking_flow` | Object (embedded) | The money and booking steps. Written only by system tools and by the background payment job, never by an agent's own decision |
| `booking_flow.step` | String | Suggested values: `summary_shown` \| `confirmed` \| `rechecked` \| `tentative_booked` \| `paid` \| `booked`. The booking is created with tentative status first and confirmed in the PMS after payment (ADR-029) |
| `booking_flow.quote_amount` | Decimal128 | |
| `booking_flow.quote_expires_at` | Date | |
| `booking_flow.confirmed_at` | Date | |
| `booking_flow.payment_status` | String | Suggested values: `none` \| `pending` \| `paid` \| `failed` |
| `booking_flow.payment_ref` | String | PayPlus reference |
| `booking_flow.idempotency_key` | String | Unique. Stops a repeated request from creating a second booking |
| `booking_flow.pms_booking_id` | String | Set when the PMS confirms the tentative booking (`step` = `tentative_booked`). The booking is final only at `step` = `booked` |
| `booking_flow.recovery_status` | String | Suggested values: `none` \| `paid_not_confirmed` \| `unpaid_tentative` \| `resolved`. `paid_not_confirmed`: payment received but the tentative booking could not be confirmed. `unpaid_tentative`: a tentative booking left unpaid after the payment expired. Existing `paid_no_booking` values are renamed `paid_not_confirmed` |
| `version` | Int32 | Starts at 1. Raised by 1 on every write |
| `updated_by` | String | Name of the agent or job that wrote last |
| `updated_at` | Date | |

**Indexes**
- Unique `{ hotel_id, session_id }`
- Unique `{ hotel_id, booking_flow.idempotency_key }`, partial: only documents that have an `idempotency_key`
- `{ hotel_id, booking_flow.recovery_status }`

**Rules**
- **Read.** Any agent of the chat may read the whole document. Governance (process 3.2) reads it to check tool calls and replies.
- **Write.** An agent changes `shared` only through a tool. Only system tools and the background payment job change `booking_flow`. The model can therefore never mark a booking as paid or booked by itself.
- **Safe updates.** A write names the `version` it read. The update runs only if the stored `version` is still the same, then raises it by 1. If it is different, the write is refused, and the agent reads the document again before trying once more. Fields are changed one by one (for example `shared.meal_plan`), never by replacing the whole `shared` object.
- `shared.guest_name` and `shared.guest_email` are personal data. They follow the same retention period and data request rules as the chat session.

**Why this is its own collection and not embedded in `chat_sessions`**
- `chat_sessions` is written by the coordinator (messages). This collection is written by many agents and tools in the same run, and by the background payment job after the chat has closed. Separate documents avoid write conflicts on one growing document.
- `idempotency_key` must be unique across all sessions.
- Cases where payment was received but the tentative booking was not confirmed, and tentative bookings left unpaid, are listed for the hotel across all sessions.

### 3.5 `audit_logs` (Audit Store)

One document per audit event.

| Field | Type | Notes |
|---|---|---|
| `_id` | ObjectId | Serves as `audit_log_id` |
| `hotel_id` | Int32 | |
| `action` | String | What was done |
| `response_payload` | Object or null | Successful control panel operation response, including widget configuration and hotel information source changes/indexing. Absent on legacy records. |
| `actor_ip_address` | String | |
| `actor_email_address` | String | |
| `created_at` | Date | Added so every event has a time |

**Indexes**
- `{ hotel_id, created_at: -1 }`

The `response_payload` field is stored as a BSON object; no collection migration is required for existing records.

**Notes**
- Append-only. The application role has no update or delete rights. Keep records for at least 24 months.
- `actor_email_address` is a plain string copied from the PMS token at the time of the event. There is no foreign-key reference to any user store because authentication is managed entirely by the PMS.

### 3.6 `hotel_policy_index` (Hotel Policy Index, vector database)

One document per chunk of approved hotel information. The index answers guest questions about the hotel (policies, facilities, check-in and check-out, and so on). It holds only approved, guest-visible text.

| Field | Type | Notes |
|---|---|---|
| `_id` | ObjectId | Serves as `chunk_id` |
| `hotel_id` | Int32 | Partition key |
| `language` | String | Partition key, for example `en` |
| `source_id` | String | The `_id` of the `hotel_information` document (one version of a source) the chunk came from, as a string |
| `source_name` | String | Copy of `hotel_information.name`, for display and clean-up |
| `chunk_no` | Int32 | Position of the chunk inside its source |
| `text` | String | The passage the agent receives |
| `embedding` | Array of Float | The vector. Its length is set by the embedding model, which must support English, Sinhala and Tamil (ADR-031) |
| `indexed_at` | Date | When the chunk was indexed |

**Indexes**
- Vector index on `embedding`, using cosine similarity, with `hotel_id` and `language` as filter fields
- `{ hotel_id, source_id }`, used to replace or remove all chunks of one source

**Rules from the DFD**
- Every similarity search is filtered to the requesting hotel and language before results come back. The hotel ID comes from the system, never from guest text.
- Only approved, non-internal items are indexed. An item that is not approved or is marked internal never gets a chunk, so no `approved` flag is stored.
- Only the Search hotel information tool reads the index (the policy search of process 4.0). Agents never touch it directly.
- Only the approval step of the control panel (process 6.4) writes to it, through the indexing job described in 3.7. When a new version of a source goes live, index its chunks, then delete the chunks of the previous version by `{ hotel_id, source_id }`.
- The index can be rebuilt at any time from `hotel_information`. The chunks are never the only copy of the hotel's information.
- The vector database is ChromaDB (ADR-026). The fields above would also work for another store. In ChromaDB, `text` is the document, `embedding` is the vector, and `hotel_id`, `language`, `source_id`, `source_name`, `chunk_no` and `indexed_at` are the metadata. Every query must pass a `where` filter on `hotel_id` and `language` (the metadata search). Adding a keyword match to the vector match (hybrid search) is proposed in ADR-032 and depends on the ChromaDB version in use. If the language has no chunks, the search falls back to the hotel's default language (ADR-031, FR-132).

### 3.7 `hotel_information` (Config Store)

One document per version of one uploaded hotel information file in one language. The hotel uploads it in the control panel, the backend checks it, and after approval the indexing job turns it into chunks in `hotel_policy_index`. This collection is the source of truth. The vector index is built from it.

| Field | Type | Notes |
|---|---|---|
| `_id` | ObjectId | Source version ID. Copied into `hotel_policy_index.source_id` as a string |
| `hotel_id` | Int32 | |
| `name` | String | Name the Owner sees, for example "Pool and spa rules". Copied into `source_name` |
| `language` | String | For example `en`. One document per language (FR-132) |
| `version_no` | Int32 | Starts at 1. A change to an approved source creates a new document with the next number |
| `status` | String | `draft` \| `approved` \| `retired` (FR-19). Only `approved` is indexed |
| `is_internal` | Bool | Internal items are never indexed (FR-113) |
| `review_date` | Date | When the hotel should review it again (FR-19) |
| `file` | Object (embedded) | The uploaded file |
| `file.file_name` | String | Original name. The file itself is kept in file storage, not in MongoDB |
| `file.file_type` | String | `pdf` \| `docx` \| `txt` \| `csv` (NFR-61) |
| `file.size_bytes` | Int32 | Within the upload limit (proposed 10 MB) |
| `file.sha256` | String | Detects the same file uploaded twice |
| `file.uploaded_at` | Date | |
| `indexing` | Object (embedded) | State of the indexing job |
| `indexing.status` | String | `not_indexed` \| `queued` \| `indexing` \| `indexed` \| `failed` |
| `indexing.chunk_count` | Int32 | Number of chunks now in the vector index |
| `indexing.embedding_model` | String | Model used. A new model means re-index |
| `indexing.indexed_at` | Date \| null | |
| `indexing.error` | String \| null | Short reason when `failed`. Never contains source text |
| `created_by` | String | Email address of the PMS user who uploaded (from their token). Plain string — no foreign key |
| `approved_by` | String \| null | Email address of the PMS user who approved. Plain string — no foreign key |
| `approved_at` | Date \| null | |
| `created_at` | Date | |
| `updated_at` | Date | |

**Indexes**
- Unique `{ hotel_id, name, language, version_no }`
- `{ hotel_id, status }`
- `{ hotel_id, indexing.status }`
- `{ hotel_id, file.sha256 }`

**How an update reaches the index**
1. **Upload (6.0).** The Owner uploads a file. The backend saves it to file storage and creates a `hotel_information` document with `status` = `draft`, `indexing.status` = `not_indexed`.
2. **Validate (6.1).** The backend scans the file, checks the type and size, and extracts the text as data only. A rejected file is logged and no document is approved from it.
3. **Test and approve (6.2, 6.3).** The draft is tested. The Owner approves it. `status` becomes `approved`, `approved_by` and `approved_at` are set and `indexing.status` becomes `queued`.
4. **Index (6.4).** The indexing job takes the queued source, sets `indexing.status` = `indexing`, splits the text into chunks, creates the embeddings and writes the chunks to `hotel_policy_index` with `hotel_id`, `language` and `source_id`. It then sets `indexing.status` = `indexed`, `chunk_count` and `indexed_at`.
5. **Replace.** If an earlier approved version exists for the same `hotel_id`, `name` and `language`, the job deletes that version's chunks by `{ hotel_id, source_id }` only after the new chunks are in place, then sets the old version to `retired`. Guests are never left without an answer, and a draft never affects live chats.
6. **Retire or delete.** Retiring a source sets `status` = `retired`, deletes its chunks and sets `indexing.status` = `not_indexed`. If the job fails, `indexing.status` = `failed`. The old version stays live and the Owner sees the error.
7. **Audit (6.5).** Every step above that changes a source writes an `audit_logs` record. A change in `status` takes effect in live chats within 1 minute (NFR-50).

**Notes**
- `status` says what the hotel decided. `indexing.status` says what the job has done. A source is live for guests only when `status` = `approved`, `is_internal` = false and `indexing.status` = `indexed`.
- The `hotel_id` always comes from the login token, never from the uploaded file or its text.
- Old versions are kept for rollback. A rollback approves the older version again and runs steps 3 to 5.

## 4. Relationships

| From | To | Type | How |
|---|---|---|---|
| `chat_sessions` | `agent_states` | One to one | Reference: `session_id` and `hotel_id` in `agent_states`. The shared state of the chat |
| `chatwidget_config` | chips and theme | One to many, one to one | Embedded in the config document |
| `agents` | tools | One to many | Embedded in the agent document. Specialized agents only; the coordinator and default agents are in the code |
| `chat_sessions` | messages | One to many | Embedded in the session document |
| `audit_logs` | (none) | None | `actor_email_address` is a plain string from the PMS token; no foreign-key reference |
| `hotel_policy_index` | `hotel_information` | Many to one | Reference: `source_id` (the `_id` as a string) and `source_name` in each chunk |
| `hotel_information` | (none) | None | `created_by` and `approved_by` are plain email strings from the PMS token; no foreign-key reference |
