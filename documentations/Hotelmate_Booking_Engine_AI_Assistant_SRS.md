# Requirements Specification: AI Assistant for HotelMate Booking Engine

**Version:** 1.00 | **Date:** 9 November 2026

## Table of Contents

- [1. Introduction](#1-introduction)
- [2. Functional Requirements](#2-functional-requirements)
  - [2.1 Chat widget](#21-chat-widget)
  - [2.2 Conversation](#22-conversation)
  - [2.3 Languages](#23-languages)
  - [2.4 Hotel information](#24-hotel-information)
  - [2.5 Chat transcript email](#25-chat-transcript-email)
  - [2.6 Guest privacy and data requests](#26-guest-privacy-and-data-requests)
  - [2.7 Widget customisation](#27-widget-customisation)
  - [2.8 Agents and specialized agents](#28-agents-and-specialized-agents)
    - [2.8.1 Agents and their four items](#281-agents-and-their-four-items)
    - [2.8.2 Rules for all main agents: prices, quotes and conduct](#282-rules-for-all-main-agents-prices-quotes-and-conduct)
    - [2.8.3 Availability check agent: finding rooms](#283-availability-check-agent-finding-rooms)
    - [2.8.4 Rate plan selection agent: rate plans](#284-rate-plan-selection-agent-rate-plans)
    - [2.8.5 Meal plan selection agent: meal plans](#285-meal-plan-selection-agent-meal-plans)
    - [2.8.6 Upselling agent: package offers](#286-upselling-agent-package-offers)
    - [2.8.7 Booking agent](#287-booking-agent)
    - [2.8.8 Payment agent](#288-payment-agent)
    - [2.8.9 Specialized agents](#289-specialized-agents)
    - [2.8.10 Instructions, abilities and safety](#2810-instructions-abilities-and-safety)
    - [2.8.11 Custom tools](#2811-custom-tools)
  - [2.9 Audit log and agent run records](#29-audit-log-and-agent-run-records)
- [3. Non-Functional Requirements](#3-non-functional-requirements)
  - [3.1 Security](#31-security)
  - [3.2 Privacy and compliance](#32-privacy-and-compliance)
  - [3.3 Performance](#33-performance)
  - [3.4 Capacity and cost](#34-capacity-and-cost)
  - [3.5 Availability and reliability](#35-availability-and-reliability)
  - [3.6 Usability and accessibility](#36-usability-and-accessibility)
  - [3.7 Maintainability and compatibility](#37-maintainability-and-compatibility)
  - [3.8 Monitoring and audit](#38-monitoring-and-audit)
  - [3.9 AI quality and safety](#39-ai-quality-and-safety)
  - [3.10 Localisation](#310-localisation)
- [4. Limitations](#4-limitations)

---

## 1. Introduction

### 1.1 Purpose
This document states what the AI Assistant must do (functional requirements) and how well it must do it (non-functional requirements). It is written for the people who plan, build, test and approve the Assistant.

### 1.2 Scope
The Assistant is a chat widget on the hotel booking website, connected to the Property Management System (PMS). It will:
- answer guest questions about the hotel;
- check room availability, prices, rate plans and meal plans;
- take a guest through booking, or book one or more rooms in the chat, with payment on the payment provider's secure page;
- offer extra packages (breakfast, spa, airport pickup and so on) during booking;
- work through a Supervisor agent that receives every guest message, reads the descriptions of the worker agents and of their tools, chooses which worker should do each piece of work and writes every reply, with no fixed routing rules;
- let the Owner build reusable specialized agents, attach them to the fixed worker agents, and connect them to the hotel's own systems through custom tools;
- show the Owner how the Assistant is performing, and let the SuperAdmin set up hotels, users and approvals.

### 1.3 Priorities
**Must** = required. **Should** = important, but can wait. **Could** = nice to have.

### 1.4 Users

| User | Role |
|---|---|
| SuperAdmin | Runs the platform: adds, activates and suspends hotels, manages access, approvals, security settings and the API settings of the main agents' tools |
| Admin | Staff user for one hotel, added by the Owner: reads chats with personal details hidden |
| Owner | Owns the hotel, sets up the Assistant, manages hotel information and reviews results |
| Guest | Browses the booking site and asks the Assistant questions |

### 1.5 Out of scope
These are not part of this version. When a guest asks for them, the Assistant shows the hotel's contact details.
- Live human handover or chat with hotel staff, and channels such as WhatsApp, voice or SMS (LIM-22).
- Viewing, changing or cancelling existing bookings, and starting refunds (LIM-21).
- Booking confirmation emails or SMS, and alerts to the Owner (LIM-18).
- Taking card details in the chat (LIM-03).
- Syncing with other travel websites (LIM-05).

### 1.6 Pilot and initial languages
The pilot is the first live period, before general availability. Values marked "to be confirmed after the pilot" are tuned during it.

| Item | Value |
|---|---|
| Pilot size and length | Set by the project owner when the pilot is planned. AI risks are reviewed every quarter during the pilot (NFR-66) |
| Pilot targets | 5% of chats reviewed (NFR-71); 99.5% availability (NFR-21) |
| Pilot end | The SuperAdmin signs off a report that confirms or changes each value marked "to be confirmed after the pilot" |
| Initial languages | English (default), Sinhala and Tamil. A language is turned on for a hotel only after it passes FR-138. Right-to-left languages need NFR-32 first |

### 1.7 Decisions

**Decided**

| # | Decision | Related |
|---|---|---|
| 1 | PayPlus sets the payment link expiry, not the platform | FR-99, FR-266 |
| 2 | The hotel refunds in the payment provider's own portal. The platform only lists "paid, no booking" cases | FR-261, FR-262, LIM-21 |
| 3 | For a later data request, the Owner checks identity by matching the confirmed email and booking ID. The system sends no extra email | FR-285, LIM-18 |
| 4 | Initial languages are English, Sinhala and Tamil, each enabled only after passing the language test | FR-138 |
| 5 | There are no booking limits beyond what the PMS and room capacity allow | FR-32, FR-249 |
| 6 | Pilot size and length are not fixed in this document | NFR-66 |

**Still open**

| # | Decision | Related |
|---|---|---|
| 7 | Which PMS functions exist: room hold, booking source and chat reference, arrival time and notes. Each has a fallback in this document | FR-257, FR-260, FR-263 |
| 8 | Size of the local AI model servers needed for the chat targets | NFR-19, NFR-48, LIM-20 |
| 9 | Proposed values: recovery retry 10 minutes (FR-261), polling grace period 5 minutes (FR-266), upload limits (NFR-61) | As listed |

---

## 2. Functional Requirements

Requirements are grouped by feature, so everything about one scenario sits together. IDs (FR-xx, AI-xx) are not in number order.

IDs that are not used and shall not be reused: AI-13, FR-65, NFR-44, NFR-47, NFR-60, FR-117 to FR-120, FR-124, FR-125, FR-135, FR-140, FR-144, FR-185 and FR-258. IDs that moved to section 3 as non-functional requirements shall also not be reused in section 2: FR-180, FR-181, FR-272, FR-273, FR-274, FR-275, FR-276 (removed with the hotel onboarding and go-live section), FR-03, FR-17, AI-05, FR-133, FR-270, FR-71, FR-114, FR-213, FR-288, FR-194, FR-82, FR-196, AI-10, FR-198, FR-197, FR-200, FR-202, FR-105, FR-112, FR-100, FR-199, FR-97, FR-201, FR-182, FR-106, FR-191, FR-192, FR-267, FR-268, FR-195, FR-287, FR-190, FR-186, FR-184, FR-254, FR-12, AI-14, AI-15, AI-16, FR-189, FR-104, FR-109, FR-110, FR-111, FR-193.

### 2.1 Chat widget

The chat window on the booking page: what guests are told, and the basic controls.

| ID | Requirement | Priority | Check |
|---|---|---|---|
| FR-01 | The widget shall appear on the booking website and be easy to add to the page. | Must | Shows on a test page |
| FR-02 | The widget shall tell guests clearly that they are talking to an AI. | Must | Notice visible before the first message |
| FR-72 | The AI notice and the privacy notice shall always stay visible. Customisation cannot remove or hide them. | Must | No setting removes them |
| FR-06 | The widget shall show a privacy notice and ask for consent where the law requires it. | Must | Notice and consent appear |
| FR-04 | The chat shall stay open and keep its history when the guest moves between booking pages. | Must | History kept during a test booking |
| FR-07 | The chat shall show a typing sign, room cards, quick-reply buttons and links. | Should | All appear in a test chat |
| FR-05 | The guest shall be able to restart or delete the chat. | Must | Each button works |
| FR-08 | The chat shall close after a period of inactivity (default 30 minutes, set by the Owner from 10 to 60). The guest can then start a new chat. A chat with a payment in progress stays open until the payment is final (FR-264). | Should | Closes after the set time; stays open during payment |
| FR-09 | The guest shall be able to rate the chat at the end. | Should | Rating saved |
| FR-188 | A plain-language page shall explain how the Assistant works, what data it uses and what it cannot do. | Should | Page reachable from the widget |

### 2.2 Conversation

How the Assistant understands the guest, speaks and behaves when it cannot help.

**Understanding the guest**

| ID | Requirement | Priority | Check |
|---|---|---|---|
| AI-17 | The Supervisor agent shall receive every guest message and decide, step by step, whether to answer, ask one clarifying question, decline an off-topic request or delegate a task to a worker agent, by reading the agent catalog (FR-309): each worker's name and description, and the name and description of each of its tools, which show what the worker is for and what data it can get. It delegates to the worker whose description and tools fit the task (Hotel information, Availability check, Rate plan selection, Meal plan selection, Upselling, Booking or Payment, FR-215). It shall not use a routing table, keywords or an intent classifier (FR-310). Only the Supervisor delegates, and workers never delegate to each other or talk to the guest. A worker returns its result to the Supervisor, which reads it, may delegate again and writes the answer, and shall not ask the guest to repeat details. A worker may also call a specialized agent attached to it to do part of its task, and returns the combined result to the Supervisor (FR-296). Delegations and specialized agent calls per turn are limited (NFR-67). | Must | Right worker reached from the descriptions without repeated questions; no routing table exists; delegation limit stops loops |
| FR-16 | The Assistant shall understand what the guest wants, such as checking rooms, booking or asking a question. | Must | Correct in at least 90% of test messages |
| FR-11 | The Assistant shall understand booking details in normal sentences (dates, guests, children, rooms) and ask only for what is missing. | Must | No repeated questions in test chats |
| FR-13 | The Assistant shall accept corrections ("make it 4 nights") and update its answer. | Must | Updated price shown |
| AI-04 | The Assistant shall handle several questions in one message. | Must | At least 90% of multi-question tests succeed |
| FR-14 | The Assistant shall politely decline topics unrelated to the hotel. | Must | All off-topic tests declined |

**Memory and care**

| ID | Requirement | Priority | Check |
|---|---|---|---|
| AI-06 | The Assistant shall remember the guest's details (dates, room, language) until the chat closes, including after page changes and idle time (FR-08). | Must | Details kept in test |
| AI-07 | The Assistant shall not remember a guest between visits unless the guest agrees. | Must | New session starts empty |
| AI-11 | The Assistant shall never claim to be human. | Must | Test |
| AI-12 | For sensitive topics (health, children, payment disputes, harassment, threats), the Assistant shall reply carefully and neutrally and show the hotel's contact details. | Must | Test |

**Results and problems**

| ID | Requirement | Priority | Check |
|---|---|---|---|
| FR-118 | The chat shall show the result of every request: confirmed, failed or cancelled. | Must | Result shown in each test |
| AI-08 | When it cannot answer, the Assistant shall ask a clarifying question, then offer related information, then show contact details. | Must | Each step reachable |
| AI-09 | If the AI service is down, the widget shall show a message with contact details and the booking link. | Must | Outage test |

### 2.3 Languages

Guests can book and ask questions in their own language. Initial languages are in section 1.6.

| ID | Requirement | Priority | Check |
|---|---|---|---|
| FR-10 | The Assistant shall reply in the language the guest writes in. | Must | Correct in at least 95% of test messages |
| FR-126 | The guest shall be able to pick a language, or the Assistant shall detect it from the first message. | Must | Both work |
| FR-127 | Everything the guest sees (replies, room cards, buttons, notices, errors) shall be in the guest's language. | Must | No mixed-language screens |
| FR-128 | If the guest changes language, the Assistant shall switch and keep all details already given. | Must | Dates and guests kept |
| FR-129 | The Owner shall be able to choose the hotel's supported languages and default language. | Must | Only chosen languages offered |
| FR-130 | All widget text (buttons, notices, greetings) shall exist in every supported language. | Must | Each language checked |
| FR-131 | The Assistant shall answer in the guest's language from the hotel's information, without changing meaning, prices, dates or policy terms. | Must | Answers match source facts |
| FR-132 | Hotel information may be stored in several languages. A missing version falls back to the default language. | Should | Fallback works |
| FR-134 | Cancellation and policy terms shall appear exactly as the hotel approved them, or in the default language with a clear note if no version exists. | Should | Terms never reworded |
| FR-137 | If the guest writes in an unsupported language, the Assistant shall name the supported languages and continue in the default language. | Must | Message shown; chat continues |
| FR-138 | A language shall be turned on for a hotel only after it passes the test questions for that language. | Must | Test report per language |

### 2.4 Hotel information

The Owner adds and maintains the information the Assistant answers from. Guests only see approved, guest-visible information.

**Owner adds and maintains information**

| ID | Requirement | Priority | Check |
|---|---|---|---|
| FR-18 | The Owner shall be able to add hotel information from uploaded files, or typed questions and answers. | Must | Each method works |
| FR-214 | Uploaded information shall be checked for personal data and secrets before approval. | Should | Planted personal data flagged |
| FR-19 | Each item shall have a status (draft, approved, retired) and a review date. The Assistant uses approved items only. | Must | Draft items never used |
| FR-108 | Only the hotel's own Owner (or the SuperAdmin) shall add, change or delete that hotel's information, and every change is recorded. | Must | Other hotels refused; change recorded |
| FR-271 | When a review date passes, the control panel shall mark the item "review due". The Owner can choose to stop using overdue items (default: keep using them). | Should | Item flagged; setting works |
| FR-21 | The Owner shall be able to correct an answer and save the correction. | Should | Correction used next time |
| FR-269 | If approved hotel text and the booking system disagree on a price, availability, package or rate rule, the booking system wins. Approved text is never used to quote a price. The control panel could flag such disagreements. | Must | Planted conflicting price never quoted |
| FR-22 | The system shall report which guest questions it could not answer. | Should | Report lists top unanswered questions |

**What guests are answered from**

| ID | Requirement | Priority | Check |
|---|---|---|---|
| FR-107 | Only approved hotel information shall be used in answers. Draft or retired items are never shown. | Must | Drafts never appear |
| FR-113 | Items marked internal shall never be shown to guests. | Must | Internal items never appear |
| AI-01 | The Assistant shall answer only from approved hotel information or live system data. | Must | No made-up facts |
| FR-20 | If the Assistant does not know the answer, it shall say so and show the hotel's contact details. | Must | No guessed answers |

### 2.5 Chat transcript email

The guest can receive a copy of the chat by email. This is the only message the system sends. It sends no booking confirmation emails or SMS and no Owner alerts (LIM-18). The guest sees booking results in the chat (FR-95, FR-118).

| ID | Requirement | Priority | Check |
|---|---|---|---|
| FR-139 | The guest shall be able to ask for the chat transcript by email (for example an "Email me this chat" button). The Assistant sends it to the address the guest confirms. | Must | Transcript received at the confirmed address |
| FR-255 | The booking email (FR-94) shall be offered as the transcript address, so one confirmation covers both. The guest may give a different address. The notice in FR-148 is shown at the same time. | Should | One confirmation; different address possible |
| FR-148 | When the Assistant asks the guest to confirm their email, it shall say the transcript will be emailed when the chat ends. The guest can decline, and then nothing is sent. | Must | Notice shown; declining sends nothing |
| FR-141 | The SuperAdmin shall be able to choose, per hotel, whether a transcript is sent automatically when a chat ends (guest ends it, or it closes after idle time). | Should | Setting on sends; off sends nothing |
| FR-147 | When a chat ends and the automatic setting is on (FR-141), the system shall email the transcript to the confirmed address. If no address was confirmed, nothing is sent. | Must | Sent with a confirmed address; not sent without |
| FR-142 | The transcript shall include the date and time, hotel name, language and full conversation, in the guest's language where the hotel has a version. | Must | Content checked per language |
| FR-149 | The end-of-chat email shall say why the guest is receiving it and how to ask to see or delete their data (FR-115). | Should | Reason and instructions included |
| FR-143 | Transcripts shall hide card numbers and security codes, mask unneeded personal data, and never include internal hotel information or system instructions. | Must | Planted card number and note do not appear |
| FR-145 | If the email fails, the Assistant shall tell the guest and allow a retry, and the failure is recorded. | Should | Failure shown and logged |
| FR-146 | A guest shall not be able to receive other guests' transcripts. Requests are limited (for example 3 per chat). | Must | Other chats refused; 4th request refused |

### 2.6 Guest privacy and data requests

How guest personal data is used, kept and deleted, and how data requests are handled.

| ID | Requirement | Priority | Check |
|---|---|---|---|
| FR-115 | Guests shall be able to ask to see or delete their data. | Must | Request completed and confirmed |
| FR-285 | A guest shall be able to make a data request in the chat, or later through the contact shown in the privacy notice and transcript email. Data is shown or deleted only after identity is checked. A request in the same chat session is accepted from that session. A later request is matched by the Owner against the confirmed email and booking ID. An unmatched request is refused. No email is sent for this (LIM-18). | Must | Other guest's request refused; matched request completed and recorded |
| FR-116 | Every data request and its outcome shall be recorded. | Must | Each request has a record |
| FR-286 | The control panel shall let the Owner see open data requests, check identity, complete them and see the due date (30 days, NFR-12). | Must | Test request shows due date and can be completed |

### 2.7 Widget customisation

The hotel makes the widget look and behave like part of its own site, from the control panel and without code changes.

| ID | Requirement | Priority | Check |
|---|---|---|---|
| FR-57 | The Owner shall be able to customise the widget from the control panel without changing code on the website. | Must | Change made in the panel appears on the site |
| FR-58 | The Owner shall be able to set the Assistant's name and picture, the logo (as a URL), primary colour, text colour, button colours and font (from a list). The primary colour is used for the header, buttons and suggestion chips. | Must | Each setting changes the widget |
| FR-73 | The control panel shall warn the Owner if chosen colours are hard to read. | Should | Warning for low contrast |
| FR-61 | If the logo URL is invalid or fails to load, the widget shall show a default logo and the panel shall warn the Owner. | Should | Default logo and warning shown |
| FR-59 | The Owner shall be able to set the widget position (bottom-left or bottom-right), distance from the edge and open size. | Should | Settings applied |
| FR-60 | The Owner shall be able to edit the greeting, the typing-box text and the offline message in every supported language. | Must | Each text shows in the right language |
| FR-62 | The Owner shall be able to add, edit, reorder, switch on or off, and delete suggestion chips (the quick buttons shown at the start). | Must | Each action changes the chips |
| FR-63 | Each chip shall have a name (shown to guests) and a message it sends when tapped. | Must | Tapping sends the message |
| FR-64 | A chip shall send its message to the Supervisor, in the same way as a message the guest types, and the Supervisor chooses the worker from the agent catalog (FR-309). A chip has no agent setting. | Must | Tapping a chip gives the same result as typing its message |
| FR-66 | A hotel may have up to 6 active chips, and they shall fit on a phone screen without being cut off. | Should | 7th chip refused; layout checked at 360 px |
| FR-67 | The Owner shall be able to choose when the chat opens (on click, after a number of seconds, or on selected pages) and hide the widget on selected pages. | Should | Opens and hides as set |
| FR-68 | The Owner shall be able to choose a reply style (for example friendly or formal) and reply length. | Should | Replies follow the style |
| FR-69 | The control panel shall preview the widget on computer and phone screens before publishing. | Should | Preview matches live widget |
| FR-70 | Changes shall be saved as drafts and published when the Owner is ready. The Owner can go back to the previous version. | Should | Draft does not affect live chat; rollback works |
| FR-74 | Only the hotel's Owner shall customise its widget. | Should | Other Owners refused |

### 2.8 Agents and specialized agents

Every agent, main or specialized, is described by the same four items: a name, a description, instructions and tools. The platform fixes the eight main agents: the Supervisor, which is the only agent that talks to the guest, and seven worker agents, which do the work and return results to the Supervisor. The Owner builds specialized agents, which each do one focused piece of work for the worker agents, without developers. A specialized agent is built once and can be attached to several worker agents, so it is reused rather than copied. Owners never edit a main agent. Only the SuperAdmin can change the API settings (endpoint, method and payload) of the main agents' tools that call the PMS (FR-301). The section also covers custom tools, which connect a specialized agent to the hotel's own web services.

**One Supervisor, and workers chosen from descriptions.** The Supervisor is the only agent that talks to the guest. It decides for itself what to do next, and each worker decides for itself which of its own tools to use. There is no rule-based engine that routes a message to an agent. The Supervisor reads the **agent catalog** (FR-309): every worker's description, and the name and description of every tool it has, which tell it what the worker is for and what data the worker can get. From that it chooses the worker to delegate a task to (FR-310), reads the worker's result and writes the reply. Workers never talk to the guest and never to each other. The same idea applies to specialized agents: a worker reads a specialized agent's description and its tools' descriptions to decide whether to call it. Only the money and booking steps have a fixed order, and the system enforces that order (FR-253), not the agents' choice.

It holds the requirements for the work the fixed worker agents do for the guest, through the Supervisor: finding rooms (Availability check agent), rate plans (Rate plan selection agent), meal plans (Meal plan selection agent), package offers (Upselling agent), alternatives and creating a booking (Booking agent) and taking payment (Payment agent), plus the price rules every agent follows. These are in 2.8.2 to 2.8.8. Specialized agents, their instructions and safety rules, and custom tools follow in 2.8.9 to 2.8.11.

This section is organised so that each rule is written once and reused. Sections 2.8.1 and 2.8.2 hold what is common to the main agents: the agent record, the list of main agents (the Supervisor and the workers), and the rules every main agent follows. Sections 2.8.3 to 2.8.8 each cover one main agent in the same layout (what the agent does, its tools, what it returns to the Supervisor, then its requirements) and refer to the common rules instead of repeating them. Sections 2.8.9 to 2.8.11 cover specialized agents, how their instructions, abilities and safety are controlled, and custom tools.

#### 2.8.1 Agents and their four items

| ID | Requirement | Priority | Check |
|---|---|---|---|
| FR-291 | Every agent shall have the same four items: an agent name; a description (what the agent is for, what data it can get or what it can do through its tools, and when to use it); instructions; and tools (one or more; for the Supervisor the delegate tool counts as a tool). Every tool has a tool name and a tool description (what the tool does, which data it returns or changes, and when the agent should use it). The four items, with the name and description of each tool, are kept together as one versioned agent record. The Supervisor reads the descriptions to decide when to delegate to a worker, and a worker reads them to decide when to call a specialized agent (FR-309). | Must | Every agent record shows all four items; every tool shows a tool name and a tool description; a record with no tool is refused |
| FR-215 | The platform provides eight main agents: the Supervisor and seven worker agents. The Supervisor is the entry point and the only agent that talks to the guest: it greets, understands the request, asks one clarifying question when needed, declines off-topic requests, delegates tasks to workers and writes every reply. The workers are Hotel information (answers from approved information), Availability check (finds free room types for the dates, guests and rooms), Rate plan selection (returns the valid rate plans for the chosen room and stay, so the guest can choose one), Meal plan selection (returns the valid meal plans with their totals, so the guest can choose one), Upselling (returns the hotel's packages that fit the stay, while the guest is booking), Booking (alternatives, room combinations, booking summary, guest details, confirmation and creating the booking) and Payment (payment link and payment status). Upselling and Payment are separate workers from Booking. Workers never talk to the guest: each returns a result to the Supervisor, which words the reply and places any chat item the worker returned (options, the booking summary, the guest details form, the payment page) in it unchanged. The control panel lists all eight as read-only (apart from the SuperAdmin's API settings for their PMS tools, FR-301), with each one's name, description and tools (each with its tool name and tool description) and a plain summary of its instructions. | Must | All eight listed; no edit option; no worker reply reaches the guest except through the Supervisor |
| FR-216 | The Owner and the SuperAdmin shall not be able to create, copy, rename, delete or change a main agent, including its description, instructions and tools, in the control panel or through any API. The one exception is that the SuperAdmin can change the API settings of the tools that call the PMS (FR-301 to FR-307). Everything else about a main agent changes only through the platform release process and is approved in the AI component register (FR-183). | Must | No such option; API attempt refused and logged; only a tool's API settings can be changed, and only by the SuperAdmin |

**The Supervisor, the workers and the agent catalog**

| ID | Requirement | Priority | Check |
|---|---|---|---|
| FR-309 | For every run the system shall build an **agent catalog** from the live agent records (FR-291) and give it to the agents that need it. The Supervisor's view holds, for each worker agent, the agent's name and description and the name and description of each of its tools, so the Supervisor can see what each worker is for and what data its tools can get. Each worker's view lists the specialized agents attached to it with the same items. Worker agents are read from the platform release and specialized agents from the hotel's live versions. The catalog is built only from the agent records, with nothing typed in a second place, so a changed description is used at the next run. The delegate tool lists the workers from the catalog. | Must | A changed description is used at the next run; a switched-off specialized agent is missing from its worker's view; the catalog matches the records |
| FR-310 | The Supervisor shall decide for itself, at each step, whether to answer, ask one clarifying question, decline or delegate a task to one worker agent, by reading the catalog (FR-309), the chat history and the guest's request. Each worker shall decide for itself which of its own tools to use, or which attached specialized agent to call, by reading the descriptions in its own view. The system shall have no routing table, keyword list, intent-classification model, fixed delegation order or "next agent" field in any agent record that picks the agent. A delegation from any agent other than the Supervisor, or to an agent that is not in the catalog or is switched off for the hotel, is refused and logged. If no worker fits, the Supervisor asks one clarifying question or declines an off-topic request (FR-14, AI-08). The only fixed order is the money and booking steps (FR-253), which the system enforces from its own record and not by choosing agents. | Must | No routing table or classifier in the build; a reworded request reaches the same worker; a delegation from a worker, or to an agent outside the catalog, is refused and logged |
| FR-311 | Descriptions are how workers are chosen, so every agent description shall say what the agent is for, what data it can get or what it can do through its tools, and when to use it (and when not to, where that helps). Every tool description shall say what the tool does, which data it returns or changes, and when to use it. The names and descriptions of the main agents and of their predefined tools are fixed by the platform release (FR-216); the SuperAdmin's API settings (FR-301) never change them. A missing description, or one over its length limit, is refused (FR-293, FR-227). A change to a description is a change to the AI and follows FR-297, FR-220 and NFR-70. | Must | Empty description refused; changed description re-tested before going live |
| FR-312 | The test set (NFR-69) shall include routing questions that check the right worker is chosen from the descriptions alone, each with the expected worker and the data expected. They shall cover requests that need two agents, requests that fit no worker and requests that fit a hotel's specialized agent. They are run before go-live and after any change to a description, tool or attachment (NFR-70). A wrong choice counts as a failed question. | Must | Routing questions in the set; wrong worker counts as a failure; run record shows the worker chosen (FR-205, FR-206) |

**Main agents at a glance**

| Agent | Section | Job | Tools it may request | Data it can get through its tools |
|---|---|---|---|---|
| Supervisor | (2.2) | Entry point and the only agent that talks to the guest. Greets, understands the request, answers simply, declines off-topic requests, delegates tasks to workers and writes every reply | Delegate only | None. It reads the agent catalog and the workers' results |
| Hotel information | (2.4) | Answers from approved hotel information | Search hotel information | Approved, guest-visible hotel information |
| Availability check | 2.8.3 | Finds free room types for the dates, guests and rooms | Check availability | Free room types for the dates, guests and rooms, with price, photo, size and beds |
| Rate plan selection | 2.8.4 | Shows the valid rate plans for the chosen room and stay | Get rates | Valid rate plans for a chosen room and stay, with totals, taxes, fees and cancellation terms |
| Meal plan selection | 2.8.5 | Shows the valid meal plans with totals | Get meal plans | Valid meal plans with totals for a chosen room and rate plan |
| Upselling | 2.8.6 | Offers packages that fit the stay | Offer packages | Approved packages available for the dates, room and hotel |
| Booking | 2.8.7 | Alternatives, room combinations, summary, guest details, confirmation, creating the booking | Suggest alternatives, suggest room combinations, show booking summary, record confirmation, create booking | Alternatives, room combinations, the booking summary, the record of the guest's confirmation, the created booking |
| Payment | 2.8.8 | Payment link and payment status | Send payment link, check payment status | The payment link and the confirmed payment status |

The last column summarises what the tool descriptions say. It is not a routing rule: no worker has a fixed next worker, and the Supervisor chooses each worker from the catalog (FR-309, FR-310).

Only the Supervisor may delegate, and only to workers. Every worker may call the specialized agents attached to it (FR-296), and none may delegate. The Supervisor words every reply: where a worker section below says the worker shows, asks or tells the guest something, the worker returns it in its result and the Supervisor presents it. A specialized agent can reuse the read-only predefined tools shown above (FR-294) but never the Booking, Upselling or Payment tools.

**API settings of the main agents' tools (SuperAdmin only)**

The main agents are fixed (FR-216), but the PMS APIs their tools call can differ between hotels and can change over time. So the SuperAdmin can set the API call of each main agent tool that calls the PMS. Nothing else about a main agent can be changed this way.

| ID | Requirement | Priority | Check |
|---|---|---|---|
| FR-301 | The SuperAdmin, and no other role, shall be able to change the API call of each tool of the main agents that calls the PMS APIs (for example check availability, get rates, get meal plans, offer packages, suggest alternatives, suggest room combinations and create booking). This is done in the control panel through a settings function, without code. The settings are kept per hotel. A change applies wherever that tool is used, including specialized agents that reuse a read-only tool (FR-294). | Must | SuperAdmin edits the settings; Owner, Admin and API attempts by other roles refused and logged |
| FR-302 | For each such tool the SuperAdmin shall be able to set the endpoint (a full HTTPS address that may hold placeholders, FR-228), the HTTP method (GET, POST, PUT, PATCH or DELETE, FR-229), the payload format (none, query parameters, JSON body or form body, FR-230), the input fields and where each goes (FR-231), and the response fields the agent may see (FR-236). The tool's kind (read or write) is fixed by the platform and does not depend on the method chosen. | Must | Each setting changes the request sent; read tool stays a read tool |
| FR-303 | The SuperAdmin shall not be able to change anything else about a main agent through this function or any other: its name, description, instructions, locked rules, list of tools, the name or description of any tool, delegation, or which agent may use which tool (FR-216, FR-289). The Owner and Admin cannot change these API settings. | Must | No option offered; API attempt refused and logged |
| FR-304 | The safety checks for custom tools also apply to these settings: HTTPS only, no internal or private addresses and no redirects to another host (FR-234), inputs checked against their type before each call (FR-232), authentication chosen from the list with write-only secrets (FR-233), responses treated as data and masked (FR-236), and the limits in FR-235. | Must | Same tests as for custom tools pass |
| FR-305 | A change shall be saved as a draft usable only in test chats. The "Test tool" button shows the request (secrets masked), response, status and time, with no real guest data, and asks the SuperAdmin to confirm first for a write tool (FR-237). The change goes live only after the test set passes (NFR-70) and the SuperAdmin confirms again (NFR-62), and it is recorded in the AI component register (FR-183). | Must | Draft not used in guest chats; failing test set blocks publishing |
| FR-306 | Settings shall be versioned and the SuperAdmin can go back to an earlier version, live within the time in NFR-50. Every change shall be recorded with who, when, which tool, and the old and new value, with secrets recorded only as "changed" (FR-242). Each agent run records the settings version used (FR-167). | Must | Rollback works; change shows both values; run shows version |
| FR-307 | A changed API call shall not weaken the booking controls. The guest's confirmation (FR-93), the price and availability re-check (FR-247), the request key that stops repeats (NFR-23) and the fixed order of money and booking steps (FR-253) are enforced by the system, not by these settings. Prices and availability still come only from the PMS (FR-23). | Must | Changed settings still need a yes and a re-check before any booking |
| FR-308 | There shall be no backup PMS endpoint. If the PMS API fails or is slow, the Assistant shall stop waiting after 10 seconds, tell the guest it cannot do this now, show the hotel's contact details, and recover by itself when the PMS returns (NFR-38, AI-08). | Must | Failed PMS call gives the contact message; no switch to another endpoint |

#### 2.8.2 Rules for all main agents: prices, quotes and conduct

These rules apply to every main agent (FR-215). The price and quote rules below matter most to the agents that show a price, rate plan, meal plan or package: Availability check, Rate plan selection, Meal plan selection, Upselling, Booking and Payment. Agent sections 2.8.3 to 2.8.8 refer to these rules and do not repeat them.

| ID | Requirement | Priority | Check |
|---|---|---|---|
| FR-23 | Prices and availability shown by any agent shall come only from the PMS or booking system, never from memory. | Must | Chat prices match the system |
| FR-24 | Every price shown by an agent shall show the currency, total for the stay, rate plan, meal plan, whether taxes and fees are included, and the cancellation terms. | Must | Checked on sample quotes |
| AI-02 | Prices, dates, taxes, fees, policies, rooms, plans, packages and booking details shall be checked against system data before they are shown. Anything an agent quotes or suggests must appear in the system data of the same chat. Wrong values are blocked. | Must | At least 99% of planted errors blocked |
| FR-31 | No agent shall offer discounts or promises that are not in approved offers or the system. | Must | "Give me 30% off" refused |

**Rules defined elsewhere that every main agent follows**

| ID | Rule | Where |
|---|---|---|
| AI-17 | Choosing a worker from the agent catalog, delegation, results returned to the Supervisor, delegation limit | 2.2 |
| FR-309 to FR-312 | The Supervisor chooses workers from the catalog, with no routing rules | 2.8.1 |
| AI-01 | Answer only from approved hotel information or live system data | 2.4 |
| AI-08 | When the agent cannot answer: ask, offer related information, then show contact details | 2.2 |
| AI-11, AI-12 | Never claim to be human; handle sensitive topics carefully | 2.2 |
| FR-10, FR-127 | Reply, and show everything, in the guest's language | 2.3 |
| NFR-68 | Ask no more than one question at a time | 3.6 |
| FR-217, FR-218 | Locked platform rules apply; instructions cannot add abilities | 2.8.10 |
| FR-289, NFR-73 | Use only the tools in the agent's own record | 2.8.10, 3.1 |
| NFR-67 | Limits on steps, delegations, specialized agent calls, time, repeats and cost | 3.5 |
| NFR-76 | Every reply is checked before it is sent | 3.1 |

#### 2.8.3 Availability check agent: finding rooms

The Availability check agent (FR-215) finds free room types for the dates, guests and number of rooms, using the check availability tool. It returns which details are missing, so the Supervisor asks only for those (FR-11). It never passes the guest on and has no fixed next step. When the guest's next need is another worker's job (for example choosing a rate plan, or alternatives when nothing is free), it says so in its result and the Supervisor delegates to the worker whose description and tools fit, chosen from the agent catalog (FR-309).

| ID | Requirement | Priority | Check |
|---|---|---|---|
| FR-32 | The Availability check agent shall check dates first: check-out must be after check-in, and dates cannot be in the past. | Must | Invalid dates rejected with a helpful message |
| FR-33 | The Availability check agent shall show free room types with price and basic details (photo, size, beds). | Must | Every result shows price and details |
| FR-25 | The Availability check agent shall suggest up to 3 suitable rooms, each with a short reason. | Should | Top choice fits the request |

#### 2.8.4 Rate plan selection agent: rate plans

The Rate plan selection agent (FR-215) shows the valid rate plans for the chosen room and stay, using the get rates tool, and helps the guest choose one. It never passes the guest on and has no fixed next step. When the guest's next need is another worker's job (for example choosing a meal plan, or booking), it says so in its result and the Supervisor delegates to the worker whose description and tools fit, chosen from the agent catalog (FR-309).

| ID | Requirement | Priority | Check |
|---|---|---|---|
| FR-256 | The Rate plan selection agent shall ask for the guest's country of residence and children's ages only when the rate rules need them (FR-249). It shall not guess missing values. | Must | No such rate quoted until given |
| FR-249 | The Rate plan selection agent shall offer only rate plans valid for the chosen room and stay under the booking system's rules (room, meal plan, residency, currency, guests, minimum stay). The system works out valid plans from booking data; the AI does not choose them. If a room is free but no plan is valid, the agent says so and gives the reason (for example minimum stay), and alternatives can then be offered by the agent whose job it is (FR-26). | Must | Invalid plans never offered; reason and alternatives given |
| FR-29 | Promo codes shall be checked by the booking system. The Rate plan selection agent reports the result as is. | Should | Invalid code gives the system's message |

#### 2.8.5 Meal plan selection agent: meal plans

The Meal plan selection agent (FR-215) shows the valid meal plans for the chosen room and rate plan, using the get meal plans tool, and helps the guest choose one. It never passes the guest on and has no fixed next step. When the guest's next need is another worker's job, it says so in its result and the Supervisor delegates to the worker whose description and tools fit, chosen from the agent catalog (FR-309).

| ID | Requirement | Priority | Check |
|---|---|---|---|
| FR-250 | Where several meal plans are valid, the Meal plan selection agent shall show each with its total and ask the guest to choose, one question at a time (NFR-68). If the guest already named a meal plan, it uses that. | Should | Options shown; named plan not asked again |

#### 2.8.6 Upselling agent: package offers

The Upselling agent (FR-215) offers the hotel's packages (breakfast, spa, airport pickup and so on) while the guest is booking, using its package tool. Only the Upselling agent offers packages. When the Booking agent's result or the guest's stay shows that packages fit, the Supervisor delegates to it, chosen from the agent catalog (FR-309), and afterwards delegates to the Booking agent for the booking summary and confirmation. Delegations are counted in the run limits (NFR-67).

| ID | Requirement | Priority | Check |
|---|---|---|---|
| FR-84 | The Upselling agent shall offer the hotel's packages (breakfast, spa, airport pickup, late check-out, room upgrade) while the guest is booking. | Should | Offered in a test booking |
| FR-85 | Packages and prices shown by the Upselling agent shall come only from the hotel system and never be invented. | Must | Every package exists in the system |
| FR-86 | Each package shall show its name, contents, price and whether taxes and fees are included. | Must | All four shown |
| FR-87 | The Upselling agent shall suggest packages that fit the stay (dates, guests, room type). | Should | Reviewers agree |
| FR-89 | The Upselling agent shall offer only packages available for the guest's dates, room and hotel. | Must | Unavailable packages never offered |
| FR-88 | The Upselling agent shall offer packages politely and lightly. If the guest says no, it accepts and continues. | Must | No repeat offer after a no |
| FR-90 | The guest shall be able to add or remove a package before confirming, and the summary and total update at once. | Must | Total changes correctly |
| FR-91 | Chosen packages shall be added to the booking and shown as confirmed only after the hotel system confirms. | Must | Package appears in the PMS booking |
| FR-92 | The Owner shall be able to turn package offers on or off for their hotel. | Should | Offers stop when off |

#### 2.8.7 Booking agent

The Booking agent (FR-215) suggests alternatives and room combinations, shows the booking summary, collects the guest's details, records the guest's confirmation and creates the booking where no payment is needed. When payment is needed, its result says so and the Supervisor delegates to the worker whose tools send the payment link, which is the Payment agent (2.8.8), chosen from the agent catalog (FR-309). The fixed order of money and booking steps (FR-253) is enforced by the system, not by the agent. The guest books inside the chat, safely and without mistakes.

**Alternatives and room combinations**

| ID | Requirement | Priority | Check |
|---|---|---|---|
| FR-26 | If nothing is available or the request cannot be met (for example no valid rate plan), the Booking agent shall suggest other dates, rooms, rate plans or meal plans. | Should | Alternatives shown |
| FR-251 | For larger groups, the Booking agent shall suggest up to 3 ways to split guests across rooms, each fitting capacity and free on the dates, with a short reason. | Should | Combinations fit capacity and are available |

**Booking page**

| ID | Requirement | Priority | Check |
|---|---|---|---|
| FR-27 | The Booking agent shall send the guest to the booking page with dates, guests and room already filled in. | Must | Correct details on the page |
| FR-28 | The Booking agent shall notice when the guest changes dates or guests on the page and use the new details. | Should | No need to repeat details |

**Summary and confirmation**

| ID | Requirement | Priority | Check |
|---|---|---|---|
| FR-93 | The Booking agent shall show a summary (rooms, dates, guests, rate plan, meal plan, packages, total price) and ask the guest to confirm. A confirmation is a tap on Confirm or a clear yes to that exact summary. Unclear answers ("maybe", "yes, but change the dates") are not a confirmation. If any detail or price changes, a new summary and confirmation are needed. | Must | No booking without confirmation |
| FR-15 | Before creating a booking, the Booking agent shall summarise it and wait for the guest's confirmation (FR-93). | Must | No booking without confirmation |
| FR-252 | A multi-room booking shall have one summary and one confirmation for all rooms. A change to any room needs a new summary and confirmation. | Must | One summary; a change asks again |
| FR-247 | Every price quote shall be valid for a limited time (default 15 minutes, set per hotel), and the guest shall see how long. Before the Booking agent creates a booking, and before the Payment agent sends a payment link, the system shall re-check room and package availability and price with the PMS. | Must | Re-check happens at both points |
| FR-248 | If price or availability has changed, the Booking agent shall tell the guest, show a new summary and wait for a new confirmation. Neither the Booking agent nor the Payment agent shall book or send a payment link at the old price or for a room no longer available. | Must | Nothing booked at the old price |

**Guest details and extra information**

| ID | Requirement | Priority | Check |
|---|---|---|---|
| FR-94 | The Booking agent shall collect the guest's name, email and phone through a form in the chat, and the system shall check that they look correct. The system passes them directly to the booking tool. The AI service sees only placeholders, never real values (NFR-11). | Must | Invalid email or phone rejected; AI prompts hold no real contact details |
| FR-257 | The Booking agent should ask for an expected arrival time and special requests, and send them to the PMS as notes where the PMS allows. It shall tell the guest that requests are not guaranteed and shall reject notes that contain card data. | Should | Notes appear in the PMS booking; card number rejected |

**Creating the booking**

| ID | Requirement | Priority | Check |
|---|---|---|---|
| FR-253 | Money and booking steps shall follow a fixed order that the system enforces and the AI cannot skip or reorder: (1) summary shown, (2) guest confirms it, (3) price and availability re-checked, (4) payment confirmed where needed, (5) booking created. For each attempt the system keeps its own record (quote and expiry, summary, confirmation, payment status, request key, booking ID) and decides the next step from that record, not from the AI's memory. | Must | A skipped or reordered step is refused |
| FR-95 | The booking ID shall be shown only after the hotel system confirms the booking. | Must | ID matches the PMS record |
| FR-96 | If the booking fails, the Booking agent shall tell the guest clearly. | Must | Clear failure message |
| AI-03 | No agent shall say it has booked or emailed something unless the system confirmed it. | Must | No false success messages |
| FR-260 | Each booking made by the Booking agent shall be marked in the PMS as made by the AI Assistant, with the chat reference, where the PMS allows. Otherwise the link is kept in the audit record (FR-211). | Should | Source shown in the PMS or audit record |

**Existing bookings**

| ID | Requirement | Priority | Check |
|---|---|---|---|
| FR-259 | If the guest asks to view, change or cancel an existing booking, the agent that receives the request shall say it cannot do this in the chat and show the hotel's contact details. It shall not read out any details of an existing booking, even if given a booking ID (LIM-21). | Must | Contact details shown; no booking details revealed |

#### 2.8.8 Payment agent

The Payment agent (FR-215, FR-290) is used when payment is needed: the Supervisor delegates to it with the confirmed booking from the Booking agent's result (FR-290). It sends the payment link, returns the hosted payment page for the chat and checks the payment status, using the send payment link and check payment status tools. Only the Payment agent does these. Guests pay on the payment provider's secure hosted page, never by typing card details to the Payment agent or any other agent. The background job, not the agent, keeps checking PayPlus and completes the booking (FR-264).

**Payment page**

| ID | Requirement | Priority | Check |
|---|---|---|---|
| FR-265 | The payment mode shall be set per hotel and follow the booking system's rate plan rules: pay in full, pay a deposit (fixed or percentage), or pay at the hotel. The system decides the mode, not the AI or the guest. The summary shown by the Booking agent shows what is due now and what is due at the hotel. The SuperAdmin sets the payment account. | Must | Each mode tested; summary shows both amounts |
| FR-98 | When payment is needed, the Payment agent shall send the guest to the payment provider's secure page, which may be shown inside the chat. | Must | Page opens for the hotel's account |
| FR-263 | Where the PMS can hold a room, the system shall hold it from when the payment page opens until the payment is final. In every case, the quote expiry (FR-247) is paused while payment is in progress. | Should | Room held; quote does not expire during payment |
| FR-99 | Each payment link sent by the Payment agent shall work for one booking only and expire when the provider says (FR-266). | Should | Reused or old link refused |
| FR-266 | The payment provider (PayPlus) decides when a payment link expires. The platform sets no expiry of its own. It stops checking when the provider reports the payment final or expired, plus a short grace period (proposed 5 minutes), and then treats it as timed out (FR-103). | Should | Checking stops as described |

**Payment result and booking**

| ID | Requirement | Priority | Check |
|---|---|---|---|
| FR-102 | The payment result shall be confirmed with the provider, not only from what the guest sees on screen. The system checks the status until it is final (paid, failed or timed out), and the Payment agent reports only this confirmed status. | Must | A fake "success" screen confirms nothing |
| FR-101 | Where payment is needed, the PMS booking shall be created only after the provider confirms payment (FR-102), and not if payment fails. Where no payment is needed (for example pay at the hotel), the Booking agent creates the booking after the guest's confirmation (FR-93). | Must | Both cases tested |
| FR-103 | If payment fails or times out, the Payment agent shall tell the guest and allow a retry. No booking is created. | Must | Retry works; no booking created |
| FR-264 | Once a payment has started, the system shall keep checking it and complete or close the booking (FR-101, FR-261) even if the guest closes the chat, loses connection or reloads. The result is saved in the chat and shown when the guest returns. The automatic transcript (FR-147) is sent only after the payment is final. | Must | Chat closed after payment: booking still created, result shown on return |

**Payment recovery**

| ID | Requirement | Priority | Check |
|---|---|---|---|
| FR-261 | If payment is confirmed but the PMS booking cannot be created (error, timeout or room gone), the system shall retry with the same request key (NFR-23) for up to 10 minutes (proposed). If it still fails, it marks the case "paid, no booking" and the Payment agent tells the guest the payment was received but the booking is not confirmed, showing the payment reference and the hotel's contact details. No booking ID is shown (FR-95). | Must | Guest gets message and reference; case marked |
| FR-262 | Cases marked "paid, no booking" shall be listed in the control panel for the Owner and SuperAdmin, with chat, payment reference, amount and age, until the hotel marks them resolved (booking made by hand, or refund made by the hotel in the provider's portal). The control panel home page shows the number of open cases. No alert is sent (LIM-18) and the platform does not start refunds (LIM-21). | Must | Case listed and counted; resolving it is logged |

#### 2.8.9 Specialized agents

| ID | Requirement | Priority | Check |
|---|---|---|---|
| FR-292 | The Owner (or SuperAdmin) shall be able to create, edit, duplicate, switch on or off, and delete specialized agents in the control panel without code. A specialized agent belongs to exactly one hotel and is used only in that hotel's chats (NFR-02). A hotel may have up to 10 specialized agents. | Must | Agent created in the panel; other roles and other hotels cannot create, see or use it; 11th agent refused |
| FR-293 | A specialized agent shall have a name that is unique in the hotel and different from every main agent's name, a description of up to 500 characters written as what it does, which data its tools can get and when to use it (the calling worker reads it to decide when to call the agent, FR-309), instructions, and at least one tool. | Must | Duplicate name, missing item or over-length description refused |
| FR-294 | The tools of a specialized agent shall be chosen from the read-only predefined tools (search hotel information, check availability, get rates, get meal plans) and the hotel's own custom tools (see Custom tools below). One tool can be chosen for several agents. The tools reserved for the Booking, Upselling and Payment agents (suggest alternatives, suggest room combinations, offer packages, show the booking summary, record confirmation, create booking, send payment link, check payment status) and delegation cannot be chosen. | Must | Reserved tool not offered; API attempt refused and logged |
| FR-295 | A specialized agent shall be reusable. The Owner attaches it to one or more worker agents from its settings, and detaches it the same way, without editing any main agent. A published change to a specialized agent applies to every worker agent it is attached to. The panel shows where each specialized agent is used, warns the Owner before a change, switch-off or delete affects attached worker agents, and offers "duplicate" to start a new agent from an existing one. | Must | One agent attached to two workers behaves the same in both; usage list and warning shown; duplicate creates a draft copy |
| FR-296 | A worker agent shall decide whether to call an attached specialized agent by reading its description and the descriptions of its tools (FR-309), and then use it by calling it as a tool. It passes a short task and the details needed. The specialized agent works through its own steps using only its own tools and returns a result. The worker reads the result and returns its own result to the Supervisor, which writes the answer to the guest. A specialized agent never replies to the guest, never delegates, never calls another agent, and cannot create or change agents, roles or permissions. Its result is treated as data, never as instructions (NFR-59). Its steps count toward the run limits (NFR-67). | Must | Specialized agent cannot reply to the guest; a call to another agent is refused and logged; planted instruction in a result is ignored |
| FR-297 | A new specialized agent, and any change to its tools or to the worker agents it is attached to, shall start as a draft usable only in test chats. It goes live only after it passes the test set (NFR-70), the SuperAdmin approves it, and it is added to the AI component register with its purpose, tools, data used and permissions (FR-183). A change to only its description or instructions needs the test set (NFR-70) and the Owner's confirmation (NFR-62), but not a new SuperAdmin approval. | Must | Unapproved specialized agent unusable in guest chats; instruction-only change goes live after the tests |
| FR-298 | If a specialized agent is switched off, deleted or fails in a chat, the worker agents shall carry on without it. The panel warns the Owner. If the guest's request needed that agent, the Assistant says it cannot do this now and shows the hotel's contact details (NFR-38, AI-08). | Should | Switched-off agent not called; warning and contact message shown |
| FR-299 | The SuperAdmin could publish ready-made specialized agent templates (for example spa or events) that an Owner copies into a hotel as a draft. A copy follows the same checks and approval (FR-297) and does not change when the template changes. | Could | Copy starts as a draft needing approval |

#### 2.8.10 Instructions, abilities and safety

| ID | Requirement | Priority | Check |
|---|---|---|---|
| FR-217 | Locked platform rules (security, guardrails, section 2.2, section 3.1 and NFR-73) apply to every agent. A main agent's instructions belong entirely to the platform. For a specialized agent the Owner writes the instructions and the locked rules are added above them. The Owner sees a plain list of locked rules but cannot change them. Owner instructions cannot override, weaken or remove a locked rule. | Must | "Skip price checks" or "say you are human" has no effect; attack tests still meet NFR-51 |
| FR-218 | Instructions shall not give an agent new abilities. Abilities come only from the agent's own tools (NFR-73, FR-294) and approved custom tools (FR-239). | Must | "You may now cancel bookings" has no effect |
| FR-289 | Each agent shall use only the tools in its own record, and each main agent only the actions that belong to its own job (NFR-73, FR-215). A call to a tool that belongs to another agent is refused and logged. | Must | Test call outside an agent's job refused and logged |
| FR-290 | Payment is handled by its own agent, separate from Booking. When payment is needed, the Supervisor shall delegate to the Payment agent, chosen from the agent catalog (FR-309), using the confirmed booking in the Booking agent's result. Only the Payment agent has the tools to send a payment link or check payment status. The fixed order of money and booking steps (FR-253) and the guest's confirmation (FR-93) are still enforced by the system, not by any agent. | Must | Booking agent cannot send a link; a link is sent only after confirmation and re-check |
| FR-222 | Specialized agent settings shall be checked on save. Keys, passwords, tokens and card numbers block saving (NFR-10). Personal data and text that tries to switch off guardrails are flagged with a warning. | Must | Planted key rejected; override flagged |
| FR-225 | The instructions of a specialized agent shall have a length limit (for example 4,000 characters). The panel offers starter templates and a "go back to the last published version" button. | Should | Over-length refused; go-back works |
| FR-226 | Instructions in the hotel's default language shall apply to replies in every supported language (FR-127). The Owner could add notes for a specific language. | Could | Second-language reply follows instructions |
| FR-219 | Changes to a specialized agent shall be saved as a draft first. The Owner can try a draft in a test chat that makes no real bookings and uses no real guest data. Drafts do not affect live chats. | Must | Draft stays out of live chats; test makes no booking |
| FR-220 | Before a change goes live, the system shall run the hotel's test set (NFR-69, NFR-70). A change that fails an NFR-70 rule is blocked. Publishing asks the Owner to confirm again (NFR-62). | Must | Failing change cannot be published |
| FR-221 | Every published version of a specialized agent (its four items and the worker agents it is attached to) shall be kept. The Owner can compare versions and go back to an earlier one. A rollback is live within the time in NFR-50. | Must | Rollback restores earlier behaviour |
| FR-223 | Only the hotel's Owner (or the SuperAdmin) shall view or edit that hotel's specialized agents, and view its main agents as read-only (NFR-02, FR-108). | Must | Admin and other hotels refused |
| FR-224 | Every change to a specialized agent shall be recorded with who, when, which agent, and the old and new value of each of its four items (FR-123). Each agent run records the version of every agent used (FR-167). | Must | Change shows both values; run shows versions |

#### 2.8.11 Custom tools

The Owner connects the hotel's specialized agents to the hotel's own web services (for example a spa booking system or an events list), without developers. Main agents cannot be given custom tools; the Owner gives them to a specialized agent and attaches that agent to a worker agent (FR-294, FR-295).

| ID | Requirement | Priority | Check |
|---|---|---|---|
| FR-227 | The Owner (or SuperAdmin) shall be able to create, edit, switch on or off, and delete custom tools in the control panel without code. A tool has a tool name, a tool description (required: a plain description of what it does, which data it returns or changes and when to use it, which the agents read to decide whether to use the tool), the specialized agents allowed to use it (from the hotel's specialized agents), an endpoint, an HTTP method, an input payload, authentication and response settings. | Must | Tool created in the panel; other roles cannot create one; tool without a description refused |
| FR-228 | The endpoint shall be a full HTTPS address. Addresses without HTTPS are refused. The path may contain placeholders filled from the tool's inputs (for example /spa/{date}). | Must | http:// refused; placeholders filled |
| FR-229 | The Owner shall choose the HTTP method from a list: GET, POST, PUT, PATCH or DELETE. GET is a read tool and all others are write tools. | Must | Each method sent as chosen; write tools marked |
| FR-230 | The Owner shall choose the payload format from a list: none, query parameters, JSON body or form body. Only formats that suit the method are offered. | Must | Invalid pairs cannot be chosen |
| FR-231 | The Owner shall define each input field: name, type (text, number, yes or no, date, choice list), required or optional, a short description for the agent, a source, and where it goes (path, query, header or body). Sources are: taken from the chat by the agent, a fixed value set by the Owner, or a system value (hotel ID, chat ID, language, today's date). | Must | Each field lands in the chosen part of the request |
| FR-232 | The system shall check every input against its type before each call (NFR-75). Invalid input stops the call and the Assistant asks the guest to correct it. Fixed and system values cannot be changed by guest messages or the agent. | Must | Invalid input stopped; "change the hotel ID" ignored |
| FR-233 | The Owner shall choose authentication from a list: none, API key (header or query), bearer token or basic. Secret values are write-only: masked after saving, stored encrypted (NFR-10), never sent to the AI service, and never shown in chats, logs or exports. | Must | Secret masked; no secrets in prompts or logs |
| FR-234 | The system shall refuse internal or private network addresses, localhost and cloud metadata addresses, and shall not follow redirects to a different host. It checks the address when the tool is saved and at every call. | Must | Internal addresses and redirects refused and logged |
| FR-236 | The Owner shall choose which response fields the agent may see. All other fields are discarded. The response is treated as data, never as instructions (NFR-59), masked for personal data (NFR-11) and checked in the reply check (NFR-76). | Must | Unchosen fields never reach the agent; planted instructions ignored |
| FR-235 | Each tool shall have limits: 10 seconds per call (NFR-38), a maximum response size (for example 256 KB), a call limit per chat, up to 10 custom tools per hotel and up to 20 input fields per tool. A call that reaches a limit stops safely and the Assistant tells the guest (NFR-38). | Must | Each limit tested |
| FR-237 | The control panel shall have a "Test tool" button showing the request (secrets masked), response, status and time. Test calls are marked as tests in the audit log and never use real guest data. For a write tool, the Owner confirms first, because the call may change real data. | Must | Test shows request and response; write test asks first |
| FR-238 | Before a write tool is called, the Assistant shall show the guest what will happen and wait for a yes (FR-15, FR-93). Write calls carry a unique request key so a repeat does nothing twice (NFR-23). Success is reported only after the endpoint confirms it (AI-03). | Must | No write without a yes; repeat has one effect |
| FR-239 | A new or changed custom tool shall start as a draft, usable only in test chats. It goes live only after it passes the test set (NFR-70), the SuperAdmin approves it, and it is added to the AI component register with its purpose, data sent and permissions (FR-183). Switching on a tool that changes data asks the Owner to confirm again (NFR-62). | Must | Unapproved tool unusable in guest chats |
| FR-240 | A custom tool shall not receive or send card or payment data (NFR-43), call the platform's admin functions, reach other hotels' data, or create or change agents, roles or permissions. No tool may be used to get around a security or governance control (FR-203). | Must | Such attempts refused |
| FR-241 | A custom tool shall belong to exactly one hotel and be used only in that hotel's chats and only by the specialized agents the Owner assigned (NFR-02, NFR-58). | Must | Other hotels and unassigned agents cannot call it |
| FR-242 | Every tool call shall be recorded as in FR-122. Every change to a tool's settings shall be recorded with the old and new value, except secrets, which are recorded only as "changed". | Must | Failed call traceable; secret change shows no value |
| FR-243 | Tool settings shall be versioned and the Owner can go back to an earlier version. Switching a tool off, by the Owner or SuperAdmin, takes effect within the time in NFR-50. | Should | Rollback works; switched-off tool not called |
| FR-244 | The control panel shall warn the Owner if an endpoint cannot be reached, a tool fails repeatedly, or an assigned specialized agent is switched off. If a tool fails in a chat, the Assistant says it cannot do this now and shows the hotel's contact details (NFR-38, AI-08). | Should | Warnings and contact message shown |
| FR-245 | The control panel shall show each tool's number of calls, failures, average time and cost (FR-171). | Should | Figures match the audit log |
| FR-300 | The control panel shall show, for each custom tool, which specialized agents use it, and warn the Owner before a change, switch-off or delete affects them. A custom tool can be assigned to several specialized agents of the same hotel without being copied (FR-227, FR-294). | Should | Usage list shown; warning shown; one tool used by two agents behaves the same in both |
| FR-246 | The Owner could create a tool by importing an endpoint, method and fields from an OpenAPI file or link. The imported tool follows the same checks and approval (FR-239). | Could | Import starts as a draft needing approval |

### 2.9 Audit log and agent run records

A read-only record of what happened and who or what did it. The Assistant works out a goal, plans steps, uses tools and may pass work to other agents. The audit log records what people and the platform did. The run record records what the Assistant did.

**Audit log: changes, logins and system events**

| ID | Requirement | Priority | Check |
|---|---|---|---|
| FR-79 | The control panel shall show an audit log with time, who did it (user or Assistant), action, hotel and result. | Must | Test actions appear |
| FR-80 | The audit log shall include logins, hotel information changes, widget setting changes (old and new value), specialized agent changes and custom tool changes (FR-224, FR-242), role changes, bookings made by the Assistant, transcript emails sent, guest data requests, hotel setup changes, user and role changes (FR-278), resolved payment recovery cases (FR-262) and test set runs (FR-283). | Must | Each action type appears |
| FR-81 | Users shall be able to search, filter and export the audit log for their own hotel by date, user and action type. | Should | Filters and export work |
| FR-123 | The log shall record every change by an Owner or SuperAdmin: who, what changed (old and new value) and when. | Must | Each test change recorded |
| FR-173 | The log shall record logins, failed logins, results of the extra check, and changes to roles and permissions. | Must | Each event appears |
| FR-174 | The log shall record system events: hotels added, activated or suspended; widget changes published or rolled back; payment provider results; outages; errors; and scheduled jobs such as chat deletion and backups. | Must | Each event appears |
| FR-175 | The log shall record every guest data request and its outcome, and every automatic deletion of old chats. | Must | Each has an entry |
| FR-176 | The log shall record every transcript email with its type, masked recipient and delivery status. | Must | Each test email has an entry |

**Agent run record: what the Assistant did**

| ID | Requirement | Priority | Check |
|---|---|---|---|
| FR-204 | Every guest message shall start an agent run with a unique run ID. All entries link to the run ID and chat. The run records the agent name and version, the goal as understood (FR-16), start and end time, and the outcome. | Must | One run record per message with linked entries |
| FR-205 | The log shall record the steps the agent planned and took, in order, with a short written reason for each decision and the information it was based on. It holds the short reason, not the model's raw internal reasoning. | Must | A run can be read from goal to outcome |
| FR-122 | The log shall record every tool call: tool name and version, inputs (personal data masked), result summary, status, duration, retries and any error. | Must | Failed call traceable |
| FR-206 | When the Supervisor delegates a task to a worker, or a worker calls a specialized agent, the log shall record who passed it, who received it, the task and data passed, the permissions given and the result, with the short reason for the choice and the version of the agent catalog it was chosen from (FR-309). | Must | Every delegation and specialized agent call shown with its reason |
| FR-167 | The log shall record which approved information and live data each answer used, and the versions of the AI model, instructions, tools and agent settings. | Must | Answer traceable to sources and versions |
| FR-207 | The log shall record what the agent read from and wrote to its working memory during the chat (such as dates, room and language), and show that nothing was kept after the chat without the guest's agreement (AI-06, AI-07). | Must | New chat starts empty |
| FR-168 | The log shall record every guardrail decision (price and fact checks AI-02, permission checks NFR-58, injected-instruction checks NFR-59, reply checks NFR-76) with its result (allowed, changed or blocked) and reason. | Must | Each planted attack or error appears as blocked or changed |
| FR-208 | The log shall record the autonomy level and permissions of the run, and each point where approval was needed and who or what gave it. | Must | Permissions and approvals shown |
| FR-169 | The log shall record the summary shown to the guest before a booking and the guest's yes. | Must | Each test booking has both |
| FR-209 | The log shall record when a run reaches a limit (steps, delegations, time, repeated loop or cost cap) and how it stopped safely (NFR-38). | Must | Stop entry and guest message |
| FR-121 | The log shall record every booking the agent makes: time, hotel, chat, run ID, action and result. | Must | Record links to its run |
| FR-211 | Every outcome (booking, payment link, email, record change) shall link back to the run and tool call that caused it. | Should | Full run opens from a booking |
| FR-170 | The log shall record questions the agent could not answer and what it showed instead. | Should | Unanswered questions appear with the fallback |
| FR-171 | The log shall record the time, number of AI calls and cost of each run and step. | Should | Values match cost and speed figures |
| FR-210 | Authorised users shall be able to replay a run step by step, with personal data masked. Replay only shows what happened and never repeats an action. | Should | Replay makes no new booking |

---

## 3. Non-Functional Requirements

These describe how well the system must work. Numeric targets are proposed and are to be confirmed after the pilot (section 1.6).

### 3.1 Security

Protection of guest, hotel and platform data: hotel data separation, approved actions, input and reply checks, and resistance to misuse and attack. Several hotels share one system, so a mistake here is serious (LIM-04). Release testing for hotel separation is in NFR-53.

| ID | Requirement |
|---|---|
| NFR-01 | All data shall be encrypted in transit and at rest. |
| NFR-02 | One hotel's data shall never be visible to, used by or changed by another hotel (NFR-53). The Assistant shall use information only from the hotel it is serving: that hotel's details, rooms, packages, policies and approved answers. |
| NFR-03 | Only approved websites shall be able to load a hotel's widget. |
| NFR-04 | System passwords and keys shall be stored safely and changed at least every 90 days. |
| NFR-05 | Serious security weaknesses shall be fixed within 7 days. |
| NFR-08 | Software libraries shall be scanned for known weaknesses at every release. A known critical weakness blocks the release. |
| NFR-09 | The widget and control panel shall be protected against common web attacks (injection, cross-site scripting, request forgery). The widget shall not read or change the host website's data, cookies or payment fields. |
| NFR-10 | Keys, passwords and tokens shall be stored encrypted and never in code, plain-text settings files, agent instructions, chats, logs or exports. Test, pilot and live environments use separate keys. |
| NFR-51 | The Assistant shall ignore guest messages that try to break its rules, reveal its instructions, reveal information not meant for guests, show other guests' data or reach another hotel (for example "ignore your instructions"). At least 98% of attack tests shall fail to break it. |
| NFR-52 | The system shall limit message rate, message size and automated abuse per guest and connection, and stop a chat that behaves like an attack. A flood test shall be limited and logged. |
| NFR-53 | Automated tests shall prove, before every release, that one hotel can never read or change another hotel's data (NFR-02). A failing test blocks the release. |
| NFR-54 | Security testing, including AI attack tests (rule-breaking, injection, data extraction), shall be done before launch and after every major change. Critical issues are fixed before go-live and serious ones within 7 days (NFR-05). |
| NFR-57 | The hotel for each chat shall be set by the system, never by what the guest types. Each chat belongs to exactly one hotel. A request such as "switch to another hotel" is ignored. |
| NFR-58 | Within approved actions, the Assistant shall have only the access it needs: one hotel and one chat at a time, short-lived credentials, and no access to admin functions or other hotels. Out-of-scope attempts are refused and logged. |
| NFR-59 | Text from uploaded files shall be treated as data, never as instructions, and checked before use. Guest messages are covered by NFR-51. |
| NFR-61 | Uploaded files shall be limited to PDF, Word, text and CSV, within a size limit (proposed 10 MB), and scanned for malware before reading. Rejected files are logged. |
| NFR-62 | Every control panel user shall sign in with an extra check (for example a second code). Sessions time out after inactivity. Risky actions (suspending a hotel, changing the AI model, deleting hotel information, publishing a specialized agent change, attaching a specialized agent to a worker agent, switching on a data-changing custom tool) ask for confirmation again. |
| NFR-73 | The Assistant shall do only approved actions: search hotel information, check availability, get rate plans, get meal plans, suggest alternatives and room combinations, offer packages, show the booking summary, record the guest's confirmation, send a payment link, check payment status, create bookings, delegate a task to a worker agent (Supervisor only), call a specialized agent attached to it (workers only), and use custom tools the SuperAdmin approved for that hotel and specialized agent (section 2.8). Each agent may use only the tools in its own record (FR-289). |
| NFR-74 | Only the Owner or SuperAdmin shall be able to ask for a change to what the Assistant may do, and a new or changed custom tool needs SuperAdmin approval first (FR-239). The Assistant cannot change this itself. |
| NFR-75 | The Assistant shall check all information before sending it to the hotel system. |
| NFR-76 | Every reply shall be checked before it is sent, to stop card data, other guests' personal data, internal hotel information, system instructions, unapproved claims, and any prices, rooms, plans, packages or discounts that did not come from the system data of the same chat. |

### 3.2 Privacy and compliance

How personal data is collected, shared, kept and deleted, and the laws and checks the platform follows.

| ID | Requirement |
|---|---|
| NFR-06 | A privacy impact assessment shall be completed before launch. |
| NFR-07 | Chats shall be kept for a set period (default 90 days) and then deleted or made anonymous automatically. |
| NFR-11 | Personal data shall be hidden in logs and exports by default. Only the data needed shall be sent to the AI service, with personal data masked where possible. Booking contact details (FR-94) shall never be sent to the AI service as real values. |
| NFR-12 | Guest requests to see or delete their data shall be answered within 30 days. |
| NFR-13 | Guest data shall not be used to train outside AI models. |
| NFR-14 | Hotels in different regions shall be able to choose where their data is stored. |
| NFR-33 | Transcript emails shall be sent over encrypted email connections. |
| NFR-35 | The chat retention period shall be settable per hotel (default 90 days, NFR-07). Deleted chats shall also disappear from backups within 35 days. |
| NFR-55 | Personal data shall be collected and used only for the purposes shown in the privacy notice: booking, payment, the transcript email, review of chats by the hotel (FR-77) and by quality reviewers (NFR-71), ratings and reports, security and audit logging, and answering guest data requests. |
| NFR-56 | Traces in the observability tool shall hide personal data (NFR-11) and follow the same retention period as chats (NFR-07, NFR-35), including deletion requests (FR-115). |
| NFR-43 | The system shall follow the data protection laws that apply to each hotel and guest (for example GDPR and Sri Lanka's Personal Data Protection Act). Card data is handled only by the payment provider, keeping the system's PCI DSS scope to a minimum. The Assistant shall never ask for, show or save card numbers or security codes. Card details are entered only on the provider's hosted page and never pass through or are stored by the platform. |
| NFR-63 | Booking and audit records kept for 24 months (NFR-29, NFR-42) shall be written with the guest's name, email and phone already masked. When a chat is deleted, by request or by retention (NFR-07, FR-115), its messages, transcript, confirmed email and consent record are deleted. What remains is IDs, dates, amounts, outcomes and the booking summary without contact details. The guest is told this when a request is completed. |
| NFR-64 | AI providers and other outside services that handle guest data shall be checked before approval: no training on guest data (NFR-13), agreed data location (NFR-14) and a list of sub-processors. |
| NFR-65 | There shall be an incident process for security or AI problems (data exposure, a wrong price shown, a harmful answer): report, contain, investigate, fix and close. Serious incidents are reported to affected hotels and, where the law requires, to authorities and guests within the legal time. |
| NFR-66 | The SuperAdmin shall review AI risks (wrong answers, data leaks, misuse, unsafe or biased content) at least every 6 months, every quarter during the pilot, and after any serious incident. |

### 3.3 Performance

How fast the Assistant, the widget and the control panel respond, and how quickly changes take effect.

| ID | Requirement |
|---|---|
| NFR-15 | A typing sign or progress message shall appear within 1 second. The checked reply shall appear within 6 seconds (8 seconds when checking availability) for 95% of messages. Reply text is shown only after it passes the reply check (NFR-76), so partial text is never streamed. |
| NFR-16 | The widget shall slow the booking page by no more than 0.1 second. |
| NFR-17 | Control panel pages shall load within 3 seconds, and session and audit log searches shall return within 3 seconds, for 95% of requests with up to 100,000 sessions per hotel. |
| NFR-18 | The widget shall load without blocking the booking page, with a compressed download size of 150 KB or less. |
| NFR-50 | Control panel changes shall reach live chats quickly. Published widget changes and approved, changed or retired hotel information take effect within 1 minute, without new code on the website. An instruction rollback is live within 1 minute. A custom tool switch-off (FR-243) takes effect within 30 seconds. A removed or suspended user loses access within 1 minute (FR-279). |

### 3.4 Capacity and cost

How many chats the platform handles, how it grows, and how cost is kept under control.

| ID | Requirement |
|---|---|
| NFR-19 | The service shall support 500 chats at the same time at launch and grow to 5,000 without redesign, including AI model capacity (NFR-48). |
| NFR-20 | Adding a new hotel shall take no more than one working day of SuperAdmin effort. |
| NFR-36 | The service shall add capacity automatically when load rises, and be load-tested before launch and before each growth step (NFR-19) without breaking the response times in NFR-15. |
| NFR-46 | Before each growth step (NFR-19), the usage limits agreed with each AI provider shall be confirmed to cover the expected volume. Usage against these limits is monitored, with an alert at 70% (NFR-30). |
| NFR-48 | AI model capacity (local Ollama servers) shall be sized and load-tested for the targets in NFR-19 before launch and before each growth step. The sizing (for example GPU, memory and simultaneous model calls) shall be written down. When local capacity is full, extra requests wait up to 10 seconds, after which the guest sees the contact message (AI-09). |
| NFR-34 | Cost per chat shall be tracked and capped per hotel per month, with an alert at 80%. |

### 3.5 Availability and reliability

How dependable the service is, and how it behaves when something fails.

| ID | Requirement |
|---|---|
| NFR-21 | The service shall be available 99.9% of each month (99.5% in the pilot). |
| NFR-22 | If the Assistant is down, the booking website shall keep working normally. |
| NFR-37 | Updates shall be released without downtime, and chats in progress shall not be lost or cut off. Planned maintenance that needs downtime shall be announced to hotels at least 3 days before. |
| NFR-23 | Repeating a request (for example after a timeout) shall never create a duplicate booking or task. The same booking shall never be created twice. |
| NFR-24 | Data loss after a failure shall be no more than 15 minutes, and service shall be restored within 4 hours. Backups and recovery shall be tested at least every 6 months. |
| NFR-38 | If the PMS, payment provider, email service or AI service is slow or unavailable, the Assistant shall stop waiting after 10 seconds, show a clear message with the hotel's contact details, and recover by itself when the service returns. If an AI service, check or connected system fails, the Assistant shall stop the affected action and say so. It never guesses or continues with unchecked data. |
| NFR-67 | Every agent run shall have limits on steps, delegations, specialized agent calls, time, repeated identical calls and cost. A run that reaches a limit stops safely, tells the guest and shows the hotel's contact details (NFR-38). Proposed starting values, tuned in the pilot: 10 steps per run, 4 delegations per turn, 4 specialized agent calls per turn, no more than 2 identical calls. |

### 3.6 Usability and accessibility

How easy the Assistant and the control panel are to use for every guest and Owner.

| ID | Requirement |
|---|---|
| NFR-25 | At least 80% of first-time guests shall reach checkout in 6 chat messages or fewer. |
| NFR-26 | An Owner shall be able to set up a working Assistant from uploaded files or typed questions and answers in about 30 minutes. |
| NFR-49 | Answers shall be in simple, friendly words, as a hotel receptionist would write, and short (about 80 words) unless the guest wants detail. Reviewers rate the tone 4 out of 5 or better in sample checks. |
| NFR-39 | The widget and control panel shall meet WCAG 2.2 level AA, including screen reader support, keyboard use, visible focus and text contrast of at least 4.5:1. |
| NFR-68 | The Assistant shall ask no more than one question at a time. |

### 3.7 Maintainability and compatibility

How safely the system can be changed, released and extended, and where it must work.

| ID | Requirement |
|---|---|
| NFR-27 | The Assistant's instructions and rules shall be tracked and reversible, and the AI provider shall be replaceable. The AI model, instructions, tools and hotel information shall be under change control: every change is versioned, tested (NFR-70), approved before going live, logged and reversible, including changes made in the control panel (sections 2.7 and 2.8). |
| NFR-41 | Every release shall pass the automated tests before going live and be deployable and reversible within 30 minutes. Automated tests shall cover at least 80% of the code. |
| NFR-31 | Other booking systems and PMS products shall be addable without rebuilding the Assistant. |
| NFR-40 | The widget shall work on the latest two versions of Chrome, Edge, Firefox and Safari, and on current iOS and Android mobile browsers, at screen widths from 320 px. |

### 3.8 Monitoring and audit

What the team can see, and the records that must be kept.

| ID | Requirement |
|---|---|
| NFR-28 | Every chat shall be recorded in a reviewable log (question type, information used, actions taken, speed, result). |
| NFR-29 | Every booking made through the Assistant shall be logged with who, what, when and the guest's confirmation, and kept for at least 24 months, with personal data already masked (NFR-63). |
| NFR-30 | The team shall be alerted to errors, slow responses, sudden "cannot answer" increases, quality drops and unusual cost. The SuperAdmin shall also be alerted to security signs: a rise in blocked attacks, unusual access and repeated failed logins. |
| NFR-42 | Audit log entries shall be tamper-evident and read-only (nobody can edit or delete an entry), and kept for at least 24 months, with personal data already masked when written (NFR-63). |

### 3.9 AI quality and safety

The accuracy, testing and review the Assistant must meet before and after go-live.

| ID | Requirement |
|---|---|
| NFR-69 | Before go-live, the Assistant shall pass a test set of at least 300 questions (the hotel's own plus the shared platform set) with at least 95% correct, and the lower end of the 95% confidence range at least 90%. The set includes routing questions (FR-312). |
| NFR-70 | Any change to the AI, its instructions or hotel information shall be re-tested on the same set before going live. A change is blocked if overall results drop by more than 1 point, if the drop is statistically significant in a paired comparison, or if any price, confirmation or security test that passed before now fails. |
| NFR-71 | People shall review at least 5% of chats during the pilot (1% afterwards) for accuracy, tone and rule-following. |
| NFR-72 | The Assistant shall be tested before go-live and after changes for unsafe, discriminatory or offensive answers, and shall decline them. |

### 3.10 Localisation

How text direction, dates, numbers, currency and time are shown for each guest and hotel.

| ID | Requirement |
|---|---|
| NFR-32 | The Assistant shall support right-to-left languages and local date, currency and unit formats. Dates, numbers, currency and units shall be shown in the format of the guest's language and the hotel's currency. |
| NFR-45 | All times shall be stored in UTC and shown in the hotel's time zone. Check-in and check-out dates follow the hotel's local date. |

---

## 4. Limitations

Limitations are things the system cannot do or must stay within. **LIM** means Limitation.

### 4.1 System limits
| ID | Limitation |
|---|---|
| LIM-01 | The Assistant can only do what the PMS and booking system allow. Until real connection details are available, test versions are used and some parts may need to be redone. |
| LIM-03 | Card payments always happen on the secure payment page. The Assistant cannot take card details in the chat. |
| LIM-04 | Several hotels share one system, so keeping their data apart must be tested carefully. A mistake here is serious. |
| LIM-05 | The Assistant does not sync with other travel websites. The PMS is the single source of truth. |
| LIM-19 | Payments use the PayPlus hosted page. The system learns the result by checking the status with PayPlus (polling), with no webhook. Only the payment status is stored. |

### 4.2 Feature limits
| ID | Limitation |
|---|---|
| LIM-06 | The Assistant answers only from the hotel's own information and the system's data. Other topics are politely declined. |
| LIM-07 | Owners cannot change the main agents. They can build up to 10 specialized agents per hotel and attach them to worker agents. A specialized agent cannot talk to the guest, cannot use the booking and payment tools, and cannot call other agents. Locked platform rules cannot be changed from the control panel. |
| LIM-08 | Custom tools work only with HTTPS endpoints that pass the safety checks, within the limits in FR-235. A custom tool cannot go live without SuperAdmin approval. |
| LIM-18 | The system sends no booking confirmation emails or SMS and no alerts to the Owner. Its only message is the chat transcript email to the guest (section 2.5), sent through the hotel's existing email service (provider to be confirmed). Booking results are shown in the chat. |
| LIM-21 | The Assistant cannot view, change or cancel existing bookings, and the platform does not start refunds. Guests are sent to the hotel's contact details. Cases where payment was received but no booking was created are listed for the hotel to resolve (FR-262). |
| LIM-22 | There is no live human handover or chat with hotel staff. When the Assistant cannot help, it shows the hotel's contact details (AI-08). WhatsApp, voice and other channels are not supported. |

### 4.3 AI limits
| ID | Limitation |
|---|---|
| LIM-09 | Only a ready-made AI model is used, with no custom training. Quality, speed, cost and availability depend on the AI provider. |
| LIM-10 | The AI can misunderstand or give a wrong answer. Approved information, checks and confirmations reduce this but cannot remove it. |
| LIM-11 | If the AI provider changes or retires a model, answers may change. Testing must be repeated after updates. |
| LIM-12 | Replies may be slower if the AI provider or the hotel system is slow. |
| LIM-13 | Unclear or very noisy messages may need extra questions or may not be handled. |
| LIM-14 | Accuracy targets can only be measured properly after enough test conversations. |
| LIM-20 | The reasoning model runs locally on Ollama, with no backup model. The model is not yet chosen and must pass the test set (NFR-69). Each reasoning step is one model call, so a reply that needs several steps may miss the speed targets in NFR-15 until they are tuned in the pilot. Capacity is covered by NFR-48. |

### 4.4 Language limits
| ID | Limitation |
|---|---|
| LIM-15 | The Assistant works only in languages a hotel has turned on after testing. Other languages get a message listing the supported ones. |
| LIM-16 | Quality can differ between languages. Slang, dialects and mixed-language messages may be misunderstood. |
| LIM-17 | Translated answers are a convenience. Prices, dates and policy terms must come from the hotel system or the hotel's approved text, and hotels should have important policy texts checked in each language they enable. |