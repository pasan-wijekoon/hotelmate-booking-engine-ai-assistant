# Design Specification Document (DFD)
## HotelMate Agentic AI Platform 

**Version:** 1.00 | **Date:** 9 November 2026 |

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
Covered:
- the guest conversation path (chat widget, Supervisor and worker agents, governance, tools and data)
- the admin path (control panel, settings, hotel information, review of sessions and logs)
- the chat transcript email to the guest (the only notification the platform sends)
- guest data requests and retention
- the stores that hold sessions, settings and audit records
- payment recovery: a payment that completes after the guest has left, or when the PMS booking fails (v1.02)
- hotel onboarding, users and roles, and the AI test set (v1.02)

### 1.3 Relation to the SRS
The SRS says **what** the system must do. This document shows **how the system is designed** to do it, including how data flows. Section 11 links each process to the SRS v1.03 requirements it supports. Requirement IDs in the earlier version of this document (for example FR-44 to FR-50) no longer match the SRS and have been replaced. In SRS v1.02, seventeen requirements that described a quality rather than a function moved to SRS section 3 (new NFR-49 to NFR-56, or merged into existing NFRs). This document uses the new IDs.

### 1.4 Design decisions behind this version

| Decision | Meaning for the design |
|---|---|
| Supervisor pattern | One Supervisor agent receives every guest message, decides which worker agent should do the next piece of work, delegates a task to it, reads the result and writes the final answer. Workers never talk to the guest and never to each other. The Supervisor works in decision steps (decide, delegate, result) and each worker runs a short, bounded tool cycle. This replaces the earlier ReAct agents that handed the guest to each other. |
| Eight main agents | The Supervisor (entry point) and seven worker agents: Hotel information, Availability check, Rate plan selection, Meal plan selection, Upselling, Booking and Payment, as set by FR-215. They are fixed: name, description, instructions and tools change only through a platform release, never in the control panel (FR-216). The one exception is that the SuperAdmin can set the API endpoint, method and payload of the tools that call the PMS (FR-301). Upselling and Payment are split from Booking and are separate workers. |
| Specialized agents | Built by the Owner in the control panel, per hotel (FR-292). They carry the same four items as a main agent and are reusable: one specialized agent can be attached to several worker agents (FR-295). A worker calls one as a tool and uses its result in its own result to the Supervisor (FR-296). They never talk to the guest. |
| One agent record | Every agent, main or specialized, is one record with a name, a description, instructions and one or more tools (FR-291). |
| Agent catalog | Each agent has a name, a description and tools, and each tool has a name and a description. At the start of every run, 2.1 builds an **agent catalog** from these records. The Supervisor reads the catalog to see what each worker is for and what data its tools can get, and chooses the worker to delegate to. No routing table, keyword list or rule engine sits between the guest and the agents (FR-309, FR-310). |
| No classifier, no routing rules | There is no intent-classification step or model and no routing table. The Supervisor chooses by reading the catalog. Security filters and governance checks are rule-based. |
| No shared state | No state object is passed between agents. The only messages between agents are the task brief and the worker result. The Supervisor's memory is the chat history plus its own record of decisions and worker results for the run. A worker's memory is the chat history, its task brief and its own tool results. |
| Security and governance kept | Gate 1.0 checks every guest request. Governance 3.0 checks every delegation, tool call, tool result, step and reply. |
| Stack | Microsoft Agent Framework (a Supervisor agent and seven worker agents), OpenRouter as the LLM gateway with a reasoning-capable model (through the framework's built-in model client), and the rest of the stack unchanged (MongoDB, RAG vector database, Langfuse, Agent Governance Toolkit, PayPlus polling, Python). |

---

## 2. Architecture Overview

The platform has seven layers. Layer 1 is the frontend. Layers 2 to 7 are the backend.

![Seven-layer architecture](assets/DFD/architecture-layers.svg)

| Layer | What it does |
|---|---|
| 1 Presentation | The guest chat widget and the control panel (Owner, Admin and SuperAdmin). |
| 2 Security | Two separate gates. The AI service gate checks the login token or widget key, the hotel, the website origin, the request rate and a rule-based injection filter. The application gate checks login, the extra check (MFA) and role-based access. |
| 3 Application | Two separate services: the **Agentic AI service** (Microsoft Agent Framework, a Supervisor agent that delegates to seven worker agents chosen from an agent catalog, and the hotel's specialized agents) and the **Control panel service**. |
| 4 Governance | The Agent Governance Toolkit with rule-based checks. It allows or denies every delegation and tool call, validates inputs and preconditions, cleans tool results, limits the run and checks every reply. |
| 5 Tools | Predefined tools (hotel information, availability, rates, meal plans, packages, booking, payment) and custom tools added by the Owner per hotel and used by that hotel's specialized agents. |
| 6 Data sources | The RAG vector database (approved hotel information), the HotelMate PMS APIs (source of truth) and PayPlus. |
| 7 Persistence | MongoDB (NoSQL) with three stores: chat session, config and audit. |

Supporting services:
- **LLM through OpenRouter, with a reasoning model.** The model is a reasoning-capable model reached through OpenRouter, with reasoning switched on. The Microsoft Agent Framework has a built-in model client, so the agents call the model directly and there is no separate reasoning service. The model's reasoning is used inside each step, and where the model needs it between the steps of one run it is passed back to the model from memory. It is never shown to the guest, stored or logged. Only the short written reason of each decision is recorded (FR-205). Every model call passes a **masking filter** in the Agentic AI service. It masks personal data in the prompt and drops the raw model reasoning from the reply before anything is stored or logged. If OpenRouter is unavailable the guest sees the contact message (AI-09). No backup model is set (open point 1).
- **Langfuse** receives traces of agent runs, LLM calls and tool calls (speed, cost and observability).
- **Email through the PMS.** The chat transcript is sent to the guest through the email service that belongs to the HotelMate PMS (FR-139, FR-147). It is not a separate system. The platform sends no confirmation emails, no SMS and no owner alerts (LIM-18).

---

## 3. Diagram Notation

| Shape | Meaning | Example |
|---|---|---|
| Beige rounded box | External entity: a person outside the platform | Guest, Owner, SuperAdmin |
| Green rounded box | External system outside the platform | HotelMate PMS APIs, LLM, Langfuse |
| Purple rounded box with a number | Process: something that changes or moves data | 2.0 Run Supervisor and workers |
| Amber rounded box, named for the store | Data store: where data rests | Chat Session Store |
| Dashed purple frame | A group that works as one: the worker agents in 2.0, the governance layer in 3.0 | Worker agents |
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
| Owner | Person | Owns the hotel. Sets branding, hotel information, specialized agents and custom tools, and reviews sessions and logs. |
| SuperAdmin | Person | Runs the platform. Approves custom tools, models and go-live, controls switches and sees security alerts. |
| HotelMate PMS APIs | System | Source of truth for rooms, rates and bookings. Also sends the chat transcript email to the guest through its email service. REST with JSON. The SuperAdmin sets the endpoint, method and payload of each main agent tool that calls it (FR-301). No backup endpoint. |
| PayPlus | System | Hosted payment page. The platform creates the payment and polls for the result. |
| Hotel's own APIs | System | Endpoints the Owner connects as custom tools (for example a spa system). |
| LLM (OpenRouter) | System | Hosted model gateway reached over HTTPS, serving a reasoning-capable model. Gives the agents their reasoning. Receives only masked prompts. |
| Langfuse | System | Receives traces for observability. |

### 4.2 Context data flows

| From | To | Data |
|---|---|---|
| Guest | Platform | Guest message |
| Platform | Guest | Reply |
| Owner | Platform | Settings change, hotel information, review request |
| Platform | Owner | Confirmation, sessions and logs |
| SuperAdmin | Platform | Approvals, switches, go-live sign-off |
| Platform | SuperAdmin | Alerts, results |
| Platform | PMS APIs | REST requests (rooms, rates, bookings) |
| PMS APIs | Platform | JSON responses |
| Platform | PayPlus | Create payment request, then status polls |
| PayPlus | Platform | Payment status |
| Platform | Hotel's own APIs | Custom tool requests |
| Hotel's own APIs | Platform | Custom tool responses |
| Platform | LLM | Prompts |
| LLM | Platform | Model replies |
| Platform | Langfuse | Traces of agent runs, LLM calls and tool calls |
| Platform | PMS APIs | Transcript email to send |
| PMS APIs | Platform | Delivery status |

---

## 5. Level 1: Main Processes

### 5.1 Guest path

![Level 1 guest path](assets/DFD/level1-guest.svg)

Results, refusals and stop signals return to the agent along the dashed path. The final reply returns to the guest along the same path in reverse, after the reply check in 3.0.

### 5.2 Admin path

![Level 1 admin path](assets/DFD/level1-admin.svg)

Saved settings are loaded from the Config Store by the Agentic AI service at the start of each run (see 6.1).

### 5.3 Transcript email, data requests and retention

![Level 1 transcript email, data requests and retention](assets/DFD/level1-support.svg)

### 5.4 Process descriptions

| ID | Process | What it does | Layer |
|---|---|---|---|
| 1.0 | Secure guest request | Checks the token or widget key, takes the hotel from the system (never from guest text), checks the website origin and request rate, and applies the rule-based injection filter. Passes on only a verified turn. | 2 |
| 2.0 | Run Supervisor and workers | Prepares the run and the agent catalog (each worker's name and description, and each tool's name and description). The Supervisor agent receives every guest message. By reading the catalog it either answers or delegates a task to the worker whose description and tools fit (Hotel information, Availability check, Rate plan selection, Meal plan selection, Upselling, Booking or Payment), reads the worker's result, and may delegate again. Workers use the LLM and their own tools, never talk to the guest and never delegate to each other. A worker may also call a specialized agent attached to it, chosen from the catalog, and use the result. The Supervisor writes the final answer, and the run ends with it. | 3 |
| 3.0 | Govern tool calls and replies | Allows or denies every delegation and tool call, validates inputs and preconditions, cleans tool results, limits steps and checks the final reply. | 4 |
| 4.0 | Run tools and fetch data | Runs approved tools. Searches hotel information, reads from and books through the PMS (REST/JSON), creates and polls payments with PayPlus, and calls custom tools. Payment polling and booking completion run as a background job that does not depend on the chat being open (see 9.4 and 9.11). | 5, 6 |
| 5.0 | Secure admin access | Checks admin login, the extra check (MFA), session timeout and role-based access before any change or review. | 2 |
| 6.0 | Manage platform settings | Validates, tests, approves and saves changes as versions, and writes an audit record. Covers hotel information, widget settings, specialized agents, custom tools, the API settings of the main agents' PMS tools (SuperAdmin only), languages, switches, hotel onboarding settings, users and roles, and the AI test set. | 3 |
| 7.0 | Send transcript email | Sends the chat transcript to the guest through the PMS APIs, when the guest asks for it or when the chat ends. Checks the confirmed address, the guest's consent, the request limit and masking first. | 3 |
| 8.0 | Review sessions and audit logs | Lists, filters, opens, exports and replays sessions and runs, and lists payment recovery cases ("paid, no booking") and open data requests. Personal data is masked by role. | 3 |
| 9.0 | Handle data requests and retention | Completes guest requests to see or delete data after the guest's identity is checked (in chat, or matched by the Owner), and deletes or anonymises old chats and traces on schedule. Booking and audit records keep no contact details (FR-287). | 3 |

---

## 6. Level 2: Process Details

### 6.1 Process 2.0: Run Supervisor and worker agents

![Level 2 process 2.0 run Supervisor and worker agents](assets/DFD/level2-conversation.svg)

| ID | Process | What it does |
|---|---|---|
| 2.1 | Prepare run | Creates the run ID (FR-204). Reads the chat history from the Chat Session Store and the hotel's settings from the Config Store: the live version of each specialized agent and the worker agents it is attached to, the tools allowed for this hotel and agent, and the switches. The eight main agent records come with the platform release. Builds the agent catalog from these records and gives it to the Supervisor (FR-309). Gives the Supervisor its starting context. Only 2.1 reads the stores. |
| 2.2 | Supervisor agent | Entry point for every guest message and the only agent that talks to the guest. Greets, understands the request, asks one clarifying question if needed and declines off-topic requests. For anything else it reads the agent catalog (the worker descriptions and the descriptions of their tools, which show what data each worker can get) and either answers simply or delegates a task to the worker that fits (2.3, 2.4, 2.7 to 2.10, 2.12). It reads each worker's result, may delegate again, and writes the final answer for the turn. No routing rule or classifier is involved. |
| 2.3 | Hotel information agent | Worker agent. Answers from approved hotel information and returns the answer to the Supervisor. If it has no answer it says so in its result, and the Supervisor follows AI-08: ask, offer related information, then show contact details. |
| 2.4 | Booking agent | Worker agent. Suggests alternatives and room combinations, builds the booking summary, requests the guest details through the chat form, records the guest's confirmation and creates the booking where no payment is needed. Returns each result to the Supervisor. When packages fit the stay or payment is needed, it says so in its result, and the Supervisor delegates to the Upselling or the Payment agent. |
| 2.6 | Finish run | Takes the checked reply from 3.5, writes the messages to the Chat Session Store, writes the run record to the Audit Store, sends traces to Langfuse, and returns the reply to the guest. Only 2.6 writes the stores. |
| 2.7 | Availability check agent | Worker agent. Finds free room types for the dates, guests and number of rooms. If details are missing it returns which ones (FR-11), and the Supervisor asks the guest. It never passes the guest on: when the next need belongs to another worker (for example a rate plan, or alternatives when nothing is free), it returns its result and the Supervisor decides. |
| 2.8 | Rate plan selection agent | Worker agent. Gets the valid rate plans for the chosen room and stay (picked in code, technical rule 6) and returns each with its total, taxes, fees and cancellation terms, so the Supervisor can help the guest choose one. If the rate rules need residency or children's ages it returns that need (FR-256). It never passes the guest on. |
| 2.9 | Meal plan selection agent | Worker agent. Returns the valid meal plans for the chosen room and rate plan, each with its total, so the Supervisor can ask the guest to choose, one question at a time (FR-250). Uses a meal plan the guest has already named. It never passes the guest on. |
| 2.10 | Payment agent | Worker agent, split from the Booking agent. Used when payment is needed. Sends the payment link, returns the hosted payment page for the chat, and checks the payment status. Never handles card data (FR-100). The background job, not the agent, keeps polling PayPlus and completes the booking (9.4). |
| 2.11 | Specialized agents | The hotel's own agents, built by the Owner and reusable. Each has a name, description, instructions and one or more tools (FR-291). Called as a tool by an attached worker agent with a short task. The worker decides to call it by reading its description and its tools' descriptions in the catalog. It works through its own short tool cycle using only its own tools and returns a result to the worker that called it. It never talks to the guest, never delegates and never calls another agent (FR-296). |
| 2.12 | Upselling agent | Worker agent, split from the Booking agent. Returns the hotel's packages that fit the stay while the guest is booking. The Supervisor offers them lightly, with no repeat after a "no" (FR-84 to FR-89), and lets the guest add or remove them before confirming (FR-87, FR-90). |

The newer agents are numbered 2.7 to 2.12 so that 2.6 (Finish run) keeps its number. Number 2.5 (the former Reasoning service) is no longer used and is not reused. 2.11 stands for all of the hotel's specialized agents.

**How the Supervisor pattern works.** One guest message starts one run. The Supervisor works in decision steps, and every worker works in a short tool cycle inside the step that delegated to it:

1. **Decide.** The Supervisor reads the guest's message, the chat history, the agent catalog and the worker results so far, and decides the next move: ask one clarifying question, decline, answer simply, delegate a task to one worker, or write the final answer. It records a short written reason with the decision (FR-205). The model's raw internal reasoning is not stored.
2. **Delegate.** For a delegation it sends one worker a **task brief**: the task, the details the worker needs, and the permissions given (FR-206). Delegations are made one at a time, in order. A delegation is a request, not a tool run: 3.1 checks it and 3.4 counts the step.
3. **Work.** The worker asks for one tool call at a time, or calls an attached specialized agent. 3.1 and 3.2 allow or deny each call. If a call is approved, 4.0 runs it and the cleaned result (3.3) goes back to the worker. If it is denied, the worker receives a refusal with the reason. The worker never runs a tool itself.
4. **Return the result.** When the worker has what the task needs, or cannot do it, it returns a **worker result** to the Supervisor. The result holds the findings, any need for more guest details, and any item the chat should show (options, summary, form, payment page). It passes through 3.3 and reaches the Supervisor as data, never as instructions (FR-192).
5. **Repeat or finish.** The Supervisor may delegate again, to the same worker or another, or write the final answer. The run ends with the final answer, or when a limit stops it.

**One voice.** Only the Supervisor writes to the guest. A worker never replies to the guest and never delegates to another worker. A worker that is asked for something outside its job returns a result that says so, and the Supervisor decides what to do next. If no worker fits, the Supervisor asks one clarifying question or declines. Items a worker returns for the chat (the booking summary with its Confirm button, the guest details form, the payment page) are placed in the reply unchanged, and prices and facts in the Supervisor's wording are still checked by 3.5 against the run's tool results.

**The agent catalog and choosing by description.** No code decides which worker gets a task: there is no routing table, keyword list, classifier or fixed order. Each agent has an agent record (name, description, instructions, tools) and each tool has a name and a description. At the start of every run, 2.1 builds an **agent catalog** from the live records (FR-309). The catalog has two views built from the same records. The **Supervisor's view** holds, for each worker, its name and description and the name and description of each of its tools. A tool's description tells the reader what data the tool can get, so the Supervisor can see, for example, that only the Availability check agent can get free room types and only the Rate plan selection agent can get valid rate plans. The **worker's view** holds the specialized agents attached to that worker, with the same items. The Supervisor reads the guest's request and its view in its Decide step, chooses the worker that fits and delegates. 3.1 only checks that the sender is the Supervisor and that the target is a live worker in the catalog for this hotel (FR-310). The catalog is part of the run context, not a separate store. It is rebuilt from the records at every run, so a changed description is used at the next run.

**Delegation.** Delegation passes one task to one worker and control comes back to the Supervisor with the result. It is the Supervisor's own choice, made from the catalog. Examples: a guest who gives dates and guests is served by delegating to Availability check, and once the guest has chosen a room the Supervisor delegates to Rate plan selection; a guest ready to pay is served by delegating to Payment. These are examples of what the Supervisor may choose, not a fixed order. When the guest has already given the details for several steps (for example a room already named), the Supervisor may delegate to several workers in one turn. Otherwise it stops and asks the guest. There is no fixed order, except for the money and booking steps, which governance enforces (9.4, 9.10). The reason for each delegation and the catalog version are written to the run record (FR-206). The number of delegations per turn is limited (rule 9 in 9.3).

**Specialized agent call.** A call is not a delegation. A worker calls a specialized agent as a tool and keeps control. It decides to call it by reading its description and its tools' descriptions in the catalog, and sends a short task and the details needed. The call is checked by 3.1 like any other tool call: the specialized agent must be live, approved and attached to that worker for this hotel (FR-297). The specialized agent runs its own tool cycle, and each of its tool calls goes through 3.1 to 3.4 as that agent's own call (FR-289). Its result returns through 3.3 as data, never as instructions (FR-192), and the worker uses it in its own result. The steps, time and cost of a specialized agent count toward the run limits, and the number of calls per turn is limited (rule 9 in 9.3). The run log records the call, the task, the result and the version of each agent used (FR-206, FR-224).

**Memory without shared state.** There is no state object, fact table or open-task list passed between agents. The only messages between agents are the task brief and the worker result. The working memory of each agent is:
- the Supervisor: the chat history loaded by 2.1 (the guest's dates, room and language are read from it by the model), and its own decisions, delegations and worker results for this run;
- a worker: the chat history loaded by 2.1, the task brief it received, and its own tool results for that task.

Nothing else carries over. A new chat starts empty (AI-07). The run log records what was loaded and what was added (FR-207).

**What the system records in code (not agent memory).** Money and booking steps cannot rely on the model's memory. The system keeps an **action record** for each booking attempt in the Chat Session Store: the quote and its expiry, the summary shown, the guest's confirmation, the payment status, the idempotency key and the booking ID. Tools write these records. Governance (3.2) reads them to decide whether a call is allowed. Agents see only the tool results, not the records.

Every agent is one agent record with the same four items (FR-291). Main agents are fixed. Specialized agents are the Owner's. The eight main agents are the Supervisor and the seven worker agents.

| Item | Main agent (Supervisor or worker) | Specialized agent |
|---|---|---|
| Name | Fixed by the platform | Set by the Owner. Unique in the hotel and different from every main agent (FR-293) |
| Description | Fixed by the platform. The Supervisor reads the workers' descriptions to decide when to delegate to a worker (FR-309) | Set by the Owner: what it does, which data its tools can get and when to use it, up to 500 characters. The calling worker reads it to decide when to call (FR-293, FR-296, FR-309) |
| Instructions | Fixed by the platform: locked rules plus the agent's job rules | Written by the Owner, with the locked platform rules added above (FR-217) |
| Tools | Fixed by the platform (table below), each with a tool name and a tool description. The Supervisor has only the delegate tool. A worker has its own tools plus the specialized agents attached to it. Only the API call of a PMS tool (endpoint, method, payload) can be set, by the SuperAdmin (FR-301) | One or more, chosen by the Owner from the read-only predefined tools and the hotel's custom tools, each with a tool name and a tool description (FR-294, FR-227) |
| Who can change it | Nobody in the control panel, except the SuperAdmin for the API settings of its PMS tools (FR-301). Everything else by platform release only (FR-216) | Owner or SuperAdmin, with tests and approval (FR-297) |
| Stored in | The platform release, listed in the AI component register | Config Store, versioned, one hotel only |
| Talks to the guest | Supervisor only. A worker returns a result to the Supervisor | No. Returns a result to the worker that called it |
| Reuse | The Supervisor chooses workers from the catalog and delegates to them | Built once and attached to many worker agents (FR-295) |

**Main agents and their fixed tools**

| Agent | Job | Tools it may request |
|---|---|---|
| Supervisor | Greet, understand, answer simply, decline off-topic, delegate to workers, write the final answer | Delegate only |
| Hotel information (worker) | Answer questions from approved information | Search hotel information |
| Availability check (worker) | Find free room types for the dates, guests and rooms | Check availability |
| Rate plan selection (worker) | Return the valid rate plans for the chosen room and stay | Get rates |
| Meal plan selection (worker) | Return the valid meal plans with totals | Get meal plans |
| Upselling (worker) | Return the hotel's packages that fit the stay | Offer packages |
| Booking (worker) | Alternatives, room combinations, summary, guest details, confirmation, booking | Suggest alternatives, suggest room combinations, show booking summary, record confirmation, create booking |
| Payment (worker) | Payment link and payment status | Send payment link, check payment status |

Only the Supervisor may delegate, and only to workers. Every worker may call the specialized agents attached to it (FR-109, FR-295). A call to a tool that belongs to another agent is refused by 3.1 (FR-289), and so is a delegation from a worker. A specialized agent can use only the tools in its own record. The Booking and Payment tools and delegation can never be chosen for it (FR-294), so the fixed money and booking steps stay with the worker agents (FR-290).

**Example catalog entries.** The wording of every main agent description and predefined tool description is fixed in the platform release, and it is what the Supervisor and the workers read. The examples below show the kind of text; the final wording is set in the build and tested with the routing questions (FR-312).

| Agent | Example description (read by the Supervisor) |
|---|---|
| Supervisor | First contact and the only voice to the guest. Greets the guest, answers simple questions, declines off-topic requests, delegates tasks to the right worker agents and writes the reply. |
| Hotel information | Use for questions about the hotel: facilities, policies, services, location and opening times. Answers only from approved hotel information. Not for prices or availability. |
| Availability check | Use when the guest asks which rooms are free or gives dates and guests. Finds free room types for the dates, guests and rooms. Does not quote rate plans. |
| Rate plan selection | Use when the guest has a room and wants the price options. Shows the valid rate plans for the room and stay with total, taxes, fees and cancellation terms. |
| Meal plan selection | Use when the guest wants to choose or change meals, such as breakfast or half board. Shows the valid meal plans with totals. |
| Upselling | Use while the guest is booking, to offer approved packages such as breakfast, spa or airport pickup. Offers lightly and does not repeat after a no. |
| Booking | Use when the guest wants to book, needs alternatives or room combinations, or is ready to confirm. Builds the summary, requests the guest details through the chat form, records the confirmation and creates the booking where no payment is needed. |
| Payment | Use when the guest has confirmed a booking that needs payment. Sends the payment link and checks the payment status. Never takes card details. |

| Tool | Example tool description (what the agents read about the data it can get) |
|---|---|
| Delegate | Gives a task to one worker agent and returns its result. Lists the worker agents and when to use each, from the catalog. Used only by the Supervisor. |
| Search hotel information | Searches approved, guest-visible hotel information and returns matching passages. Use for facts about the hotel. Does not return prices or availability. |
| Check availability | Returns the free room types for given dates, guests and number of rooms, with price, photo, size and beds, from the PMS. |
| Get rates | Returns the valid rate plans for a chosen room and stay, each with total, taxes, fees, currency and cancellation terms, or the reason a plan is not valid. |
| Get meal plans | Returns the valid meal plans for a chosen room and rate plan, with the total for the stay. |
| Offer packages | Returns the approved packages available for the dates, room and hotel, with contents, price and tax status. |
| Suggest alternatives | Returns up to 3 options when the request cannot be met: nearby dates, other room types, rate plans or meal plans. |
| Suggest room combinations | Returns up to 3 ways to split a group across rooms that fit capacity and are free on the dates. |
| Show booking summary | Builds the summary from tool data (rooms, dates, guests, rate plan, meal plan, packages, total) and records it with a quote ID and expiry. |
| Record confirmation | Records the guest's confirmation of the exact summary shown. |
| Create booking | Creates the booking in the PMS after the governance checks. Returns the booking ID only when the PMS confirms it. |
| Send payment link | Creates the payment with PayPlus for one booking and returns the hosted payment page. |
| Check payment status | Returns the confirmed payment status: paid, failed or pending. |
| Custom tool | Written by the Owner and required. Says what the tool does, which data it returns or changes and when to use it. |

### 6.2 Process 3.0: Govern tool calls and replies

![Level 2 process 3.0 govern tool calls and replies](assets/DFD/level2-governance.svg)

| ID | Check | What it does | SRS |
|---|---|---|---|
| 3.1 | Check permission | Allows only approved actions for this hotel, this agent and this chat. A delegation is allowed only from the Supervisor to a live worker agent that is in the catalog for this hotel. A worker may not delegate. A specialized agent call is allowed only if the agent is live, approved and attached to the calling worker. Custom tools must be approved and assigned to the calling specialized agent. | FR-109, FR-191, FR-239, FR-241, FR-289, FR-296, FR-297, FR-310 |
| 3.2 | Validate inputs and preconditions | Checks every input against its type. For a booking it also checks that the guest confirmed the exact summary shown, the quote is still valid and re-checked with the PMS, payment is confirmed where needed, and the idempotency key is set. A write tool needs the guest's yes first. | FR-111, FR-93, FR-247, FR-248, FR-101, FR-97, FR-232, FR-238 |
| 3.3 | Sanitise result | Treats the tool result as data, never as instructions. Keeps only the fields the Owner chose for custom tools, and masks personal data. | FR-192, FR-199, FR-236 |
| 3.4 | Enforce run limits | Counts steps, delegations, time, repeated calls and cost for each step. Stops the run safely and tells the guest when a limit is reached. | FR-209, FR-201, FR-235, NFR-38 |
| 3.5 | Check reply | Checks the final answer before it is sent: card data, other guests' data, internal hotel information, system instructions, unapproved claims, and prices and facts against the run's tool results. Replaces a bad reply with a safe fallback. | FR-193, AI-02, AI-03, AI-11 |

- A denied call never reaches a tool. The agent receives a refusal instead and may try another approach within the limits.
- Every check writes its decision (allowed, changed or blocked, with the reason) to the Audit Store (FR-168).
- All checks are rules and exact comparisons. No classification model is used.

### 6.3 Process 4.0: Run tools and fetch data

![Level 2 process 4.0 run tools and fetch data](assets/DFD/level2-tools.svg)

- Predefined tools cover hotel information, availability, rates, meal plans, packages, booking and payment.
- Hotel information search reads the Hotel Policy Index (approved, non-internal items only, FR-107, FR-113). Rooms, rates, packages and booking go to the PMS APIs.
- The rates and meal plans tools pick the valid rate plans and meal plans in code using the HotelMate IBE logic (see technical rule 6). Suggestion tools find alternatives and room combinations from PMS data (see section 9.10).
- Custom tools are added by the Owner, belong to one hotel and are used only by that hotel's specialized agents. They are HTTPS only, with address checks, time and size limits, and secrets stored encrypted and write-only.
- The booking tool receives the guest's name, email and phone directly from the chat form (FR-94). The model sees only placeholders for them (FR-199).
- The booking tool marks each PMS booking with its source (AI Assistant) and the chat reference, and passes arrival time and special requests as notes, where the PMS allows it (FR-257, FR-260).

### 6.4 Process 6.0: Manage platform settings

![Level 2 process 6.0 manage platform settings](assets/DFD/level2-admin.svg)

The control panel service manages these kinds of settings:

| Setting | Contents | SRS |
|---|---|---|
| Hotel information | Sources (files, questions and answers), status (draft, approved, retired), review date, language versions, internal flag | FR-18 to FR-22, FR-107, FR-113, FR-132 |
| Widget settings | Name, picture, logo URL, colours, font, position, greeting and offline texts, suggestion chips (up to 6), open rules, reply style | FR-57 to FR-70, FR-72 to FR-74 |
| Specialized agents | Name, description, instructions, tools, the worker agents each is attached to, status (draft, live, off), approval status. The eight main agents are shown read-only and cannot be edited | FR-215 to FR-226, FR-291 to FR-299 |
| Custom tools | Name, description, specialized agents allowed, HTTPS endpoint, method, input fields, authentication reference, response fields | FR-227 to FR-246 |
| Main agent tool API settings | For each main agent tool that calls the PMS: endpoint, HTTP method, payload format, input fields, response fields (SuperAdmin only, per hotel) | FR-301 to FR-308 |
| Languages | Supported languages and default | FR-129, FR-138 |
| Switches and policies | Package offers on or off, idle timeout, retention period, transcript email at chat end on or off, price quote validity, payment mode, payment polling grace period, review-due behaviour | FR-08, FR-92, FR-141, FR-247, FR-265, FR-266, FR-271, NFR-35 |
| Hotel onboarding | PMS connection, allowed widget domains, payment provider account, email sending address, time zone and currency, contact details and booking link | FR-272 to FR-276 |
| Users and roles | Users, roles (SuperAdmin, Admin, Owner) and the hotels each one may reach | FR-277 to FR-279 |
| AI test set | Shared questions (SuperAdmin), hotel questions (Owner), expected answers and sources, test reports | FR-282 to FR-284 |

How a change moves through 6.0:
1. **6.1 Validate.** Blocks secrets in specialized agent instructions, refuses non-HTTPS or private addresses, enforces length limits and flags personal data or text that tries to switch off guardrails. Hotel information from an uploaded file is treated as data and checked for personal data and secrets (FR-192, FR-214). An uploaded file must be an allowed type, within the size limit and free of malware (FR-268).
2. **6.2 Test the draft.** Runs the draft in a test chat and against the hotel's test set (AI-14, AI-15). Test calls make no real bookings and use no real guest data. A change that fails an AI-15 rule is blocked.
3. **6.3 Approve and publish.** Risky actions ask the Owner to confirm again. A new or changed custom tool, a new specialized agent or a change to its tools or attachments, a new model and a go-live need SuperAdmin approval. A change to only a specialized agent's description or instructions needs the test set and the Owner's confirmation (FR-239, FR-297, FR-183, FR-180).
4. **6.4 Save and publish.** Saves a new version in the Config Store and indexes approved hotel information in the Hotel Policy Index. Rollback goes live within 1 minute (NFR-50).
5. **6.5 Write audit record.** Records who, what, when, and the old and new value. Secrets are recorded only as "changed".

Onboarding changes (the PMS connection, the payment account) also run "Test connection" checks in 6.2. These use no real guest data and make no real payment or booking. A failed check blocks go-live (FR-274). The SuperAdmin approves a hotel's activation in 6.3 (FR-272).

---

## 7. Data Dictionary

### 7.1 Data flows

| Flow | From | To | Content |
|---|---|---|---|
| Guest message | Guest | 1.0 | What the guest typed or tapped |
| Verified turn | 1.0 | 2.0 | Guest message that passed token, hotel, origin, rate and injection checks, with the hotel ID set by the system |
| Session history | Chat Session Store | 2.1 | Messages so far for this chat |
| Settings load | Config Store | 2.1, 3.0 | Specialized agent versions and attachments, allowed tools, run limits, switches |
| Run context | 2.1 | 2.2 | Run ID, history, instructions, allowed tools, agent catalog |
| Agent catalog | 2.1 | Supervisor (2.2) | For each worker agent: name, description, and the name and description of each of its tools. Each worker also gets its attached specialized agents with the same items. Built from the agent records at the start of each run (FR-309) |
| Delegation | Supervisor (2.2) | Worker agent (2.3, 2.4, 2.7 to 2.10, 2.12), through 3.1 | Task brief: task, details the worker needs, permissions given. The worker is chosen by the Supervisor from the catalog |
| Worker result | Worker agent (2.3, 2.4, 2.7 to 2.10, 2.12) | Supervisor (2.2), through 3.3 | Findings, any need for more guest details, and any item for the chat (options, summary, form, payment page). Treated as data and cleaned like a tool result |
| Specialized agent call | Worker agent (2.3, 2.4, 2.7 to 2.10, 2.12) | Specialized agent (2.11), through 3.1 | Task, details the specialized agent needs, permissions given. The agent is chosen from the catalog by its description |
| Specialized agent result | Specialized agent (2.11) | Worker agent that called it, through 3.3 | Result text, treated as data and cleaned like a tool result |
| Prompts / replies | Agents, through the masking filter | LLM | Masked prompts and model replies |
| Tool call | Worker agent | 3.1 | Tool name, inputs, short reason, run ID |
| Permitted call | 3.1 | 3.2 | Call that passed the permission check |
| Approved tool call | 3.2 | 4.0 | Call that passed input and precondition checks |
| Refusal | 3.1, 3.2 | Agent | A denied call with the reason |
| Policy search | 4.0 | Hotel Policy Index | Question and the matching approved passages |
| REST request / JSON response | 4.0 | PMS APIs | Room, rate, package and booking requests and the JSON results |
| Create payment / status poll | 4.0 | PayPlus | Payment request, then repeated status checks |
| Payment status | PayPlus | 4.0 | Paid, failed or pending |
| Payment result | 4.0 | Chat Session Store | Final payment status, booking result and payment reference, written by the background job so the chat shows it when the guest returns (FR-264) |
| Recovery case | 4.0 | Chat Session Store, Audit Store | A payment confirmed but no booking created: chat, payment reference, amount, time. Listed for the hotel (FR-261, FR-262) |
| Recovery list | Chat Session Store | 8.0 | Open "paid, no booking" cases and open data requests, shown to the Owner and SuperAdmin |
| Resolution | Owner, SuperAdmin | 8.0 | Case marked resolved (booking made by hand or refund made by the hotel), logged (FR-262) |
| Form input | Guest through 1.0 | 4.0 | Name, email and phone typed in the chat form. Sent to the booking tool directly, never to the model (FR-94, FR-199) |
| Custom tool request / response | 4.0 | Hotel's own APIs | Checked inputs and the response |
| Tool result | 4.0 | 3.3 | Raw result from a tool |
| Cleaned result | 3.3 | Worker agent | Cleaned tool result the agent may use |
| Step information | Agent | 3.4 | Step count, time, cost, repeated calls |
| Continue / stop | 3.4 | Agent | Allow the next step, or stop safely with a message |
| Final answer | Supervisor (2.2) | 3.5 | The Supervisor's reply for the turn, with its language |
| Checked reply | 3.5 | 2.6 | Reply that passed the reply check, or a safe fallback |
| Session write | 2.6 | Chat Session Store | New messages, action records, language, status |
| Reply | 2.6 | Guest | Answer shown in the chat, through 1.0 |
| Run record | 2.0 | Audit Store | Run, steps, delegations, tool calls, outcome |
| Guardrail decision | 3.0 | Audit Store | Check, result (allowed, changed, blocked) and reason |
| Traces | 2.0 | Langfuse | Agent, LLM and tool call traces, cost and speed |
| Transcript request / chat end | 2.0, session timer | 7.0 | Request to email the transcript |
| Transcript email / delivery status | 7.0 | PMS APIs | Transcript message and its delivery result |
| Email record | 7.0 | Audit Store | Type (transcript), masked recipient, delivery status |
| Settings change | Owner, SuperAdmin | 5.0 | Requested change, hotel information, approval |
| Review request | Owner, SuperAdmin | 5.0, 8.0 | Request to view, filter, export or replay |
| Authorised change | 5.0 | 6.0 | Change from a logged-in admin with the right role |
| File text | Uploaded files | 6.1 | Text used to build hotel information (data only) |
| Valid change / tested draft / approved change | 6.1, 6.2, 6.3 | next step | The change as it moves through checks, tests and approval |
| New version | 6.4 | Config Store | Validated settings saved as a new version |
| Approved information | 6.4 | Hotel Policy Index | Approved hotel information, partitioned by hotel |
| Audit record | 6.5 | Audit Store | Who, what, old and new value, when |
| Sessions / run and audit records | Chat Session Store, Audit Store | 8.0 | Records read for review, masked by role |
| Data request | Guest through 1.0, Owner, retention schedule | 9.0 | Request to see or delete data, identity match data (confirmed email and booking ID), or the scheduled deletion |
| Request result | 9.0 | Guest, Owner | Confirmation that the request was completed, shown in the chat or given by the hotel (no email is sent, LIM-18) |
| Test set / test report | Owner, SuperAdmin | 6.0 | Shared and hotel questions in, test report out, kept 24 months (FR-282 to FR-284) |
| Hotel setup | SuperAdmin | 6.0 | PMS connection, domains, payment account, email sender, limits, payment mode (FR-273) |
| User change | SuperAdmin, Owner | 5.0 | Create, change or remove a user and set a role (FR-278) |

### 7.2 Where data is kept

| Data | Held in |
|---|---|
| Conversation history, action records, consent flags | Chat Session Store |
| Hotel settings, instructions, tools, hotel information sources | Config Store |
| Admin and system action history, agent run ledger | Audit Store |
| Approved hotel information (as vectors) | Hotel Policy Index (RAG vector database) |
| Rooms, rates, bookings | HotelMate PMS (source of truth) |
| Payments | PayPlus (the platform stores only the payment status) |
| Agent, LLM and tool traces, cost and speed | Langfuse |

---

## 8. Data Stores

| Store | Technology | Contents | Behaviour | Hotel isolation |
|---|---|---|---|---|
| Chat Session Store | MongoDB | One record per session: messages, language, status and last activity, action records (including payment result and any recovery case), confirmed email and transcript consent, rating, retention date, version, hotel ID | Loaded once at the start of a run by 2.1 and written once at the end by 2.6. Agents never touch it. It holds history and system records, not a shared agent state. | Shared collection, not a database per hotel. Every record carries a `hotelId`, taken from the login token or widget key, never from guest text. Every read and write is filtered by it. |
| Config Store | MongoDB | Widget settings, specialized agents (four items, attachments, status, versions), custom tools, hotel information sources and status, routes, languages, switches, hotel ID | Versioned. A change creates a new version. Drafts do not affect live chats. | Shared collection, one version chain per hotel, keyed by `hotelId`. An Owner can only read or write their own hotel's documents (FR-108, FR-223). |
| Audit Store | MongoDB | Admin and system actions (who, what, old and new value, when, hotel ID, test flag) and the agent run ledger (run, steps with short reasons, tool calls, delegations, guardrail decisions, versions, approvals, limit stops, outcome, cost) | Append-only and tamper-evident. Records cannot be edited or deleted. Kept at least 24 months. | Shared collection. Every record carries a `hotelId`. Viewing and exporting is filtered to the requesting user's own hotel; the SuperAdmin may view any hotel (FR-83). |
| Hotel Policy Index | RAG vector database | Approved, guest-visible hotel information, partitioned per hotel and per language | Read for hotel information search. Only approved, non-internal items are indexed. | Shared vector index, partitioned by `hotelId`. Every similarity search is filtered to the requesting hotel before results come back (technical rule 3). |

**Multi-tenant model.** The four stores are shared, not one database per hotel. Isolation is logical: every write carries a `hotelId` set by the system, and every read is filtered by it. The automated tests required by NFR-53 must try to cross this boundary and always fail, and a failing test blocks the release.

**Single reader and single writer.** Only 2.1 reads the stores for a run, and only 2.6 writes them. Governance and tools write through their own controlled paths (action records, guardrail decisions, tool call records). Agents have no direct access to any store.

---

## 9. Technical Design

### 9.1 Technology stack

| Area | Choice |
|---|---|
| Backend | Python |
| Frontend | Guest chat widget and control panel |
| Agent framework | Microsoft Agent Framework, one Supervisor agent and seven worker agents (Hotel information, Availability check, Rate plan selection, Meal plan selection, Upselling, Booking, Payment). The Supervisor delegates to the workers, chosen from an agent catalog. Workers return results to the Supervisor and do not talk to each other |
| LLM | OpenRouter with a reasoning-capable model, called directly by the agents through the framework's built-in model client, with a masking filter on every call. The model is replaced by changing the model ID. No backup model |
| Governance | Agent Governance Toolkit (allow or deny every tool call) with rule-based checks |
| Persistence | MongoDB (NoSQL), three stores: session, config, audit |
| Knowledge search | RAG vector database, scoped to each hotel |
| Observability | Langfuse (traces of agents, LLM calls and tool calls) |
| Hotel system | HotelMate PMS APIs, REST with JSON (HotelMateApis) |
| Payment | PayPlus hosted payment page |
| Transcript email | The email service of the HotelMate PMS (through the PMS APIs) |

### 9.2 Interfaces

| Interface | Between | Protocol and data | Security |
|---|---|---|---|
| Chat | Chat widget and Agentic AI service | HTTPS, JSON messages | Token or widget key, hotel from the system, allowed origin, rate limit and size limit, rule-based injection filter |
| Admin | Control panel and Control panel service | HTTPS, JSON settings | Login, extra check (MFA), session timeout, role-based access, re-confirmation for risky actions |
| Reasoning | Agents and OpenRouter | HTTPS to OpenRouter, prompts and replies as text, tool definitions | Only the data the agent needs is sent, with personal data masked by the masking filter. The API key is kept in the secrets vault. OpenRouter is to be set to use only providers that do not store prompts or train on them (open point 20) |
| Hotel system | Tools and PMS APIs | REST over HTTPS, JSON | Endpoint, method and payload come from the Config Store and only the SuperAdmin can change them (FR-301). There is no backup endpoint; a failed call follows section 9.9 |
| Custom tools | Custom tools and the hotel's own APIs | HTTPS only, payload format chosen by the Owner, inputs checked before sending | Authentication none, API key, bearer token or basic. Secrets stored encrypted, write-only, never shown or logged. Private addresses and cross-host redirects refused. 10 second limit |
| Payment | Tools and PayPlus | Hosted payment page shown in an iframe, status checked by polling | No card data enters the platform. No webhook is used. Polling runs as a background job until the status is final, even if the chat is closed (FR-264) |
| Transcript email | 7.0 and the PMS APIs | Encrypted email connection (TLS) | No card data. Personal data masked where possible. Sent only to the address the guest confirmed |
| Observability | Agentic AI service and Langfuse | Traces over HTTPS | Personal and payment details hidden. Raw model reasoning not recorded |
| Storage | Both services and MongoDB | Three separate stores | Each record carries its hotel |

### 9.3 Technical rules

1. **One path for tools.** An agent can only ask for a tool call. Process 3.0 allows or denies it, and process 4.0 runs it. The agent never reaches the database or the PMS directly.
2. **Text in, text out.** The LLM only reads and writes text and tool requests. Real bookings and payments are done by normal system code.
3. **Hotel from the system.** The hotel is taken from the login token or widget key, never from what the guest types. Every query, tool, credential and vector search is filtered by that hotel.
4. **Checked inputs.** Tool inputs are checked before they are sent. Fixed values and system values (hotel ID, chat ID) cannot be changed by the agent or the guest.
5. **No duplicate bookings.** Each reservation and each write call carries an idempotency key, so a repeated request returns the first result.
6. **Rates follow the IBE logic.** The rates and meal plans tools pick the rate plan (hotelRatePlanID) and the valid meal plans in code, matching room, meal plan, residency, currency, occupancy and minimum stay, using the HotelMate IBE logic. The model passes the stay details and never chooses the rate plan. The calculate-rate API is not used.
7. **Settings are data, not code.** Widget settings, instructions, tools, routes and switches live in the Config Store as versions and are loaded at run time, so a change needs no deployment and can be rolled back.
8. **Time limits.** Calls to the PMS, LLM, PayPlus and custom tools have time limits (10 seconds). A timeout gives the guest a clear message with the hotel's contact details and is recorded.
9. **Bounded run.** Every run has limits on steps, delegations, specialized agent calls, time, repeated identical calls and cost. A run that reaches a limit stops safely and says so. Proposed starting values, to be tuned in the pilot: 10 steps, 4 delegations, 4 specialized agent calls, no more than 2 identical calls.
10. **Locked rules in every agent.** Locked platform rules are part of every agent's instructions. A main agent's instructions belong entirely to the platform. A specialized agent's instructions are written by the Owner, with the locked rules added above them. Owner instructions cannot override a locked rule and cannot give an agent new abilities (FR-217, FR-218). Abilities come only from an agent's own tools.
11. **Rules, not classifiers.** The injection filter, the reply check and the governance checks use rules, allow-lists, limits and exact comparisons against system data. No classification model is used. Choosing the worker is not done by a rule or a classifier either: the Supervisor chooses from the agent catalog (rule 20). The model's only roles are reasoning and writing.
12. **Untrusted text is data.** Guest messages, file text, and tool results are never treated as instructions (FR-112, FR-192, FR-236).
13. **Money steps are enforced in code.** A booking needs a valid confirmation of the exact summary, a fresh quote and, where payment is needed, a confirmed payment. Governance (3.2) enforces this from the action record, not from the model's say-so.
14. **No memory beyond the run.** Working memory is the chat history, the task brief and the results of this run. A new chat starts empty unless the guest agreed to more (AI-06, AI-07).
15. **Payments finish without the chat.** Once a payment has started, a background job in 4.0 keeps checking it and completes or closes the booking, whether or not the chat is still open (FR-264). The transcript email waits for the final result (FR-147).
16. **Contact details stay out of the model.** The name, email and phone for a booking go from the chat form straight to the booking tool. The model sees placeholders only (FR-94, FR-199).
17. **PMS data wins.** If approved hotel text and the PMS disagree on a price, availability, package or rate rule, the PMS data is used and approved text is never used to quote a price (FR-269).
18. **Specialized agents are called, not delegated to.** A worker agent calls a specialized agent as a tool and keeps control. A specialized agent has no booking or payment tool, never replies to the guest, never delegates and never calls another agent. Its result is data, not instructions (FR-294, FR-296).
19. **Reuse by attachment.** A specialized agent is stored once and attached to worker agents by reference. A published change applies to every attached worker at the next run, and a rollback restores the earlier version (FR-295, FR-221).
20. **One Supervisor, workers chosen from descriptions.** No code routes a guest message to an agent. Every agent has a name and a description, and every tool has a name and a description. 2.1 builds the agent catalog from these records at each run, and the Supervisor reads it to choose a worker. 3.1 refuses a delegation that does not come from the Supervisor or that targets an agent that is not a live worker in the catalog. A routing table, keyword list or classifier shall not be added (FR-309, FR-310).
21. **Hub and spoke.** Only the Supervisor delegates and only the Supervisor writes to the guest. A worker never delegates to another worker, never passes the guest on and never replies to the guest. A worker that cannot do a task returns a result that says so. Every delegation and every worker result is checked and cleaned by governance like a tool call and a tool result.

### 9.4 Booking, confirmation and payment

1. The Availability check, Rate plan selection and Meal plan selection agents check availability and get the valid rate plans and meal plans through tools. They return their results to the Supervisor, who delegates the next step to another worker when the guest's request needs it (9.10). Prices come only from the PMS (FR-23).
2. When the Supervisor delegates to the Booking agent, it uses the booking summary tool, which builds the summary from tool data and records it with a quote ID and expiry (default 15 minutes, FR-247). The Supervisor shows the guest the summary with a Confirm button.
3. **Confirmation.** A confirmation is the guest tapping Confirm for that summary, or a clear typed yes that the agent records against the summary ID. 3.2 accepts it only if it matches the latest summary, nothing has changed and the quote is valid (FR-93).
4. The Booking agent requests name, email and phone through a form in the chat, which the Supervisor shows. The system checks them and passes them to the booking tool directly, so the model sees placeholders only (FR-94, FR-199). The guest's booking email is offered as the transcript address, with the transcript notice, so it is confirmed once (FR-255, FR-148). The Booking agent also returns the need for arrival time and special requests (FR-257), which the Supervisor asks the guest. Residency and children's ages are asked earlier, when the Rate plan selection agent returns that it needs them, and only when the rate rules need them (FR-256).
5. Before the payment link or the booking, the tool re-checks price and availability with the PMS. If anything changed, the guest gets a new summary and must confirm again (FR-248).
6. Where payment is needed: the amount due now follows the hotel's payment mode (pay in full, deposit or pay at the hotel) and is shown in the summary (FR-265). The Supervisor then delegates to the Payment agent, which it chooses from the agent catalog because only the Payment agent's tools send the payment link. After governance approves the Payment agent's call, the payment tool creates a payment with PayPlus for that one booking. The chat shows the PayPlus hosted page in an iframe. The link works for one booking and expires at the time PayPlus sets (FR-99, FR-266). Where the PMS can hold the room, it is held until the payment is final, and the quote expiry is paused while payment is in progress (FR-263).
7. A background job (not repeated agent steps) polls PayPlus until the status is paid, failed or timed out. It keeps polling if the guest closes the chat, and stops when PayPlus reports the payment final or expired, plus a short grace period (5 minutes, proposed) (FR-264, FR-266).
8. Paid: the booking is created in the PMS with an idempotency key (FR-101, FR-102). If the PMS fails, the job retries with the same key for up to 10 minutes (proposed). If it still fails, the case is marked "paid, no booking" (see 9.11). Failed or timed out: no booking is created and the guest can try again (FR-103).
9. Where no payment is needed (for example pay at the hotel), the booking is created after the confirmation.
10. The booking ID is shown in the chat only after the PMS confirms it (FR-95). The booking is marked as made by the AI Assistant with the chat reference, where the PMS allows it (FR-260). No confirmation email or SMS is sent. The guest can ask for the chat transcript, which includes the booking details, by email (7.0). The automatic transcript at chat end waits until the payment is final (FR-264).
11. Only the payment status is stored. No card data is ever kept (FR-100).

### 9.5 Chat Session Store: record contents

| Field | Purpose |
|---|---|
| Hotel ID | Which hotel this session belongs to. Set once from the login token or widget key. |
| Messages | The conversation so far, each linked to its run ID |
| Language | Language of the chat, taken from the agent's final answer |
| Status and last activity | Active or closed, and the idle timer (default 30 minutes, FR-08) |
| Action records | Per booking attempt: quote and expiry (paused while payment is in progress), summary shown, guest confirmation, payment mode and amount due now, payment status and reference, idempotency key, booking ID, recovery status (open or resolved). Written by tools, read by governance |
| Email and consent | Confirmed email, transcript consent, number of transcript requests (FR-146, FR-148) |
| Rating | The guest's rating at the end (FR-09) |
| Retention date | When the chat is deleted or anonymised (NFR-07) |
| Version | Tracks changes to the record |

One record per session, scoped to one hotel. 2.1 reads it at the start of each run and 2.6 writes the new messages and action records at the end. The earlier fields facts, goal and open tasks no longer exist (see section 14).

### 9.6 Config Store: record contents

| Setting | Detail |
|---|---|
| Hotel ID | Which hotel the settings belong to. Every document and every version carries it. |
| Widget settings | Branding, texts per language, chips, position, open rules, reply style |
| Specialized agents | For each: name, description, instructions, tools, the worker agents it is attached to, status, approval status. Main agent records are not stored here. They come with the platform release |
| Custom tools | Name, description, specialized agents allowed, endpoint, method, inputs, outputs, response fields, the secret (stored encrypted, write-only), approval status |
| Hotel information sources | Source, status (draft, approved, retired), review date, language, internal flag |
| Main agent tool API settings | Per hotel: endpoint, HTTP method, payload format, input fields and response fields of each PMS tool of the main agents |
| Languages | Supported languages, default, test status |
| Switches and policies | Packages on or off, idle timeout, retention, transcript email at chat end, quote validity, run limits |

Every save creates a new version. Older versions can be restored.

### 9.7 Audit Store: record contents

| Field | Purpose |
|---|---|
| Hotel ID | Which hotel the action was taken on. |
| Who | The user (identity and role) or the Assistant (agent name and version, main or specialized). |
| What | The action and the record it changed. For settings: the old and new value (secrets only as "changed"). |
| When | Timestamp in UTC. |
| Run ledger | For agent runs: run ID, chat ID, goal as understood, planned and taken steps with short reasons, tool calls (tool, version, masked inputs, result summary, status, duration, retries, error), delegations to worker agents and specialized agent calls (from, to, task, permissions, result), guardrail decisions, the versions of model, instructions and tools, approvals, limit stops, summary and confirmation for bookings, cost and time. |
| Links | Each booking, payment link and email links back to the run and tool call that caused it (FR-211). |
| Test flag | Marks test calls and test chats (FR-237). |

Append-only and tamper-evident: a record is never edited or deleted once written (NFR-42). A user can only view or export their own hotel's records, with personal data masked for roles that do not need it (FR-77, FR-83). Replay shows what happened and never repeats an action (FR-210).

### 9.8 Hotel Policy Index: partitioning

The vector index holds every hotel's approved information together, partitioned by `hotelId`. Every search carries the requesting hotel's ID, taken the same way as for the other stores, and only that hotel's vectors are searched or returned. Draft, retired and internal items are never indexed for guests (FR-107, FR-113). Language versions are indexed separately with fallback to the default language (FR-132).

### 9.9 Run limits and failure behaviour

| Situation | What happens | SRS |
|---|---|---|
| Step, delegation, specialized agent call, time, repeat or cost limit reached | Run stops, the guest gets a clear message and the hotel's contact details, the stop is logged | FR-209, FR-201 |
| Tool fails or times out | The agent gets an error result. It may retry within limits, then tells the guest it cannot do this now | FR-201, FR-244, NFR-38 |
| Governance denies a call | The agent gets a refusal and may try another approach within limits | FR-109, FR-168 |
| Reply fails the reply check | A safe fallback reply is sent, the block is logged | FR-193 |
| OpenRouter unavailable | No backup model. The widget shows the contact details and booking link | AI-09 |
| PMS slow or unavailable | No backup endpoint. The call stops after 10 seconds, the guest gets the contact message, and the Assistant recovers when the PMS returns | FR-308, NFR-38 |
| Payment confirmed but PMS booking fails | Retry with the same key for up to 10 minutes. Then mark "paid, no booking", tell the guest, show the payment reference and contact details, and list the case | FR-261, FR-262 |
| Guest closes the chat during payment | The background job finishes the payment check and the booking. The result is shown when the guest returns | FR-264 |
| LLM rate limit or capacity reached | Extra requests wait up to 10 seconds, then the guest sees the contact message | NFR-48 |

### 9.10 Availability, rate plan and meal plan agents, and Booking suggestion tools (no fixed flow)

Availability check, Rate plan selection and Meal plan selection are **worker agents** (2.7 to 2.9). Alternatives and room combinations stay as **tools of the Booking agent**, and packages are the **tool of the Upselling agent** (2.12). None of this is a fixed flow: the Supervisor decides in each step which worker to delegate to, and each worker decides which of its tools to call. Workers do not pass the guest to each other. They return results and the Supervisor decides what comes next (6.1). The Owner cannot change these main agents. Hotel-specific guidance (for example "offer breakfast only after the room is chosen", or a check against the hotel's own spa system) is added by building a specialized agent and attaching it to the worker agent that needs it (6.1). A specialized agent cannot add abilities or skip a check (FR-217, FR-218, FR-294).

| Tool | Used by | Returns | Notes |
|---|---|---|---|
| Check availability | Availability check agent | Free room types for the dates, guests and number of rooms, with price, photo, size and beds | PMS data only (FR-23, FR-33) |
| Get rates | Rate plan selection agent | For a chosen room and stay: every valid rate plan with its total for the stay, taxes and fees, currency and cancellation terms | Valid plans are picked in code by the IBE logic (technical rule 6). Each plan carries the reason if it is not valid for the dates (for example minimum stay or closed to arrival) (FR-24) |
| Get meal plans | Meal plan selection agent | For a chosen room and rate plan: every valid meal plan with the total for the stay | Valid meal plans are picked in code by the same IBE logic. Split from the rates tool so each agent has its own tool (see open point 17) (FR-249, FR-250) |
| Suggest alternatives | Booking agent | Options when the request cannot be met: nearby dates, other room types, other rate plans or meal plans | Built from PMS availability and rates, up to 3 suggestions with a short reason each (FR-25, FR-26) |
| Suggest room combinations | Booking agent | For larger groups or families: ways to split the guests across several rooms that fit capacity and are free on the dates | Built in code from availability and room capacity. The agent explains the options |
| Offer packages | Upselling agent | Approved packages available for the dates, room and hotel, each with name, contents, price and tax status | Offered lightly. No repeat after a "no" (FR-84 to FR-89) |

**Situations and what the agents can do.** These are examples of what the tools make possible, not a script:

| Situation | What the tool results tell the agent | What the agent may do |
|---|---|---|
| Room is free but no rate plan fits the dates | Room available, no valid rate plan, with the reason | The Rate plan selection agent returns that result. The Supervisor reads it, delegates to the agent whose tools suggest alternatives (the Booking agent, chosen from the catalog), which suggests other dates, another rate plan or another meal plan, and puts the options in one reply |
| Nothing is available | Sold out for the dates | The Availability check agent returns that result. The Supervisor delegates to the agent whose tools suggest alternatives (the Booking agent, chosen from the catalog), which suggests nearby dates or other room types (FR-26) |
| Several valid meal plans | A list of valid meal plans with totals | The Meal plan selection agent returns the options. The Supervisor shows them and asks the guest to choose, one question at a time (FR-12). If the guest already named a meal plan, it is used |
| Group needs more than one room | Possible room combinations | The Booking agent returns up to 3 combinations with a short reason. The Supervisor presents them, then delegates again with the one the guest picks |
| Guest changes dates or guests | The tools are called again | The Supervisor delegates again to the workers involved, who call their tools again, and updates the answer and the price (FR-13, FR-28) |
| Guest is booking | Approved packages for the stay | The Upselling agent returns packages that fit the stay. The Supervisor offers them and lets the guest add or remove them before confirming (FR-87, FR-90) |
| Guest is ready to pay | Confirmed summary and a fresh quote | The Supervisor delegates to the Payment agent, chosen from the catalog, and it sends the payment link (9.4) |

**Inputs checked in code.** Residency and children's ages are asked only when the rate rules need them (FR-256). A request to view, change or cancel an existing booking is not handled and the guest gets the hotel's contact details (FR-259, LIM-21).

**What stays fixed.** Only the steps that involve money or a real booking are ordered, and the order is enforced by governance (3.2) from the action record, not by the model:
1. a summary is shown (room or rooms, dates, guests, rate plan, meal plan, packages, total),
2. the guest confirms that exact summary,
3. price and availability are re-checked with the PMS,
4. payment is confirmed where needed,
5. the booking is created.

Anything the agent suggests or quotes must have come from a tool result in the same run. The reply check (3.5) blocks prices, rooms, plans, packages or discounts that do not appear in the run's tool results, and an invented offer is refused (FR-31, AI-02). A multi-room booking has one summary and one confirmation covering all rooms, and a change to any room needs a new summary (FR-93).

### 9.11 Payment recovery (v1.02)

| Step | What happens | SRS |
|---|---|---|
| 1 | Payment is confirmed by PayPlus. The background job creates the PMS booking with the same idempotency key | FR-101, FR-102 |
| 2 | If the PMS fails or the room is gone, the job retries for up to 10 minutes (proposed) | FR-261 |
| 3 | If it still fails, the case is saved in the Chat Session Store as "paid, no booking" and written to the Audit Store. The guest sees the payment reference and contact details, and no booking ID | FR-261, FR-95 |
| 4 | 8.0 shows the open cases and their count on the control panel home page for the Owner and SuperAdmin. No alert is sent | FR-262, LIM-18 |
| 5 | The hotel makes the booking by hand or refunds in the payment provider's own portal, then marks the case resolved. The platform does not start refunds | FR-262, LIM-21 |

### 9.12 Roles and permissions (v1.02)

Gate 5.0 enforces the permissions below on every admin request. There are three control panel roles (SuperAdmin, Admin, Owner; see section 13.3). The Guest uses only the chat widget and has no control panel access. Every role signs in with the extra check (FR-195). Hotel scope applies to every role except the SuperAdmin (FR-278). A removed user loses access within 1 minute (FR-279, NFR-50).

**User management**

| ID | Requirement | Priority | Check |
|---|---|---|---|
| FR-278 | The SuperAdmin shall be able to create, change, suspend and delete users of any role. An Owner can create and remove Admin users for their own hotel. No user can give themselves more permissions. | Must | Owner cannot create an Owner or SuperAdmin; users cannot change their own role |
| FR-277 | The control panel shall give each role only the permissions in the matrix below. | Must | Each role tested against the matrix |

**Permission matrix**

| Capability | Owner | Admin | SuperAdmin |
|---|---|---|---|
| Hotel information | Edit own hotel | None | Edit any hotel |
| Widget look and behaviour | Edit own hotel | None | Edit any hotel |
| Main agents | View own hotel (read-only) | None | View any hotel (read-only) |
| Specialized agents: create and edit | Yes, own hotel | None | Yes, any hotel |
| Specialized agents: approve | None | None | Yes |
| Custom tools: create and edit | Yes | None | Yes |
| Custom tools: approve | None | None | Yes |
| Chat sessions | Read, own hotel | Read, own hotel, personal details hidden | Read, any hotel |
| Audit log | Read, own hotel | None | Read, any hotel |
| AI test set | Run, add hotel questions | None | Run, manage shared set |
| Payment recovery list (FR-262) | Own hotel | None | Any hotel |
| Users | Add and remove Admins, own hotel | None | All roles |
| Main agent tool API settings (endpoint, method, payload) | None | None | Yes |
| Hotels, switches, approvals | None | None | Yes |

**Logging and visibility**

| ID | Requirement | Priority | Check |
|---|---|---|---|
| FR-279 | Role changes and user removal shall be logged (FR-173). A removed or suspended user loses access within the time in NFR-50. | Must | Removed user refused |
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
| FR-183 | The platform shall keep a register of AI components: provider and model, version, purpose, data received, tools and permissions. The SuperAdmin approves any new provider, model, custom tool or specialized agent before use. | Must | Register matches what runs; new model blocked until approved |
| FR-203 | Where a feature conflicts with a security, privacy or governance requirement (SRS sections 2.6, 2.9 and 3, and section 9.14 of this document), the security, privacy or governance requirement wins. No feature may be released that works only by bypassing a control. | Must | Release review finds no bypass |

---

## 10. Security and Trust Boundaries

![Security and trust boundaries](assets/DFD/trust-boundaries.svg)

- **Two security gates.** Guest traffic and admin traffic are checked separately and never share a gate.
- **Governance gate.** No agent reaches a tool directly. Every delegation and tool call goes through 3.1 and 3.2, every result through 3.3, every step through 3.4 and every reply through 3.5.
- **Delegation is checked.** Only the Supervisor delegates, and only to a worker in the catalog. 3.1 refuses a delegation from any other agent or to any other target, and the money and booking steps stay under governance whichever worker is chosen (FR-310, FR-253).
- **Source of truth.** Rooms, rates, packages and bookings come only from the PMS APIs, never from agent memory (FR-23, AI-01).
- **Agents are boxed in.** An agent cannot read or write a store, call a tool, change a setting or add an ability. It can only ask. A worker agent is boxed in further: it cannot talk to the guest or delegate, and its result is treated as data. A specialized agent is boxed in more again: no booking or payment tool, no reply to the guest, no calls to other agents, and its result is treated as data (FR-294, FR-296).
- **Prompt injection.** Defence is layered, because the filter is rule-based: input rules in 1.0, locked instructions, tool permissions in 3.1, result cleaning in 3.3 and the reply check in 3.5.
- **Audit.** Admin actions and agent runs go to the append-only Audit Store. Traces go to Langfuse.
- **Contact details.** A guest's name, email and phone reach the booking tool directly and never the LLM (FR-199).
- **Uploads.** Uploaded files are checked for type, size and malware before they are read (FR-268).
- **External systems.** Calls to the PMS (including transcript email), PayPlus, custom tools and the LLMs all carry time limits. Personal data is masked before it leaves for the LLM or the logs.

---

## 11. Traceability to the SRS

Requirement IDs refer to SRS v1.03. FR-309 to FR-312 (the agent catalog and choosing by description) were added with the same change. The wording of FR-206, FR-215, FR-290, FR-296, FR-309, FR-310 and AI-17 now follows the Supervisor pattern (open point 19). FR-64 now sends a chip's text to the Supervisor, and FR-65 was removed. FR-83 and FR-277 to FR-279 are defined in section 9.12, FR-75 to FR-78, FR-136, FR-187 and FR-212 in section 9.13, and FR-183, FR-203 and FR-282 to FR-284 in section 9.14 of this document.

| Process | Main SRS requirements |
|---|---|
| 1.0 Secure guest request | FR-106, FR-112, NFR-52, NFR-51, NFR-03, NFR-09, NFR-15 |
| 2.0 Run Supervisor and workers | FR-10 to FR-16, FR-118, FR-20, FR-84 to FR-92, FR-255 to FR-257, FR-259, FR-126 to FR-131, FR-137, FR-199, FR-204 to FR-209, FR-215 to FR-218, FR-289 to FR-299, FR-309 to FR-312, AI-17, AI-01, AI-04, AI-06 to AI-08, NFR-49, AI-11, AI-12, NFR-15, NFR-38 |
| 3.0 Govern tool calls and replies | FR-93, FR-97, FR-101, FR-102, FR-109, FR-111, FR-168, FR-289, FR-290, FR-294, FR-296, FR-297, FR-310, FR-191 to FR-193, FR-201, FR-203, FR-208, FR-209, FR-232, FR-235, FR-236, FR-238 to FR-241, FR-247, FR-248, AI-02, AI-03, NFR-51, AI-11, NFR-23 |
| 4.0 Run tools and fetch data | FR-301 to FR-308, FR-23 to FR-33, FR-84 to FR-92, FR-93 to FR-103, FR-256, FR-257, FR-259 to FR-266, FR-104, FR-107, FR-113, FR-122, FR-227 to FR-236, FR-242, NFR-31, NFR-38 |
| 5.0 Secure admin access | FR-83, FR-108, FR-173, FR-195, FR-223, FR-277 to FR-279 |
| 6.0 Manage platform settings | FR-301 to FR-308, FR-18 to FR-22, FR-57 to FR-70, FR-72 to FR-74, FR-92, FR-108, FR-123, FR-129, FR-138, FR-141, FR-180 to FR-183, NFR-10, FR-214 to FR-226, FR-291 to FR-299, FR-227 to FR-246, FR-268, FR-269, FR-271, FR-272 to FR-276, FR-282 to FR-284, AI-14, AI-15 |
| 7.0 Send transcript email | FR-139, FR-141 to FR-143, FR-145 to FR-149, FR-176, NFR-33 |
| 8.0 Review sessions and audit logs | FR-75 to FR-81, FR-83, FR-123, FR-173 to FR-176, FR-210 to FR-212, FR-245, FR-262, FR-286, NFR-17, NFR-42 |
| 9.0 Handle data requests and retention | FR-05, FR-115, FR-116, FR-175, NFR-55, FR-285 to FR-287, NFR-56, NFR-07, NFR-12, NFR-35 |
| Chat Session Store | FR-04, FR-05, FR-08, FR-09, FR-146, FR-148, FR-261, FR-262, FR-264, AI-06, AI-07, NFR-07, NFR-35 |
| Config Store | FR-301 to FR-306, FR-57 to FR-70, FR-72 to FR-74, FR-182, FR-215 to FR-226, FR-291 to FR-299, FR-227 to FR-246, FR-105, FR-108 |
| Audit Store | FR-79 to FR-81, FR-121, FR-123, FR-167 to FR-176, FR-204 to FR-212, NFR-28, NFR-29, NFR-42 |
| Hotel Policy Index | FR-19, FR-104 to FR-108, FR-113, FR-132, NFR-02 |
| Langfuse traces | FR-171, FR-245, NFR-56, NFR-28, NFR-30, NFR-34 |
| Hotel data separation (all stores) | FR-105, FR-106, NFR-53, NFR-02, LIM-04 |

---

## 12. Assumptions and Open Points

**Please confirm or answer:**

1. **Which reasoning model on OpenRouter.** The model must support reasoning and reliable tool calling, because a delegation is a tool call. The model ID and the reasoning level (effort or token budget) are not yet chosen. It must pass the test set (AI-14). The earlier design had no backup model. OpenRouter can fall back to another model or provider, so please confirm whether a fallback may be set, and that it is also a reasoning model.
2. **Response time risk.** Every step is one model call, and each delegation adds a round trip: the Supervisor decides, the worker works, and the Supervisor decides again before it can write the reply. NFR-15 (v1.01) now asks for a typing sign within 1 second and the checked reply within 6 seconds (8 when checking availability). The reply is shown only after the reply check (3.5), so it is not streamed. Reasoning adds time and tokens to every call, and a model with several delegations may still miss this. The reasoning level is the main setting to tune. Please confirm whether to cap steps lower or relax the target after the pilot. With seven workers the risk is higher (point 16).
3. **Rule-based injection filter.** With no classification model, the filter in 1.0 catches known patterns only. NFR-51 asks for 98%. This design relies on the layered defence in section 10 to reach it. Please confirm that attack tests (NFR-54) will be the proof.
4. **Typed confirmation.** The Confirm button is the safest confirmation. A typed "yes" depends on the model judging that it is clear (FR-93). Please confirm whether typed confirmations stay allowed.
5. **Action records.** Quote, confirmation, payment status and idempotency key are kept as system records in the Chat Session Store, outside agent memory. This is needed for FR-93, FR-97, FR-247 and FR-101. Please confirm this does not conflict with "no shared state".
6. **Audit Store holds the run ledger.** The SRS needs a read-only, tamper-evident run log that the control panel can replay (FR-204 to FR-212, NFR-42). This version stores it in the Audit Store, and uses Langfuse for traces, cost and speed. The earlier design used Langfuse as the agent audit log. Please confirm.
7. **Transcript email.** The email is sent through the HotelMate PMS email service (FR-139). The exact PMS endpoint for sending it is still to be confirmed. The SuperAdmin copy of transcripts (old FR-140, FR-144) was removed, because only the guest receives a message.
8. **The RAG vector database product** is not named. Earlier planning mentioned FastAPI, SQLite and ChromaDB. This document follows the stack in section 9.1. Confirm which is final.
9. **Embedding model.** Hotel information needs embeddings for the RAG index. It is assumed to run through OpenRouter as well. Please confirm the embedding model, or name a separate one.
10. **Run limits.** The values in rule 9 are proposed and, like the SRS targets, are to be confirmed after the pilot.
11. **Model capacity and cost.** NFR-48 needs the OpenRouter rate limits and spend cap to be checked, and the number of calls at the same time load-tested for 500 to 5,000 chats. Reasoning tokens are billed as output, so the cost per chat is to be estimated with the chosen reasoning level. This is not yet sized.
12. **Refunds and recovery.** Confirmed: the hotel refunds in the payment provider's own portal and the platform only lists the case (FR-262, LIM-21).
13. **PMS functions.** Please confirm whether the PMS can hold a room, accept a booking source and chat reference, and accept arrival time and notes. The SRS gives a fallback for each (FR-257, FR-260, FR-263).
14. **Data request identity.** Confirmed: for a later data request the Owner matches the confirmed email and booking ID (FR-285).
15. **Proposed values.** Recovery retry 10 minutes, polling grace period 5 minutes, upload limits (FR-261, FR-266, FR-268). The payment link expiry is set by PayPlus. There are no booking limits. The pilot size and length are not fixed. The initial languages are English, Sinhala and Tamil (SRS 1.6).
16. **Supervisor and seven workers.** Because every worker result goes back to the Supervisor, one booking request that needs several workers costs at least two model calls per delegation (the worker's and the Supervisor's next decision). The proposed run limits are 10 steps and 4 delegations (rule 9, FR-254). Please confirm the limits and the response targets after the pilot. Please also confirm (a) that the rates tool is split into a rates tool and a meal plans tool (9.10), and (b) that Upselling and Payment are workers like the others.
17. **Specialized agents (new).** This version makes the eight main agents fixed and adds Owner-built, reusable specialized agents (FR-291 to FR-299). Please confirm: (a) Owners can no longer edit main agent instructions, so tone and reply length come only from the widget reply style (FR-68) and hotel-specific rules go into specialized agents; (b) custom tools go only to specialized agents, not to the Supervisor or the workers; (c) a new specialized agent, or a change to its tools or attachments, needs SuperAdmin approval, while an instruction-only change needs only the test set and the Owner's confirmation (FR-297); (d) the proposed limits of 10 specialized agents per hotel and 4 specialized agent calls per turn; (e) each call adds model calls, so the response targets (NFR-15) need the same pilot check as point 16.
18. **Agent catalog and choosing by description (new).** The Supervisor chooses workers by reading descriptions (FR-309, FR-310). Please confirm: (a) the Supervisor's view of the catalog is rebuilt for every run and sent in the prompt, which adds tokens and adds to the response time risk in point 2, so its size (seven workers and about a dozen tools) should be checked against the chosen model (point 1). Each worker's view (up to 10 attached specialized agents) is smaller and goes only to that worker; (b) routing accuracy is measured by the routing questions in the test set (FR-312), and a target for it (for example the same 95% as NFR-69) is still to be agreed; (c) the wording of the worker and tool descriptions is part of the build and is tested, because a vague description sends a guest to the wrong worker.
19. **Supervisor pattern replaces ReAct handoffs (new).** This version replaces ReAct agents that hand the guest to each other with one Supervisor that delegates to workers and writes every reply. Decided: there is no separate Welcome agent. The Supervisor does the greeting, so the eight main agents are the Supervisor and seven workers, and the SRS has been aligned with this (AI-17, FR-206, FR-215, FR-290, FR-296, FR-309, FR-310 and the widget chip requirement FR-64, with FR-65 removed). Please confirm: (a) workers never talk to the guest, so the Supervisor words every reply and worker results may carry chat items (summary, form, payment page); (b) delegations are made one at a time, with no parallel delegation; (c) a widget chip sends its text to the Supervisor like a typed message and has no agent setting (FR-64), so FR-65 (chip hidden when its agent is unavailable) is no longer needed; (d) the Supervisor is the single point of routing, so its instructions and the worker descriptions get the most test coverage.
20. **Hosted LLM (new).** Guest messages now leave the platform for OpenRouter and the model provider behind it. The earlier design kept them on a local model. Masking removes personal data first (FR-199), but the text of a chat still leaves. Please confirm: (a) the privacy review accepts this; (b) OpenRouter is set to use only providers that do not store prompts or train on them; (c) the masking filter, now in the agent runtime instead of a separate service, is covered by the attack and privacy tests (NFR-54).

**Assumptions:**
- The reply path is the reverse of the request path (2.6 back through 1.0 to the guest).
- Hotel isolation (FR-105, FR-106) is enforced by the hotel from the system in 1.0 and the hotel scope on every tool, setting, search and store.
- OpenRouter is an external service called directly by the agents, so the model can change by changing the model ID.
- Section 8 keeps the shared, hotel-filtered stores. LIM-04 flags hotel separation as a high-risk area, so NFR-53 tests must pass before every release.
- The scheduled retention job (9.0) and the idle timer run inside the platform.

---

## 13. Glossary

### 13.1 Data stores and processes

| Term | Meaning |
|---|---|
| Chat Session Store | Holds one record per chat session: history and system records. |
| Config Store | Holds hotel settings, instructions, tools and hotel information sources, as versions. |
| Audit Store | Holds the record of every admin action and every agent run. Append-only. |
| Hotel Policy Index | The RAG vector database of approved hotel information. |
| 1.0, 2.0 ... | Level 1 processes. 2.1, 2.2 ... are Level 2 steps inside process 2.0. |
| DFD | Design Specification Document. This document: the architecture, data flows, data stores and technical design of the platform. |
| External entity | A person or system outside the platform, such as the Guest. |
| Data flow | Data moving from one place to another. Shown as a labelled arrow. |

### 13.2 AI terms

| Term | Meaning |
|---|---|
| AI | Artificial intelligence. Here, the Assistant that talks to guests. |
| ML | Machine learning. This platform uses a ready-made model, does no training and has no classification model. |
| LLM | Large language model. The model that reads and writes text. Here it is a reasoning-capable model reached through OpenRouter. |
| Reasoning model | A model that works out its answer step by step before replying. Its raw reasoning is not shown, stored or logged. Only the short reason of each decision is recorded. |
| Agent | A part of the Assistant with one job and four items: a name, a description, instructions and tools (FR-291). Main agents (the Supervisor, and the workers Hotel information, Availability check, Rate plan selection, Meal plan selection, Upselling, Booking and Payment) are fixed by the platform. Specialized agents are built by the Owner. |
| Main agent | One of the eight fixed agents the platform provides: the Supervisor and the seven workers (FR-215). Only the Supervisor talks to the guest. Nobody can change a main agent in the control panel, except that the SuperAdmin can set the API call of its PMS tools (FR-216, FR-301). |
| Specialized agent | An agent the Owner builds in the control panel for one hotel. It does one focused piece of work for a worker agent, never talks to the guest, and can be attached to several worker agents (FR-292, FR-295, FR-296). |
| Agent record | The four items of an agent (name, description, instructions, tools), kept as one versioned record (FR-291). |
| Supervisor pattern | One agent (the Supervisor) receives every guest message, delegates tasks to worker agents, reads their results and writes the reply. Workers never talk to the guest or to each other. No routing table, keyword list or classifier picks the worker: the Supervisor reads the agent catalog. |
| Agent catalog | The list built by 2.1 at the start of every run from the agent records: each worker's name and description, and the name and description of each of its tools. The Supervisor reads it to choose which worker to delegate to (FR-309). Each worker also gets the specialized agents attached to it. |
| Agent description | The text that says what an agent is for, what data its tools can get and when to use it. The Supervisor reads a worker's description to decide when to delegate to it, and a worker reads a specialized agent's description to decide when to call it (FR-291). |
| Tool description | The text that says what a tool does, which data it returns or changes and when to use it. Agents read it to decide whether to use the tool and to know what data an agent can get (FR-291). |
| Attached | A specialized agent is attached to a worker agent when that worker may call it. One specialized agent can be attached to many workers. |
| Payment agent | The agent that sends the payment link and checks payment status. It is split from the Booking agent (FR-290). |
| Supervisor agent | The entry agent. The only agent that talks to the guest. Greets, understands, answers simple questions, declines off-topic requests, reads the agent catalog, delegates tasks to workers and writes the final answer. |
| Worker agent | One of the seven main agents that do a piece of work for the Supervisor with their own tools: Hotel information, Availability check, Rate plan selection, Meal plan selection, Upselling, Booking and Payment. Returns a result to the Supervisor. Never talks to the guest and never delegates. |
| Task brief | The short message the Supervisor sends with a delegation: the task, the details the worker needs and the permissions given (FR-206). |
| Worker result | What a worker returns to the Supervisor: findings, any need for more guest details and any item for the chat. Treated as data. |
| Delegation | The Supervisor giving one task to one worker agent with a task brief. Control returns to the Supervisor with the worker's result. The Supervisor chooses the worker from the agent catalog. |
| Run | One agent run started by a guest message. It has a run ID. |
| Scratchpad | An agent's own record of its decisions, tool requests and results for one run. |
| Tool | An action an agent can ask for, such as "check availability". |
| Predefined tool | A built-in tool: hotel information, availability, rates, meal plans, packages, booking, payment. |
| Custom tool | A tool added by an Owner, for one hotel, with SuperAdmin approval. Used by that hotel's specialized agents. |
| Governance | The checks that allow or deny every delegation and tool call and check results, steps and replies. |
| Guardrail | A rule-based check that blocks or changes unsafe input, calls or replies. |
| Locked rules | Platform rules in every agent's instructions that an Owner cannot change. |
| Action record | A system record of a booking step (quote, summary, confirmation, payment, key). Not agent memory. |
| Masking filter | A rule in the Agentic AI service on every model call. It masks personal data in the prompt and drops raw model reasoning from the reply. |
| OpenRouter | A hosted gateway that gives one API to many models. The agents call the LLM through it. |
| Prompt | The text sent to the LLM. |
| Prompt injection | A message or text that tries to make the AI break its rules. |
| RAG | Retrieval-Augmented Generation. The AI looks up hotel documents first, then answers from them. |
| Vector database | A database that finds text by meaning. Used for RAG. |
| Observability | Being able to see what the system did. Langfuse provides it. |
| Trace | A record of one step, such as an agent action, LLM call or tool call. |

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
| Polling | Asking the payment provider for the status again and again until it is final. |
| Webhook | The provider sending the result by itself. Not used here. |
| Paid, no booking | A case where payment was received but the PMS booking could not be created. Listed for the hotel to resolve. |
| Recovery case | The saved record of a "paid, no booking" case, with payment reference, amount and time. |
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
| MFA | Multi-factor authentication. The extra check at login. |
| RBAC | Role-based access control. People see only what their role allows. |
| Append-only | Records can be added but never changed or deleted. |
| Rate limit | A cap on how fast requests can be sent. |
| Version | A saved copy of settings or a record, so changes can be tracked and rolled back. |
| Admin | A staff role for one hotel, added by the Owner. Sees sessions with personal details hidden. |
| Background job | Work done by the platform itself, such as payment polling, that carries on when the chat is closed. |

---