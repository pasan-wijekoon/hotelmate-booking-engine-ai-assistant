# HotelMate Agentic AI Platform: Database Design 

This document describes the NoSQL database design for the HotelMate Agentic AI Platform. It follows the DFD (section 8, Data Stores) and the SRS. .

---

## 1. Overview

The platform uses **MongoDB** for six collections, grouped into the three stores named in the DFD, and a **vector database** for the Hotel Policy Index used by RAG. That makes four stores and seven collections in all.

| Store | Collections |
|---|---|
| Config Store | `users`, `chatwidget_config`, `agents` |
| Chat Session Store | `chat_sessions`, `agent_states` |
| Audit Store | `audit_logs` |
| Hotel Policy Index (vector database) | `hotel_policy_index` |

Not stored in this database: rooms, rates and bookings (they stay in the HotelMate PMS), payments (they stay in PayPlus, the platform keeps only the status), and agent, LLM and tool traces (they go to Langfuse). No card data is stored.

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

One document per hotel. It holds the widget look and the recommendation chips.

| Field | Type | Notes |
|---|---|---|
| `_id` | ObjectId | |
| `hotel_id` | Int32 \| null | Unique. Null marks the platform default document |
| `logo_url` | String \| null | |
| `theme` | Object (embedded) | Six reusable colors, see below |
| `theme.brand_color` | String | `#RRGGBB`, default `#00aeef`, CSS `--brand` |
| `theme.text_color` | String | default `#0d2b3b`, CSS `--ink` |
| `theme.muted_text_color` | String | default `#566b78`, CSS `--muted` |
| `theme.soft_surface_color` | String | default `#eef3f6`, CSS `--mist` |
| `theme.border_color` | String | default `#d8e2e8`, CSS `--line` |
| `theme.link_color` | String | default `#00709f`, CSS `--link` |
| `chips` | Array of Object (embedded) | Recommendation chips |
| `chips[].chip_text` | String | Text shown on the chip |
| `chips[].sort_order` | Int32 | Chips are shown in this order. Unique within the array (checked by the app) |
| `chips[].is_active` | Bool | |

**Indexes**
- Unique `{ hotel_id }`

**Reusable colors.** One platform default document (`hotel_id` is null) holds the default colors above. A hotel document stores only the colors it overrides, and the app merges them over the default. A new theme color is a new key in `theme`, not a schema change.

**Not stored.** Fixed colors for states and surfaces (error, hover, selected session, white backgrounds, scrollbars, overlays, shadows) stay in CSS. Add fields only if hotels need to customize them.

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
| `location` | String \| null | Module path of the agent code, for example `agents.booking`. Null for specialized agents |
| `status` | String | Suggested values: `draft` \| `live` \| `off` |
| `tools` | Array of Object (embedded) | The tools this agent may call |
| `tools[].tool_name` | String | The Python function name. Unique within the agent (checked by the app) |
| `tools[].tool_description` | String | Required. Agents read it to decide whether to use the tool |
| `tools[].function_location` | String | Module path of the function, for example `tools.pms.check_availability` |
| `tools[].approval_status` | String | `draft` \| `tested` \| `approved`. Only approved tools run |

**Indexes**
- Unique `{ hotel_id, name }`

**Notes**
- A tool is a Python function found through `function_location`. Its type hints and docstring give the agent its inputs. The function source is not stored in the database, so every tool must point to code that ships with the platform.
- The supervisor, default agents and their tools are fixed by the platform release. Only specialized agents can be changed in the control panel.

### 3.4 `chat_sessions` (Chat Session Store)

One document per chat. It holds the chat history that agents read at the start of a run.

| Field | Type | Notes |
|---|---|---|
| `_id` | ObjectId | |
| `session_id` | String | UUID |
| `hotel_id` | Int32 | |
| `started_at` | Date | |
| `messages` | Array of Object (embedded) | Chat history only |
| `messages[].role` | String | `guest` \| `assistant` |
| `messages[].content` | String | Masked text |
| `messages[].created_at` | Date | |

**Indexes**
- Unique `{ hotel_id, session_id }` (the composite key)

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
| `source_id` | String | The hotel information source the chunk came from |
| `source_name` | String | Name of that source, for display and clean-up |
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
- Only the approval step of the control panel (process 6.4) writes to it. When a source changes, delete its chunks by `{ hotel_id, source_id }` and index the new text.
- Which vector database to use (for example MongoDB Atlas Vector Search or a separate vector store) is not fixed by the SRS or DFD. The fields above work for either.

## 4. Relationships

| From | To | Type | How |
|---|---|---|---|
| `chat_sessions` | `agent_states` | One to many | Reference: `session_id` and `hotel_id` in `agent_states` |
| `chatwidget_config` | chips and theme | One to many, one to one | Embedded in the config document |
| `agents` | tools | One to many | Embedded in the agent document |
| `chat_sessions` | messages | One to many | Embedded in the session document |
| `audit_logs` | `users` | None | Plain `actor_email_address`, no reference |
| `hotel_policy_index` | hotel information source | Many to one | `source_id` and `source_name` in each chunk. The source records are not in this design yet (see section 7) |

