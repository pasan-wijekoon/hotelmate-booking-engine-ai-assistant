# HotelMate Agentic AI Platform: Database Design 

This document describes the NoSQL database design for the HotelMate Agentic AI Platform. It follows the DFD (section 8, Data Stores) and the SRS. .

---

## 1. Overview

The platform uses **MongoDB** for seven collections, grouped into the three stores named in the DFD, and a **vector database** for the Hotel Policy Index used by RAG. That makes four stores and eight collections in all. MongoDB holds the hotel information sources (what the hotel uploaded, its status and its indexing state). The vector database holds only the searchable chunks built from them.

| Store | Collections |
|---|---|
| Config Store | `users`, `chatwidget_config`, `agents`, `hotel_information` |
| Chat Session Store | `chat_sessions`, `agent_states` |
| Audit Store | `audit_logs` |
| Hotel Policy Index (vector database) | `hotel_policy_index` |

Not stored in this database: the uploaded files themselves (they stay in file storage), rooms, rates and bookings (they stay in the HotelMate PMS), payments (they stay in PayPlus, the platform keeps only the status), and agent, LLM and tool traces (they go to Langfuse). No card data is stored.

## 2. Design rules

1. **Multi-tenant by `hotel_id`.** Every document carries `hotel_id`, the HotelMate hotel ID. It is set by the system from the login token or widget key, never from guest text. Every query filters by it and every index starts with it. There is no `hotels` collection, so `hotel_id` is a plain field.
2. **The Hotel Policy Index follows the same tenant rule.** Every chunk carries `hotel_id` and `language`, and every search filters by both before any result comes back.
3. **Embed what is read together and always small.** Theme colors, chips, tools and chat messages live inside their parent document.
4. **Keep separate what is written by a different process or queried across parents.** `agent_states` and `audit_logs` are their own collections.
5. **Composite keys become unique compound indexes.** For example, a chat session is unique by `{ hotel_id, session_id }`. The `_id` field is a normal ObjectId.
6. **Types.** `Int32`, `String`, `Bool`, `Date`, `Decimal128`, `ObjectId`, `Object` and `Array`. A vector is an `Array of Float`. A field written `Int32 | null` may be null.

## 3. Collections

### 3.1 `users` (Config Store)

One document per user of the control panel.

| Field | Type | Notes |
|---|---|---|
| `_id` | ObjectId | User ID |
| `hotel_id` | Int32 \| null | Null for a SuperAdmin |
| `email` | String | Unique |
| `password` | String | Stores a hash, never plain text |
| `role` | String | `superadmin` \| `owner` \| `admin` |
| `status` | String | `active` \| `disabled` |

**Indexes**
- Unique `{ email }`
- `{ hotel_id, role }`

### 3.2 `chatwidget_config` (Config Store)

One document per hotel. It holds the widget identity, greeting, theme and recommendation chips. The platform default document may use `hotel_id: null`.

| Field | Type | Notes |
|---|---|---|
| `_id` | ObjectId | |
| `hotel_id` | Int32 \| null | Unique. Null marks the platform default document |
| `hotel_name` | String | Defaults to empty string; maximum 120 characters |
| `logo_url` | String \| null | Maximum 2048 characters |
| `theme` | Object (embedded) | All color values are `#RRGGBB` strings; stored nested under `theme` |
| `theme.brand_color` | String | Default `#00aeef` |
| `theme.text_color` | String | Default `#0d2b3b` |
| `theme.muted_text_color` | String | Default `#566b78` |
| `theme.soft_surface_color` | String | Default `#eef3f6` |
| `theme.border_color` | String | Default `#d8e2e8` |
| `theme.link_color` | String | Default `#00709f` |
| `theme.surface_color` | String | Default `#ffffff` |
| `theme.input_border_color` | String | Default `#b9c8d2` |
| `theme.placeholder_color` | String | Default `#74868f` |
| `theme.hover_surface_color` | String | Default `#e6f7fe` |
| `theme.selected_surface_color` | String | Default `#eaf8fe` |
| `theme.selected_border_color` | String | Default `#bfe9fa` |
| `theme.scrollbar_color` | String | Default `#b7c7d1` |
| `theme.scrollbar_hover_color` | String | Default `#93aab8` |
| `theme.scrollbar_active_color` | String | Default `#6f8a99` |
| `theme.danger_color` | String | Default `#b3261e` |
| `theme.danger_surface_color` | String | Default `#fdf2f2` |
| `theme.send_button_text_color` | String | Default `#ffffff` |
| `theme.send_button_hover_color` | String | Default `#008ec3` |
| `theme.shadow_color` | String | Default `#0d2b3b` |
| `theme.overlay_color` | String | Default `#0d2b3b` |
| `greeting` | String | Default greeting; maximum 300 characters |
| `chips` | Array of Object (embedded) | Recommendation chips |
| `chips[].chip_text` | String | Text shown on the chip |
| `chips[].sort_order` | Int32 | Zero-based display order |
| `chips[].is_active` | Bool | Defaults to true; inactive chips are omitted from widget responses |

**Indexes**
- Unique `{ hotel_id }`

**Stored values and widget response.** The backend saves the full theme object and stores chips as objects. The widget configuration API returns theme colors as top-level fields and converts active chip objects to strings. The export shows a hotel document with all 22 theme fields and five active chips.

**Defaults.** The backend supplies defaults for every theme color, greeting and chips when building a configuration. A hotel document may store customized values; absent theme keys use the backend defaults when read.

### 3.3 `agents` (Config Store)

One document per agent. It holds the eight main agents (shipped by platform release) and the specialized agents an Owner builds for one hotel.

| Field | Type | Notes |
|---|---|---|
| `_id` | ObjectId | |
| `hotel_id` | Int32 \| null | Null for the supervisor and default agents |
| `agent_type` | String | `supervisor` \| `default` \| `specialized` |
| `name` | String | Unique within the hotel |
| `description` | String | Maximum 500 characters. Agents read it to choose who to hand a task to |
| `instructions` | String | |
| `status` | String | Suggested values: `draft` \| `live` \| `off` |
| `tools` | Array of Object (embedded) | The tools this agent may call |
| `tools[].tool_name` | String | The Python function name. Unique within the agent (checked by the model validator) |
| `tools[].tool_description` | String | Required. Agents read it to decide whether to use the tool |
| `tools[].function_location` | String | Module path of the function, for example `tools.pms.check_availability` |
| `tools[].approval_status` | String | `draft` \| `tested` \| `approved`. Only approved tools run |

**Indexes**
- Unique `{ hotel_id, name }`

**Notes**
- A tool is a Python function found through `function_location`. Its type hints and docstring give the agent its inputs. The function source is not stored in the database, so every tool must point to code that ships with the platform.
- The supervisor, default agents and their tools are fixed by the platform release. Only specialized agents can be changed in the control panel.
- `DefaultAgent` and `DefaultAgentTool` are typed model variants for the platform-wide `agent_type=default`, `hotel_id=null` records; tools remain embedded in each agent document.

### 3.4 `chat_sessions` (Chat Session Store)

One document per chat. It holds the chat history that agents read at the start of a run.

| Field | Type | Notes |
|---|---|---|
| `_id` | ObjectId | |
| `session_id` | String | UUID |
| `process_id` | String | Identifier of the current processing run for this chat session; updated for each run |
| `hotel_id` | Int32 | |
| `started_at` | Date | |
| `messages` | Array of Object (embedded) | Chat history only |
| `messages[].role` | String | `guest` \| `assistant` |
| `messages[].content` | String | Masked text |
| `messages[].created_at` | Date | |
| `rating` | Int32 \| null | Optional guest rating; integer from 1 to 5. A session can receive one rating only |
| `rated_at` | Date \| null | Timestamp of rating submission |

**Indexes**
- Unique `{ hotel_id, session_id }` (the composite key)

Ratings are stored on the chat session. The rating endpoint only updates sessions where `rating` is absent, preventing repeat submissions.

**Notes**
- The DFD loads the history once at the start of a run (process 2.1) and writes it once at the end (process 2.6). Agents share no state object, fact table or task list.
- `messages[]` is bounded by the run limits and the chat retention period. If chats could grow close to the 16 MB document limit, move messages to their own collection.

### 3.5 `agent_states` (Chat Session Store)

One document per booking attempt. It is the system's own record of the money and booking steps, written by the tools and by the background payment job, and read by governance (process 3.2). Agents never see it.

| Field | Type | Notes |
|---|---|---|
| `_id` | ObjectId | |
| `session_id` | String | Reference to `chat_sessions` |
| `hotel_id` | Int32 | Reference to `chat_sessions` |
| `step` | String | Suggested values: `summary_shown` \| `confirmed` \| `rechecked` \| `paid` \| `booked` |
| `quote_amount` | Decimal128 | |
| `quote_expires_at` | Date | |
| `confirmed_at` | Date | |
| `payment_status` | String | Suggested values: `none` \| `pending` \| `paid` \| `failed` |
| `payment_ref` | String | PayPlus reference |
| `idempotency_key` | String | Unique. Stops a repeated request from creating a second booking |
| `pms_booking_id` | String | Set only when the PMS confirms the booking |
| `recovery_status` | String | Suggested values: `none` \| `paid_no_booking` \| `resolved` |
| `updated_at` | Date | |

**Indexes**
- Unique `{ hotel_id, idempotency_key }`
- `{ hotel_id, session_id }`
- `{ hotel_id, recovery_status }`

**Why this is its own collection and not embedded in `chat_sessions`**
- The background payment job writes it after the chat has closed.
- `idempotency_key` must be unique across all sessions.
- Cases where payment was received but no booking was created are listed for the hotel across all sessions.

### 3.6 `audit_logs` (Audit Store)

One document per audit event.

| Field | Type | Notes |
|---|---|---|
| `_id` | ObjectId | Serves as `audit_log_id` |
| `hotel_id` | Int32 | |
| `action` | String | What was done |
| `actor_ip_address` | String | |
| `actor_email_address` | String | |
| `created_at` | Date | Added so every event has a time |

**Indexes**
- `{ hotel_id, created_at: -1 }`

**Notes**
- Append-only. The application role has no update or delete rights. Keep records for at least 24 months.
- There is no reference to `users`, so logs survive when a user is deleted.

### 3.7 `hotel_policy_index` (Hotel Policy Index, vector database)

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
| `embedding` | Array of Float | The vector. Its length is set by the embedding model |
| `indexed_at` | Date | When the chunk was indexed |

**Indexes**
- Vector index on `embedding`, using cosine similarity, with `hotel_id` and `language` as filter fields
- `{ hotel_id, source_id }`, used to replace or remove all chunks of one source

**Rules from the DFD**
- Every similarity search is filtered to the requesting hotel and language before results come back. The hotel ID comes from the system, never from guest text.
- Only approved, non-internal items are indexed. An item that is not approved or is marked internal never gets a chunk, so no `approved` flag is stored.
- Only the Search hotel information tool reads the index (the policy search of process 4.0). Agents never touch it directly.
- Only the approval step of the control panel (process 6.4) writes to it, through the indexing job described in 3.8. When a new version of a source goes live, index its chunks, then delete the chunks of the previous version by `{ hotel_id, source_id }`.
- The index can be rebuilt at any time from `hotel_information`. The chunks are never the only copy of the hotel's information.
- Which vector database to use (for example MongoDB Atlas Vector Search or a separate store such as ChromaDB) is not fixed by the SRS or DFD. The fields above work for any of them. In ChromaDB, `text` is the document, `embedding` is the vector, and `hotel_id`, `language`, `source_id`, `source_name`, `chunk_no` and `indexed_at` are the metadata. Every query must pass a `where` filter on `hotel_id` and `language`.

### 3.8 `hotel_information` (Config Store)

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
| `created_by` | ObjectId | Reference to `users` |
| `approved_by` | ObjectId \| null | Reference to `users` |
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
| `chat_sessions` | `agent_states` | One to many | Reference: `session_id` and `hotel_id` in `agent_states` |
| `chatwidget_config` | chips and theme | One to many, one to one | Embedded in the config document |
| `agents` | tools | One to many | Embedded in the agent document |
| `chat_sessions` | messages | One to many | Embedded in the session document |
| `audit_logs` | `users` | None | Plain `actor_email_address`, no reference |
| `hotel_policy_index` | `hotel_information` | Many to one | Reference: `source_id` (the `_id` as a string) and `source_name` in each chunk |
| `hotel_information` | `users` | Many to one | Reference: `created_by` and `approved_by` |
