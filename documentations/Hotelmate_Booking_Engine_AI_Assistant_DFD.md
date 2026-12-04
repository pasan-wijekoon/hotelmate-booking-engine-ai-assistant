# Design Specification Document (DFD)
## HotelMate Agentic AI Platform 

**Version:** 1.00 | **Date:** 4 December 2026 |


**Contents**
1. [Introduction](#1-introduction)
2. [Architecture Overview](#2-architecture-overview)
3. [Diagram Notation](#3-diagram-notation)
4. [Level 0: Context Diagram](#4-level-0-context-diagram)
5. [Level 1: Main Processes](#5-level-1-main-processes)
6. [Level 2: Process Details](#6-level-2-process-details)
7. [Data Dictionary](#7-data-dictionary)
8. [Data Stores](#8-data-stores)
9. [Technical Design](#9-technical-design)
10. [Security and Trust Boundaries](#10-security-and-trust-boundaries)
11. [Traceability to the SRS](#11-traceability-to-the-srs)
12. [Assumptions and Open Points](#12-assumptions-and-open-points)
13. [Glossary](#13-glossary)

---

## 1. Introduction

### 1.1 Purpose
This Design Specification Document (DFD) describes the design of the HotelMate Agentic AI Platform. It shows the architecture, how data moves through the platform (who sends data in, which processes handle it, where it is stored and what leaves the system), the data stores and the technical design. It carries the design detail that the SRS leaves out, and follows the seven-layer architecture.

### 1.2 Scope
Covered: current guest chat, control-panel routes, PMS data access, local hotel document indexing, transcript requests, persistence, and hosted payment-session creation. Retention, payment recovery, full onboarding, and policy administration are target workflows and are labeled accordingly.

### 1.3 Relation to the SRS
The SRS says **what** the system must do. This document shows **how the system is designed** to do it, including how data flows. Section 11 links each process to the SRS v1.03 requirements it supports. Requirement IDs in the earlier version of this document (for example FR-44 to FR-50) no longer match the SRS and have been replaced. In SRS v1.02, seventeen requirements that described a quality rather than a function moved to SRS section 3 (new NFR-49 to NFR-56, or merged into existing NFRs). This document uses the new IDs.

---

## 2. Architecture Overview

The platform has seven layers. Layer 1 is the frontend. Layers 2 to 7 are the backend.

![Seven-layer architecture](assets/DFD/architecture-layers.svg)

| Layer | What it does |
|---|---|
| 1 Presentation | The guest chat widget and the control panel (Owner, Admin and SuperAdmin). |
| 2 Security | Two separate gates. The AI service gate checks the login token or widget key, the hotel, the website origin, the request rate and a rule-based injection filter. The application gate checks the PMS access token, the hotel and role in it, and role-based access. Login and the extra check (MFA) are done by the HotelMate PMS (ADR-030). |
| 3 Application | FastAPI exposes guest chat, session, transcript, health, widget configuration, hotel information, PMS-backed authentication, and agent routes. Chat starts or reuses a per-session Coordinator process. One Coordinator loop uses a catalog of seven built-in agents and eligible specialized agents. |
| 4 Governance | Repository governance modules apply prompt-injection detection, masking, state ownership and booking precondition checks, bounded execution, observation sanitization, and reply fact checks. These controls should not be described as complete certification or an external Agent Governance Toolkit product. |
| 5 Tools | Built-in Python tools call hotel-information retrieval and PMS APIs, manage agent state, and request hosted payment sessions. Specialized agent tool code is written to backend filesystem locations and loaded at runtime. Reservation write operations are blocked pending contract verification. |
| 6 Data sources | Local ChromaDB index of approved hotel documents; Ollama embeddings; HotelMate PMS APIs; NVIDIA NIM chat API; PMS-mediated PayPlus checkout; optional Langfuse. |
| 7 Persistence | MongoDB collections are initialized from Beanie models and indexes, including `chat_sessions`, `agent_states`, `agents`, `chatwidget_config`, `hotel_information`, `audit_logs`, and `guardrail_logs`. Hotel source files and ChromaDB data are filesystem-backed. A payment-jobs collection is used only by the gated polling service when configured. |

Supporting services:
- **LLM: NVIDIA NIM.** `NVIDIAChatClient` calls the OpenAI-compatible chat completion endpoint using `NVIDIA_API_KEY`, `NVIDIA_BASE_URL`, and `NVIDIA_MODEL`. Ollama is configured separately for embeddings. No automatic provider fallback is implemented.
- **Langfuse** receives filtered traces when enabled and configured. `LANGFUSE_ENABLED` defaults to false; do not assume all runs are exported or that Langfuse is the durable audit record.
- **Transcript email.** The transcript route saves a text file and calls the PMS email API. This endpoint exists, but the current route does not establish the consent, verified address, or end-of-chat automation described by target requirements.

---

## 3. Diagram Notation

| Shape | Meaning | Example |
|---|---|---|
| Beige rounded box | External entity: a person outside the platform | Guest, Owner, SuperAdmin |
| Green rounded box | External system outside the platform | HotelMate PMS APIs, LLM, Langfuse |
| Purple rounded box with a number | Process: something that changes or moves data | 2.0 Run Coordinator and agents |
| Amber rounded box, named for the store | Data store: where data rests | Chat Session Store |
| Dashed purple frame | A group that works as one: the agents in 2.0, the governance layer in 3.0 | Agents called by the Coordinator |
| Arrow with a label | Data flow, in the direction of the arrow | guest message |
| Arrow with two heads | Data flow in both directions (read and write, request and response) | session read / write |
| Dashed arrow | A return path | tool result |

Numbering: Level 1 processes are 1.0, 2.0 and so on. Level 2 processes are 2.1, 2.2 and so on, under their parent.

---

## 4. Level 0: Context Diagram

The whole platform is one process. It shows only what is outside it.

![Level 0 context diagram](assets/DFD/context.svg)

### 4.1 External entities

| Entity | Type | Role |
|---|---|---|
| Guest | Person | Chats with the Assistant through the chat widget. |
| Owner | Person | Owns the hotel. Sets branding, hotel information and specialized agents with their tools, and reviews sessions and logs. |
| SuperAdmin | Person | Runs the platform. Approves specialized agents, their tools, models and go-live, controls switches and sees security alerts. |
| HotelMate PMS APIs | System | Supplies hotel/booking-engine data, handles PMS-backed login, accepts transcript email requests, and creates hosted PayPlus sessions when configured. Guest reservation create/confirm and payment status operations are not verified. REST with JSON. |
| PayPlus | System | Hosts the payment page. The HotelMate PMS backend communicates with PayPlus and polls for payment status; the guest's card details stay on the hosted page. |
| Hotel's own APIs | System | Endpoints that a tool of a specialized agent calls (for example a spa system). The tool is a Python function that ships with the platform. |
| NVIDIA NIM | System | Hosted chat completion service called through its OpenAI-compatible API. Configuration is read from `NVIDIA_*` settings. |
| Langfuse | System | Receives traces for observability. |

### 4.2 Context data flows

| From | To | Data |
|---|---|---|
| Guest | Platform | Guest message |
| Platform | Guest | Status events while the run works, then the reply, as an SSE stream (ADR-028) |
| Owner | Platform | Settings change, hotel information, review request |
| Platform | Owner | Confirmation, sessions and logs |
| SuperAdmin | Platform | Approvals, switches, go-live sign-off |
| Platform | SuperAdmin | Alerts, results |
| Platform | PMS APIs | REST requests for hotel data and hosted PayPlus session creation. Reservation writes and status polling are subject to verified contracts and are not asserted as operational. |
| PMS APIs | Platform | JSON responses, including hosted PayPlus checkout URL when session creation succeeds |
| PMS APIs | PayPlus | PMS-mediated hosted checkout session request |
| PayPlus | Guest browser | Hosted checkout interaction; completion is not treated as confirmed by this platform without an authoritative verified status contract |
| Platform | Hotel's own APIs | Tool requests |
| Hotel's own APIs | Platform | Tool responses |
| Platform | NVIDIA NIM | Chat prompts and tool descriptions |
| NVIDIA NIM | Platform | Model replies and tool calls |
| Platform | Langfuse | Traces of agent runs, LLM calls and tool calls |
| Platform | PMS APIs | Transcript email request (route available) |
| PMS APIs | Platform | Email API response |

---

## 5. Level 1: Main Processes

### 5.1 Guest path

![Level 1 guest path](assets/DFD/level1-guest.svg)

Results, refusals and stop signals return to the agent along the dashed path. The final reply returns to the guest along the same path in reverse, after the reply check in 3.0.

### 5.2 Admin path

![Level 1 admin path](assets/DFD/level1-admin.svg)

Specialized agents with the status `live` are loaded from the Config Store by the Coordinator process when it starts and again at the start of each run (see 6.1).

### 5.3 Transcript email, data requests and retention

![Level 1 transcript email, data requests and retention](assets/DFD/level1-support.svg)

### 5.4 Process descriptions

| ID | Process | What it does | Layer |
|---|---|---|---|
| 1.0 | Secure guest request | Checks the token or widget key, takes the hotel from the system (never from guest text), checks the website origin and request rate, and applies the rule-based injection filter. Passes on only a verified turn. | 2 |
| 2.0 | Run Coordinator and tools | Starts or reuses a per-chat Coordinator process. The Coordinator runs the bounded ReAct loop and calls built-in tools from a catalog of seven agents; specialized agent definitions are loaded from MongoDB and their Python tool modules from disk. Tools return observations to the Coordinator, which writes the guest-facing reply. No independent Welcome agent or agent-to-agent runtime is present. | 3 |
| 3.0 | Govern tool calls and replies | Allows or denies every delegation, tool call and state write, validates inputs and preconditions, cleans tool results, limits steps and checks the final reply. | 4 |
| 4.0 | Run tools and fetch data | Runs built-in and eligible specialized tools. Searches ChromaDB, uses Ollama for embeddings, reads PMS data, and can request a hosted PayPlus session through the PMS. Reservation writes and payment status polling are not considered available until their contracts are verified and the status reader is configured. | 5, 6 |
| 5.0 | Secure admin access | Checks the HotelMate PMS access token (the PMS login, with its extra check, issues it), reads the hotel and role from it, and enforces session timeout and role-based access before any change or review (ADR-030). | 2 |
| 6.0 | Manage platform settings | Validates, tests, approves and saves changes, and writes an audit record. Covers hotel information (and its indexing), widget settings, specialized agents and their tools, the API settings of the default agents' PMS tools (SuperAdmin only), and the AI test set. Other settings are listed in open point 25. | 3 |
| 7.0 | Send transcript email | Accepts a transcript request, masks sensitive patterns, writes a text transcript under the backend data directory, and calls the PMS email API. Consent and end-of-chat sending are not established by the route. | 3 |
| 8.0 | Review sessions and audit logs | Control-panel routes support session listing/detail and frontend review; MongoDB has audit and guardrail records. Langfuse replay, payment recovery case review, role-based PII masking, and data-request queues are target behavior unless separately implemented. | 3 |
| 9.0 | Handle data requests and retention | Target process only. Current routes include session deletion, but scheduled retention, verified identity workflow, export, and full erasure of associated files/traces are not established. | 3 |

---

## 6. Level 2: Process Details

> **Target-only diagrams and legacy detail:** The attached SVGs and detailed target-flow sections were authored for the broader design. They are not evidence that every depicted booking, payment-polling, retention, authorization, or recovery flow is active. Follow the relevant ADRs and the constraints in section 12.1 when they differ.

### 6.1 Process 2.0: Run Coordinator and agents

![Level 2 process 2.0 run Coordinator and agents](assets/DFD/level2-conversation.svg)

| ID | Process | What it does |
|---|---|---|
| 2.1 | Start or resume the Coordinator process | **First message of a chat:** creates the `chat_sessions` document (session ID, hotel ID from 1.0, start time, `coordinator_status` = `starting`) and the `agent_states` document (empty `shared`, `version` 1). Allocates an operating-system process for the chat and records its `coordinator_pid` and `coordinator_status` = `running`. Inside the process it builds the Coordinator agent from the codebase (name, instructions, tools), loads the live specialized agents of the hotel from the Config Store, and builds the agent catalog (FR-309). **Every later message:** finds the chat by `{ hotel_id, session_id }` and hands the turn to the same process. If the process is gone (idle stop, restart or failure) it starts a new one and reloads the messages from the chat session. Either way it sets `last_active_at`, appends the guest message and, at the start of each run, reads the live specialized agents again and rebuilds the catalog if they changed. Apart from the state tools, only 2.1 reads the stores for a run. |
| 2.2 | Coordinator agent | Entry point for every guest message and the only agent that talks to the guest. Greets, understands the request, asks one clarifying question if needed and declines off-topic requests. For anything else it reads the shared state and the agent catalog (the agent descriptions and the descriptions of their tools, which show what data each agent can get) and either answers simply or calls the agent tool of the default agent or specialized agent that fits (2.3, 2.4, 2.7 to 2.12). It works as a ReAct loop: reason, act, read the output, reason again. It may call another agent, and it writes the final answer for the turn. No routing rule or classifier is involved. |
| 2.3 | Hotel information agent | Default agent. Answers from approved hotel information and returns the answer to the Coordinator. If it has no answer it says so in its output, and the Coordinator follows AI-08: ask, offer related information, then show contact details. |
| 2.4 | Booking agent | Default agent. Suggests alternatives and room combinations, builds the booking summary, requests guest details through the chat form, records exact confirmation and requests a tentative reservation through the PMS (ADR-029). This write is enabled only after the PMS guest-reservation contract is verified under ADR-035; the currently mapped booking-feed operation is not yet verified for this use. It asks for residency and, when foreign, country. Returns each result to the Coordinator. When packages fit or payment is needed, it reports that; the Coordinator calls Upselling or Payment. |
| 2.6 | Finish run | Takes the checked reply from 3.5, appends the final answer to `messages[]` of the chat session, sets `coordinator_status` = `idle` and `last_active_at`, sends the run's traces to Langfuse and returns the reply to the guest on the SSE stream, only after the reply check (ADR-028). If the process fails before the final answer, `coordinator_status` becomes `failed` and the guest gets the contact message. State changes that were already saved stay saved (see Shared state). |
| 2.7 | Availability check agent | Default agent. Finds free room types for the dates, guests and number of rooms. If details are missing it returns which ones (FR-11), and the Coordinator asks the guest. It never passes the guest on: when the next need belongs to another agent (for example a rate plan, or alternatives when nothing is free), it returns its output and the Coordinator decides. |
| 2.8 | Rate plan selection agent | Default agent. Gets the valid rate plans for the chosen room and stay (picked in code, technical rule 6) and returns each with its total, taxes, fees and cancellation terms, so the Coordinator can help the guest choose one. If the rate rules need residency or children's ages it returns that need (FR-256). It never passes the guest on. |
| 2.9 | Meal plan selection agent | Default agent. Returns the valid meal plans for the chosen room and rate plan, each with its total, so the Coordinator can ask the guest to choose, one question at a time (FR-250). Uses a meal plan the guest has already named. It never passes the guest on. |
| 2.10 | Payment agent | Built-in agent that can request a hosted PayPlus URL through the PMS. It does not establish payment success or booking completion. The separate polling service starts only with a verified status reader. |
| 2.11 | Specialized agents | Specialized agent metadata is read from MongoDB; tool modules are loaded from the backend filesystem. The Coordinator can expose eligible specialized tools at runtime. The current code does not establish a separate nested ReAct agent process. |
| 2.12 | Upselling agent | Default agent, split from the Booking agent. Returns the hotel's packages that fit the stay while the guest is booking. The Coordinator offers them lightly, with no repeat after a "no" (FR-84 to FR-89), and lets the guest add or remove them before confirming (FR-87, FR-90). |

The newer agents are numbered 2.7 to 2.12 so that 2.6 (Finish run) keeps its number. Number 2.5 (the former Reasoning service) is no longer used and is not reused. 2.11 stands for all of the hotel's specialized agents.

**The three patterns in one run.** One guest message starts one run inside the chat's Coordinator process. The Coordinator works in ReAct decision steps (reason, act, observe), and every agent it calls works in its own short ReAct tool cycle inside the step that called it:

1. **Decide.** The Coordinator reads the guest's message, the recent chat, the shared state, the agent catalog and the agent outputs so far, and decides the next move: ask one clarifying question, decline, answer simply, call one agent, or write the final answer. It records a short written reason with the decision (FR-205). The model's raw internal reasoning is not stored.
2. **Delegate.** To call an agent the Coordinator calls that agent's agent tool with a **task brief**: the task, the details the agent needs and the permissions given (FR-206). Calls are made one at a time, in order. A call is a request, not a tool run: 3.1 checks it and 3.4 counts the step. A default agent is created from the codebase the first time it is called in the chat.
3. **Work.** The agent reasons about its task, chooses one of its own tools, and asks for it. 3.1 and 3.2 allow or deny the call. If it is approved, 4.0 runs it and the cleaned result (3.3) goes back to the agent, which reasons again. The agent may also read the shared state or ask to update a field it owns. If a call is denied, the agent receives a refusal with the reason. The agent never runs a tool itself.
4. **Return the output.** When the agent has what the task needs, or cannot do it, it returns an **agent output** to the Coordinator. The output holds the findings, any need for more guest details, and any item the chat should show (options, summary, form, payment page). It passes through 3.3 and reaches the Coordinator as data, never as instructions (FR-192).
5. **Repeat or finish.** The Coordinator may call another agent, or the same one again, or write the final answer. The run ends with the final answer, or when a limit stops it.

**One voice.** Only the Coordinator writes to the guest. An agent never replies to the guest and never calls another agent. An agent that is asked for something outside its job returns an output that says so, and the Coordinator decides what to do next. If no agent fits, the Coordinator asks one clarifying question or declines. Items an agent returns for the chat (the booking summary with its Confirm button, the guest details form, the payment page) are placed in the reply unchanged, and prices and facts in the Coordinator's wording are still checked by 3.5 against the run's tool results. The Coordinator process is also the only writer of the chat messages.

**Reply language (ADR-031).** The Coordinator always answers in the language of the guest's latest message, whatever the hotel's default language. It saves that language in `shared.language`. The Search hotel information tool looks in the index partition of that language and falls back to the hotel's default language (FR-132). Fixed texts (the contact message, the safe fallback reply, status labels) exist for each supported language. The initial languages are English, Sinhala and Tamil.

**Handoffs.** In this design a handoff is never a direct transfer between agents. When one agent's result is needed by the next (for example the chosen room, which the Rate plan selection agent needs), the first agent saves it in the shared state or returns it in its output, and the Coordinator calls the next agent. The next agent reads the facts from the shared state. Meal plans and rate plans depend on each other, so when the guest changes one the Coordinator calls the other agent again. Section 6.5 lists the inputs, outputs and handoff data of every default agent.

**Plan, then execute (proposed, ADR-033).** For a request that needs several agents, such as a booking, the Coordinator first writes a short plan (the agents it expects to call, in order) in the same model call as its first decision. It then carries the plan out with ReAct steps and changes it when an output or the guest's answer changes the facts. The plan is recorded in the run trace with the written reason. It is not stored in the shared state and gives no permission: governance (3.1 to 3.4) and the booking order (9.4) apply to every call as before. The plan is written by the model from the agent catalog, so it is not a routing table.

**The agent catalog and choosing by description.** No code decides which agent gets a task: there is no routing table, keyword list, classifier or fixed order. Each agent has a name, a description, instructions and tools, and each tool has a name and a description. The catalog is built in 2.1 when the process starts, from two sources: the seven default agents (from the codebase) and the live specialized agents of the hotel (from the `agents` collection, where the Owner's description is read by the Coordinator to choose which agent to call). It holds, for each agent, its name and description and the name and description of each of its tools. Each agent's description says what kind of problem the agent solves. A tool's description says which inputs the tool takes and what data it can return, so the Coordinator can see, for example, that only the Availability check agent can get free room types and only the Rate plan selection agent can get valid rate plans. 3.1 only checks that the sender is the Coordinator and that the target is a default agent or a live specialized agent in the catalog for this hotel (FR-310). The catalog is part of the Coordinator process, not a separate store. At the start of every run 2.1 reads the live specialized agents again, so a specialized agent that was switched on or off is used at the next message (NFR-50).

**Delegation.** Delegation passes one task to one agent and control comes back to the Coordinator with the output. In the framework it is a call to that agent's agent tool. It is the Coordinator's own choice, made from the catalog. Examples: a guest who gives dates and guests is served by calling Availability check, and once the guest has chosen a room the Coordinator calls Rate plan selection; a guest ready to pay is served by calling Payment; a guest who asks for the hotel's spa treatments may be served by a specialized agent whose description says so. These are examples of what the Coordinator may choose, not a fixed order. When the guest has already given the details for several steps (for example a room already named), the Coordinator may call several agents in one turn. Otherwise it stops and asks the guest. There is no fixed order, except for the money and booking steps, which governance enforces (9.4, 9.10). The reason for each call is written to the run trace in Langfuse (FR-206). The number of calls per turn is limited (rule 9 in 9.3).

**Specialized agent call.** A specialized agent is called exactly like a default agent, but with tighter limits. 3.1 allows the call only if the agent belongs to this hotel and has the status `live`, and allows each of its tool calls only if the tool is listed in the agent's own document with `approval_status` = `approved` (FR-297, FR-289). Its tools are Python functions found through `function_location`, so they can only be code that ships with the platform. It can never get a booking or payment tool, and it cannot call another agent or write the shared state (FR-294). Its output returns through 3.3 as data, never as instructions (FR-192). The steps, time and cost of a specialized agent count toward the run limits. The trace records the call, the task, the output and the agent name and tool approval status (FR-206, FR-224).

**Coordinator process.** A chat is one session, and a session has one Coordinator process. When the first message of a chat passes 1.0, 2.1:
1. creates the chat session (a UUID `session_id`) and the shared state document;
2. allocates an operating-system process and records `coordinator_pid` and `coordinator_status`;
3. in the process, creates the **Coordinator agent** from the codebase with its name, instructions (the locked rules plus its job rules) and tools: the agent tools and the state tools;
4. loads the live specialized agents of the hotel from the Config Store and builds the agent catalog;
5. hands the verified turn to the Coordinator, which creates a default agent from the codebase only when it first needs it. Each default agent has its name, instructions and tools (its own tools and the state tools it may use).

The process is started with the hotel ID and session ID set by the system. It serves one chat and one hotel only, so one guest's state and agents can never be reached from another chat. Each guest message is one run inside it. One run works at a time: a message that arrives during a run waits in the process until it ends. The process keeps the chat history in memory. When a run ends `coordinator_status` becomes `idle`. A cleanup job uses the index `{ hotel_id, coordinator_status, last_active_at }` to find processes that have been idle longer than the idle timeout (FR-08) or that have failed. It stops them, clears `coordinator_pid` and sets `coordinator_status` to `stopped` or `failed`. A stopped chat is not lost: the messages are in the chat session and the shared state is in `agent_states`, so the next message starts a new process that reloads them and carries on. `coordinator_pid` is valid only on the server that started the process. If the backend runs on more than one server, a `coordinator_host` field is added next to it (Database Design, 3.3).

![Session process isolation](assets/DFD/process-isolation.svg)

**Shared state.** The shared state is one document for the chat, in the `agent_states` collection (Database Design, 3.4). It has two parts:

| Part | Fields | Written by |
|---|---|---|
| `shared` (what the guest has chosen so far) | `check_in`, `check_out`, `adults`, `children` | Coordinator, Availability check agent |
| | `room_type` | Availability check agent, Booking agent |
| | `rate_plan_id` | Rate plan selection agent |
| | `meal_plan` | Meal plan selection agent |
| | `language` | Coordinator. The language of the guest's latest message (ADR-031) |
| | `residency`, `country` | Rate plan selection agent, Booking agent. `residency` is `local` or `foreign`. `country` is set for a foreign guest (ADR-029) |
| | `guest_name`, `guest_email` | The guest details form tool (a system tool), from the chat form. Never typed by the model (open point 21) |
| `booking_flow` (money and booking steps) | `step` (`summary_shown`, `confirmed`, `rechecked`, `tentative_booked`, `paid`, `booked`), `quote_amount`, `quote_expires_at`, `confirmed_at`, `payment_status`, `payment_ref`, `idempotency_key`, `pms_booking_id`, `recovery_status` | System tools (show booking summary, record confirmation, send payment link, create booking) and the background payment job only. Never an agent's own decision |
| Control fields | `version`, `updated_by`, `updated_at` | Every write |

Every field can be null until it is known. The state holds facts only. It never holds card data, raw tool results or model reasoning (FR-199). `guest_name` and `guest_email` are personal data: the model sees placeholders for them, and they follow the same retention and data-request rules as the chat (FR-317).

**How agents use it.**
- **Read.** Any agent of the chat may read the whole document through the read state tool, at the start of its task and before asking the guest for something that may already be known. Governance (3.0) reads it to check tool calls and replies. The state is put into prompts as data, never as instructions (FR-192).
- **Update.** An agent changes `shared` only by calling the update state tool with the field, the new value, a short reason and the `version` it read. 3.1 checks that the agent owns the field. 3.2 checks the value: the right type and, for `room_type`, `meal_plan` and `rate_plan_id`, that a tool returned that value in this chat, so an agent cannot select a room or plan that no tool returned. A change to the stay (`check_in`, `check_out`, `adults`, `children`) also sets `room_type`, `meal_plan` and `rate_plan_id` to null, so the guest must choose again (FR-13, FR-28). A denied update returns a refusal, like a denied tool call.
- **Safe updates.** 4.0 applies an approved update only if the stored `version` is still the one the agent read, and raises it by 1. If the version is different, the write is refused, and the agent reads the document again before trying once more. Fields are changed one by one (for example `shared.meal_plan`), never by replacing the whole `shared` object.
- **Saved at once.** An approved update is written to `agent_states` immediately, so the next agent, or the next process after a restart, sees it. Because the write does not wait for the end of the run, a run that stops later may leave the state ahead of the last reply the guest saw. This is accepted and listed in open point 21.
- **Recorded.** Every state read, update and refusal is a step in the run trace in Langfuse, with the old value (FR-207).

**What the state changes.** An agent no longer has to find the dates or the chosen room by reading the chat history again, and the Coordinator no longer has to repeat details to each agent. Each agent starts from the same facts and the task brief can be short. The chat history is still loaded, for tone and for anything the guest said that has not yet been put into the state.

**Memory in four places.** The working memory of an agent is: the recent chat history held by the process, the shared state it reads, the task brief it received and its own tool results for that task. Nothing else carries over. A new chat starts with an empty state (AI-07).

| Memory | Held in | Seen by agents? |
|---|---|---|
| What was said | `chat_sessions.messages` | Yes, a recent window |
| What the guest has chosen | `agent_states.shared` | Yes, through the state tools |
| Money and booking steps | `agent_states.booking_flow` | Read only. Written by system tools and the payment job |
| What each run did | Traces in Langfuse | No |

**What the system records in code (not an agent's decision).** Money and booking steps cannot rely on the model's memory or on a field that an agent can write. The system keeps them in `booking_flow`: the quote and its expiry, the guest's confirmation, the payment status and reference, the idempotency key and the booking ID. System tools write the steps in this order: `summary_shown`, `confirmed`, `rechecked`, `tentative_booked`, `paid`, `booked` (ADR-029). The booking is created first with tentative status, and the background payment job confirms it after payment, also after the chat has closed. Governance (3.2) reads `booking_flow` to decide whether a call is allowed. The platform allows **one booking per chat session**. A guest who wants another booking starts a new chat.

Every agent has the same four items (FR-291). Default agents are fixed in code. Specialized agents are the Owner's. The Coordinator and the seven default agents together are the main agents.

| Item | Coordinator and default agents (in code) | Specialized agent (in the `agents` collection) |
|---|---|---|
| Name | Fixed by the platform | Set by the Owner. Unique in the hotel (`{ hotel_id, name }`) and different from every main agent (FR-293) |
| Description | Fixed by the platform. The Coordinator reads the descriptions of the default agents to decide when to call them (FR-309) | Set by the Owner: what it does, which data its tools can get and when to use it, up to 500 characters. The Coordinator reads it to decide when to call it (FR-293, FR-296, FR-309) |
| Instructions | Fixed by the platform: locked rules plus the agent's job rules | Written by the Owner, with the locked platform rules added above (FR-217) |
| Tools | Fixed by the platform (table below), each with a tool name and a tool description. The Coordinator has the agent tools and the state tools. A default agent has its own tools and the state tools it may use. Only the API call of a PMS tool (endpoint, method, payload) can be set, by the SuperAdmin (FR-301) | One or more, embedded in the agent document. Each has `tool_name` (the Python function name), `tool_description` (required), `function_location` (module path, for example `tools.pms.check_availability`) and `approval_status` (`draft`, `tested`, `approved`). Only approved tools run (FR-294, FR-227) |
| Who can change it | Nobody in the control panel, except the SuperAdmin for the API settings of its PMS tools (FR-301). Everything else by platform release only (FR-216) | Owner or SuperAdmin, with tests and approval (FR-297) |
| Stored in | The codebase, shipped with each platform release and listed in the AI component register | `agents` collection, one hotel only. Status `draft`, `live` or `off`. Only `live` agents are loaded |
| Talks to the guest | Coordinator only. A default agent returns an output to the Coordinator | No. Returns an output to the Coordinator |
| Reuse | The Coordinator chooses agents from the catalog and calls them | One document per agent for one hotel. There is no attachment to default agents |

**Main agents and their fixed tools**

| Agent | Job | Tools it may request |
|---|---|---|
| Coordinator | Greet, understand, answer simply, decline off-topic, call agents, write the final answer | The agent tools (seven default agents and the live specialized agents), read state, update state (`check_in`, `check_out`, `adults`, `children`, `language`) |
| Hotel information (default) | Answer questions from current, approved, guest-visible information | `search_hotel_information`, read state |
| Availability check (default) | Find room types that fit the dates, occupancy and room count using current availability | `check_child_policy`, `get_available_room_types_with_rates`, `check_availability`, `confirm_availability_summary`, read state, update state (stay fields, `room_type`) |
| Rate plan selection (default) | Return only rate plans that pass the booking system's rules for the selected room and stay | `find_available_rateplans`, `check_rate_plan_availability`, `calculate_rate`, `offer_rate_plans`, `select_rate_plan`, `remove_rate_plan`, read state, update state (`rate_plan_id`, `residency`, `country`) |
| Meal plan selection (default) | Return only meal plans valid for the selected room, rate plan and stay, with totals | `find_mealplans_for_rateplans`, `offer_meal_plans`, `select_meal_plan`, `remove_meal_plan`, read state, update state (`meal_plan`) |
| Upselling (default) | Return optional packages confirmed to fit the current stay, before the final summary | `load_hotel_packages`, `validate_and_record_packages`, `offer_packages`, `select_package`, `remove_package`, read state |
| Booking (default) | Prepare a summary, collect protected guest details, record exact confirmation, recheck and create a tentative reservation | `validate_booking_handoff`, `record_booking_selection`, `record_booking_remarks`, `verify_booking_complete`, `prepare_booking_summary`, `confirm_booking_summary`, `recheck_booking`, `create_tentative_booking`, `record_guest_name`, `record_guest_email`, `record_guest_phone`, read state, update state (`room_type`, `residency`, `country`) |
| Payment (default) | Create a hosted payment link for the confirmed tentative booking; payment status is handled by the system | `check_payment_gateways`, `create_payment_link`, read state. Status polling and reservation confirmation are system/background operations, not agent tools. |

Only the Coordinator may delegate (call an agent tool), to a default agent or a live specialized agent. Every agent has the read state tool. Update state is limited to the fields the agent owns (table above): a specialized agent cannot update the state, and no agent can write `booking_flow` or `version`. A call to a tool that belongs to another agent is refused by 3.1 (FR-289), and so is a delegation from any agent other than the Coordinator. A specialized agent can use only the tools in its own document. The Booking and Payment tools, the state update tool and delegation can never be chosen for it (FR-294), so the fixed money and booking steps stay with the default agents (FR-290).

**Example catalog entries.** The wording of every default agent description and predefined tool description is fixed in the platform release, and it is what the Coordinator reads. The examples below show the kind of text; the final wording is set in the build and tested with the routing questions (FR-312).

| Agent | Example description (read by the Coordinator) |
|---|---|
| Coordinator | First contact and the only voice to the guest. Greets the guest, answers simple questions, declines off-topic requests, calls the right agents and writes the reply. |
| Hotel information | Use for questions about the hotel: facilities, policies, services, location and opening times. Answers only from approved hotel information. Not for prices or availability. |
| Availability check | Use when the guest asks which rooms are free or gives dates and guests. Finds free room types for the dates, guests and rooms. Does not quote rate plans. |
| Rate plan selection | Use when the guest has a room and wants the price options. Shows the valid rate plans for the room and stay with total, taxes, fees and cancellation terms. |
| Meal plan selection | Use when the guest wants to choose or change meals, such as breakfast or half board. Shows the valid meal plans with totals. |
| Upselling | Use while the guest is booking, to offer approved packages such as breakfast, spa or airport pickup. Offers lightly and does not repeat after a no. |
| Booking | Use when the guest wants to book, needs alternatives or room combinations, or is ready to confirm. Builds the summary, requests the guest details through the chat form, records the confirmation and creates the tentative booking. |
| Payment | Use after the system records a tentative booking and payment is due. Requests a hosted PayPlus link from the PMS and returns its HTTP response link. Payment status is handled by the background service polling the PMS; never takes card details or treats a redirect as paid. |
| Specialized agent (Owner) | Written by the Owner for one hotel, for example: "Answers questions about the hotel's spa treatments and prices from the spa system. Use when the guest asks about spa treatments." |

| Tool name | Tool description (what the agent may get or change and when it is used) |
|---|---|
| Agent tools | One tool per default agent and per live specialized agent, named and described like the agent (see the agent descriptions above). Calling it gives the task to that agent and returns its output. Used only by the Coordinator. |
| Read state | Returns the shared state document of this chat: the stay details, choices and booking steps. Use at the start of a task and before asking the guest for something that may already be known. |
| Update state | Saves one field the agent owns in the shared state (for example the stay dates or the chosen rate plan), with a short reason and the version read. Refused if the field is not the agent's, the value was not returned by a tool, or the version has changed. |
| `search_hotel_information` | Searches approved, guest-visible hotel information for the system-selected hotel and language; returns matching passages and source details. Use for hotel facts, not live price or availability. |
| `get_available_room_types_with_rates` | Returns room types that meet the supplied occupancy and have active rate plans for the dates. Use as a discovery step; it is not, by itself, a PMS inventory hold. |
| `check_availability` | Checks the selected room type for the supplied dates and guests. Reject invalid dates and occupancy. Return availability only from a live PMS result; fail closed if the result is missing or stale. |
| `check_child_policy` | Reads the hotel's child policy and reports whether child ages are required. Do not silently convert children to adults unless the approved PMS/IBE rule explicitly requires it. |
| `find_available_rateplans` / `check_rate_plan_availability` | Returns rate plans for the selected stay and checks a selected plan against PMS/IBE rules. Residency, currency, occupancy, meal selection and minimum stay must be validated by the booking rules, not chosen by the model. |
| `calculate_rate` | Calculates the selected plan's stay total and daily rates using the supplied room, dates, currency, meal plan and occupancy. Return only fields present in the validated result; do not fill missing taxes, fees or cancellation terms from memory. |
| `find_mealplans_for_rateplans` / `offer_meal_plans` | Lists meal choices for the selected rate/room context and provides the PMS-derived total. A global meal-plan catalogue is not proof of eligibility. |
| `load_hotel_packages` / `offer_packages` | Lists active hotel packages and presents only those confirmed to apply to the current dates, room and guests. The package catalogue alone does not prove availability or attachment to the reservation. |
| `prepare_booking_summary` | Builds the summary from validated room, dates, guests, rate, meal plan, packages and totals, and records the quote version and expiry. Any changed item invalidates it. |
| `confirm_booking_summary` | Records guest confirmation of the exact summary token. A changed summary requires new confirmation. |
| `recheck_booking` | Refreshes availability and pricing immediately before tentative reservation creation. The final contract must also refresh meal/package applicability and totals; stop if any part cannot be verified. |
| `create_tentative_booking` | Requests a tentative PMS reservation only after exact confirmation and recheck. Returns success only from a verified guest-reservation endpoint. The current `/api/reservation/booking-feed` mapping is unverified and must remain blocked pending ADR-035. |
| `create_payment_link` | Creates the hosted PayPlus session for the amount and reservation/order reference held in system state. It must not accept an agent-invented amount or treat a redirect as paid. |
| System payment status check | Target only. The polling service starts only with an injected verified reader; current configuration does not establish an authoritative status result. |
| Alternative suggestions / room combinations | Returns up to three alternative dates, rooms, plans or room splits only when the PMS has confirmed current capacity, availability and pricing. |
| Protected guest details tools | `record_guest_name`, `record_guest_email` and `record_guest_phone` validate form values and store them outside model prompts. The model receives placeholders, not raw contact details. |
| Specialized agent tool | A Python function that ships with the platform, chosen by the Owner for one specialized agent. Its description is required and says what the tool does, which data it returns and when to use it. |

### 6.5 Default agents: inputs, outputs and handoffs

![Level 3 default agents](assets/DFD/level3-agents.svg)

Each default agent has one job. The table gives what the agent needs, what it returns to the Coordinator and which shared state fields it writes. The inputs come from the task brief and from the shared state, so the Coordinator does not repeat details to each agent.

| Agent | Solves | Inputs | Output to the Coordinator | Writes in the shared state | Handoff data to the next agent |
|---|---|---|---|---|---|
| Hotel information | Questions about the hotel (policies, facilities, times, location) | The question, the hotel and language (from the system and `shared.language`) | An answer from approved hotel information, or "no answer" (AI-08) | None | None |
| Availability check | Which rooms fit and are free | `check_in`, `check_out`, `adults`, `children`, `room_count`, optional child ages when policy requires them, and an optional requested room type | Missing/invalid fields or a current availability result for each suitable room type; include prices only when supplied by a current rate result | `room_type` and validated stay fields | Selected room type and stay criteria |
| Rate plan selection | Which rates apply to the selected room and stay | Stay, `room_type`, party/room count, currency, meal selection where relevant, and `residency`/country/child ages only when booking rules require them | Eligible rate plan IDs and PMS-derived totals/terms, or a no-eligible-plan reason; preserve source and quote time | `rate_plan_id`, `residency`, `country` | Validated rate plan ID and quote reference |
| Meal plan selection | Which meals may be selected for the room and rate | Stay, `room_type`, `rate_plan_id`, occupancy and currency | Eligible meal plan IDs and recalculated totals from PMS/IBE rules | `meal_plan` | Selected meal plan and refreshed quote reference |
| Upselling | Which optional packages fit before final confirmation | System hotel and current stay, room, guests, rate/meal choices and currency; existing selections/declines | Eligible packages with contents, price, currency and tax status only when the PMS confirms applicability; guest selections or decline | Package selection is kept in booking context and included in the next summary | Selected package IDs and refreshed quote inputs for Booking |
| Booking | Making the reservation | Name, email, phone, local or foreign and, for a foreign guest, the country. Room, rate plan, meal plan and packages from the shared state | A booking with tentative status (ADR-029), or the reason it cannot be made | `room_type`, `residency`, `country`. The booking steps go to `booking_flow` through system tools | `tentative_booked` for Payment |
| Payment | Creating the hosted payment session after the tentative reservation | The tentative booking (from `booking_flow`) | The PayPlus hosted link from the PMS HTTP response, or a message that no payment method is available. Payment status is polled from the PMS by the background system. | None. `booking_flow` is written by system tools and the background job | Payment result to the background job, which confirms the booking |

The order in the last column is an example of how facts travel, not a fixed flow. The Coordinator may call any agent when the guest's request needs it. Only the money and booking order is fixed (9.10). Packages are offered before the final summary when the guest is booking; adding or removing a package invalidates the previous quote and confirmation. No worker may claim an unverified API result as a completed operation.

**Locked instructions for the seven default agents.** These rules supplement the agent descriptions and are enforced by tools and governance where possible; they are not substitutes for those checks.

| Agent | Instructions and hard limits |
|---|---|
| Hotel information | Use only approved, current, guest-visible information for the system-selected hotel. Do not answer price, availability or booking status from stored text. Return “not found” and the safe contact path when evidence is missing. |
| Availability check | Validate dates, party size and room count; ask for child ages only when policy requires them. Use live inventory data and state its timestamp/expiry. Never claim an inventory hold unless the PMS confirms one. |
| Rate plan selection | Offer only plans valid for the selected room and stay under PMS/IBE rules, including required currency, residency, occupancy, meal choice and minimum stay. Never guess missing eligibility data or derive a price from memory. |
| Meal plan selection | Offer only meal plans valid for the selected room, rate and stay. Recalculate the total after a choice or change; do not treat a catalogue entry as a valid booking option. |
| Upselling | Offer applicable packages before the final summary, lightly and once. A decline is respected. Package add/remove invalidates quote and confirmation; claim attachment only after the PMS confirms it. |
| Booking | Collect personal details through the protected form. Show one complete summary and wait for a clear confirmation of that exact summary. Recheck room, rate, meal, package and total; any change requires a new summary and confirmation. Use a tenant-bound idempotency key. Create only through the verified guest-reservation contract in ADR-035. |
| Payment | Use a hosted payment page and the exact amount/order from system state. Never request card details or treat a browser redirect as proof of payment. The background system verifies status and confirms the tentative reservation; the agent cannot write payment or booking state. |

**Hotel information agent.** It uses a RAG pipeline. The search tool first filters by metadata (`hotel_id` and `language`, set by the system), then looks for matches. A hybrid search (meaning plus exact words) is proposed in ADR-032 (open point 28).

**Tool descriptions.** Every tool description says which inputs the tool takes and which output it returns, because the agents and the Coordinator choose by reading them (FR-291).

**Swagger mapping status (reviewed 26 November 2026).** The descriptions above specify the intended agent capability. The following mappings are candidates only where the Swagger contract supplies compatible inputs and outputs. A proposed tool must not be enabled for a live guest action until its adapter has validated the full contract, tenant binding, authorization, errors and result fields.

| Agent/tool capability | Swagger operation(s) | What the contract establishes | Gap or use boundary |
|---|---|---|---|
| Availability — check room-type availability | `GET /api/roomtype/available-rooms` | `hotelId`, `hotelRoomTypeId`, `checkInDate`, `checkOutDate` query fields | Checks a supplied room type; it does not show party size, child ages, room count or an all-room-type search contract. Map only after verifying its response schema and occupancy rules. |
| Availability — check a physical room | `GET /api/roomtype/check-room-availability` | `hotelId`, `roomId`, dates; `RoomAvailabilityCheckDto` response | Physical room check, not proof of guest-facing room-type search or room assignment. |
| Availability — IBE search | `GET /api/ibe/room-type-availability`; `GET /api/ibe/full-house-availability` | Both expose `hotelId` in Swagger | Dates, occupancy and response fields needed for a quote are not established in this snapshot. Do not use as a complete booking quote without a confirmed contract. |
| Rate plan — list plans | `GET /api/hotelrateplans/availability/{hotelId}` | Hotel, date range, rate code, search and currency inputs; `HotelRateDto` response | The schema does not show room type, meal plan, occupancy, residency or minimum-stay inputs for complete eligibility. Validate the code-side filtering and PMS rules before presenting options. |
| Rate plan — calculate selected rate | `GET /api/hotelrateplans/calculate-rate` | Hotel, rate plan, currency, meal plan, room type, dates and pax count inputs; `RateCalculationResponseDto` response | Candidate for totals; response fields and business semantics must be checked for taxes, fees, cancellation terms and exact occupancy. |
| Meal plans — list/configure | `GET /api/mealplan`; `GET /api/hotelmealallocation/by-hotel/{hotelId}` | Meal catalogue and hotel allocation operations | The specification does not establish eligibility or total for a selected room, rate and stay. Do not treat catalogue presence as guest eligibility. |
| Upselling — list packages | `GET /api/package` | Hotel and package type filters; package records include fields such as description, price, currency and minimum stay | Does not establish date/room/guest availability, a quote, or attaching a selected package to a guest reservation. Admin package write operations are not guest tools. |
| Booking — create tentative guest reservation | `POST /api/reservation/booking-feed` | Accepts `BookingRevisionDto`; summary says it processes a channel-manager booking revision | Current backend code uses this path for tentative create and later confirmation, but Swagger does not establish either guest-booking use. Treat the code path as unverified and block it until the PMS confirms the semantics or supplies a guest reservation contract. |
| Payment — create hosted session | `POST /api/payplus/payment-session` | Accepts `CreatePaymentSessionRequest` with hotel, currency, amount, order ID, description, redirect URL and customer info. Per project clarification, the PMS returns the PayPlus link in the HTTP response. | Swagger does not document the response schema. Add the link field, expiry/error behavior and order/quote binding to the PMS contract. |
| Payment — poll status | Conditional background service | A reader can be injected to check status; no default verified status mapping is active. | Confirm an authoritative payment-status field and semantics before enabling polling. |

Accordingly, ADR-029 remains the intended transaction order (confirmed summary → recheck → tentative reservation → payment → system confirmation), but its PMS write and confirmation operations are an integration gate, not a capability proven by this Swagger snapshot. A tool returns a hard failure and the guest receives the safe contact path when a required contract is unavailable; the agent must not substitute a similarly named operation.

**Implementation mismatches found during this review.** The rate-selection tools can substitute a fixed `100.0` when a PMS rate field is missing; this violates the rule that every price comes from the PMS and must be removed before a quote can be shown. The booking tools and payment background service use `/api/reservation/booking-feed` for tentative create/confirmation, while Swagger describes it as channel-manager revision processing. The payment poller reads `status` or `paymentStatus` from `GET /api/reservation/{id}`, but those fields are absent from the documented `ReservationResponseDto`. These are release blockers until the tools use verified contracts and refuse unsupported or incomplete results.

### 6.2 Process 3.0: Govern tool calls and replies

![Level 2 process 3.0 govern tool calls and replies](assets/DFD/level2-governance.svg)

| ID | Check | What it does | SRS |
|---|---|---|---|
| 3.1 | Check permission | Allows only approved actions for this hotel, this agent and this chat. A delegation is allowed only from the Coordinator to an agent that is in the catalog for this hotel: a default agent or a specialized agent with status `live`. No other agent may delegate or call another agent. A tool call is allowed only if the tool belongs to the calling agent. A specialized agent's tool must also have `approval_status` = `approved` and may not be a booking, payment or state-update tool. A state update is allowed only for a field the calling agent owns, and never for `booking_flow`. | FR-109, FR-191, FR-239, FR-241, FR-289, FR-296, FR-297, FR-310 |
| 3.2 | Validate inputs and preconditions | Checks tool input types and business preconditions. Booking/payment preconditions exist in code, but PMS reservation writes and status confirmation remain blocked by ADR-035 until their contracts are verified. State changes are checked for field ownership and type. | FR-111, FR-93, FR-247, FR-248, FR-97, FR-232, FR-238 |
| 3.3 | Sanitise result | Treats the tool result and the agent output as data, never as instructions. Keeps only the fields the tool is allowed to return and masks personal data. | FR-192, FR-199, FR-236 |
| 3.4 | Enforce run limits | Counts steps, delegations, time, repeated calls and cost for each step. Stops the run safely and tells the guest when a limit is reached. | FR-209, FR-201, FR-235, NFR-38 |
| 3.5 | Check reply | Checks the final answer before it is sent: card data, other guests' data, internal hotel information, system instructions, unapproved claims, and prices and facts against the run's tool results. Replaces a bad reply with a safe fallback. | FR-193, AI-02, AI-03, AI-11 |

- A denied call never reaches a tool. The agent receives a refusal instead and may try another approach within the limits.
- Every check writes its decision (allowed, changed or blocked, with the reason) to the run trace in Langfuse (FR-168). The Audit Store keeps only admin and system actions (open point 6).
- All checks are rules and exact comparisons. No classification model is used.
- The version check of a state write is made by 4.0 at the moment of the write, because it must compare with the stored document.

### 6.3 Process 4.0: Run tools and fetch data

![Level 2 process 4.0 run tools and fetch data](assets/DFD/level2-tools.svg)

- Predefined tools cover hotel information, availability, rates, meal plans, packages, booking and payment. Every tool of the default agents and of the specialized agents is a Python function that ships with the platform.
- The read state and update state tools work on the `agent_states` document of the chat in the Chat Session Store. They go through 3.1 and 3.2 like any tool call. 4.0 applies an approved update with a version check: the update runs only if the stored `version` is still the one the agent read, and then raises it by 1.
- The system tools that write `booking_flow` (show booking summary, record confirmation, send payment link, create booking) are run by 4.0 after governance approves them. The background payment job writes the payment result.
- Hotel information search reads the Hotel Policy Index (approved, non-internal items only, FR-107, FR-113). Rooms, rates, packages and booking go to the PMS APIs.
- The rates and meal plans tools pick the valid rate plans and meal plans in code using the HotelMate IBE logic (see technical rule 6). Suggestion tools find alternatives and room combinations from PMS data (see section 9.10).
- A specialized agent's tools are chosen by the Owner from the platform's tools and belong to one agent of one hotel. A tool that calls the hotel's own API uses HTTPS only, with address checks, time and size limits, and secrets from the secrets vault.
- The booking tool receives the guest's name, email and phone directly from the chat form (FR-94). The model sees only placeholders for them (FR-199).
- The booking tool marks each PMS booking with its source (AI Assistant) and the chat reference, and passes arrival time and special requests as notes, where the PMS allows it (FR-257, FR-260).

### 6.4 Process 6.0: Manage platform settings

![Level 2 process 6.0 manage platform settings](assets/DFD/level2-admin.svg)

The control panel service manages these kinds of settings:

| Setting | Contents | SRS |
|---|---|---|
| Hotel information | `hotel_information`: name, language, version number, status (`draft`, `approved`, `retired`), internal flag, review date, the uploaded file (name, type, size, hash) and the indexing state | FR-18 to FR-22, FR-107, FR-113, FR-132 |
| Widget settings | `chatwidget_config`: logo URL, theme (twenty-one reusable colors, merged over the platform default) and suggestion chips (text, order, active) | FR-57 to FR-70, FR-72 to FR-74 |
| Specialized agents | `agents`: name, description, instructions, status (`draft`, `live`, `off`) and tools (name, description, function location, approval status). The Coordinator and the seven default agents are shown read-only from the code | FR-215 to FR-226, FR-291 to FR-299 |
| Default agent tool API settings | For each default agent tool that calls the PMS: endpoint, HTTP method, payload format, input fields, response fields (SuperAdmin only, per hotel). No collection in the Database Design yet (open point 25) | FR-301 to FR-308 |
| Users and roles | Not a platform setting. Users, roles and sign-in are managed in the HotelMate PMS. The platform reads `hotel_id` and the role from the PMS token (ADR-030, open point 27) | FR-277 to FR-279 |
| AI test set | Shared questions (SuperAdmin), hotel questions (Owner), expected answers and sources, test reports. No collection in the Database Design yet (open point 25) | FR-282 to FR-284 |
| Other settings | Languages, switches and policies (package offers, idle timeout, retention period, transcript email at chat end, price quote validity, payment mode, payment polling grace period, run limits), hotel onboarding (PMS connection, allowed widget domains, payment provider account, email sending address, time zone and currency, contact details and booking link). No collection in the Database Design yet (open point 25) | FR-08, FR-92, FR-129, FR-138, FR-141, FR-247, FR-265, FR-266, FR-271, FR-272 to FR-276, NFR-35 |

How a change moves through 6.0:
1. **6.1 Validate.** Blocks secrets in specialized agent instructions, refuses non-HTTPS or private addresses, enforces length limits and flags personal data or text that tries to switch off guardrails. Hotel information from an uploaded file is treated as data and checked for personal data and secrets (FR-192, FR-214). An uploaded file must be an allowed type (`pdf`, `docx`, `txt` or `csv`), within the size limit and free of malware (FR-268). A rejected file is logged and no document is approved from it.
2. **6.2 Test the draft.** Runs the draft in a test chat and against the hotel's test set (AI-14, AI-15). Test calls make no real bookings and use no real guest data. A change that fails an AI-15 rule is blocked.
3. **6.3 Approve and publish.** Risky actions ask the Owner to confirm again. A tool of a specialized agent moves from `draft` to `tested` to `approved`. A new specialized agent, a new or changed tool, a new model and a go-live need SuperAdmin approval. A change to only a specialized agent's description or instructions needs the test set and the Owner's confirmation (FR-239, FR-297, FR-183, FR-180).
4. **6.4 Save and publish.** Saves the document in the Config Store. For hotel information it sets `status` = `approved` and `indexing.status` = `queued`, and the indexing job then runs (see below). A change of `status` takes effect in live chats within 1 minute (NFR-50).
5. **6.5 Write audit record.** Writes an `audit_logs` record: hotel, what was done, who (email and IP address) and when. Secrets are recorded only as "changed".

**Hotel information indexing (part of 6.4).** The Owner uploads a file in the control panel (6.0). The backend saves it to file storage and creates a `hotel_information` document with `status` = `draft` and `indexing.status` = `not_indexed`. After validation and test, the Owner approves it. The indexing job takes the queued source, sets `indexing.status` = `indexing`, splits the text into chunks, creates the embeddings and writes the chunks to `hotel_policy_index` with `hotel_id`, `language` and `source_id`. It then sets `indexing.status` = `indexed`, with `chunk_count` and `indexed_at`. If an earlier approved version exists for the same hotel, name and language, the job deletes that version's chunks only after the new chunks are in place, then sets the old version to `retired`, so guests are never left without an answer. Retiring a source deletes its chunks. If the job fails, `indexing.status` = `failed`, the old version stays live and the Owner sees the error. A rollback approves the older version again and runs the same steps. A source is live for guests only when `status` = `approved`, `is_internal` = false and `indexing.status` = `indexed`. The `hotel_id` always comes from the login token, never from the uploaded file or its text (Database Design, 3.7).

Onboarding changes (the PMS connection, the payment account) also run "Test connection" checks in 6.2. These use no real guest data and make no real payment or booking. A failed check blocks go-live (FR-274). The SuperAdmin approves a hotel's activation in 6.3 (FR-272).

---

## 7. Data Dictionary

### 7.1 Data flows

| Flow | From | To | Content |
|---|---|---|---|
| Guest message | Guest | 1.0 | What the guest typed or tapped |
| Verified turn | 1.0 | 2.0 (2.1) | Guest message that passed token, hotel, origin, rate and injection checks, with the hotel ID set by the system |
| Chat start | 2.1 | Chat Session Store | A new `chat_sessions` document (session ID, hotel ID, start time, `coordinator_status` = `starting`) and a new `agent_states` document (empty `shared`, `version` 1) |
| Process status | 2.1, 2.6, cleanup job | Chat Session Store | `coordinator_pid`, `coordinator_status` and `last_active_at` of the chat |
| History load | Chat Session Store | 2.1 | The messages of this chat, loaded when a process is started again after a stop or a failure |
| Settings load | Config Store | 2.1 | The live specialized agents of the hotel with their tools, read when the process starts and at the start of each run |
| Run context | 2.1 | 2.2 | Run ID, recent messages, instructions, allowed tools, agent catalog |
| Agent catalog | 2.1 | Coordinator (2.2) | For each default agent and each live specialized agent: name, description, and the name and description of each of its tools. Built when the Coordinator process starts and checked at the start of each run (FR-309) |
| Delegation | Coordinator (2.2) | Default agent (2.3, 2.4, 2.7 to 2.10, 2.12) or specialized agent (2.11), through 3.1 | Task brief: task, details the agent needs, permissions given. The agent is chosen by the Coordinator from the catalog |
| Agent output | Default agent (2.3, 2.4, 2.7 to 2.10, 2.12) or specialized agent (2.11) | Coordinator (2.2), through 3.3 | Findings, any need for more guest details, and any item for the chat (options, summary, form, payment page). Treated as data and cleaned like a tool result |
| State read | Agent | 3.0, then 4.0 reads `agent_states` | Request to read the shared state, and the document returned. Data, not instructions |
| State update | Agent | 3.1, 3.2, then 4.0, then Chat Session Store | Field, new value, short reason and the version read. Refused if the agent does not own the field, a tool did not return the value, or the stored version has changed |
| Message write | 2.1 (guest message on arrival), 2.6 (final answer) | Chat Session Store | One message appended to `messages[]` of the chat session. Agents never write messages |
| Booking flow write | Booking and payment tools, background job | Chat Session Store | Step, quote and expiry, confirmation, payment status and reference, idempotency key, booking ID, recovery status (`booking_flow`) |
| Rating | Guest through 1.0, rating API | Chat Session Store | Rating 1 to 5, optional masked comment and time, written once to the chat session (never by an agent) |
| Prompts / replies | Agents, through the masking filter | LLM | Masked prompts and model replies |
| Tool call | Agent | 3.1 | Tool name, inputs, short reason, run ID |
| Permitted call | 3.1 | 3.2 | Call that passed the permission check |
| Approved tool call | 3.2 | 4.0 | Call that passed input and precondition checks |
| Refusal | 3.1, 3.2 | Agent | A denied call with the reason |
| Policy search | 4.0 | Hotel Policy Index | Question and the matching approved passages, filtered by hotel ID and language |
| REST request / JSON response | 4.0 | PMS APIs | Room, rate, package and booking requests and the JSON results |
| Create payment / status poll | 4.0 | PMS APIs | Request for a hosted PayPlus session, then repeated payment-status queries to the PMS |
| Payment status | PMS APIs | 4.0 | Paid, failed or pending; the PMS obtains status by polling PayPlus |
| Payment result | 4.0 (background job) | Chat Session Store | Final `payment_status`, booking result and payment reference, written to `booking_flow` so the chat shows it when the guest returns (FR-264) |
| Recovery case | Target | Future persistence and admin workflow | Requires verified payment status and reservation contracts; not available as a current recovery workflow. |
| Recovery list | Chat Session Store | 8.0 | Open "paid, no booking" cases (found by `{ hotel_id, booking_flow.recovery_status }`) and open data requests, shown to the Owner and SuperAdmin |
| Resolution | Owner, SuperAdmin | 8.0 | Case marked resolved (booking made by hand or refund made by the hotel), logged (FR-262) |
| Form input | Guest through 1.0 | 4.0 | Name, email and phone typed in the chat form. Sent to the guest details tool and the booking tool directly, never to the model (FR-94, FR-199). Name and email are saved in `shared` |
| Tool request / response | 4.0 | Hotel's own APIs | Checked inputs and the response, for a specialized agent's tool that calls the hotel's own API |
| Tool result | 4.0 | 3.3 | Raw result from a tool |
| Cleaned result | 3.3 | Agent | Cleaned tool result the agent may use |
| Step information | Agent | 3.4 | Step count, time, cost, repeated calls |
| Continue / stop | 3.4 | Agent | Allow the next step, or stop safely with a message |
| Final answer | Coordinator (2.2) | 3.5 | The Coordinator's reply for the turn, with its language |
| Checked reply | 3.5 | 2.6 | Reply that passed the reply check, or a safe fallback |
| Reply | 2.6 | Guest | The checked answer, sent as SSE events and shown in the chat, through 1.0 |
| Status event | 2.0 | Guest | Typing, working and a fixed step label (for example "checking availability") sent on the SSE stream while the run works. Fixed text only, never model text, tool results or agent outputs (ADR-028) |
| Run trace | 2.0, 3.0 | Langfuse | Run, steps with short reasons, delegations, tool calls, state reads and updates, guardrail decisions (check, result, reason), outcome, cost and speed. Masked, no raw model reasoning |
| Transcript request / chat end | 2.0, idle timer | 7.0 | Request to email the transcript |
| Transcript email / delivery status | 7.0 | PMS APIs | Transcript message and its delivery result |
| Email record | 7.0 | Audit Store | An `audit_logs` record: type (transcript), masked recipient, delivery status |
| Settings change | Owner, SuperAdmin | 5.0 | Requested change, hotel information, approval |
| Review request | Owner, SuperAdmin | 5.0, 8.0 | Request to view, filter, export or replay |
| Authorised change | 5.0 | 6.0 | Change from a logged-in admin with the right role |
| File text | Uploaded files | 6.1 | Text used to build hotel information (data only) |
| Valid change / tested draft / approved change | 6.1, 6.2, 6.3 | next step | The change as it moves through checks, tests and approval |
| Saved change | 6.4 | Config Store | Validated document saved: a widget config, an agent, a user, or a hotel information source (a new version number for an approved source) |
| Indexing job | 6.4 | Hotel Policy Index, Config Store | Chunks with embeddings written to the index, then `indexing.status`, `chunk_count` and `indexed_at` written back to the `hotel_information` document |
| Audit record | 6.5 | Audit Store | Hotel, what was done, actor email and IP address, time |
| Sessions / audit records | Chat Session Store, Audit Store | 8.0 | Records read for review, masked by role |
| Run replay | Langfuse | 8.0 | Run traces read for replay. Replay shows what happened and never repeats an action |
| Data request | Guest through 1.0, Owner, retention schedule | 9.0 | Request to see or delete data, identity match data (confirmed email and booking ID), or the scheduled deletion |
| Request result | 9.0 | Guest, Owner | Confirmation that the request was completed, shown in the chat or given by the hotel (no email is sent, LIM-18) |
| Test set / test report | Owner, SuperAdmin | 6.0 | Shared and hotel questions in, test report out, kept 24 months (FR-282 to FR-284) |
| Hotel setup | SuperAdmin | 6.0 | PMS connection, domains, payment account, email sender, limits, payment mode (FR-273) |

### 7.2 Where data is kept

| Data | Held in |
|---|---|
| Conversation history, guest rating, process id and status | Chat Session Store: `chat_sessions` |
| Shared state (guest's choices) and booking flow (money and booking steps) | Chat Session Store: `agent_states` |
| Widget settings (colors, chips), specialized agents and their tools, hotel information sources | Config Store: `chatwidget_config`, `agents`, `hotel_information` |
| Users, passwords, roles and sign-in | HotelMate PMS (the platform keeps none of them) |
| Coordinator and default agents, predefined tools | The codebase (shipped with each platform release, not in the database) |
| Admin and system action history | Audit Store: `audit_logs` |
| Approved hotel information (as chunks and vectors) | Hotel Policy Index: `hotel_policy_index` (RAG vector database) |
| Uploaded hotel information files | File storage |
| Rooms, rates, bookings | HotelMate PMS (source of truth) |
| Payments | PayPlus (the platform stores only the payment status) |
| Agent, LLM and tool traces, run record, guardrail decisions, cost and speed | Langfuse |

---

## 8. Data Stores

| Store | Technology | Contents | Behaviour | Hotel isolation |
|---|---|---|---|---|
| Chat Session Store | MongoDB | Two collections. `chat_sessions`: one document per chat with the session ID, start time, the Coordinator process (`coordinator_pid`, `coordinator_status`, `last_active_at`), the guest's rating and the embedded messages. `agent_states`: one document per chat with the shared state (`shared`), the booking flow (`booking_flow`), a `version` and who wrote last | `chat_sessions` is created by 2.1 and appended to by the Coordinator process (2.1 and 2.6). `agent_states` is written when each approved update is made: `shared` by the state tools, `booking_flow` by system tools and the background payment job. Agents never touch the store: they use the state tools and 3.0 decides. | Shared collections, not a database per hotel. Every document carries a `hotel_id`, taken from the login token or widget key, never from guest text. Every read and write is filtered by it, and every index starts with it. |
| Config Store | MongoDB | Three collections: `chatwidget_config` (one per hotel, plus the platform default), `agents` (specialized agents only, tools embedded) and `hotel_information` (one document per version of one source in one language) | A specialized agent has a status (`draft`, `live`, `off`) and only `live` agents are loaded. A hotel information source has a version number and a status, and a draft never affects live chats. | Shared collections, keyed by `hotel_id` (null for the platform default widget config). An Owner can only read or write their own hotel's documents (FR-108, FR-223). |
| Audit Store | MongoDB | One collection, `audit_logs`: admin and system actions (hotel, action, actor email address, actor IP address, time) | Append-only. The application role has no update or delete rights. Kept at least 24 months. The platform has no user store, so logs survive when a user is removed in the PMS. | Shared collection. Every record carries a `hotel_id`. Viewing and exporting is filtered to the requesting user's own hotel; the SuperAdmin may view any hotel (FR-83). |
| Hotel Policy Index | RAG vector database | `hotel_policy_index`: one document per chunk of approved, guest-visible hotel information, with the text, the embedding, the hotel, the language and the source it came from | Read by the Search hotel information tool only. Written only by the indexing job after approval (6.4). It can be rebuilt at any time from `hotel_information`. | Shared vector index, partitioned by `hotel_id` and `language`. Every similarity search is filtered by both before results come back (technical rule 3). |

**Not stored in these stores.** The Coordinator and the default agents (they are in the code), the uploaded files (they stay in file storage), rooms, rates and bookings (they stay in the PMS), payments (they stay in PayPlus, the platform keeps only the status), and agent, LLM and tool traces (they go to Langfuse). No card data is stored.

**Multi-tenant model.** The stores are shared, not one database per hotel. Isolation is logical: every write carries a `hotel_id` set by the system, and every read is filtered by it. The automated tests required by NFR-53 must try to cross this boundary and always fail, and a failing test blocks the release.

**Who reads and who writes.**
- **Reads.** 2.1 reads the chat session, the messages (when a process is restarted) and the live specialized agents. Agents read the shared state only through the read state tool, which 4.0 runs after 3.0 approves.
- **Writes.** The Coordinator process writes the messages (the guest message when it arrives, the final answer after the reply check). The state tools write `shared`, one field at a time with a version check, after 3.0 approves. System tools and the background payment job write `booking_flow`. The rating API writes the rating. The control panel service writes the Config Store and the indexing job writes the Hotel Policy Index. Every audit record is appended by the process that took the action.
- Agents have no direct access to any store. The field lists and indexes of every collection are in the Database Design document.

---

## 9. Technical Design

### 9.1 Technology stack

| Area | Choice |
|---|---|
| Backend | Python (FastAPI) |
| Guest response channel | The guest message is an HTTPS POST. The response is a Server-Sent Events (SSE) stream: status events during the run and the checked reply at the end (ADR-028) |
| Admin sign-in | HotelMate PMS login and access token (ADR-030). The platform stores no users or passwords |
| Frontend | Guest chat widget and control panel |
| Agent framework | Microsoft Agent Framework-backed runtime with one Coordinator and seven built-in agent descriptors/tools, plus specialized agent metadata from MongoDB. The Coordinator uses the catalog and invokes available agent tools. |
| Agent design patterns | One bounded Coordinator ReAct loop with governed tool calls and shared state. Do not imply separate nested agent processes. |
| Runtime | One operating-system process per chat session (the Coordinator process), started by the Agentic AI service when the first message of a chat arrives and stopped by a cleanup job when it is idle |
| LLM | NVIDIA NIM chat endpoint configured with `NVIDIA_*`; Ollama is used for embeddings. No automatic provider fallback. |
| Governance | Repository rule checks for injection, masking, state and tool constraints, run bounds, and reply checks. |
| Persistence | MongoDB collections for sessions, state, agents, widget configuration, hotel information, audit and guardrail records; uploaded files and ChromaDB vectors are filesystem-backed. |
| Knowledge search | ChromaDB (ADR-026), scoped to each hotel and language. Metadata filter and hybrid search are proposed (ADR-032) |
| Observability | Optional Langfuse traces; disabled by default. |
| Hotel system | HotelMate PMS APIs, REST with JSON (HotelMateApis) |
| Payment | PayPlus hosted payment page |
| Transcript email | The email service of the HotelMate PMS (through the PMS APIs) |

### 9.2 Interfaces

| Interface | Between | Protocol and data | Security |
|---|---|---|---|
| Chat | Chat widget and Agentic AI service | HTTPS. The guest message is a JSON POST. The response is a Server-Sent Events (SSE) stream (ADR-028) | Token or widget key, hotel from the system, allowed origin, rate limit and size limit, rule-based injection filter |
| Coordinator process | Agentic AI service and the process of one chat | Local process start and message hand-off on the server that started the process (`coordinator_pid`) | The process is started with the hotel ID and session ID set by the system and serves only that chat. It has no access to another chat's state |
| Admin | Control panel and Control panel service | HTTPS, JSON settings | PMS access token (sign-in and extra check done by the PMS), session timeout, role-based access, re-confirmation for risky actions |
| Chat model | Coordinator and NVIDIA NIM | HTTPS chat-completion request/response | Configuration uses `NVIDIA_*`; prompts pass through repository masking logic. Provider terms and masking coverage require deployment review. |
| Hotel system | Tools and PMS APIs | REST over HTTPS, JSON | Endpoint, method and payload can be changed only by the SuperAdmin (FR-301). There is no backup endpoint; a failed call follows section 9.9 |
| Hotel's own APIs | A specialized agent's tool and the hotel's own API | HTTPS only, inputs checked before sending | Authentication none, API key, bearer token or basic. Secrets from the secrets vault, never shown or logged. Private addresses and cross-host redirects refused. 10 second limit |
| Payment | PMS payment-session API; PayPlus hosted page | PMS returns a hosted checkout URL; status polling is conditional on an injected verified status reader | Card fields are not accepted by the payment adapter. Do not claim payment confirmation or booking completion until contracts are verified. |
| Transcript email | 7.0 and the PMS APIs | Encrypted email connection (TLS) | No card data. Personal data masked where possible. Sent only to the address the guest confirmed |
| Observability | Coordinator process and Langfuse | Traces over HTTPS | Personal and payment details hidden. Raw model reasoning not recorded |
| Storage | Backend and MongoDB | MongoDB collections; local upload and ChromaDB vector directories | Hotel-scoped records are used in the application, but route-level tenant enforcement varies and must be reviewed. |

### 9.3 Technical rules

1. **One path for tools.** An agent can only ask for a tool call. Process 3.0 allows or denies it, and process 4.0 runs it. The agent never reaches the database or the PMS directly. State reads and writes are tool calls too.
2. **Text in, text out.** The LLM only reads and writes text and tool requests. Real bookings and payments are done by normal system code.
3. **Hotel from the system.** The hotel is taken from the login token or widget key, never from what the guest types. Every query, tool, credential and vector search is filtered by that hotel, and the Coordinator process is started with it.
4. **Checked inputs.** Tool inputs are checked before they are sent. Fixed values and system values (hotel ID, session ID) cannot be changed by the agent or the guest.
5. **No duplicate bookings.** Each reservation and each write call carries an idempotency key, so a repeated request returns the first result. The key is stored in `booking_flow.idempotency_key`, which has a unique index per hotel.
6. **Rates follow the IBE logic.** The rates and meal plans tools pick the rate plan (hotelRatePlanID) and the valid meal plans in code, matching room, meal plan, residency, currency, occupancy and minimum stay, using the HotelMate IBE logic. The model passes the stay details and never chooses the rate plan. The calculate-rate API is not used.
7. **Settings are data, the main agents are code.** Widget settings, specialized agents and their tools, and hotel information live in the Config Store and are loaded at run time, so a change needs no deployment. The Coordinator, the default agents and the predefined tools are code and change only with a platform release.
8. **Time limits.** Calls to the PMS, LLM, PayPlus and tools that call a hotel's own API have time limits (10 seconds). A timeout gives the guest a clear message with the hotel's contact details and is recorded.
9. **Bounded run.** Every run has limits on steps, delegations, time, repeated identical calls and cost. A call to a specialized agent counts as a delegation. A run that reaches a limit stops safely and says so. Proposed starting values, to be tuned in the pilot: 10 steps, 4 delegations, no more than 2 identical calls.
10. **Locked rules in every agent.** Locked platform rules are part of every agent's instructions. The instructions of the Coordinator and the default agents belong entirely to the platform. A specialized agent's instructions are written by the Owner, with the locked rules added above them. Owner instructions cannot override a locked rule and cannot give an agent new abilities (FR-217, FR-218). Abilities come only from an agent's own tools.
11. **Rules, not classifiers.** The injection filter, the reply check and the governance checks use rules, allow-lists, limits and exact comparisons against system data. No classification model is used. Choosing the agent is not done by a rule or a classifier either: the Coordinator chooses from the agent catalog (rule 20). The model's only roles are reasoning and writing.
12. **Untrusted text is data.** Guest messages, file text, tool results, agent outputs and values read from the shared state are never treated as instructions (FR-112, FR-192, FR-236).
13. **Money steps are enforced in code.** A tentative booking needs a valid confirmation of the exact summary and a fresh quote. A payment link needs an existing tentative booking. The booking is confirmed only after a confirmed payment. Governance (3.2) and the background job enforce this from `booking_flow`, not from the model's say-so (ADR-029).
14. **Memory lasts one session.** Working memory is the recent chat history, the shared state, the task brief and the results of this run. A new chat starts with an empty state unless the guest agreed to more (AI-06, AI-07).
15. **Payments finish without the chat.** Once a payment has started, a background job in 4.0 keeps checking it and confirms the tentative booking or leaves it for the hotel, whether or not the chat is still open and whether or not its process is still running (FR-264). The transcript email waits for the final result (FR-147).
16. **Contact details stay out of the model.** The name, email and phone for a booking go from the chat form straight to the guest details tool and the booking tool. The model sees placeholders only, also for `shared.guest_name` and `shared.guest_email` (FR-94, FR-199).
17. **PMS data wins.** If approved hotel text and the PMS disagree on a price, availability, package or rate rule, the PMS data is used and approved text is never used to quote a price (FR-269).
18. **Specialized agents are called by the Coordinator, with tighter limits.** A specialized agent has no booking, payment or state-update tool, never replies to the guest, never delegates and never calls another agent. Only its own approved tools run. Its output is data, not instructions (FR-294, FR-296).
19. **Agents are code or data, never both.** The Coordinator and the seven default agents are in the codebase and are not stored in the database. Only specialized agents are stored, one document per agent for one hotel. A status change of a specialized agent applies at the next run, and setting it to `off` switches it off (FR-221).
20. **One Coordinator, agents chosen from descriptions.** No code routes a guest message to an agent. Every agent has a name and a description, and every tool has a name and a description. 2.1 builds the agent catalog from the code and the hotel's live specialized agents when the Coordinator process starts (and checks the specialized agents again at the start of each run), and the Coordinator reads it to choose an agent. 3.1 refuses a delegation that does not come from the Coordinator or that targets an agent that is not in the catalog for this hotel. A routing table, keyword list or classifier shall not be added (FR-309, FR-310).
21. **Hub and spoke.** Only the Coordinator delegates and only the Coordinator writes to the guest. A default or specialized agent never delegates, never passes the guest on and never replies to the guest. An agent that cannot do a task returns an output that says so. Every delegation and every agent output is checked and cleaned by governance like a tool call and a tool result.
22. **One process per chat.** A Coordinator process is created when a chat starts, with its `coordinator_pid` and `coordinator_status` kept on the chat session. It serves that chat and that hotel only and never another. One run works at a time in a process. Everything the process holds can be rebuilt from `chat_sessions` and `agent_states`, so a restart loses at most the run in progress.
23. **State writes are governed.** An agent changes the shared state only through the update state tool. 3.1 checks that the agent owns the field and 3.2 checks the value (type and, for `room_type`, `meal_plan` and `rate_plan_id`, that a tool returned it in this chat). Each write names the `version` it read and changes named fields only. The state holds no card data, raw tool results or model reasoning.
24. **Money steps are written by the system only.** `booking_flow` is written only by system tools and the background payment job. An agent can read it but never write it, and a chosen room or rate plan in `shared` never counts as a confirmation (rule 13). The platform allows one booking per chat session.
25. **Idle processes are stopped.** A cleanup job stops a Coordinator process that has been idle longer than the idle timeout, or that has failed, and sets `coordinator_status` to `stopped` or `failed` and clears `coordinator_pid`. The next message of that chat starts a new process.

### 9.4 Booking, confirmation and payment

1. The Availability check, Rate plan selection and Meal plan selection agents check availability and get the valid rate plans and meal plans through tools. They return their outputs to the Coordinator, who calls the next agent when the guest's request needs it (9.10). The chosen room, rate plan and meal plan are saved in `shared` through the state tools. Prices come only from the PMS (FR-23).
2. When the Coordinator calls the Booking agent, it uses the show booking summary tool, which builds the summary from tool data and records the quote in `booking_flow` (`step` = `summary_shown`, `quote_amount` and `quote_expires_at`, default 15 minutes, FR-247). The Coordinator shows the guest the summary with a Confirm button.
3. **Confirmation.** A confirmation is the guest tapping Confirm for that summary, or a clear typed yes that the agent records against the summary. 3.2 accepts it only if it matches the latest summary, nothing has changed and the quote is valid (FR-93). The record confirmation tool then sets `step` = `confirmed` and `confirmed_at`.
4. The Booking agent requests name, email, phone and whether the guest is local or foreign (and the country of a foreign guest) through a form in the chat, which the Coordinator shows. The system checks them and passes them to the booking tool directly, so the model sees placeholders only (FR-94, FR-199). The name and email are saved in `shared.guest_name` and `shared.guest_email`. The phone goes to the booking tool and is not stored by the platform. The guest's booking email is offered as the transcript address, with the transcript notice, so it is confirmed once (FR-255, FR-148). The Booking agent also returns the need for arrival time and special requests (FR-257), which the Coordinator asks the guest. Residency may already be known: the Rate plan selection agent asks it earlier when the rate rules need it, and the Booking agent then does not ask again. Children's ages are asked only when the rate rules need them (FR-256).
5. Before the tentative booking is created, the tool re-checks price and availability with the PMS and sets `step` = `rechecked`. If anything changed, the guest gets a new summary and must confirm again (FR-248).
6. **Reservation write (target, blocked by ADR-035).** Booking state and tool code exist, but the mapped PMS booking-feed operation has not been verified as a guest reservation create endpoint. Do not enable the write or tell the guest a reservation exists until the PMS contract is confirmed.
7. **Hosted payment session.** The payment tool can ask the PMS to create a PayPlus session and return its HTTPS checkout URL. Payment status, payment expiry, and association with a confirmed reservation are not established as current capabilities; those remain target requirements blocked by ADR-035.
8. **Payment status (target, blocked by ADR-035).** The payment polling service requires an injected verified status reader and does not start without one. Current deployment therefore does not confirm paid/failed/timed-out state or run payment recovery.
9. **Booking completion (target, blocked by ADR-035).** The post-payment reservation confirmation and recovery cases are not enabled product behavior. Do not show a booking ID or claim completion without an authoritative verified PMS response.
10. Where no payment is needed (for example pay at the hotel), the booking is created after the confirmation and the re-check, with the status that the hotel's payment mode requires (open point 26). No confirmation email or SMS is sent. The guest can ask for the chat transcript, which includes the booking details, by email (7.0). The automatic transcript at chat end waits until the payment is final (FR-264).
11. Only the payment status and reference are stored. No card data is ever kept (FR-100).
12. **One booking per chat.** The platform allows one booking per chat session. A guest who wants another booking starts a new chat. A repeated request with the same `idempotency_key` cannot create a second booking (unique index `{ hotel_id, booking_flow.idempotency_key }`).

### 9.5 Chat Session Store: record contents

The Chat Session Store has two collections. The field lists and indexes are in the Database Design document (3.3 and 3.4). In short:

| Collection | Holds | Written by |
|---|---|---|
| `chat_sessions` | One document per chat: `session_id` (UUID), `hotel_id`, `started_at`; the Coordinator process (`coordinator_pid`, `coordinator_status`: `starting`, `running`, `idle`, `stopped`, `failed`; `last_active_at`); the guest's `rating` (1 to 5), masked `rating_comment` and `rated_at`; and `messages[]` (role `guest` or `assistant`, masked content, time) | 2.1 (create, status, guest message), 2.6 (final answer, status), the cleanup job (status), the rating API (rating) |
| `agent_states` | One document per chat: `session_id`, `hotel_id`, `shared` (`check_in`, `check_out`, `adults`, `children`, `room_type`, `meal_plan`, `rate_plan_id`, `guest_name`, `guest_email`), `booking_flow` (`step`, `quote_amount`, `quote_expires_at`, `confirmed_at`, `payment_status`, `payment_ref`, `idempotency_key`, `pms_booking_id`, `recovery_status`), `version`, `updated_by`, `updated_at` | State tools through 3.0 (`shared`), system tools and the background payment job (`booking_flow`), 2.1 (create) |

Indexes: unique `{ hotel_id, session_id }` on both; `{ hotel_id, coordinator_status, last_active_at }` (the cleanup job); `{ hotel_id, rating, started_at }` (the control panel filters low-rated chats); unique partial `{ hotel_id, booking_flow.idempotency_key }`; `{ hotel_id, booking_flow.recovery_status }` (payment recovery list).

`chat_sessions` and `agent_states` are separate documents on purpose. `chat_sessions` is written by the Coordinator process (messages). `agent_states` is written by many agents and tools in the same run, and by the background payment job after the chat has closed. Separate documents avoid write conflicts on one growing document, the idempotency key must be unique across all sessions, and the cases where payment was received but no booking was created can be listed for the hotel across all sessions. `messages[]` is bounded by the run limits and the chat retention period. If chats could grow close to the 16 MB document limit, the messages move to their own collection.

### 9.6 Config Store: record contents

| Collection | Detail |
|---|---|
| (no `users` collection) | Users, roles and sign-in are managed by the HotelMate PMS. The platform reads `hotel_id` and the role from the PMS token and never stores users or passwords (ADR-030) |
| `chatwidget_config` | One document per hotel, unique by `hotel_id`, plus a platform default document where `hotel_id` is null. `logo_url`, `theme` (twenty-one reusable colors with defaults; a hotel stores only the colors it overrides and the app merges them over the default) and `chips` (text, sort order, active) |
| `agents` | Specialized agents only. `hotel_id`, `agent_type` (always `specialized`), unique `name` within the hotel, `description` (up to 500 characters), `instructions`, `status` (`draft`, `live`, `off`) and embedded `tools` (`tool_name`, `tool_description`, `function_location`, `approval_status`). Indexes: unique `{ hotel_id, name }` and `{ hotel_id, agent_type, status }` (the Coordinator process loads the live specialized agents of its hotel) |
| `hotel_information` | One document per version of one source in one language: `name`, `language`, `version_no`, `status`, `is_internal`, `review_date`, `file` (name, type, size, SHA-256, upload time), `indexing` (status, chunk count, embedding model, time, error), `created_by`, `approved_by`, `approved_at`. The source of truth for the vector index |

A specialized agent has no versions: it has a status, and only `live` agents are loaded. A hotel information source has a version number, and old versions are kept for rollback. Settings that are not in these four collections are listed in open point 25.

### 9.7 Audit Store: record contents

| Field | Purpose |
|---|---|
| `hotel_id` | Which hotel the action was taken on. |
| `action` | What was done and to which record. For settings, the change made (secrets only as "changed"). |
| `actor_email_address` | The user who took the action. The platform has no user store, so logs survive when a user is removed in the PMS. |
| `actor_ip_address` | Where the action came from. |
| `created_at` | Timestamp in UTC. |

Index: `{ hotel_id, created_at: -1 }`. Append-only: the application role has no update or delete rights, and a record is never edited or deleted once written (NFR-42). Kept at least 24 months. A user can only view or export their own hotel's records, with personal data masked for roles that do not need it (FR-77, FR-83).

**Agent run record.** The agent run record (run ID, chat ID, goal as understood, steps with short reasons, tool calls with masked inputs and result summary, delegations and specialized agent calls with task and result, state reads and updates with old and new value, guardrail decisions, the agent names and tool approval status used, approvals, limit stops, cost and time) is not stored in MongoDB. It goes to Langfuse as the run trace. Each booking, payment link and email links back to its trace (FR-211). Test calls and test chats are marked in the trace (FR-237). Replay in 8.0 reads the trace, shows what happened and never repeats an action (FR-210). See open point 6.

### 9.8 Hotel Policy Index: partitioning

The vector index holds every hotel's approved information together, partitioned by `hotel_id` and `language`. Each chunk (`hotel_policy_index`) has `hotel_id`, `language`, `source_id` (the `_id` of the `hotel_information` document it came from), `source_name`, `chunk_no`, `text`, `embedding` and `indexed_at`. Every search carries the requesting hotel's ID and the language, taken the same way as for the other stores, and only that hotel's vectors are searched or returned. Draft, retired and internal items are never indexed for guests, so no `approved` flag is kept on a chunk (FR-107, FR-113). Language versions are indexed separately with fallback to the default language (FR-132). Only the Search hotel information tool reads the index and only the indexing job (6.4) writes to it. A search filters by `hotel_id` and `language` first (metadata search). Adding a keyword match to the meaning match (hybrid search) is proposed in ADR-032 and depends on open point 28. The index can be rebuilt at any time from `hotel_information`. When a new version of a source goes live, its chunks are indexed first and the chunks of the previous version are deleted afterwards, by `{ hotel_id, source_id }`.

### 9.9 Run limits and failure behaviour

| Situation | What happens | SRS |
|---|---|---|
| Step, delegation, time, repeat or cost limit reached | Run stops, the guest gets a clear message and the hotel's contact details, the stop is logged in the trace | FR-209, FR-201 |
| Tool fails or times out | The agent gets an error result. It may retry within limits, then tells the Coordinator it cannot do this now | FR-201, FR-244, NFR-38 |
| Governance denies a call | The agent gets a refusal and may try another approach within limits | FR-109, FR-168 |
| Reply fails the reply check | A safe fallback reply is sent, the block is logged | FR-193 |
| LLM unavailable (NVIDIA NIM) | No configured provider fallback. The chat stream returns an error; fallback wording depends on the runtime path | AI-09 |
| PMS slow or unavailable | No backup endpoint. The call stops after 10 seconds, the guest gets the contact message, and the Assistant recovers when the PMS returns | FR-308, NFR-38 |
| Payment confirmed but the PMS cannot confirm the tentative booking | Retry with the same key for up to 10 minutes. Then set `recovery_status` = `paid_not_confirmed`, tell the guest, show the payment reference, the reservation reference and contact details, and list the case | FR-261, FR-262 |
| The hotel has no payment method available, or the payment link cannot be created | The guest sees an error message with the hotel's contact details. The tentative booking stays and is listed as `unpaid_tentative` after the hold time | FR-266, ADR-029 |
| Guest closes the chat during payment | The background job finishes the payment check and the booking. The result is shown when the guest returns | FR-264 |
| LLM rate limit or capacity reached | Extra requests wait up to 10 seconds, then the guest sees the contact message | NFR-48 |
| The Coordinator process fails or is restarted | `coordinator_status` becomes `failed`. The run that was working is lost, but state changes already saved stay in `agent_states`. The next message starts a new process, which reloads the messages and carries on | FR-313, FR-316 (proposed) |
| The Coordinator process is idle too long | The cleanup job stops it and sets `coordinator_status` = `stopped`. The next message starts a new process | FR-08, FR-319 (proposed) |
| A state write is refused because the `version` changed | The agent reads the document again and tries once more. If it is refused again the agent gets an error result and the run goes on within its limits | FR-316 (proposed) |
| A message arrives while a run is working | It waits in the process until the run finishes, up to the run time limit, then is handled | FR-318 (proposed) |

### 9.10 Availability, rate plan and meal plan agents, and Booking suggestion tools (no fixed flow)

Availability check, Rate plan selection and Meal plan selection are **default agents** (2.7 to 2.9). Alternatives and room combinations stay as **tools of the Booking agent**, and packages are the **tool of the Upselling agent** (2.12). None of this is a fixed flow: the Coordinator decides in each step which default agent to delegate to, and each default agent decides which of its tools to call. Default agents do not pass the guest to each other. They return results and the Coordinator decides what comes next (6.1). The shared state carries the facts between them (dates, guests, chosen room and plan), so a default agent starts from what is already known. The Owner cannot change these main agents. Hotel-specific guidance (for example "offer breakfast only after the room is chosen", or a check against the hotel's own spa system) is added by building a specialized agent that the Coordinator can call (6.1). A specialized agent cannot add abilities or skip a check (FR-217, FR-218, FR-294).

| Tool | Used by | Returns | Notes |
|---|---|---|---|
| Check availability | Availability check agent | Free room types for the dates, guests and number of rooms, with price, photo, size and beds | PMS data only (FR-23, FR-33) |
| Get rates | Rate plan selection agent | For a chosen room and stay: every valid rate plan with its total for the stay, taxes and fees, currency and cancellation terms | Valid plans are picked in code by the IBE logic (technical rule 6). Each plan carries the reason if it is not valid for the dates (for example minimum stay or closed to arrival) (FR-24) |
| Get meal plans | Meal plan selection agent | For a chosen room and rate plan: every valid meal plan with the total for the stay | Valid meal plans are picked in code by the same IBE logic. Split from the rates tool so each agent has its own tool (see open point 16) (FR-249, FR-250) |
| Suggest alternatives | Booking agent | Options when the request cannot be met: nearby dates, other room types, other rate plans or meal plans | Built from PMS availability and rates, up to 3 suggestions with a short reason each (FR-25, FR-26) |
| Suggest room combinations | Booking agent | For larger groups or families: ways to split the guests across several rooms that fit capacity and are free on the dates | Built in code from availability and room capacity. The agent explains the options |
| Offer packages | Upselling agent | Approved packages available for the dates, room and hotel, each with name, contents, price and tax status | Offered lightly. No repeat after a "no" (FR-84 to FR-89) |

**Situations and what the agents can do.** These are examples of what the tools make possible, not a script:

| Situation | What the tool results tell the agent | What the agent may do |
|---|---|---|
| Room is free but no rate plan fits the dates | Room available, no valid rate plan, with the reason | The Rate plan selection agent returns that result. The Coordinator reads it, delegates to the agent whose tools suggest alternatives (the Booking agent, chosen from the catalog), which suggests other dates, another rate plan or another meal plan, and puts the options in one reply |
| Nothing is available | Sold out for the dates | The Availability check agent returns that result. The Coordinator delegates to the agent whose tools suggest alternatives (the Booking agent, chosen from the catalog), which suggests nearby dates or other room types (FR-26) |
| Several valid meal plans | A list of valid meal plans with totals | The Meal plan selection agent returns the options. The Coordinator shows them and asks the guest to choose, one question at a time (FR-12). If the guest already named a meal plan, it is used |
| Group needs more than one room | Possible room combinations | The Booking agent returns up to 3 combinations with a short reason. The Coordinator presents them, then delegates again with the one the guest picks |
| Guest changes dates or guests | The tools are called again | The Coordinator updates the stay fields in the shared state (which clears the earlier choices), delegates again to the default agents involved, who call their tools again, and updates the answer and the price (FR-13, FR-28) |
| Guest is booking | Approved packages for the stay | The Upselling agent returns packages that fit the stay. The Coordinator offers them and lets the guest add or remove them before confirming (FR-87, FR-90) |
| Guest is ready to pay | Confirmed amount and permitted payment-session tool call | The tool may create a hosted PayPlus session; booking prerequisite and payment completion remain subject to ADR-035 |

**Inputs checked in code.** Residency and children's ages are asked only when the rate rules need them (FR-256). A request to view, change or cancel an existing booking is not handled and the guest gets the hotel's contact details (FR-259, LIM-21).

**What stays fixed.** Only the steps that involve money or a real booking are ordered, and the order is enforced by governance (3.2) from `booking_flow`, not by the model:
1. a summary is shown (room or rooms, dates, guests, rate plan, meal plan, packages, total),
2. the guest confirms that exact summary,
3. price and availability are re-checked with the PMS,
4. the tentative booking is created,
5. payment is confirmed where needed,
6. the booking is confirmed in the PMS by the system.

Anything the agent suggests or quotes must have come from a tool result in the same run. The reply check (3.5) blocks prices, rooms, plans, packages or discounts that do not appear in the run's tool results, and an invented offer is refused (FR-31, AI-02). A multi-room booking has one summary and one confirmation covering all rooms, and a change to any room needs a new summary (FR-93).

### 9.11 Payment recovery (v1.02, reworked in v1.04, ADR-029)

| Step | What happens | SRS |
|---|---|---|
| 1 | The PMS reports payment as paid after its PayPlus status polling. The background job confirms the tentative PMS booking with the same idempotency key | FR-101, FR-102 |
| 2 | If the PMS fails, or the tentative booking was released or has expired, the job retries for up to 10 minutes (proposed) | FR-261 |
| 3 | If it still fails, `recovery_status` is set to `paid_not_confirmed` in `booking_flow` and an audit record is written. The guest sees the payment reference, the reservation reference and contact details | FR-261, FR-95 |
| 4 | A tentative booking that stays unpaid after the payment has expired is set to `unpaid_tentative` (hold time proposed: the payment expiry plus the grace period) and listed | FR-262 |
| 5 | 8.0 shows the open cases and their count on the control panel home page for the Owner and SuperAdmin. No alert is sent | FR-262, LIM-18 |
| 6 | The hotel confirms or releases the booking by hand, or refunds in the payment provider's own portal, then marks the case resolved. The platform does not cancel bookings or start refunds | FR-262, LIM-21 |

### 9.12 Roles and permissions (v1.02)

Gate 5.0 enforces the permissions below on every admin request. There are three control panel roles (SuperAdmin, Admin, Owner; see section 13.3). The Guest uses only the chat widget and has no control panel access. Every role signs in through the HotelMate PMS login, which also gives the extra check (ADR-030, FR-195). Hotel scope applies to every role except the SuperAdmin (FR-278). A user removed in the PMS loses access when the PMS token expires or is refused (FR-279, open point 27).

**User management**

| ID | Requirement | Priority | Check |
|---|---|---|---|
| FR-278 | Users and roles shall be created, changed, suspended and removed in the HotelMate PMS. The platform shall read the hotel and role from the PMS token and shall not store users or passwords (ADR-030). No user can give themselves more permissions. | Must | The platform has no user store; a role is taken only from the token |
| FR-277 | The control panel shall give each role only the permissions in the matrix below. | Must | Each role tested against the matrix |

**Permission matrix**

| Capability | Owner | Admin | SuperAdmin |
|---|---|---|---|
| Hotel information | Edit own hotel | None | Edit any hotel |
| Widget look and behaviour | Edit own hotel | None | Edit any hotel |
| Coordinator and default agents (from the code) | View own hotel (read-only) | None | View any hotel (read-only) |
| Specialized agents: create and edit | Yes, own hotel | None | Yes, any hotel |
| Specialized agents: approve | None | None | Yes |
| Specialized agent tools: choose and edit | Yes | None | Yes |
| Specialized agent tools: approve | None | None | Yes |
| Chat sessions | Read, own hotel | Read, own hotel, personal details hidden | Read, any hotel |
| Audit log | Read, own hotel | None | Read, any hotel |
| AI test set | Run, add hotel questions | None | Run, manage shared set |
| Payment recovery list (FR-262) | Own hotel | None | Any hotel |
| Users and roles | Managed in the HotelMate PMS, not in this platform (ADR-030) | None | Managed in the HotelMate PMS |
| Main agent tool API settings (endpoint, method, payload) | None | None | Yes |
| Hotels, switches, approvals | None | None | Yes |

**Logging and visibility**

| ID | Requirement | Priority | Check |
|---|---|---|---|
| FR-279 | Actions by users shall be logged with the email and IP address from the token (FR-173). A user removed or suspended in the PMS loses access when the PMS token expires or is refused (the time is open point 27). | Must | Removed user refused |
| FR-83 | Sessions and audit logs shall be visible only to allowed roles and only for their own hotel. The SuperAdmin may view any hotel. | Must | Owner cannot open another hotel's data |

### 9.13 Chat review and quality checks

The Owner and reviewers read chats, and people check samples for accuracy, tone and rule-following.

| ID | Requirement | Priority | Check |
|---|---|---|---|
| FR-75 | The control panel shall list the hotel's chat sessions with date and time, language, agent used, outcome (for example booking made) and guest rating. | Must | All test sessions listed |
| FR-76 | Users shall be able to search and filter sessions by date, language, agent, outcome and rating. | Should | Each filter works |
| FR-77 | Users shall be able to open a session and read the full conversation, with personal details hidden for roles that do not need them. | Must | Opens; masked for the Admin role |
| FR-136 | The Owner shall see the guest's message and a translation into the hotel's working language when reading chats. | Should | Both texts shown |
| FR-78 | Users shall be able to export the session list for their own hotel. | Should | Export matches the screen |
| FR-187 | Review findings (NFR-71) shall be recorded and tracked until fixed. | Should | Findings list shows status |
| FR-212 | Guest ratings and review findings shall be linked to the run they refer to. | Should | A rating or finding opens its run |

### 9.14 AI testing, change control and governance

How the Assistant is tested, and how changes are approved. No AI feature goes live for a hotel until these controls are in place. Where a feature conflicts with them, they win (FR-203).

**Testing before go-live and after changes**

| ID | Requirement | Priority | Check |
|---|---|---|---|
| FR-282 | The platform shall hold a shared test set, versioned by the SuperAdmin. The Owner or SuperAdmin adds the hotel's own questions, each with expected answer and source. Together they reach the size NFR-69 requires. | Must | Too few questions blocks go-live |
| FR-283 | The Owner and SuperAdmin shall be able to run the test set from the control panel in test chats with no real booking, payment or guest data (FR-219). The report shows the number of questions, score, confidence range, failed questions and comparison with the previous run (NFR-70). | Must | Report shows each item |
| FR-284 | Test reports shall be kept at least 24 months, with the versions of model, instructions, tools and hotel information tested. | Should | Report opens with versions |

**Change control and approvals**

| ID | Requirement | Priority | Check |
|---|---|---|---|
| FR-183 | The platform shall keep a register of AI components: provider and model, version, purpose, data received, tools and permissions. The SuperAdmin approves any new provider, model, specialized agent or specialized agent tool before use. | Must | Register matches what runs; new model blocked until approved |
| FR-203 | Where a feature conflicts with a security, privacy or governance requirement (SRS sections 2.6, 2.9 and 3, and section 9.14 of this document), the security, privacy or governance requirement wins. No feature may be released that works only by bypassing a control. | Must | Release review finds no bypass |

---

## 10. Security and Trust Boundaries

![Security and trust boundaries](assets/DFD/trust-boundaries.svg)

- **Two security gates.** Guest traffic and admin traffic are checked separately and never share a gate.
- **Governance gate.** No agent reaches a tool or the shared state directly. Every delegation, tool call and state write goes through 3.1 and 3.2, every result through 3.3, every step through 3.4 and every reply through 3.5.
- **Delegation is checked.** Only the Coordinator delegates, and only to a default agent or a live specialized agent of the same hotel that is in the catalog. 3.1 refuses a delegation from any other agent or to any other target, and the money and booking steps stay under governance whichever agent is chosen (FR-310, FR-253).
- **Source of truth.** Rooms, rates, packages and bookings come only from the PMS APIs, never from agent memory (FR-23, AI-01).
- **Agents are boxed in.** An agent cannot read or write a store, call a tool, change a setting or add an ability. It can only ask. A default agent is boxed in further: it cannot talk to the guest or delegate, and its output is treated as data. A specialized agent is boxed in more again: no booking, payment or state-update tool, no reply to the guest, no calls to other agents, only approved tools, and its output is treated as data (FR-294, FR-296).
- **Process and session isolation.** Each chat has its own operating-system process, started with the hotel ID and session ID set by the system, and its own shared state document. An agent reaches only its own chat's state, through the state tools, and 3.0 checks every write. A write is refused if the stored `version` has changed. Only system tools and the background payment job write `booking_flow`, so the model can never mark a booking as paid or booked.
- **Prompt injection.** Defence is layered, because the filter is rule-based: input rules in 1.0, locked instructions, tool permissions in 3.1, result cleaning in 3.3 and the reply check in 3.5.
- **Audit.** Admin actions go to the append-only Audit Store. Agent runs, delegations, state writes and guardrail decisions go to Langfuse as traces.
- **Contact details.** A guest's name, email and phone reach the guest details tool and the booking tool directly and never the LLM. The name and email kept in the shared state are shown to the model as placeholders (FR-199).
- **Uploads.** Uploaded files are checked for type, size and malware before they are read (FR-268).
- **External systems.** Calls to the PMS (including transcript email), PayPlus, a hotel's own APIs and the LLM all carry time limits. Personal data is masked before it leaves for the LLM or the logs.

---

## 11. Traceability to the SRS

Requirement IDs refer to SRS v1.03. FR-309 to FR-312 (the agent catalog and choosing by description) were added with the same change. The wording of FR-206, FR-215, FR-290, FR-296, FR-309, FR-310 and AI-17 follows the Coordinator pattern (open point 19) and still says "worker agent" where this document now says "default agent". FR-64 sends a chip's text to the Coordinator, and FR-65 was removed. FR-83 and FR-277 to FR-279 are defined in section 9.12, FR-75 to FR-78, FR-136, FR-187 and FR-212 in section 9.13, and FR-183, FR-203 and FR-282 to FR-284 in section 9.14 of this document.

**Proposed for SRS v1.04.** The Coordinator process and the shared state need requirements that the SRS does not yet have. FR-313 to FR-318 were proposed in v1.01 and are reworded here. FR-319 to FR-321 are new:

| ID | Proposed requirement |
|---|---|
| FR-313 | The platform shall create one Coordinator process for each chat session, started when the first message of the chat arrives, isolated by hotel ID and session ID. It shall record the process ID and status on the chat session, and shall start a new process from the stored messages and state when the process is missing. |
| FR-314 | The platform shall keep a shared state document for each chat with the guest's choices (dates, guests, room type, meal plan, rate plan, guest name and email) and the booking flow, and shall let every agent of the chat read it. |
| FR-315 | An agent shall change the shared state only through the update state tool. Governance shall allow the write only for a field the agent owns and only for values that pass the type check and, for a room, meal plan or rate plan, were returned by a tool in the chat. Only system tools and the background payment job shall write the booking flow. |
| FR-316 | Every state write shall name the version it read and shall be refused if the stored version has changed. The agent shall read the state again before trying once more. An approved write shall be saved at once, and a run that fails later shall leave earlier approved writes saved. |
| FR-317 | The shared state shall hold no card data, raw tool results or model reasoning. The guest's name and email in it shall be shown to the model only as placeholders, and shall be deleted or anonymised with the chat. |
| FR-318 | A Coordinator process shall handle one run at a time. A message that arrives during a run shall wait for it. |
| FR-319 | The platform shall stop a Coordinator process that has been idle longer than the idle timeout and shall record its status. The next message of that chat shall be answered by a new process without the guest repeating anything. |
| FR-320 | The platform shall allow one booking per chat session. A repeated booking request with the same idempotency key shall not create a second booking. |
| FR-321 | The platform shall load only the specialized agents of the chat's hotel that have the status live, and only their approved tools, and shall check this again at the start of every run. |

| Process | Main SRS requirements |
|---|---|
| 1.0 Secure guest request | FR-106, FR-112, NFR-52, NFR-51, NFR-03, NFR-09, NFR-15 |
| 2.0 Run Coordinator and agents | FR-10 to FR-16, FR-118, FR-20, FR-84 to FR-92, FR-255 to FR-257, FR-259, FR-126 to FR-131, FR-137, FR-199, FR-204 to FR-209, FR-215 to FR-218, FR-289 to FR-299, FR-309 to FR-312, FR-313 to FR-321, AI-17, AI-01, AI-04, AI-06 to AI-08, NFR-49, AI-11, AI-12, NFR-15, NFR-38 |
| 3.0 Govern tool calls and replies | FR-93, FR-97, FR-101, FR-102, FR-109, FR-111, FR-168, FR-289, FR-290, FR-294, FR-296, FR-297, FR-310, FR-315, FR-316, FR-191 to FR-193, FR-201, FR-203, FR-208, FR-209, FR-232, FR-235, FR-236, FR-238 to FR-241, FR-247, FR-248, AI-02, AI-03, NFR-51, AI-11, NFR-23 |
| 4.0 Run tools and fetch data | FR-301 to FR-308, FR-23 to FR-33, FR-84 to FR-92, FR-93 to FR-103, FR-256, FR-257, FR-259 to FR-266, FR-104, FR-107, FR-113, FR-122, FR-227 to FR-236, FR-242, FR-316, FR-320, NFR-31, NFR-38 |
| 5.0 Secure admin access | FR-83, FR-108, FR-173, FR-195, FR-223, FR-277 to FR-279 |
| 6.0 Manage platform settings | FR-301 to FR-308, FR-18 to FR-22, FR-57 to FR-70, FR-72 to FR-74, FR-92, FR-108, FR-123, FR-129, FR-138, FR-141, FR-180 to FR-183, NFR-10, FR-214 to FR-226, FR-291 to FR-299, FR-227 to FR-246, FR-268, FR-269, FR-271, FR-272 to FR-276, FR-282 to FR-284, FR-321, AI-14, AI-15 |
| 7.0 Send transcript email | FR-139, FR-141 to FR-143, FR-145 to FR-149, FR-176, NFR-33 |
| 8.0 Review sessions and audit logs | FR-75 to FR-81, FR-83, FR-123, FR-173 to FR-176, FR-210 to FR-212, FR-245, FR-262, FR-286, NFR-17, NFR-42 |
| 9.0 Handle data requests and retention | FR-05, FR-115, FR-116, FR-175, NFR-55, FR-285 to FR-287, NFR-56, NFR-07, NFR-12, NFR-35 |
| Chat Session Store | FR-313 to FR-320, FR-04, FR-05, FR-08, FR-09, FR-146, FR-148, FR-261, FR-262, FR-264, AI-06, AI-07, NFR-07, NFR-35 |
| Config Store | FR-301 to FR-306, FR-57 to FR-70, FR-72 to FR-74, FR-182, FR-215 to FR-226, FR-291 to FR-299, FR-227 to FR-246, FR-105, FR-108, FR-321 |
| Audit Store | FR-79 to FR-81, FR-121, FR-123, FR-167 to FR-176, NFR-28, NFR-29, NFR-42 |
| Hotel Policy Index | FR-19, FR-104 to FR-108, FR-113, FR-132, NFR-02 |
| Langfuse traces | FR-171, FR-204 to FR-212, FR-245, NFR-56, NFR-28, NFR-30, NFR-34 |
| Hotel data separation (all stores) | FR-105, FR-106, NFR-53, NFR-02, LIM-04 |

---

## 12. Assumptions and Open Points

### 12.1 Implementation constraints confirmed by repository review

- Chat model: NVIDIA NIM (`NVIDIA_BASE_URL`, `NVIDIA_MODEL`, `NVIDIA_API_KEY`); embeddings: Ollama (`OLLAMA_BASE_URL`, `OLLAMA_EMBEDDING_MODEL`). OpenRouter is not used by the current runtime.
- Agent runtime: a single Coordinator ReAct loop with seven built-in agents and specialized agent records. Do not model each agent as a separate operating-system process or claim independent nested agent loops.
- Persistence: MongoDB models include sessions, shared state, widget configuration, agents, hotel information, audit logs, and guardrail logs. Hotel document uploads and ChromaDB vectors are filesystem-backed. Langfuse is optional.
- Payment: the implemented adapter fetches the active PayPlus gateway and requests a hosted session through the PMS. Polling code is gated by the presence of an injected status reader. No payment success, booking confirmation, or recovery case should be represented as active product behavior.
- PMS reservation writes: ADR-035 governs. `/api/reservation/booking-feed` is not assumed to be a guest reservation endpoint. Verify method, path, tenant authorization, request/response schema, idempotency, and payment status before enabling writes or claiming booking completion.
- Specialized tools: the control panel accepts Python snippets and writes tool modules to the backend filesystem. This is a privileged code execution surface; do not describe custom tools as merely declarative API configurations or as isolated sandboxed code.
- Session APIs expose listing, detail, rating, deletion, message sync, and email updates; authentication/tenant checks vary by route. Do not claim comprehensive role isolation or GDPR workflows based solely on these endpoints.

### 12.2 Target design questions retained from the original document

**Please confirm or answer:**

1. **Model configuration and language quality.** Current chat uses the configured NVIDIA NIM model; Ollama supplies embeddings. Model choice, fallback behavior, and quality targets in English, Sinhala, and Tamil remain deployment/product decisions, not OpenRouter configuration.
2. **Response time risk.** Every step is one model call, and each delegation adds a round trip: the Coordinator decides, the agent works, and the Coordinator decides again before it can write the reply. The first message of a chat also has to start a process and build the agents before the first call. NFR-15 (v1.01) asks for a typing sign within 1 second and the checked reply within 6 seconds (8 when checking availability). The reply is shown only after the reply check (3.5), so the model's tokens are not streamed. The SSE stream carries status events during the run and the checked reply at the end (ADR-028), so the guest sees progress before the reply arrives. Reasoning adds time and tokens to every call, and a model with several delegations may still miss this. The reasoning level is the main setting to tune. Please confirm whether to cap steps lower or relax the target after the pilot, and whether the process start time for the first message is acceptable (point 22).
3. **Rule-based injection filter.** With no classification model, the filter in 1.0 catches known patterns only. NFR-51 asks for 98%. This design relies on the layered defence in section 10 to reach it. Please confirm that attack tests (NFR-54) will be the proof.
4. **Typed confirmation.** The Confirm button is the safest confirmation. A typed "yes" depends on the model judging that it is clear (FR-93). Please confirm whether typed confirmations stay allowed.
5. **Booking flow and shared state in one document.** In the Database Design the facts the guest chose (`shared`) and the money and booking steps (`booking_flow`) are two parts of one `agent_states` document, kept apart from the chat messages. Please confirm: (a) any agent may read the whole document, including `booking_flow`, as the Database Design says; (b) the write protection of `booking_flow` is enforced by 3.1 and by the tools, because MongoDB does not protect one part of a document from another.
6. **Run record in Langfuse.** The earlier design stored the agent run ledger in the Audit Store (FR-204 to FR-212, NFR-42). The Database Design stores only `audit_logs` in MongoDB and sends agent, LLM and tool traces to Langfuse. Please confirm: (a) Langfuse is the run record and the source for replay in 8.0, including delegations, state writes and guardrail decisions (FR-168, FR-207); (b) Langfuse keeps traces for 24 months and is tamper-evident enough for NFR-42, or an `agent_runs` collection is added; (c) a booking, payment and email can be linked to their trace (FR-211).
7. **Transcript email.** The email is sent through the HotelMate PMS email service (FR-139). The exact PMS endpoint for sending it is still to be confirmed. The SuperAdmin copy of transcripts (old FR-140, FR-144) was removed, because only the guest receives a message. The address comes from `shared.guest_email`. The consent flag is not in the Database Design (point 25).
8. **The RAG vector database product.** Decided: ChromaDB (ADR-026), as the code uses today. The fields work for any store, so a later move stays possible. Hybrid search needs a check against the ChromaDB version in use (point 28).
9. **Embedding model.** Hotel information needs embeddings for the RAG index. The embedding model is not chosen. It must support English, Sinhala and Tamil, because the index is per language and the guest is answered in their own language (ADR-031). It is recorded in `hotel_information.indexing.embedding_model`, and a new model means re-indexing.
10. **Run limits.** The values in rule 9 are proposed and, like the SRS targets, are to be confirmed after the pilot. A call to a specialized agent now counts as a delegation, so the separate limit of 4 specialized agent calls is gone.
11. **Model capacity and cost.** NVIDIA NIM limits and costs, configured concurrency, and process/memory capacity need deployment sizing. No evidence in this repository establishes the target load or spend cap.
12. **Refunds and recovery.** Confirmed: the hotel refunds in the payment provider's own portal and the platform only lists the case (FR-262, LIM-21).
13. **PMS functions.** Please confirm whether the PMS can hold a room, accept a booking source and chat reference, and accept arrival time and notes. The SRS gives a fallback for each (FR-257, FR-260, FR-263).
14. **Data request identity.** Confirmed: for a later data request the Owner matches the confirmed email and booking ID (FR-285).
15. **Proposed values.** Recovery retry 10 minutes, polling grace period 5 minutes, upload limits (FR-261, FR-266, FR-268; the Database Design proposes 10 MB). The payment link expiry is set by PayPlus. There are no booking limits other than one booking per chat. The pilot size and length are not fixed. The initial languages are English, Sinhala and Tamil (SRS 1.6).
16. **Coordinator and seven default agents.** Because every agent output goes back to the Coordinator, one booking request that needs several agents costs at least two model calls per delegation (the agent's and the Coordinator's next decision). The proposed run limits are 10 steps and 4 delegations (rule 9, FR-254). Please confirm the limits and the response targets after the pilot. Please also confirm (a) that the rates tool is split into a rates tool and a meal plans tool (9.10), and (b) that Upselling and Payment are default agents like the others.
17. **Specialized agents (changed in v1.03).** The Coordinator and the seven default agents are fixed in code, and the Owner builds specialized agents (FR-291 to FR-299). Please confirm: (a) Owners cannot edit default agent instructions, so tone and reply length come only from the widget reply style (FR-68) and hotel-specific rules go into specialized agents; (b) every tool of a specialized agent is a Python function that ships with the platform and is chosen by the Owner, so a tool that does something new needs a platform release (the Database Design stores no custom tool definitions); (c) a new specialized agent, or a new or changed tool, needs SuperAdmin approval (`approval_status`), while an instruction-only change needs only the test set and the Owner's confirmation (FR-297); (d) specialized agents are called by the Coordinator and are no longer attached to default agents, so FR-295 (reuse by attachment) falls away; (e) the proposed limit of 10 specialized agents per hotel; (f) each call adds model calls, so the response targets (NFR-15) need the same pilot check as point 16.
18. **Agent catalog and choosing by description.** The Coordinator chooses agents by reading descriptions (FR-309, FR-310). Please confirm: (a) the catalog is sent in the prompt of the Coordinator, which adds tokens and adds to the response time risk in point 2, so its size (seven default agents, up to 10 specialized agents and about a dozen tools) should be checked against the chosen model (point 1); (b) routing accuracy is measured by the routing questions in the test set (FR-312), and a target for it (for example the same 95% as NFR-69) is still to be agreed; (c) the wording of the agent and tool descriptions is part of the build and of the Owner's work, and is tested, because a vague description sends a guest to the wrong agent; (d) the `agents` document has no version or update time, so the process reads the live specialized agents again at the start of each run instead of comparing versions.
19. **Coordinator pattern.** One Coordinator receives every message, calls agents and writes every reply. Decided: there is no separate Welcome agent, so the Coordinator and seven default agents are the main agents, and the SRS has been aligned (AI-17, FR-206, FR-215, FR-290, FR-296, FR-309, FR-310 and the widget chip requirement FR-64, with FR-65 removed). Please confirm: (a) agents never talk to the guest, so the Coordinator words every reply and agent outputs may carry chat items (summary, form, payment page); (b) delegations are made one at a time, with no parallel delegation; (c) a widget chip sends its text to the Coordinator like a typed message and has no agent setting (FR-64); (d) the Coordinator is the single point of routing, so its instructions and the agent descriptions get the most test coverage; (e) the SRS wording "worker agent" is changed to "default agent".
20. **Hosted LLM.** Guest prompts are sent to NVIDIA NIM. Confirm the applicable provider data terms and privacy review; masking utilities exist, but their coverage and legal sufficiency require validation.
21. **Shared state (changed in v1.03).** The shared state has the fields in the Database Design. Please confirm: (a) the field ownership in 6.1, in particular that only the Coordinator and the Availability check agent write the stay fields and each default agent writes only the field it owns; (b) `guest_name` and `guest_email` are in the state and are written by the guest details form tool (a new system tool that this version adds to the Booking agent), and the model sees placeholders; (c) an approved update is saved at once, so after a run that fails the state can be ahead of the last reply the guest saw. The v1.01 design saved the state at the end of the run to avoid this; (d) a change of dates clears `room_type`, `meal_plan` and `rate_plan_id`; (e) because `agent_states` has no field for the IDs that tools returned, the check that a selected value came from a tool uses a list that the process keeps in memory, and after a restart the agent calls the tool again. `language`, `residency` and `country` are now fields of `shared` (ADR-029, ADR-031). The Database Design still has no fields for the goal and open tasks, arrival time, special requests, children's ages, the chosen packages or the summary content. They stay in the chat history until fields are added (point 25).
22. **Coordinator process.** Each chat has its own operating-system process. Please confirm: (a) the idle timeout that stops a process (FR-08 default 30 minutes; v1.01 proposed 10 minutes for dropping a runtime from memory) and that a stopped chat is picked up again by a new process from `chat_sessions` and `agent_states`; (b) the number of processes one server can hold, and how the first message is kept within the response target while a process starts (for example by keeping a spare process ready); (c) if the backend runs on more than one server, `coordinator_pid` is valid only on the server that started it, so a `coordinator_host` field is added and a message is routed to that server or its process is stopped and a new one started; (d) how a stuck or crashed process is found and set to `failed` (the cleanup job only sees the status and `last_active_at`); (e) the process starts with the hotel ID and session ID only and its credentials are limited to what the Coordinator needs.
23. **Database layout.** Please confirm the layout of the Database Design: `chat_sessions` with embedded messages and the rating, `agent_states` with `shared` and `booking_flow`, `audit_logs` only, `agents` for specialized agents only, `hotel_information` with its indexing state, and `hotel_policy_index` in the vector database. Please also confirm that the Coordinator, the default agents and the predefined tools ship with the platform release and are not stored in the database, and that existing `supervisor` and `default` agent documents are removed once.
24. **SRS alignment (new).** These SRS items no longer match this design and need a change in SRS v1.04: FR-292 to FR-297 and FR-295 (agents attached to workers; now called directly by the Coordinator); FR-206, FR-215, FR-290, FR-296 ("worker agent" now "default agent"); FR-168 and FR-204 to FR-212, FR-224 (run ledger and guardrail decisions now in Langfuse, not the Audit Store); FR-227 to FR-246 (custom tools with an endpoint, secrets and response fields; now Python functions shipped with the platform); FR-75 (the session list needs language, agent used and outcome, which are not fields of `chat_sessions`: the outcome can come from `booking_flow.step` and the agent used from the trace); and the new FR-313 to FR-321 in section 11.
25. **Settings and fields with no collection yet (new).** The Database Design has no place for: languages, switches and policies (idle timeout, retention period, quote validity, payment mode, polling grace period, run limits, package offers, transcript email at chat end), hotel onboarding (PMS connection, widget domains, payment account, email sender, time zone, contact details), the API settings of the default agents' PMS tools (FR-301), the AI test set and reports, the widget settings other than logo, theme and chips (greeting, position, font, offline text, reply style), the secrets of tools that call a hotel's own API, the transcript consent flag, the retention date of a chat, and the language and status of a chat. Please say where each of these lives (the PMS, platform configuration, or new collections).

26. **Tentative booking (new, ADR-029).** Please confirm: (a) the PMS can create a booking with tentative status and later confirm it after payment, and which endpoint does each; (b) what happens to an unpaid tentative booking: the PMS releases it after a time, or it stays until the hotel releases it (this design lists it as `unpaid_tentative` and does not cancel, LIM-21); (c) whether the hold time is the payment expiry plus the grace period (proposed); (d) whether deposit and pay-at-hotel modes (FR-265) stay, because the project notes describe full payment only, and which booking status a pay-at-hotel booking gets; (e) the guest sees a tentative booking as "reserved, awaiting payment" with the PMS reservation reference.
27. **PMS sign-in (new, ADR-030).** Please confirm: (a) how the PMS token role values map to SuperAdmin, Owner and Admin; (b) the token lifetime, and so how soon a user removed in the PMS loses access (the earlier target was 1 minute, NFR-50); (c) the PMS login gives the extra check (MFA) for every role; (d) Owners add and remove their Admin users in the PMS, so the control panel has no user screen. The SRS items FR-195, FR-277 to FR-279 and NFR-50 need a change.
28. **Hybrid search and plan-then-execute (new, proposed).** (a) ADR-032: the ChromaDB version in use must support a keyword (sparse or BM25) match next to the vector match, or a keyword index is kept beside it. Please confirm. (b) ADR-033: please confirm that the Coordinator writes a short plan in its first decision, and that the pilot compares it with plain ReAct on the multi-step test questions.
29. **PMS API and tool contract mapping (ADR-035).** Confirm room/rate/meal/package inputs and responses, guest reservation creation/confirmation, and authoritative payment status. The hosted payment-session response currently supplies the checkout link. The polling service requires a verified status reader. Treat `/api/reservation/booking-feed` and any status fields as unverified until the PMS confirms their semantics. Do not report booking/payment success without validated API results.
30. **README alignment (new).** Keep the DFD/ADR model of one Coordinator and seven default agents as the canonical roster. Reconcile the README's eight-agent list, which includes a Welcome Agent, with this model and the SRS. Also reconcile its claim that PayPlus status polling is not implemented with the payment flow described here and the current background polling service.

**Assumptions:**
- The reply path is the reverse of the request path (2.6 back through 1.0 to the guest).
- Hotel isolation (FR-105, FR-106) is enforced by the hotel from the system in 1.0 and the hotel scope on every tool, setting, search and store.
- The chat model is an external NVIDIA NIM service configured through the `NVIDIA_*` settings; Ollama is used for embeddings.
- Section 8 keeps the shared, hotel-filtered stores. LIM-04 flags hotel separation as a high-risk area, so NFR-53 tests must pass before every release.
- The scheduled retention job (9.0), the cleanup job for idle processes and the idle timer run inside the platform.

---

## 13. Glossary

### 13.1 Data stores and processes

| Term | Meaning |
|---|---|
| Chat Session Store | Holds two collections: `chat_sessions` (history, rating, process id and status) and `agent_states` (the shared state and the booking flow). |
| Config Store | Holds three collections: `chatwidget_config`, `agents` (specialized agents) and `hotel_information` (sources of hotel information). Users are not stored: the HotelMate PMS manages them (ADR-030). |
| Audit Store | Holds `audit_logs`, the record of admin and system actions. Append-only. |
| Hotel Policy Index | The RAG vector database of approved hotel information (`hotel_policy_index`), built from `hotel_information`. |
| 1.0, 2.0 ... | Level 1 processes. 2.1, 2.2 ... are Level 2 steps inside process 2.0. |
| DFD | Design Specification Document. This document: the architecture, data flows, data stores and technical design of the platform. |
| External entity | A person or system outside the platform, such as the Guest. |
| Data flow | Data moving from one place to another. Shown as a labelled arrow. |

### 13.2 AI terms

| Term | Meaning |
|---|---|
| AI | Artificial intelligence. Here, the Assistant that talks to guests. |
| ML | Machine learning. This platform uses a ready-made model, does no training and has no classification model. |
| LLM | Large language model. The current chat model is reached through NVIDIA NIM. |
| Reasoning model | A model that works out its answer step by step before replying. Its raw reasoning is not shown, stored or logged. Only the short reason of each decision is recorded. |
| Agent | A part of the Assistant with one job and four items: a name, a description, instructions and tools (FR-291). The Coordinator and the default agents are fixed in the code. Specialized agents are built by the Owner and stored in the database. |
| Main agent | One of the eight agents in the code: the Coordinator and the seven default agents (FR-215). Only the Coordinator talks to the guest. Nobody can change a main agent in the control panel, except that the SuperAdmin can set the API call of its PMS tools (FR-216, FR-301). |
| Default agent | One of the seven agents in the code that do a piece of work for the Coordinator with their own tools: Hotel information, Availability check, Rate plan selection, Meal plan selection, Upselling, Booking and Payment. Called a worker agent in v1.00 to v1.02 and in the SRS. Returns an output to the Coordinator. Never talks to the guest and never delegates. Created inside the Coordinator process the first time it is needed. |
| Specialized agent | An agent the Owner builds in the control panel for one hotel and that is stored in the `agents` collection. It does one focused piece of work for the Coordinator, never talks to the guest, never calls another agent, and uses only its own approved tools (FR-292, FR-296). |
| Agent record | The four items of an agent (name, description, instructions, tools). For a specialized agent it is one `agents` document with the tools embedded (FR-291). |
| Coordinator pattern | One agent (the Coordinator, named the Supervisor in v1.00) receives every guest message, works as a ReAct loop, calls default and specialized agents as agent tools, reads their outputs and writes the reply. Agents never talk to the guest or to each other. No routing table, keyword list or classifier picks the agent: the Coordinator reads the agent catalog. |
| ReAct | A way for an agent to work: reason about what to do, act by calling a tool or an agent, read the result and reason again, until it can answer. The Coordinator uses it to choose agents. Each agent uses it to choose its tools. |
| Shared state pattern | Agents share facts by reading and writing one state document, not by passing text to each other. Writes go through state tools that governance checks, with a version check. |
| Agent tool | A default agent or specialized agent wrapped as a tool of the Coordinator. Its name and description are the agent's name and description. Calling it is a delegation. |
| Coordinator process | The operating-system process allocated to one chat session. It builds the Coordinator agent from the codebase, creates default agents when needed, loads the hotel's live specialized agents, holds the chat history in memory and answers every message of that chat, one at a time. Its id and status are kept on the chat session (`coordinator_pid`, `coordinator_status`). It is stopped by a cleanup job when idle. |
| Shared state | The `agent_states` document of one chat. Its `shared` part holds what the guest has chosen so far (dates, guests, room type, meal plan, rate plan, guest name and email). Its `booking_flow` part holds the money and booking steps. Any agent may read it. Agents update `shared` only through the update state tool, checked by governance, with a version check. |
| State tools | Read state and update state. The only way an agent reads or changes the shared state. |
| Agent catalog | The list built by 2.1 when the Coordinator process starts from the default agents (code) and the hotel's live specialized agents (database): each agent's name and description, and the name and description of each of its tools. The Coordinator reads it to choose which agent to call (FR-309). |
| Agent description | The text that says what an agent is for, what data its tools can get and when to use it. The Coordinator reads it to decide when to call the agent (FR-291). |
| Tool description | The text that says what a tool does, which data it returns or changes and when to use it. Agents read it to decide whether to use the tool and to know what data an agent can get (FR-291). |
| Payment agent | The built-in agent that can request a hosted PayPlus session through the PMS. The polling service starts only with a verified status reader; payment confirmation is not guaranteed by the current configuration. |
| Coordinator agent | The entry agent, built from the codebase. The only agent that talks to the guest. Greets, understands, answers simple questions, declines off-topic requests, reads the agent catalog, calls agents and writes the final answer. |
| Task brief | The short message the Coordinator sends with a delegation: the task, the details the agent needs and the permissions given (FR-206). |
| Agent output | What a default or specialized agent returns to the Coordinator: findings, any need for more guest details and any item for the chat. Treated as data. Called a worker result in v1.01 and v1.02. |
| Delegation | The Coordinator giving one task to one default or specialized agent with a task brief. Control returns to the Coordinator with the agent's output. The Coordinator chooses the agent from the agent catalog. |
| Run | One agent run started by a guest message. It has a run ID. |
| Scratchpad | An agent's own record of its decisions, tool requests and results for one run. The shared state is separate: it lasts the whole chat. |
| Tool | An action an agent can ask for, such as "check availability". Every tool is a Python function that ships with the platform. |
| Predefined tool | A built-in tool: hotel information, availability, rates, meal plans, packages, booking, payment, state. |
| Specialized agent tool | A tool chosen by the Owner for one specialized agent, stored in the agent's document with its function location and approval status (`draft`, `tested`, `approved`). Only approved tools run. |
| Governance | The checks that allow or deny every delegation, tool call and state write and check results, steps and replies. |
| Guardrail | A rule-based check that blocks or changes unsafe input, calls or replies. |
| Locked rules | Platform rules in every agent's instructions that an Owner cannot change. |
| Booking flow | The `booking_flow` part of the shared state document: the system's record of the quote, confirmation, payment, idempotency key and booking ID. Written only by system tools and the background payment job. Not an agent's decision. |
| Masking filter | A rule in the Coordinator process on every model call. It masks personal data in the prompt and drops raw model reasoning from the reply. |
| Ollama | Local embedding server used by hotel-information indexing and retrieval. `OLLAMA_EMBEDDING_MODEL` selects the embedding model; chat uses NVIDIA NIM. |
| SSE | Server-Sent Events. A one-way stream from the server to the browser over HTTPS. The chat API uses it to send status events and then the checked reply (ADR-028). |
| Prompt | The text sent to the LLM. |
| Prompt injection | A message or text that tries to make the AI break its rules. |
| RAG | Retrieval-Augmented Generation. The AI looks up hotel documents first, then answers from them. |
| Vector database | A database that finds text by meaning. Used for RAG. |
| Observability | Being able to see what the system did. Langfuse provides it. |
| Trace | A record of one step, such as an agent action, LLM call or tool call. The run record is a set of traces in Langfuse. |

### 13.3 Hotel and payment terms

| Term | Meaning |
|---|---|
| PMS | Property Management System. The hotel's main system for rooms, rates and bookings. |
| IBE | Internet Booking Engine. The HotelMate booking engine whose logic the rates follow. |
| Rate plan | A set of price rules. Chosen by hotelRatePlanID. |
| Meal plan | The meals included in a rate, for example Half Board. |
| Quote | A price shown to the guest, valid for a limited time. |
| Hotel scope | Limiting data, tools and searches to one hotel so hotels never see each other's data. |
| PayPlus | The payment provider. It hosts the payment page. |
| iframe | A page shown inside another page. The payment page appears inside the chat. |
| Polling | The payment polling service has an injected reader interface, but will not start unless a verified PMS status reader is configured. |
| Webhook | The provider sending the result by itself. Not used here. |
| Paid, no booking | A target recovery case; current code does not provide verified payment status or a live recovery workflow. |
| Recovery case | A proposed record for resolving a verified payment without a completed reservation. |
| Payment mode | How much is due at booking: full payment, a deposit, or pay at the hotel. Set per hotel. |

### 13.4 Technical terms

| Term | Meaning |
|---|---|
| API | A way for one program to ask another for data or actions. |
| REST | A common style of API that uses web requests. |
| JSON | A simple text format for sending data. |
| HTTP / HTTPS / TLS | The web protocol. HTTPS adds TLS encryption. |
| MongoDB / NoSQL | A database that stores flexible records instead of fixed tables. |
| Session | One conversation between a guest and the Assistant. |
| Idempotency key | A unique ID on a request so a repeat does not create a second booking. |
| Bearer token | A secret key sent with an API request to prove it is allowed. |
| MFA | Multi-factor authentication. The extra check at login, done by the HotelMate PMS login (ADR-030). |
| RBAC | Role-based access control. People see only what their role allows. |
| Append-only | Records can be added but never changed or deleted. |
| Rate limit | A cap on how fast requests can be sent. |
| Version | A saved copy of settings or a record, so changes can be tracked and rolled back. |
| Admin | A staff role for one hotel, added by the Owner. Sees sessions with personal details hidden. |
| OS process | A program that the operating system runs with its own memory. The platform starts one for each chat (the Coordinator process). |
| Background job | Work done by the platform outside a guest request. Payment polling code is gated on a verified status reader. |

---
