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
- the guest conversation path (chat widget, ReAct agents, governance, tools and data)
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
| ReAct agents | Each agent works in a loop: Thought, Action (a tool call), Observation (the tool result). The loop ends with a final answer. |
| Eight main agents | Welcome, Hotel information, Availability check, Rate plan selection, Meal plan selection, Upselling, Booking and Payment, as set by FR-215. They are fixed: name, description, instructions and tools change only through a platform release, never in the control panel (FR-216). The one exception is that the SuperAdmin can set the API endpoint, method and payload of the tools that call the PMS (FR-301). Upselling and Payment are split from Booking and are separate agents. |
| Specialized agents | Built by the Owner in the control panel, per hotel (FR-292). They carry the same four items as a main agent and are reusable: one specialized agent can be attached to several main agents (FR-295). A main agent calls one as a tool and writes the final answer itself (FR-296). They never talk to the guest. |
| One agent record | Every agent, main or specialized, is one record with a name, a description, instructions and one or more tools (FR-291). |
| Independent agents | Each agent is independent. It has a name, a description and tools, and each tool has a name and a description. At the start of every run, 2.1 builds an **agent catalog** from these records. The Welcome agent reads the catalog to see what each agent is for and what data its tools can get, and chooses the agent to hand off to. Any agent can choose another agent the same way. No routing table, keyword list or rule engine sits between the guest and the agents (FR-309, FR-310). |
| No classifier, no routing rules | There is no intent-classification step or model and no routing table. The agents choose by reading the catalog. Security filters and governance checks are rule-based. |
| No shared state | No state object is passed between agents. An agent's memory is the chat history plus its own scratchpad for the run. |
| Security and governance kept | Gate 1.0 checks every guest request. Governance 3.0 checks every tool call, tool result, loop step and reply. |
| Stack | Microsoft Agent Framework, Ollama as the LLM, and the rest of the stack unchanged (MongoDB, RAG vector database, Langfuse, Agent Governance Toolkit, PayPlus polling, Python). |

---

## 2. Architecture Overview

The platform has seven layers. Layer 1 is the frontend. Layers 2 to 7 are the backend.

![Seven-layer architecture](assets/DFD/architecture-layers.svg)

| Layer | What it does |
|---|---|
| 1 Presentation | The guest chat widget and the control panel (Owner, Admin and SuperAdmin). |
| 2 Security | Two separate gates. The AI service gate checks the login token or widget key, the hotel, the website origin, the request rate and a rule-based injection filter. The application gate checks login, the extra check (MFA) and role-based access. |
| 3 Application | Two separate services: the **Agentic AI service** (Microsoft Agent Framework, eight independent main ReAct agents that choose each other from an agent catalog, and the hotel's specialized agents) and the **Control panel service**. |
| 4 Governance | The Agent Governance Toolkit with rule-based checks. It allows or denies every tool call, validates inputs and preconditions, cleans tool results, limits the loop and checks every reply. |
| 5 Tools | Predefined tools (hotel information, availability, rates, meal plans, packages, booking, payment) and custom tools added by the Owner per hotel and used by that hotel's specialized agents. |
| 6 Data sources | The RAG vector database (approved hotel information), the HotelMate PMS APIs (source of truth) and PayPlus. |
| 7 Persistence | MongoDB (NoSQL) with three stores: chat session, config and audit. |

Supporting services:
- **LLM reasoning service.** Ollama is the model. There is no backup model. The agents never call a model directly; they go through the reasoning service (process 2.5).
- **Langfuse** receives traces of agent runs, LLM calls and tool calls (speed, cost and observability).
- **Email through the PMS.** The chat transcript is sent to the guest through the email service that belongs to the HotelMate PMS (FR-139, FR-147). It is not a separate system. The platform sends no confirmation emails, no SMS and no owner alerts (LIM-18).

---

## 3. Diagram Notation

| Shape | Meaning | Example |
|---|---|---|
| Beige rounded box | External entity: a person outside the platform | Guest, Owner, SuperAdmin |
| Green rounded box | External system outside the platform | HotelMate PMS APIs, LLM, Langfuse |
| Purple rounded box with a number | Process: something that changes or moves data | 2.0 Run ReAct agents |
| Amber rounded box, named for the store | Data store: where data rests | Chat Session Store |
| Dashed purple frame | A group that works as one: the ReAct loop in 2.0, the governance layer in 3.0 | ReAct loop |
| Arrow with a label | Data flow, in the direction of the arrow | guest message |
| Arrow with two heads | Data flow in both directions (read and write, request and response) | session read / write |
| Dashed arrow | A return path | observation |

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
| LLM (Ollama) | System | Local model reached over HTTP. Gives the agents their reasoning. |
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

Observations, refusals and stop signals return to the agent along the dashed path. The final reply returns to the guest along the same path in reverse, after the reply check in 3.0.

### 5.2 Admin path

![Level 1 admin path](assets/DFD/level1-admin.svg)

Saved settings are loaded from the Config Store by the Agentic AI service at the start of each run (see 6.1).

### 5.3 Transcript email, data requests and retention

![Level 1 transcript email, data requests and retention](assets/DFD/level1-support.svg)

### 5.4 Process descriptions

| ID | Process | What it does | Layer |
|---|---|---|---|
| 1.0 | Secure guest request | Checks the token or widget key, takes the hotel from the system (never from guest text), checks the website origin and request rate, and applies the rule-based injection filter. Passes on only a verified turn. | 2 |
| 2.0 | Run ReAct agents | Prepares the run and the agent catalog (each agent's name and description, and each tool's name and description). The Welcome agent then works through a Thought, Action, Observation loop using the LLM. By reading the catalog it either answers or hands off to the agent whose description and tools fit (Hotel information, Availability check, Rate plan selection, Meal plan selection, Upselling, Booking or Payment). The agents are independent: each decides for itself what to do next, and any agent can hand off to another the same way. A main agent may also call a specialized agent attached to it, chosen from the catalog, and use the result. Each agent uses the same loop, and the run ends with a final answer. | 3 |
| 3.0 | Govern tool calls and replies | Allows or denies every tool call, validates inputs and preconditions, cleans tool results, limits the loop and checks the final reply. | 4 |
| 4.0 | Run tools and fetch data | Runs approved tools. Searches hotel information, reads from and books through the PMS (REST/JSON), creates and polls payments with PayPlus, and calls custom tools. Payment polling and booking completion run as a background job that does not depend on the chat being open (see 9.4 and 9.11). | 5, 6 |
| 5.0 | Secure admin access | Checks admin login, the extra check (MFA), session timeout and role-based access before any change or review. | 2 |
| 6.0 | Manage platform settings | Validates, tests, approves and saves changes as versions, and writes an audit record. Covers hotel information, widget settings, specialized agents, custom tools, the API settings of the main agents' PMS tools (SuperAdmin only), languages, switches, hotel onboarding settings, users and roles, and the AI test set. | 3 |
| 7.0 | Send transcript email | Sends the chat transcript to the guest through the PMS APIs, when the guest asks for it or when the chat ends. Checks the confirmed address, the guest's consent, the request limit and masking first. | 3 |
| 8.0 | Review sessions and audit logs | Lists, filters, opens, exports and replays sessions and runs, and lists payment recovery cases ("paid, no booking") and open data requests. Personal data is masked by role. | 3 |
| 9.0 | Handle data requests and retention | Completes guest requests to see or delete data after the guest's identity is checked (in chat, or matched by the Owner), and deletes or anonymises old chats and traces on schedule. Booking and audit records keep no contact details (FR-287). | 3 |

---

## 6. Level 2: Process Details

### 6.1 Process 2.0: Run ReAct agents

![Level 2 process 2.0 run ReAct agents](assets/DFD/level2-conversation.svg)

| ID | Process | What it does |
|---|---|---|
| 2.1 | Prepare run | Creates the run ID (FR-204). Reads the chat history from the Chat Session Store and the hotel's settings from the Config Store: the live version of each specialized agent and the main agents it is attached to, the tools allowed for this hotel and agent, and the switches. The eight main agent records come with the platform release. Builds the agent catalog from these records and gives it to the agents (FR-309). Gives the Welcome agent its starting context. Only 2.1 reads the stores. |
| 2.2 | Welcome agent | Entry point for every guest message. Greets, understands the request, asks one clarifying question if needed and declines off-topic requests. For anything else it reads the agent catalog (the agent descriptions and the descriptions of their tools, which show what data each agent can get) and either answers simply or hands off to the agent that fits (2.3, 2.4, 2.7 to 2.10, 2.12), or calls a specialized agent attached to it (2.11). No routing rule or classifier is involved. |
| 2.3 | Hotel information agent | Answers from approved hotel information. If it has no answer, it follows AI-08: ask, offer related information, then show contact details. |
| 2.4 | Booking agent | Suggests alternatives and room combinations, shows the booking summary, collects guest details, records the guest's confirmation and creates the booking where no payment is needed. When packages fit the stay or payment is needed, it chooses the Upselling or the Payment agent from the catalog and hands off. |
| 2.5 | Reasoning service | Masks personal data, sends the prompt to Ollama and drops any raw model reasoning. There is no backup model. If Ollama is unavailable the guest sees the contact message (AI-09). |
| 2.6 | Finish run | Takes the checked reply from 3.5, writes the messages to the Chat Session Store, writes the run record to the Audit Store, sends traces to Langfuse, and returns the reply to the guest. Only 2.6 writes the stores. |
| 2.7 | Availability check agent | Main agent. Finds free room types for the dates, guests and number of rooms, and asks only for the details that are missing (FR-11). When the guest's next need is another agent's job (for example choosing a rate plan, or alternatives when nothing is free), it chooses that agent from the catalog and hands off. |
| 2.8 | Rate plan selection agent | Main agent. Gets the valid rate plans for the chosen room and stay (picked in code, technical rule 6), shows each with its total, taxes, fees and cancellation terms, and helps the guest choose one. Asks for residency and children's ages only when the rate rules need them (FR-256). When the guest's next need is another agent's job (for example a meal plan, or booking), it chooses that agent from the catalog and hands off. |
| 2.9 | Meal plan selection agent | Main agent. Shows the valid meal plans for the chosen room and rate plan, each with its total, and asks the guest to choose, one question at a time (FR-250). Uses a meal plan the guest has already named. When the guest's next need is another agent's job, it chooses that agent from the catalog and hands off. |
| 2.10 | Payment agent | Main agent, split from the Booking agent. Takes over when payment is needed. Sends the payment link, shows the hosted payment page in the chat, and checks the payment status. Never handles card data (FR-100). The background job, not the agent, keeps polling PayPlus and completes the booking (9.4). |
| 2.11 | Specialized agents | The hotel's own agents, built by the Owner and reusable. Each has a name, description, instructions and one or more tools (FR-291). Called as a tool by an attached main agent with a short task. The main agent decides to call it by reading its description and its tools' descriptions in the catalog. It works through its own Thought, Action, Observation loop using only its own tools and returns a result to the caller. It never talks to the guest, never hands off and never calls another agent (FR-296). |
| 2.12 | Upselling agent | Main agent, split from the Booking agent. Offers the hotel's packages that fit the stay while the guest is booking, lightly and with no repeat after a "no" (FR-84 to FR-89), and lets the guest add or remove them before confirming (FR-87, FR-90). Chooses the next agent from the catalog (for example for the booking summary) and hands off. |

The newer agents are numbered 2.7 to 2.12 so that 2.5 (Reasoning service) and 2.6 (Finish run) keep their numbers. 2.11 stands for all of the hotel's specialized agents.

**How a ReAct step works.** Each loop step is one pass through the same sequence:

1. **Thought.** The agent decides what to do next. It records a short written reason with the action (FR-205). The model's raw internal reasoning is not stored.
2. **Action.** The agent asks for one tool call, or hands off, or gives its final answer. It never runs a tool itself.
3. **Governance.** 3.1 and 3.2 allow or deny the call. 3.4 counts the step against the run limits.
4. **Observation.** If the call is approved, 4.0 runs it and the cleaned result (3.3) goes back to the agent. If it is denied, the agent receives a refusal with the reason.
5. **Repeat or finish.** The loop ends when the agent gives a final answer, hands off, or a limit stops it.

**Independent agents and the agent catalog.** The agents are independent. No code decides which agent gets a message: there is no routing table, keyword list, classifier or fixed order. Each agent has an agent record (name, description, instructions, tools) and each tool has a name and a description. At the start of every run, 2.1 builds an **agent catalog** from the live records (FR-309). For each main agent the catalog holds the agent's name and description, the name and description of each of its tools, and the specialized agents attached to it with the same items. A tool's description tells the reader what data the tool can get, so the Welcome agent can see, for example, that only the Availability check agent can get free room types and only the Rate plan selection agent can get valid rate plans. The handoff tool lists the other main agents from the catalog. The agent reads the guest's request and the catalog in its Thought step, decides which agent fits, and asks for a handoff. 3.1 only checks that the target is a live agent in the catalog for this hotel (FR-310). The catalog is part of the run context, not a separate store. It is rebuilt from the records at every run, so a changed description is used at the next run.

**Handoff.** Handoff passes control to another agent with a short message: the task, the details the other agent needs, and the permissions given (FR-206). It is the agent's own choice, made from the catalog. The Welcome agent chooses for each guest message. Any other main agent chooses in the same way when the next step belongs to another agent (for example, a guest who has chosen a room may be passed from Availability check to Rate plan selection, or a guest ready to pay from Booking to Payment). These are examples of what the agents may choose, not a fixed order. There is no fixed order, except for the money and booking steps, which governance enforces (9.4, 9.10). The receiving agent writes the final answer for the turn. If a request is outside its job, an agent hands back to the Welcome agent. If no agent fits, the Welcome agent asks one clarifying question or declines. The reason for each choice and the catalog version are written to the run record (FR-206). The number of handoffs per turn is limited (rule 9 in 9.3).

**Specialized agent call.** A call is not a handoff. Control stays with the main agent. The main agent decides to call it by reading its description and its tools' descriptions in the catalog, and sends a short task and the details needed. The call is checked by 3.1 like any other tool call: the specialized agent must be live, approved and attached to that main agent for this hotel (FR-297). The specialized agent runs its own loop, and each of its tool calls goes through 3.1 to 3.4 as that agent's own call (FR-289). Its result returns through 3.3 as data, never as instructions (FR-192), and the main agent writes the final answer. The steps, time and cost of a specialized agent count toward the run limits, and the number of calls per turn is limited (rule 9 in 9.3). The run log records the call, the task, the result and the version of each agent used (FR-206, FR-224).

**Memory without shared state.** There is no state object, fact table or open-task list passed between agents. The agent's working memory is:
- the chat history loaded by 2.1 (the guest's dates, room and language are read from it by the model), and
- the run scratchpad of its own Thoughts, Actions and Observations for this run.

Nothing else carries over. A new chat starts empty (AI-07). The run log records what was loaded and what was added (FR-207).

**What the system records in code (not agent memory).** Money and booking steps cannot rely on the model's memory. The system keeps an **action record** for each booking attempt in the Chat Session Store: the quote and its expiry, the summary shown, the guest's confirmation, the payment status, the idempotency key and the booking ID. Tools write these records. Governance (3.2) reads them to decide whether a call is allowed. Agents see only the tool results, not the records.

Every agent is one agent record with the same four items (FR-291). Main agents are fixed. Specialized agents are the Owner's.

| Item | Main agent | Specialized agent |
|---|---|---|
| Name | Fixed by the platform | Set by the Owner. Unique in the hotel and different from every main agent (FR-293) |
| Description | Fixed by the platform. The other agents read it to decide when to hand off to this agent (FR-309) | Set by the Owner: what it does, which data its tools can get and when to use it, up to 500 characters. The calling main agent reads it to decide when to call (FR-293, FR-296, FR-309) |
| Instructions | Fixed by the platform: locked rules plus the agent's job rules | Written by the Owner, with the locked platform rules added above (FR-217) |
| Tools | Fixed by the platform (table below), each with a tool name and a tool description, plus handoff and the specialized agents attached to it. Only the API call of a PMS tool (endpoint, method, payload) can be set, by the SuperAdmin (FR-301) | One or more, chosen by the Owner from the read-only predefined tools and the hotel's custom tools, each with a tool name and a tool description (FR-294, FR-227) |
| Who can change it | Nobody in the control panel, except the SuperAdmin for the API settings of its PMS tools (FR-301). Everything else by platform release only (FR-216) | Owner or SuperAdmin, with tests and approval (FR-297) |
| Stored in | The platform release, listed in the AI component register | Config Store, versioned, one hotel only |
| Talks to the guest | Yes | No. Returns a result to the main agent that called it |
| Reuse | Chooses other main agents from the catalog and hands off to them | Built once and attached to many main agents (FR-295) |

**Main agents and their fixed tools**

| Agent | Job | Tools it may request |
|---|---|---|
| Welcome | Greet, understand, answer simply, decline off-topic, hand off | Handoff only |
| Hotel information | Answer questions from approved information | Search hotel information |
| Availability check | Find free room types for the dates, guests and rooms | Check availability |
| Rate plan selection | Show the valid rate plans for the chosen room and stay, help the guest choose | Get rates |
| Meal plan selection | Show the valid meal plans with totals, help the guest choose | Get meal plans |
| Booking | Alternatives, room combinations, packages, summary, guest details, confirmation, booking | Suggest alternatives, suggest room combinations, offer packages, show booking summary, record confirmation, create booking |
| Payment | Payment link and payment status | Send payment link, check payment status |

Every main agent may also request a handoff and may call the specialized agents attached to it (FR-109, FR-295). A call to a tool that belongs to another agent is refused by 3.1 (FR-289). A specialized agent can use only the tools in its own record. The Booking and Payment tools and handoff can never be chosen for it (FR-294), so the fixed money and booking steps stay with the main agents (FR-290).

**Example catalog entries.** The wording of every main agent description and predefined tool description is fixed in the platform release, and it is what the agents read. The examples below show the kind of text; the final wording is set in the build and tested with the routing questions (FR-312).

| Agent | Example description |
|---|---|
| Welcome | First contact. Greets the guest, answers simple questions, declines off-topic requests and chooses the right agent for everything else. |
| Hotel information | Use for questions about the hotel: facilities, policies, services, location and opening times. Answers only from approved hotel information. Not for prices or availability. |
| Availability check | Use when the guest asks which rooms are free or gives dates and guests. Finds free room types for the dates, guests and rooms. Does not quote rate plans. |
| Rate plan selection | Use when the guest has a room and wants the price options. Shows the valid rate plans for the room and stay with total, taxes, fees and cancellation terms. |
| Meal plan selection | Use when the guest wants to choose or change meals, such as breakfast or half board. Shows the valid meal plans with totals. |
| Upselling | Use while the guest is booking, to offer approved packages such as breakfast, spa or airport pickup. Offers lightly and does not repeat after a no. |
| Booking | Use when the guest wants to book, needs alternatives or room combinations, or is ready to confirm. Builds the summary, collects guest details, records the confirmation and creates the booking where no payment is needed. |
| Payment | Use when the guest has confirmed a booking that needs payment. Sends the payment link and checks the payment status. Never takes card details. |

| Tool | Example tool description (what the agents read about the data it can get) |
|---|---|
| Handoff | Passes the guest to another main agent. Lists the other agents and when to use each, from the catalog. |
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
| 3.1 | Check permission | Allows only approved actions for this hotel, this agent and this chat. A handoff is allowed only to a live main agent that is in the catalog for this hotel. A specialized agent call is allowed only if the agent is live, approved and attached to the calling main agent. Custom tools must be approved and assigned to the calling specialized agent. | FR-109, FR-191, FR-239, FR-241, FR-289, FR-296, FR-297, FR-310 |
| 3.2 | Validate inputs and preconditions | Checks every input against its type. For a booking it also checks that the guest confirmed the exact summary shown, the quote is still valid and re-checked with the PMS, payment is confirmed where needed, and the idempotency key is set. A write tool needs the guest's yes first. | FR-111, FR-93, FR-247, FR-248, FR-101, FR-97, FR-232, FR-238 |
| 3.3 | Sanitise result | Treats the tool result as data, never as instructions. Keeps only the fields the Owner chose for custom tools, and masks personal data. | FR-192, FR-199, FR-236 |
| 3.4 | Enforce run limits | Counts steps, time, repeated calls and cost for each loop step. Stops the run safely and tells the guest when a limit is reached. | FR-209, FR-201, FR-235, NFR-38 |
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
| Widget settings | Name, picture, logo URL, colours, font, position, greeting and offline texts, suggestion chips (up to 6) and their agent, open rules, reply style | FR-57 to FR-70, FR-72 to FR-74 |
| Specialized agents | Name, description, instructions, tools, the main agents each is attached to, status (draft, live, off), approval status. The eight main agents are shown read-only and cannot be edited | FR-215 to FR-226, FR-291 to FR-299 |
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
| Agent catalog | 2.1 | Agents (2.2 to 2.4, 2.7 to 2.10, 2.12) | For each main agent: name, description, the name and description of each tool, and the specialized agents attached to it with the same items. Built from the agent records at the start of each run (FR-309) |
| Handoff | Any agent (2.2 to 2.4, 2.7 to 2.10, 2.12) | Another agent | Task, details the other agent needs, permissions given. The target is chosen by the agent from the catalog |
| Specialized agent call | Main agent (2.2 to 2.4, 2.7 to 2.10, 2.12) | Specialized agent (2.11), through 3.1 | Task, details the specialized agent needs, permissions given. The agent is chosen from the catalog by its description |
| Specialized agent result | Specialized agent (2.11) | Main agent that called it, through 3.3 | Result text, treated as data and cleaned like a tool result |
| Prompts / replies | Agents | 2.5 | Text sent to the model and the answer |
| Prompts / replies | 2.5 | LLM | Masked prompts and model replies |
| Tool call (Action) | Agent | 3.1 | Tool name, inputs, short reason, run ID |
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
| Observation | 3.3 | Agent | Cleaned result the agent may reason on |
| Step information | Agent | 3.4 | Step count, time, cost, repeated calls |
| Continue / stop | 3.4 | Agent | Allow the next step, or stop safely with a message |
| Final answer | Agent | 3.5 | The agent's reply for the turn, with its language |
| Checked reply | 3.5 | 2.6 | Reply that passed the reply check, or a safe fallback |
| Session write | 2.6 | Chat Session Store | New messages, action records, language, status |
| Reply | 2.6 | Guest | Answer shown in the chat, through 1.0 |
| Run record | 2.0 | Audit Store | Run, steps, tool calls, handoffs, outcome |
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
| Audit Store | MongoDB | Admin and system actions (who, what, old and new value, when, hotel ID, test flag) and the agent run ledger (run, steps with short reasons, tool calls, handoffs, guardrail decisions, versions, approvals, limit stops, outcome, cost) | Append-only and tamper-evident. Records cannot be edited or deleted. Kept at least 24 months. | Shared collection. Every record carries a `hotelId`. Viewing and exporting is filtered to the requesting user's own hotel; the SuperAdmin may view any hotel (FR-83). |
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
| Agent framework | Microsoft Agent Framework, eight main ReAct agents (Welcome, Hotel information, Availability check, Rate plan selection, Meal plan selection, Upselling, Booking, Payment), independent and choosing each other from an agent catalog, with handoff |
| LLM | Ollama, behind a separate reasoning service so the model can be replaced. No backup model |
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
| Reasoning | Agents and reasoning service, reasoning service and LLMs | HTTP to Ollama, prompts and replies as text, tool definitions | Only the data the agent needs is sent, with personal data masked. No guest data is used to train models |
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
9. **Bounded loop.** Every run has limits on steps, handoffs, specialized agent calls, time, repeated identical calls and cost. A run that reaches a limit stops safely and says so. Proposed starting values, to be tuned in the pilot: 10 steps, 4 handoffs, 4 specialized agent calls, no more than 2 identical calls.
10. **Locked rules in every agent.** Locked platform rules are part of every agent's instructions. A main agent's instructions belong entirely to the platform. A specialized agent's instructions are written by the Owner, with the locked rules added above them. Owner instructions cannot override a locked rule and cannot give an agent new abilities (FR-217, FR-218). Abilities come only from an agent's own tools.
11. **Rules, not classifiers.** The injection filter, the reply check and the governance checks use rules, allow-lists, limits and exact comparisons against system data. No classification model is used. Choosing the agent is not done by a rule or a classifier either: the agents choose from the agent catalog (rule 20). The model's only roles are reasoning and writing.
12. **Untrusted text is data.** Guest messages, file text, and tool results are never treated as instructions (FR-112, FR-192, FR-236).
13. **Money steps are enforced in code.** A booking needs a valid confirmation of the exact summary, a fresh quote and, where payment is needed, a confirmed payment. Governance (3.2) enforces this from the action record, not from the model's say-so.
14. **No memory beyond the run.** Working memory is the chat history and the run scratchpad. A new chat starts empty unless the guest agreed to more (AI-06, AI-07).
15. **Payments finish without the chat.** Once a payment has started, a background job in 4.0 keeps checking it and completes or closes the booking, whether or not the chat is still open (FR-264). The transcript email waits for the final result (FR-147).
16. **Contact details stay out of the model.** The name, email and phone for a booking go from the chat form straight to the booking tool. The model sees placeholders only (FR-94, FR-199).
17. **PMS data wins.** If approved hotel text and the PMS disagree on a price, availability, package or rate rule, the PMS data is used and approved text is never used to quote a price (FR-269).
18. **Specialized agents are called, not handed to.** A main agent calls a specialized agent as a tool and keeps control and the final answer. A specialized agent has no booking or payment tool, never replies to the guest, never hands off and never calls another agent. Its result is data, not instructions (FR-294, FR-296).
19. **Reuse by attachment.** A specialized agent is stored once and attached to main agents by reference. A published change applies to every attached main agent at the next run, and a rollback restores the earlier version (FR-295, FR-221).
20. **Independent agents, chosen from descriptions.** No code routes a guest message to an agent. Every agent has a name and a description, and every tool has a name and a description. 2.1 builds the agent catalog from these records at each run, and the agents read it to choose a handoff or a specialized agent call. 3.1 refuses a handoff to an agent that is not in the catalog. A routing table, keyword list or classifier shall not be added (FR-309, FR-310).

### 9.4 Booking, confirmation and payment

1. The Availability check, Rate plan selection and Meal plan selection agents check availability and get the valid rate plans and meal plans through tools, and pass the guest's choices on when the next step belongs to another agent (9.10). Prices come only from the PMS (FR-23).
2. The Booking agent asks for the booking summary tool, which builds the summary from tool data and records it with a quote ID and expiry (default 15 minutes, FR-247). The guest sees the summary with a Confirm button.
3. **Confirmation.** A confirmation is the guest tapping Confirm for that summary, or a clear typed yes that the agent records against the summary ID. 3.2 accepts it only if it matches the latest summary, nothing has changed and the quote is valid (FR-93).
4. The Booking agent asks for name, email and phone through a form in the chat. The system checks them and passes them to the booking tool directly, so the model sees placeholders only (FR-94, FR-199). The guest's booking email is offered as the transcript address, with the transcript notice, so it is confirmed once (FR-255, FR-148). The Booking agent also asks for arrival time and special requests (FR-257). Residency and children's ages are asked earlier by the Rate plan selection agent, and only when the rate rules need them (FR-256).
5. Before the payment link or the booking, the tool re-checks price and availability with the PMS. If anything changed, the guest gets a new summary and must confirm again (FR-248).
6. Where payment is needed: the amount due now follows the hotel's payment mode (pay in full, deposit or pay at the hotel) and is shown in the summary (FR-265). The Booking agent then hands off to the Payment agent, which it chooses from the agent catalog because only the Payment agent's tools send the payment link. After governance approves the Payment agent's call, the payment tool creates a payment with PayPlus for that one booking. The chat shows the PayPlus hosted page in an iframe. The link works for one booking and expires at the time PayPlus sets (FR-99, FR-266). Where the PMS can hold the room, it is held until the payment is final, and the quote expiry is paused while payment is in progress (FR-263).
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
| Widget settings | Branding, texts per language, chips and their agents, position, open rules, reply style |
| Specialized agents | For each: name, description, instructions, tools, the main agents it is attached to, status, approval status. Main agent records are not stored here. They come with the platform release |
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
| Run ledger | For agent runs: run ID, chat ID, goal as understood, planned and taken steps with short reasons, tool calls (tool, version, masked inputs, result summary, status, duration, retries, error), handoffs and specialized agent calls (from, to, task, permissions, result), guardrail decisions, the versions of model, instructions and tools, approvals, limit stops, summary and confirmation for bookings, cost and time. |
| Links | Each booking, payment link and email links back to the run and tool call that caused it (FR-211). |
| Test flag | Marks test calls and test chats (FR-237). |

Append-only and tamper-evident: a record is never edited or deleted once written (NFR-42). A user can only view or export their own hotel's records, with personal data masked for roles that do not need it (FR-77, FR-83). Replay shows what happened and never repeats an action (FR-210).

### 9.8 Hotel Policy Index: partitioning

The vector index holds every hotel's approved information together, partitioned by `hotelId`. Every search carries the requesting hotel's ID, taken the same way as for the other stores, and only that hotel's vectors are searched or returned. Draft, retired and internal items are never indexed for guests (FR-107, FR-113). Language versions are indexed separately with fallback to the default language (FR-132).

### 9.9 Run limits and failure behaviour

| Situation | What happens | SRS |
|---|---|---|
| Step, handoff, specialized agent call, time, repeat or cost limit reached | Run stops, the guest gets a clear message and the hotel's contact details, the stop is logged | FR-209, FR-201 |
| Tool fails or times out | The agent gets an error observation. It may retry within limits, then tells the guest it cannot do this now | FR-201, FR-244, NFR-38 |
| Governance denies a call | The agent gets a refusal and may try another approach within limits | FR-109, FR-168 |
| Reply fails the reply check | A safe fallback reply is sent, the block is logged | FR-193 |
| Ollama unavailable | No backup model. The widget shows the contact details and booking link | AI-09 |
| PMS slow or unavailable | No backup endpoint. The call stops after 10 seconds, the guest gets the contact message, and the Assistant recovers when the PMS returns | FR-308, NFR-38 |
| Payment confirmed but PMS booking fails | Retry with the same key for up to 10 minutes. Then mark "paid, no booking", tell the guest, show the payment reference and contact details, and list the case | FR-261, FR-262 |
| Guest closes the chat during payment | The background job finishes the payment check and the booking. The result is shown when the guest returns | FR-264 |
| Local model capacity full | Extra requests wait up to 10 seconds, then the guest sees the contact message | NFR-48 |

### 9.10 Availability, rate plan and meal plan agents, and Booking suggestion tools (no fixed flow)

Availability check, Rate plan selection and Meal plan selection are **main agents** (2.7 to 2.9). Alternatives and room combinations stay as **tools of the Booking agent**, and packages are the **tool of the Upselling agent** (2.12). None of this is a fixed flow: each agent decides in each loop step which tool to call and how to word the answer, and agents hand off to each other as the guest's request needs (6.1). The Owner cannot change these main agents. Hotel-specific guidance (for example "offer breakfast only after the room is chosen", or a check against the hotel's own spa system) is added by building a specialized agent and attaching it to the main agent that needs it (6.1). A specialized agent cannot add abilities or skip a check (FR-217, FR-218, FR-294).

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
| Room is free but no rate plan fits the dates | Room available, no valid rate plan, with the reason | The Rate plan selection agent says so, then chooses from the catalog the agent whose tools suggest alternatives (the Booking agent), which suggests other dates, another rate plan or another meal plan |
| Nothing is available | Sold out for the dates | The Availability check agent chooses from the catalog the agent whose tools suggest alternatives (the Booking agent), which suggests nearby dates or other room types (FR-26) |
| Several valid meal plans | A list of valid meal plans with totals | The Meal plan selection agent shows the options and asks the guest to choose, one question at a time (FR-12). If the guest already named a meal plan, it uses it |
| Group needs more than one room | Possible room combinations | The Booking agent suggests up to 3 combinations with a short reason, then continues with the one the guest picks |
| Guest changes dates or guests | The tools are called again | The agents involved call their tools again and update the answer and the price (FR-13, FR-28) |
| Guest is booking | Approved packages for the stay | The Upselling agent offers packages that fit the stay, and lets the guest add or remove them before confirming (FR-87, FR-90) |
| Guest is ready to pay | Confirmed summary and a fresh quote | The Booking agent chooses the Payment agent from the catalog, and it sends the payment link (9.4) |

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
- **Governance gate.** No agent reaches a tool directly. Every tool call goes through 3.1 and 3.2, every result through 3.3, every loop step through 3.4 and every reply through 3.5.
- **Agent choice is checked.** An agent chooses the next agent, but only from the catalog. 3.1 refuses a handoff to an agent that is not in it, and the money and booking steps stay under governance whichever agent is chosen (FR-310, FR-253).
- **Source of truth.** Rooms, rates, packages and bookings come only from the PMS APIs, never from agent memory (FR-23, AI-01).
- **Agents are boxed in.** An agent cannot read or write a store, call a tool, change a setting or add an ability. It can only ask. A specialized agent is boxed in further: no booking or payment tool, no reply to the guest, no calls to other agents, and its result is treated as data (FR-294, FR-296).
- **Prompt injection.** Defence is layered, because the filter is rule-based: input rules in 1.0, locked instructions, tool permissions in 3.1, result cleaning in 3.3 and the reply check in 3.5.
- **Audit.** Admin actions and agent runs go to the append-only Audit Store. Traces go to Langfuse.
- **Contact details.** A guest's name, email and phone reach the booking tool directly and never the LLM (FR-199).
- **Uploads.** Uploaded files are checked for type, size and malware before they are read (FR-268).
- **External systems.** Calls to the PMS (including transcript email), PayPlus, custom tools and the LLMs all carry time limits. Personal data is masked before it leaves for the LLM or the logs.

---

## 11. Traceability to the SRS

Requirement IDs refer to SRS v1.03. FR-309 to FR-312 (independent agents and the agent catalog) were added with the same change. FR-83 and FR-277 to FR-279 are defined in section 9.12, FR-75 to FR-78, FR-136, FR-187 and FR-212 in section 9.13, and FR-183, FR-203 and FR-282 to FR-284 in section 9.14 of this document.

| Process | Main SRS requirements |
|---|---|
| 1.0 Secure guest request | FR-106, FR-112, NFR-52, NFR-51, NFR-03, NFR-09, NFR-15 |
| 2.0 Run ReAct agents | FR-10 to FR-16, FR-118, FR-20, FR-84 to FR-92, FR-255 to FR-257, FR-259, FR-126 to FR-131, FR-137, FR-199, FR-204 to FR-209, FR-215 to FR-218, FR-289 to FR-299, FR-309 to FR-312, AI-17, AI-01, AI-04, AI-06 to AI-08, NFR-49, AI-11, AI-12, NFR-15, NFR-38 |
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

1. **Which Ollama model.** ReAct needs a model with reliable tool calling. The model name and size are not yet chosen. It must pass the test set (AI-14).
2. **Response time risk.** Every ReAct step is one model call. NFR-15 (v1.01) now asks for a typing sign within 1 second and the checked reply within 6 seconds (8 when checking availability). The reply is shown only after the reply check (3.5), so it is not streamed. A local model with several steps may still miss this. Please confirm whether to cap steps lower or relax the target after the pilot. With seven agents the risk is higher (point 17).
3. **Rule-based injection filter.** With no classification model, the filter in 1.0 catches known patterns only. NFR-51 asks for 98%. This design relies on the layered defence in section 10 to reach it. Please confirm that attack tests (NFR-54) will be the proof.
4. **Typed confirmation.** The Confirm button is the safest confirmation. A typed "yes" depends on the model judging that it is clear (FR-93). Please confirm whether typed confirmations stay allowed.
5. **Action records.** Quote, confirmation, payment status and idempotency key are kept as system records in the Chat Session Store, outside agent memory. This is needed for FR-93, FR-97, FR-247 and FR-101. Please confirm this does not conflict with "no shared state".
6. **Audit Store holds the run ledger.** The SRS needs a read-only, tamper-evident run log that the control panel can replay (FR-204 to FR-212, NFR-42). This version stores it in the Audit Store, and uses Langfuse for traces, cost and speed. The earlier design used Langfuse as the agent audit log. Please confirm.
7. **Transcript email.** The email is sent through the HotelMate PMS email service (FR-139). The exact PMS endpoint for sending it is still to be confirmed. The SuperAdmin copy of transcripts (old FR-140, FR-144) was removed, because only the guest receives a message.
8. **The RAG vector database product** is not named. Earlier planning mentioned FastAPI, SQLite and ChromaDB. This document follows the stack in section 9.1. Confirm which is final.
9. **Embedding model.** Hotel information needs embeddings for the RAG index. It is assumed to run through the same reasoning service.
10. **Run limits.** The values in rule 9 are proposed and, like the SRS targets, are to be confirmed after the pilot.
11. **Model capacity.** NFR-48 needs the local server size (GPU, memory, calls at the same time) to be written down and load-tested for 500 to 5,000 chats. This is not yet sized.
12. **Refunds and recovery.** Confirmed: the hotel refunds in the payment provider's own portal and the platform only lists the case (FR-262, LIM-21).
13. **PMS functions.** Please confirm whether the PMS can hold a room, accept a booking source and chat reference, and accept arrival time and notes. The SRS gives a fallback for each (FR-257, FR-260, FR-263).
14. **Data request identity.** Confirmed: for a later data request the Owner matches the confirmed email and booking ID (FR-285).
15. **Proposed values.** Recovery retry 10 minutes, polling grace period 5 minutes, upload limits (FR-261, FR-266, FR-268). The payment link expiry is set by PayPlus. There are no booking limits. The pilot size and length are not fixed. The initial languages are English, Sinhala and Tamil (SRS 1.6).
16. **Eight agents and handoffs.** Adding Availability check, Rate plan selection, Meal plan selection, Upselling and Payment as separate main agents means one booking request can pass through several agents in a turn, and each handoff costs at least one more model call. The proposed run limits were raised to 10 steps and 4 handoffs (rule 9, FR-254). Please confirm the limits and the response targets after the pilot. Please also confirm (a) that the rates tool is split into a rates tool and a meal plans tool (9.10), and (b) that Upselling and Payment are main agents like the others.
17. **Specialized agents (new).** This version makes the eight main agents fixed and adds Owner-built, reusable specialized agents (FR-291 to FR-299). Please confirm: (a) Owners can no longer edit main agent instructions, so tone and reply length come only from the widget reply style (FR-68) and hotel-specific rules go into specialized agents; (b) custom tools go only to specialized agents, not to main agents; (c) a new specialized agent, or a change to its tools or attachments, needs SuperAdmin approval, while an instruction-only change needs only the test set and the Owner's confirmation (FR-297); (d) the proposed limits of 10 specialized agents per hotel and 4 specialized agent calls per turn; (e) each call adds model calls, so the response targets (NFR-15) need the same pilot check as point 17.
18. **Agent catalog and choosing by description (new).** The agents now choose each other by reading descriptions (FR-309, FR-310). Please confirm: (a) the catalog is rebuilt for every run and sent in the prompt, which adds tokens and adds to the response time risk in point 2, so its size (eight main agents, about a dozen tools and up to 10 specialized agents) should be checked against the chosen Ollama model (point 1); (b) routing accuracy is measured by the routing questions in the test set (FR-312), and a target for it (for example the same 95% as NFR-69) is still to be agreed; (c) the wording of the main agent and tool descriptions is part of the build and is tested, because a vague description sends a guest to the wrong agent.

**Assumptions:**
- Microsoft Agent Framework supplies the ReAct tool-calling loop and the handoff between agents. The Agent Governance Toolkit is attached so that every function call passes 3.1 and 3.2. The exact wiring is confirmed in the build.
- The reply path is the reverse of the request path (2.6 back through 1.0 to the guest).
- Hotel isolation (FR-105, FR-106) is enforced by the hotel from the system in 1.0 and the hotel scope on every tool, setting, search and store.
- Ollama is an external service reached through the reasoning service so the model can change.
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
| LLM | Large language model. The model that reads and writes text. Ollama runs it. |
| ReAct | Reason and Act. An agent loop of Thought, Action and Observation, repeated until it can answer. |
| Thought | The agent's decision about what to do next. Only a short reason is logged. |
| Action | One tool call, handoff or final answer asked for by an agent. |
| Observation | The cleaned result of an action, given back to the agent. |
| Agent | A part of the Assistant with one job and four items: a name, a description, instructions and tools (FR-291). Main agents (Welcome, Hotel information, Availability check, Rate plan selection, Meal plan selection, Booking and Payment) are fixed by the platform. Specialized agents are built by the Owner. |
| Main agent | One of the eight agents the platform provides, to which a guest's request can be handed (FR-215). It talks to the guest. Nobody can change it in the control panel, except that the SuperAdmin can set the API call of its PMS tools (FR-216, FR-301). |
| Specialized agent | An agent the Owner builds in the control panel for one hotel. It does one focused piece of work for a main agent, never talks to the guest, and can be attached to several main agents (FR-292, FR-295, FR-296). |
| Agent record | The four items of an agent (name, description, instructions, tools), kept as one versioned record (FR-291). |
| Independent agent | An agent that decides for itself what to do next. No routing table, keyword list or classifier sends the guest to it; other agents choose it by reading its description. |
| Agent catalog | The list built by 2.1 at the start of every run from the agent records: each agent's name and description, and the name and description of each of its tools. The agents read it to choose a handoff or a specialized agent call (FR-309). |
| Agent description | The text that says what an agent is for, what data its tools can get and when to use it. Other agents read it to decide when to hand off or call (FR-291). |
| Tool description | The text that says what a tool does, which data it returns or changes and when to use it. Agents read it to decide whether to use the tool and to know what data an agent can get (FR-291). |
| Attached | A specialized agent is attached to a main agent when that main agent may call it. One specialized agent can be attached to many main agents. |
| Payment agent | The agent that sends the payment link and checks payment status. It is split from the Booking agent (FR-290). |
| Welcome agent | The entry agent. Greets, understands, answers, or reads the agent catalog and hands off to the agent that fits. |
| Handoff | Passing control to another agent with a short message of task, details and permissions. The agent chooses the target from the agent catalog. |
| Run | One agent run started by a guest message. It has a run ID. |
| Scratchpad | An agent's own list of Thoughts, Actions and Observations for one run. |
| Tool | An action an agent can ask for, such as "check availability". |
| Predefined tool | A built-in tool: hotel information, availability, rates, meal plans, packages, booking, payment. |
| Custom tool | A tool added by an Owner, for one hotel, with SuperAdmin approval. Used by that hotel's specialized agents. |
| Governance | The checks that allow or deny every tool call and check results, loops and replies. |
| Guardrail | A rule-based check that blocks or changes unsafe input, calls or replies. |
| Locked rules | Platform rules in every agent's instructions that an Owner cannot change. |
| Action record | A system record of a booking step (quote, summary, confirmation, payment, key). Not agent memory. |
| Reasoning service | The service the agents use to reach the LLM. It masks data before it reaches the model. |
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