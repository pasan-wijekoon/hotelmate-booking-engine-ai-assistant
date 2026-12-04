# Architecture Decision Record (ADR) Log
## HotelMate Agentic AI Platform

**Date:** 4 December 2026


**Contents**
1. [Purpose and how to maintain this log](#1-purpose-and-how-to-maintain-this-log)
2. [Decision index](#2-decision-index)
3. [Decisions](#3-decisions)
4. [Template for a new decision](#4-template-for-a-new-decision)

---

## 1. Purpose and how to maintain this log

This document records **why** the platform is built the way it is. The DFD shows **how** it works and mentions a decision only by its number (for example "ADR-005"). The reasoning and the alternatives for each decision live here.

The log is a history. Decisions are not rewritten when they change. They are replaced by a new decision, and the old one stays as a record.

**Rules for maintaining it**

1. **One decision per record.** Each has an ID (`ADR-001`, `ADR-002` ...). IDs are never reused or renumbered.
2. **Do not rewrite an accepted decision.** To change one, add a new ADR that says what it replaces. Set the old ADR's status to `Superseded by ADR-0xx`.
3. **Small clarifications are allowed in place** (a typo, a section number, a new link) if the meaning does not change.
4. **New decisions start as `Proposed`.** They become `Accepted` when confirmed. A decision that is turned down is set to `Rejected` and kept, so the same idea is not argued again without the reason.
5. **The DFD carries only the ADR number.** When a design change needs a reason, write it here and put the ADR number in the DFD.
6. **Update section 2 (the index)** whenever a record is added or its status changes.

**Statuses**

| Status | Meaning |
|---|---|
| Proposed | Suggested, waiting for confirmation. The design may not rely on it yet. |
| Accepted | In force. The DFD follows it. |
| Accepted, open point | In force, but one part still needs confirmation (the DFD open point is named). |
| Superseded | Replaced by a later ADR. Kept for history. |
| Accepted, amended | In force, but one part was replaced by a later ADR (named in the status). The rest of the record still stands. |
| Rejected | Considered and turned down. Kept for history. |

---

## 2. Decision index

| ID | Decision | Status | DFD sections |
|---|---|---|---|
| ADR-001 | Seven layers, two services, two separate security gates | Accepted | 2, 10 |
| ADR-002 | Python (FastAPI) and Microsoft Agent Framework | Accepted | 9.1 |
| ADR-003 | Coordinator pattern: hub and spoke, one voice | Accepted | 6.1, 9.3 |
| ADR-004 | ReAct in the Coordinator and in every agent | Accepted | 6.1 |
| ADR-005 | Agents are chosen from a catalog of descriptions, not by routing rules | Accepted | 6.1, 9.3 |
| ADR-006 | Shared state document as the agents' memory | Accepted, open point 21 | 6.1, 9.5 |
| ADR-007 | Money and booking steps are written by the system and enforced in code | Accepted, amended by ADR-029 | 6.2, 9.4 |
| ADR-008 | One operating-system process per chat, for session isolation | Accepted, open point 22 | 6.1, 9.2 |
| ADR-009 | Main agents in code, specialized agents in the database | Accepted, open point 23 | 6.1, 9.6 |
| ADR-010 | Specialized agents are called by the Coordinator and are tightly limited | Accepted, open point 17 | 6.1, 9.3 |
| ADR-011 | Seven default agents, with Booking, Payment and Upselling split | Accepted, open point 16 | 6.1, 9.10 |
| ADR-012 | One governed path for every tool call and state write | Accepted | 6.2, 10 |
| ADR-013 | Rules and exact comparisons, no classification model | Accepted, open point 3 | 6.2, 9.3 |
| ADR-014 | Rate plans and meal plans are picked in code, and PMS data wins | Accepted | 9.3, 9.10 |
| ADR-015 | PayPlus hosted page, PMS status polling and a background job, no webhook | Accepted, amended by ADR-029 and ADR-035 | 9.2, 9.4 |
| ADR-016 | Payment recovery: retry, list the case, no refund by the platform | Superseded by ADR-029 | 9.11 |
| ADR-017 | Gemini reasoning model called directly by the agents | Superseded by ADR-027 | 2, 9.2 |
| ADR-018 | Masking filter, and contact details never reach the model | Accepted, open point 20 | 2, 9.3 |
| ADR-019 | MongoDB with three stores, shared collections and logical hotel isolation | Accepted | 8 |
| ADR-020 | `chat_sessions` and `agent_states` are separate documents | Accepted, open point 23 | 9.5 |
| ADR-021 | Run record in Langfuse, Audit Store for admin and system actions only | Accepted, open point 6 | 9.7 |
| ADR-022 | Hotel information in a per-hotel, per-language vector index | Accepted, open point 9 | 9.8 |
| ADR-023 | Transcript email through the PMS, the only notification | Accepted, open point 7 | 2, 5.3 |
| ADR-024 | Three roles, with SuperAdmin approval for risky changes | Accepted, amended by ADR-030 | 6.4, 9.12 |
| ADR-025 | Every run is bounded | Accepted, values proposed | 9.3, 9.9 |
| ADR-026 | ChromaDB as the vector database | Accepted, open point 9 | 8, 9.8 |
| ADR-027 | Local LLM through Ollama, model set by configuration | Superseded by implementation alignment: NVIDIA NIM chat; Ollama embeddings | 2, 9.1, 9.2 |
| ADR-028 | SSE stream: status events during the run, the checked reply at the end | Accepted | 6.1, 9.2 |
| ADR-029 | Tentative booking first, then payment, confirmed by the system | Accepted, amended by ADR-035; open point 26 | 6.1, 9.4, 9.11 |
| ADR-030 | Sign-in delegated to the HotelMate PMS | Accepted, open point 27 | 2, 6.4, 9.12 |
| ADR-031 | Reply in the language of the guest's message | Accepted, open point 9 | 6.1 |
| ADR-032 | Metadata filter and hybrid search for hotel information | Proposed, open point 28 | 6.5, 9.8 |
| ADR-033 | Plan, then execute, inside the Coordinator's ReAct loop | Proposed, open point 28 | 6.1 |
| ADR-034 | Bounded ReAct loop with classified observations and governed state writes | Proposed, open point 28 | 6.1, 9.3, 9.5 |
| ADR-035 | Map guest tools to verified PMS API contracts | Accepted, open point 29 | 6.5, 9.3, 9.4 |

---

## 3. Decisions

### ADR-001. Seven layers, two services, two separate security gates
- **Status:** Accepted.
- **Decision:** The platform has seven layers (presentation, security, application, governance, tools, data sources, persistence). The backend runs as two services, the Agentic AI service and the Control panel service. Guest traffic and admin traffic pass through two separate security gates.
- **Why:** Guests and staff are different kinds of users with different risks. A shared gate would let a weakness on one path affect the other.
- **Trade-off:** Two gates and two services to build and test.

### ADR-002. Python (FastAPI) and Microsoft Agent Framework
- **Status:** Accepted.
- **Decision:** The backend is Python with FastAPI. The agents are built with the Microsoft Agent Framework.
- **Why:** The framework supports agents that call other agents as tools, so no separate reasoning service is needed (ADR-027).
- **Trade-off:** The platform depends on the framework's agent-as-tool behaviour.

### ADR-003. Coordinator pattern: hub and spoke, one voice
- **Status:** Accepted; current code uses a single Coordinator runtime loop. **Replaces:** the Supervisor with worker agents (earlier design).
- **Decision:** One Coordinator agent receives every guest message, calls default and specialized agents as agent tools, reads their outputs and writes the only reply. Agents never talk to the guest or to each other. There is no separate Welcome agent. Calls are made one at a time, with no parallel delegation. A "handoff" between agents means the Coordinator calling the next agent with the facts already saved in the shared state. Agents never transfer the conversation to each other.
- **Why:** One voice keeps the tone and the checks consistent, and one point of delegation is easy to govern and trace.
- **Trade-off:** Every agent output returns to the Coordinator, so each delegation costs at least two model calls. This is a response-time risk (DFD open points 2 and 16). The Coordinator's instructions and the agent descriptions need the most test coverage.

### ADR-004. ReAct in the Coordinator and in every agent
- **Status:** Accepted as original design; nested agent loops are not present in the current runtime.
- **Decision:** The Coordinator works as a bounded ReAct loop (reason, act, observe) and invokes governed tools. Earlier design records described each called agent as running its own independent ReAct loop; current code does not establish that nested runtime.
- **Why:** The next move depends on what the last tool or agent returned, so a fixed script does not fit guest conversations.
- **Trade-off:** More model calls per turn, and a bounded run is needed (ADR-025).

### ADR-005. Agents are chosen from a catalog of descriptions, not by routing rules
- **Status:** Accepted.
- **Decision:** When the Coordinator process starts it builds an agent catalog (agent name and description, and the name and description of each tool). The Coordinator reads it and chooses. There is no intent classifier, routing table, keyword list or fixed order. A routing table, keyword list or classifier shall not be added.
- **Why:** Hotel-specific agents can be added without changing code. Descriptions say what data each agent's tools can get, so the model can tell which agent fits.
- **Trade-off:** A vague description sends the guest to the wrong agent. Routing accuracy is measured with routing questions in the test set. The catalog adds tokens to every Coordinator prompt (DFD open point 18). Governance only checks that the caller is the Coordinator and the target is in the hotel's catalog.

### ADR-006. Shared state document as the agents' memory
- **Status:** Accepted, open point 21.
- **Decision:** Agents share facts through one state document per chat (`agent_states`), not by passing text to each other. The `shared` part holds the guest's choices. Agents change it only through the update state tool, one field at a time, each write naming the `version` it read. Each field has an owner agent. A change of dates clears the room, meal plan and rate plan. Approved updates are saved at once.
- **Why:** Each agent starts from the same facts and the task brief can stay short. Version checks stop two writers overwriting each other. Governance can check every write.
- **Trade-off:** Saving at once means a run that fails later can leave the state ahead of the last reply the guest saw. This was accepted. The check that a value came from a tool uses an in-memory list, so after a restart the agent calls the tool again.

### ADR-007. Money and booking steps are written by the system and enforced in code
- **Status:** Accepted, amended by ADR-029 (the booking is now created first with tentative status, and payment is confirmed before the booking is confirmed. The rest of this record stands).
- **Decision:** The quote, the guest's confirmation, the payment status, the idempotency key and the booking ID are kept in `booking_flow`. Only system tools and the background payment job write it. Governance (3.2) allows a booking only if the guest confirmed the exact summary, the quote is valid and was re-checked, and payment is confirmed where needed. The platform allows one booking per chat session.
- **Why:** The model's memory or say-so cannot be trusted for money. The model must never be able to mark a booking as paid or booked.
- **Trade-off:** MongoDB cannot protect one part of a document from another, so the protection is made by governance and the tools (DFD open point 5). A guest who wants a second booking starts a new chat.

### ADR-008. One operating-system process per chat, for session isolation
- **Status:** Accepted, open point 22. **Replaces:** dropping a runtime from memory after 10 minutes (earlier design).
- **Decision:** The first message of a chat creates the chat session and allocates an operating-system process (the Coordinator process). The same process answers every later message. A cleanup job stops idle or failed processes. A stopped chat is not lost: a new process reloads the messages and the shared state.
- **Process-level session isolation:**
  - The process is started with the hotel ID and session ID set by the system, never taken from guest text, and it serves that one chat and that one hotel only.
  - The chat history, the Coordinator agent, the default agents and the agent catalog live in that process's own memory, so one guest's agents and data cannot be reached from another chat's process.
  - Each chat has its own shared state document. An agent reaches only its own chat's state, and only through the state tools, which governance (3.0) checks on every write. A write is refused if the stored `version` has changed.
  - One run works at a time inside a process. A message that arrives during a run waits for it.
  - The process credentials are limited to what the Coordinator needs (to be confirmed, open point 22e).
- **Why:** An operating-system process gives a hard boundary between guests' sessions, which is stronger than separating chats only by a filter inside one shared process. Everything the process holds can be rebuilt from `chat_sessions` and `agent_states`, so a restart loses at most the run in progress.
- **Trade-off:** The process isolates memory and execution only. The stores are still shared by all chats, so isolation in the database depends on the `hotel_id` and `session_id` filters (ADR-019, ADR-020). Memory and process count per server need sizing. The first message must stay within the response target while a process starts (a spare process may be kept ready). `coordinator_pid` is valid only on the server that started the process, so a `coordinator_host` field is needed if there is more than one server. A stuck process is found only through status and `last_active_at`.

### ADR-009. Main agents in code, specialized agents in the database
- **Status:** Accepted, open point 23.
- **Decision:** The Coordinator, the seven default agents and the predefined tools are part of the codebase and ship with each release. They are not stored in the database and nobody edits them in the control panel. The only exception is the API endpoint, method and payload of the tools that call the PMS, which the SuperAdmin can set (FR-301). Specialized agents are data: one `agents` document per agent for one hotel.
- **Why:** Behaviour that touches money, safety and routing should change only with a reviewed release. Hotel-specific behaviour should change without a deployment.
- **Trade-off:** Owners cannot edit default agent instructions. Tone and reply length come only from the widget reply style (FR-68), and hotel rules go into specialized agents. Existing `supervisor` and `default` agent documents are removed once.

### ADR-010. Specialized agents are called by the Coordinator and are tightly limited
- **Status:** Accepted, open point 17. **Replaces:** attachment to worker agents (earlier design), and custom tools with their own endpoint (earlier design).
- **Decision:** The Coordinator calls a live specialized agent the same way it calls a default agent. A specialized agent never talks to the guest, never calls another agent, cannot write the shared state and can never be given a booking, payment or state-update tool. Only its own approved tools run. Every tool is a Python function that ships with the platform and is chosen by the Owner. A new specialized agent or a new or changed tool needs SuperAdmin approval.
- **Why:** The Owner needs to add hotel knowledge, but the money and booking steps must stay with the fixed agents. Tools that are shipped code avoid arbitrary endpoints and secrets in the database.
- **Trade-off:** A tool that does something new needs a platform release. Each specialized agent call adds model calls, so the same pilot check as ADR-003 applies. A limit of 10 specialized agents per hotel is proposed.

### ADR-011. Seven default agents, with Booking, Payment and Upselling split
- **Status:** Accepted, open point 16.
- **Decision:** The default agents are Hotel information, Availability check, Rate plan selection, Meal plan selection, Upselling, Booking and Payment. Payment (FR-290) and Upselling are split from the Booking agent. The rates tool is split into a rates tool and a meal plans tool, so each agent has its own tool.
- **Why:** Each agent has a small job and a small set of tools, which makes its description clear for the Coordinator (ADR-005) and its permissions easy to check. Payment stays apart from the rest of booking.
- **Trade-off:** More agents mean more delegations per booking. Alternatives and room combinations stay as tools of the Booking agent.

### ADR-012. One governed path for every tool call and state write
- **Status:** Accepted.
- **Decision:** An agent can only ask for a tool call. Process 3.0 (Agent Governance Toolkit) allows or denies it, and process 4.0 runs it. Delegations, tool results, steps and final replies are also checked. The agent never reaches a store or the PMS directly.
- **Why:** One path means one place to enforce permissions and one place to record every decision.
- **Trade-off:** Every call pays for the checks. The version check of a state write is made by 4.0, because it must compare with the stored document.

### ADR-013. Rules and exact comparisons, no classification model
- **Status:** Accepted, open point 3.
- **Decision:** The injection filter, the reply check and the governance checks use rules, allow-lists, limits and exact comparisons against system data. No classification model is used anywhere. The model's only roles are reasoning and writing.
- **Why:** Rules are predictable, cheap and testable, and they cannot be talked around by a guest message.
- **Trade-off:** The rule-based injection filter catches known patterns only. NFR-51 asks for 98%, which relies on the layered defence in DFD section 10. Attack tests (NFR-54) are the proof.

### ADR-014. Rate plans and meal plans are picked in code, and PMS data wins
- **Status:** Accepted.
- **Decision:** The rates and meal plans tools pick the valid plans in code using the HotelMate IBE logic (room, meal plan, residency, currency, occupancy, minimum stay). The model passes the stay details and never chooses the rate plan. The calculate-rate API is not used. If approved hotel text and the PMS disagree, the PMS is used, and hotel text is never used to quote a price.
- **Why:** Prices and rules must match the booking engine exactly.
- **Trade-off:** The platform must follow the IBE logic as it changes.

### ADR-015. PayPlus hosted page, PMS status polling and a background job, no webhook
- **Status:** Accepted as target design; operational polling and booking completion blocked by ADR-035.
- **Decision:** Payment uses the PayPlus hosted page shown in an iframe, so no card data enters the platform. The platform requests the hosted link from the HotelMate PMS and receives it in the HTTP response. The PMS backend communicates with PayPlus and polls provider status; the platform's background job polls the PMS for the resulting status. No webhook is used. Polling and booking completion run independently of the chat and Coordinator process. The job writes the result to `booking_flow` and stops when payment is final plus a grace period (5 minutes proposed).
- **Why:** A guest may close the chat during payment. A job outside the process still completes or closes the booking. No webhook is used.
- **Trade-off:** Polling adds calls between the platform and PMS, and between the PMS and PayPlus. The PMS response must expose an authoritative payment status; the current Swagger `ReservationResponseDto` does not list `status` or `paymentStatus` (ADR-035). The quote expiry is paused while payment is in progress.

**Implementation note:** The current payment service creates hosted sessions. The polling service does not start when no verified status reader is supplied, so this record's end-to-end flow is not active.

### ADR-016. Payment recovery: retry, list the case, no refund by the platform
- **Status:** Superseded by ADR-029.
- **Decision:** If payment is confirmed but the PMS booking fails, the job retries with the same idempotency key for up to 10 minutes (proposed). Then `recovery_status` = `paid_no_booking`, the guest sees the payment reference and contact details, and the case is listed for the Owner and SuperAdmin. The hotel makes the booking by hand or refunds in the provider's own portal. No alert is sent and the platform does not start refunds.
- **Why:** Refunds and manual bookings are business decisions. The platform sends no owner alerts or SMS (LIM-18, LIM-21).
- **Trade-off:** The hotel must look at the list. Confirmed by the business (DFD open point 12).

### ADR-017. Gemini reasoning model called directly by the agents
- **Status:** Superseded by ADR-027. **Replaces:** a separate Reasoning service (former 2.5).
- **Decision:** The agents call a Google Gemini reasoning-capable model directly through the framework's Gemini client with thinking switched on. The raw reasoning is never shown to the guest, stored or logged. Only the short written reason of each decision is recorded. The model is replaced by changing the model ID. If Gemini is unavailable the guest sees the contact message.
- **Why:** The model's reasoning is used inside each step, and a delegation is a tool call, so the model must reason and call tools reliably. A separate service added a hop and no value.
- **Trade-off:** Reasoning adds time and tokens, and reasoning tokens are billed as output. Capacity and cost are not yet sized (DFD open point 11). The model ID is pending (DFD open point 1).

### ADR-018. Masking filter, and contact details never reach the model
- **Status:** Accepted, open point 20.
- **Decision:** Every model call passes a masking filter in the Coordinator process. It masks personal data in the prompt and drops raw model reasoning from the reply. A guest's name, email and phone go from the chat form straight to the guest details tool and the booking tool. The model sees placeholders, including for `shared.guest_name` and `shared.guest_email`.
- **Why:** Chat text leaves the platform for a hosted model, so the data that must not leave is removed first (FR-94, FR-199).
- **Trade-off:** The text of a chat leaves the platform for the configured hosted model. Provider data terms and masking coverage need deployment review and validation (NFR-54).

### ADR-019. MongoDB with three stores, shared collections and logical hotel isolation
- **Status:** Accepted.
- **Decision:** MongoDB holds a Config Store, a Chat Session Store and an Audit Store. The collections are shared by all hotels, not one database per hotel. Isolation is logical: every document carries a `hotel_id` set by the system, every read is filtered by it and every index starts with it.
- **Why:** One set of collections is simpler to run and allows cross-hotel lists such as the payment recovery list and the unique idempotency key.
- **Trade-off:** A bug in a filter could leak data between hotels. The automated tests of NFR-53 must try to cross this boundary and always fail, and a failing test blocks the release (LIM-04).

### ADR-020. `chat_sessions` and `agent_states` are separate documents
- **Status:** Accepted, open point 23.
- **Decision:** The chat messages and the shared state are two collections, one document per chat each.
- **Why:** `chat_sessions` is written by the Coordinator process. `agent_states` is written by many agents and tools in one run and by the payment job after the chat has closed, so separate documents avoid write conflicts on one growing document. The idempotency key must be unique across all sessions. "Paid, no booking" cases can be listed across all sessions.
- **Trade-off:** Two reads at restart. If chats grow close to the 16 MB document limit, `messages[]` moves to its own collection.

### ADR-021. Run record in Langfuse, Audit Store for admin and system actions only
- **Status:** Accepted, open point 6. **Replaces:** the run ledger in the Audit Store.
- **Decision:** Agent runs, delegations, state reads and writes, tool calls and guardrail decisions go to Langfuse as masked traces. They are the source for replay in 8.0. MongoDB keeps only `audit_logs` (admin and system actions), which is append-only.
- **Why:** Traces are large and fit an observability tool. The audit log stays small and easy to protect.
- **Trade-off:** Langfuse must keep traces for 24 months and be tamper-evident enough for NFR-42, or an `agent_runs` collection is added. A booking, payment and email must link to their trace (FR-211).

### ADR-022. Hotel information in a per-hotel, per-language vector index
- **Status:** Accepted, open point 9.
- **Decision:** Approved, guest-visible hotel information is chunked and embedded into one vector index, partitioned by `hotel_id` and `language`. Only the Search hotel information tool reads it and only the indexing job writes it. When a new version goes live its chunks are indexed first and the old chunks are deleted afterwards. The index can be rebuilt at any time from `hotel_information`.
- **Why:** Guests are never left without an answer during a change, and hotels never see each other's vectors.
- **Trade-off:** A new embedding model means re-indexing. The embedding model is pending in open point 9.

### ADR-023. Transcript email through the PMS, the only notification
- **Status:** Accepted, open point 7.
- **Decision:** The chat transcript is sent to the guest through the email service of the HotelMate PMS. The platform sends no confirmation emails, no SMS and no owner alerts (LIM-18). The SuperAdmin copy of transcripts was removed.
- **Why:** The PMS already has an email service, and fewer outgoing channels means less personal data in motion.
- **Trade-off:** The exact PMS endpoint is still to be confirmed. The consent flag has no place in the Database Design yet (open point 25).

### ADR-024. Three roles, with SuperAdmin approval for risky changes
- **Status:** Accepted, amended by ADR-030 (sign-in, the extra check and user management are done by the HotelMate PMS. The three roles and the approval rules stand).
- **Decision:** The control panel has three roles: SuperAdmin, Owner and Admin. A new specialized agent, a new or changed tool, a new model and a go-live need SuperAdmin approval. A change of only a description or instructions needs the test set and the Owner's confirmation. Every role signs in with MFA. Hotel scope applies to every role except the SuperAdmin.
- **Why:** The riskiest changes get the most review, and everyday edits stay with the Owner.
- **Trade-off:** SuperAdmin approval can slow a hotel's launch.

### ADR-025. Every run is bounded
- **Status:** Accepted, values proposed.
- **Decision:** Every run has limits on steps, delegations, time, repeated identical calls and cost, enforced by governance (3.4). Proposed starting values: 10 steps, 4 delegations, no more than 2 identical calls, 10 seconds for external calls. A call to a specialized agent counts as a delegation. A run that reaches a limit stops safely and says so.
- **Why:** With a model in a loop, a run must always end.
- **Trade-off:** Low limits may stop a legitimate booking. The values are tuned in the pilot (DFD open points 10 and 16).

### ADR-026. ChromaDB as the vector database
- **Status:** Accepted, open point 9.
- **Decision:** The Hotel Policy Index (ADR-022) is kept in ChromaDB, as the code does today. The embedding model is still to be chosen. It is recorded in `hotel_information.indexing.embedding_model`.
- **Why:** The code already uses ChromaDB, so the index needs no migration. The fields of ADR-022 (`hotel_id`, `language`, `source_id`) work with it.
- **Trade-off:** It is a separate store to run, secure and back up. Hotel isolation depends on the `hotel_id` and `language` filters on every search. A new embedding model means re-indexing.

### ADR-027. Local LLM through Ollama, model set by configuration
- **Status:** Superseded by implementation alignment on 4 December 2026. **Replaces:** ADR-017.
- **Decision:** The agents call a locally hosted model through Ollama. The model is chosen by `OLLAMA_CHAT_MODEL`; the Ollama server is configured by `OLLAMA_BASE_URL`. The raw reasoning is never shown to the guest, stored or logged. Only the short written reason of each decision is recorded. If the LLM is unavailable the guest sees the contact message.
- **Why:** The model's reasoning is used inside each step, and a delegation is a tool call, so the model must reason and call tools reliably. One API lets the model change by configuration, and no separate reasoning service is needed.
- **Trade-off:** Reasoning adds latency and local compute demand. The model must be installed on the Ollama server and sized for expected concurrency. Chat text remains within the configured Ollama deployment.

**Implementation note (4 December 2026):** Current `backend.llm` uses NVIDIA NIM via `NVIDIA_BASE_URL`, `NVIDIA_MODEL`, and `NVIDIA_API_KEY`. Ollama is used for RAG embeddings only. OpenRouter and Ollama chat are not active in this repository.

### ADR-028. SSE stream: status events during the run, the checked reply at the end
- **Status:** Accepted. Confirmed by the project owner on 19 November 2026.
- **Decision:** The chat API answers a guest message with a Server-Sent Events (SSE) stream. While the run works, the stream carries status events (typing, working, and a fixed step label such as "checking availability"). The Coordinator's final answer is sent only after the reply check (3.5), as one event or in small chunks cut from the checked text. Model tokens are never streamed straight to the guest. Status events carry fixed text only, never model text, tool results or agent outputs.
- **Why:** The guest sees progress inside the response target (NFR-15), and the reply check (ADR-013) still reads the whole reply before the guest does. SSE is one-way, works over plain HTTPS and fits FastAPI.
- **Trade-off:** The first words of the reply arrive later than with token streaming. Streaming the checked text in chunks gives a typing effect but no speed gain. Proxy buffering and a dropped stream must be tested: the checked reply is already in `messages[]`, so the widget can fetch it again after a reconnect. Token streaming would need a new ADR that deals with the reply-check risk.

### ADR-029. Tentative booking first, then payment, confirmed by the system
- **Status:** Accepted as target flow; implementation blocked by ADR-035. **Replaces:** ADR-016. **Amends:** the booking order in ADR-007 and ADR-015.
- **Decision:** After the guest confirms the exact summary and the quote is re-checked, the Booking agent's create booking tool creates the PMS booking with **tentative** status. The guest details include local or foreign and, for a foreign guest, the country. Payment follows: the Payment agent requests a PayPlus hosted page from the PMS for the amount due; the link is returned in the PMS HTTP response. PayPlus handles the payment methods, so the platform has no method choice. The PMS backend polls PayPlus and exposes the resulting status to the platform, whose background job polls the PMS and, once paid, confirms the tentative booking in the PMS with the same idempotency key. No webhook is used (ADR-035). If payment is confirmed but the confirmation fails, the job retries for up to 10 minutes (proposed), then `recovery_status` = `paid_not_confirmed` and the case is listed. A tentative booking left unpaid after the payment has expired is listed as `unpaid_tentative`. If the hotel has no payment method available, the guest sees an error message with the hotel's contact details. The platform does not cancel bookings or start refunds (LIM-21). `booking_flow.step` runs `summary_shown`, `confirmed`, `rechecked`, `tentative_booked`, `paid`, `booked`.
- **Why:** The room is held in the PMS before the guest pays, so a guest does not pay for a room that has gone in the meantime, and the "paid, no booking" case becomes rare. The idempotency key and the one-booking-per-chat rule of ADR-007 still stop a second booking.
- **Trade-off:** Unpaid tentative bookings can hold rooms until the hotel releases them. The PMS must support a tentative status and a confirm-after-payment call, and the hotel needs a release rule (open point 26). Governance allows the payment link only when a tentative booking exists. Deposit and pay-at-hotel modes (FR-265) need a decision, because the notes describe full payment only. The 26 November 2026 Swagger review did not verify a guest-safe tentative-create or confirm endpoint; `/api/reservation/booking-feed` is described as channel-manager ingestion. ADR-035 blocks enabling these writes until the PMS confirms and documents the contract.

**Implementation note:** Reservation and payment completion steps in this ADR are not operational product capabilities until the PMS API owner verifies the contracts and the adapter is enabled accordingly.

### ADR-030. Sign-in delegated to the HotelMate PMS
- **Status:** Accepted, open point 27. **Amends:** ADR-024 (sign-in, the extra check, user management) and removes the `users` collection that ADR-019 and the DFD listed.
- **Decision:** The platform stores no users or passwords. Control panel sign-in is done by the PMS login endpoint. The PMS issues the access token, and the platform reads `hotel_id` and the role from it on every request. Users, roles and the extra check (MFA) are managed in the PMS. The three roles and the SuperAdmin approval rules stay.
- **Why:** The PMS already manages the hotel's users. One identity source means no password handling in the platform, and it matches the Database Design.
- **Trade-off:** MFA, session lifetime and how fast a removed user loses access depend on the PMS token (open point 27). The Owner adds and removes Admin users in the PMS, so the control panel has no user screen. The PMS role values must map to SuperAdmin, Owner and Admin. FR-195, FR-277 to FR-279 and NFR-50 change in the SRS.

### ADR-031. Reply in the language of the guest's message
- **Status:** Accepted, open point 9. From the project owner's notes.
- **Decision:** The Coordinator always answers in the language of the guest's latest message, whatever the hotel's default language. The language is saved in `shared.language`. The Search hotel information tool looks in that language's index partition and falls back to the hotel's default language (FR-132). Fixed texts (contact message, safe fallback reply, status labels) exist for each supported language. The initial languages are English, Sinhala and Tamil.
- **Why:** Guests expect an answer in their own language, and the hotel information index is already per language (ADR-022).
- **Trade-off:** The chosen model must answer well in Sinhala and Tamil and pass the test set in each language (open point 1). The embedding model must support all three (open point 9). A guest who switches language changes the reply language at once. The rule-based injection filter and reply check must cover all three scripts. Fixed texts must be kept in step in every language.

### ADR-032. Metadata filter and hybrid search for hotel information
- **Status:** Proposed, open point 28. **Extends:** ADR-022 and ADR-026.
- **Decision:** The Search hotel information tool filters by metadata first (`hotel_id` and `language`, set by the system), then combines a meaning (vector) match with a keyword match and merges the two by rank.
- **Why:** A vector search alone can miss exact words a guest types, such as a room name, a time or "pets". The metadata filter keeps hotels apart.
- **Trade-off:** Needs a keyword match in ChromaDB or beside it. Support depends on the ChromaDB version (open point 28). A second index means more to rebuild when hotel information changes. Sinhala and Tamil keyword matching needs a test.

### ADR-033. Plan, then execute, inside the Coordinator's ReAct loop
- **Status:** Proposed, open point 28. **Extends:** ADR-004.
- **Decision:** For a request that needs several agents, such as a booking, the Coordinator first writes a short plan (the agents it expects to call, in order) in the same model call as its first decision. It carries the plan out with ReAct steps and changes it when an output or the guest's answer changes the facts. The plan is recorded in the run trace with the written reason. It is not stored in the shared state and gives no permission: governance (3.1 to 3.4) and the booking order (ADR-029) apply to every call as before.
- **Why:** Long requests stay in order, and a reviewer can see what the Coordinator meant to do.
- **Trade-off:** More tokens per first decision, and a plan can go stale. The plan must not turn into a routing table (ADR-005): it is written by the model from the catalog. The pilot compares it with plain ReAct on the multi-step test questions.

### ADR-034. Bounded ReAct loop with classified observations and governed state writes
- **Status:** Superseded in part by current implementation; retained as design history. **Extends:** ADR-004 and ADR-006.
- **Decision:** The single Coordinator uses a bounded Thought → Action → Observation loop with one flat catalog built from code-defined default agents and specialized-agent records retrieved from MongoDB and instantiated at runtime. Approved context-bound tools from both are exposed to the Coordinator; specialized-agent instructions remain metadata and are not executed as sub-agents. No agent-to-agent delegation or second LLM runtime is introduced. Tool results become compact observations with explicit error kinds and retryability; independent non-money tools may run concurrently, while booking and payment actions remain sequential. Only validated facts from successful observations are written to shared state through the existing field-ownership checks. A compact, non-PII observation history is retained in `agent_states`; thoughts and tool details are never sent to the guest.
- **Why:** Typed observations prevent credential failures from being retried as if they were transient, and an owner-checked state snapshot gives later turns grounded context without changing guest chat-history storage.
- **Trade-off:** Traces add state writes and require strict secret/PII scrubbing. Parallel execution is limited to calls that are outside the booking/payment path; run, tool, delegation, and retry limits remain mandatory.

**Implementation note (4 December 2026):** The code implements a bounded Coordinator ReAct runtime and classified observations/state ownership checks. Do not interpret this ADR's multi-agent-runtime wording as independent OS processes or as evidence that payment/reservation actions are enabled.

### ADR-035. Map guest tools to verified PMS API contracts
- **Status:** Accepted, open point 29. Confirmed by project owner on 26 November 2026.
- **Decision:** Treat `swagger.json` as an operation inventory, not as proof that an operation is safe or complete for guest booking. Every predefined PMS tool must name its HTTP method and path and map its typed inputs and permitted response fields to a reviewed API contract. Do not infer guest capabilities from endpoint names. The reviewed snapshot lists `POST /api/reservation/booking-feed` as channel-manager revision processing, not guest reservation creation; current backend code uses it for tentative creation and confirmation, so those calls are an unverified code-to-contract mismatch and must be blocked or replaced until the PMS confirms the semantics. The PMS returns the hosted PayPlus link in the payment-session HTTP response; the PMS backend polls PayPlus, and the assistant polls the PMS for payment status. The webhook route in Swagger is not used. Keep ADR-029's tentative-reservation-before-payment order, but block live reservation writes and payment completion claims until the PMS confirms the required contracts and the adapters pass integration checks. The Payment agent may create a hosted session only after the confirmed amount and order are bound by system state; payment results are processed by the system, never by an agent interpreting redirect text. The assistant's current `GET /api/reservation/{id}` poll expects `status` or `paymentStatus`, but these fields are absent from the Swagger `ReservationResponseDto`; the PMS contract must resolve this mismatch. Rate tools must also fail closed when the PMS response omits a rate; they must not substitute a fixed fallback price.
- **Why:** A plausible path name or request shape cannot establish that an endpoint creates the right reservation, enforces tenant scope, or provides an authoritative payment result. Treating channel-manager ingestion as guest checkout could create incorrect or duplicate records.
- **Trade-off:** Guest booking remains unavailable until the API owner supplies and verifies the missing contracts. Contract review adds integration work, but prevents the system from claiming or writing a booking based on unsupported behavior.

**Current code boundary:** The payment adapter's hosted-session path is implemented (`GET /api/hotelipg`, then `POST /api/payplus/payment-session`, expecting `data.link`). The polling service refuses to start without an injected status reader. The current booking adapter's use of `/api/reservation/booking-feed` must not be treated as a verified guest reservation create/confirm contract. Keep payment success, reservation completion, and recovery claims disabled until the contract and adapter behavior are confirmed.

---

## 4. Template for a new decision

```
### ADR-0xx. Short title
- **Status:** Proposed. **Replaces:** ADR-0xx (if any).
- **Decision:** What was decided, in one or two sentences.
- **Why:** The reason, in plain words.
- **Trade-off:** What this costs or risks, and any open point.
```
