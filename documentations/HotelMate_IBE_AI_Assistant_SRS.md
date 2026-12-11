# HotelMate IBE AI Assistant – Software Requirements Specification

**Version:** 1.12
**Date:** 2026-12-10
**Related documents:** Final Epics and Tasks; Product Backlog

## Document control

| Item | Value |
|---|---|
| Product | HotelMate IBE AI Assistant |
| Stakeholders | Guest, Admin, Owner, SuperAdmin |
| Priority | Must, Should, Could |

## 1. Introduction

### 1.1 Purpose
This document specifies the requirements of the HotelMate IBE AI Assistant, an assistant built into the hotel Internet Booking Engine (IBE). It is the basis for design, development, testing and acceptance once approved.

### 1.2 Scope
The assistant lets a hotel guest check availability and rates, ask questions and complete a booking and payment inside a chat in the hotel's IBE. Hotels configure the assistant through a control panel. The platform team verifies and enables hotel-specific custom micro assistants and custom nano helpers before they run for guests. The first version covers IBE chat; further channels, including voice, come later.

Future (not in the first version): CRM integration for lead capture (Salesforce, HubSpot).

### 1.3 Definitions

| Term | Meaning |
|---|---|
| IBE | Internet Booking Engine: the hotel's online booking pages where guests search rooms, book and pay. The chat widget is placed here, not on the hotel's other website pages |
| PMS | Property management system holding rooms, rates, availability and reservations |
| Default micro assistant | Platform-level micro assistants, managed by the SuperAdmin, that understand what the guest wants and handle the core tasks. They need no hotel verification |
| Custom micro assistant | Hotel-level specialised micro assistant built by the hotel for one goal, with inputs; runs only after SuperAdmin verification |
| Tenant | One hotel and all of its data |
| Default nano helper | Platform-provided tool, such as a PMS call, used by default and custom micro assistants; managed by the SuperAdmin |
| Custom nano helper | Hotel-created Python tool that defines helper behavior and invokes HTTPS operations through the platform gateway; used by custom micro assistants only after SuperAdmin verification |
| Rich element | An interactive chat component such as buttons, carousel or calendar |
| Grounding | Answering only from the hotel information and live hotel data |
| System audit log | Read-only record of who changed what on the platform: admin changes to settings and hotel information, and the submission, verification, enabling and editing of custom micro assistants and custom nano helpers |
| AI agent audit log | Record of what the micro assistants did. There are two: one for default micro assistants and one for custom micro assistants. Each entry is a run record |
| Run record | The AI agent audit log entry for one micro assistant run: input, nano helper calls, output and timing |
| PayPlus | Payment gateway used for in-chat payment |

### 1.4 Stakeholders

| Stakeholder | Description |
|---|---|
| Guest | Person chatting in the hotel's IBE |
| Admin | Hotel manager or staff using the control panel |
| Owner | Hotel owner |
| SuperAdmin | HotelMate platform team |

### 1.5 Document overview
Section 2 describes the product. Section 3 lists external interfaces. Section 4 lists functional requirements by area. Section 5 lists non-functional requirements with measurable targets. Section 6 covers acceptance. The appendix gives the rich element catalogue.

## 2. Overall description

### 2.1 Product perspective
The assistant serves many hotels. Guests use it in a chat in the hotel's IBE to ask questions, check availability and rates, and book and pay. It reads each hotel's live rooms, rates and bookings from the hotel's booking system and takes payment through PayPlus. Owners and Admins manage it through a control panel, and the SuperAdmin manages the platform and verifies custom micro assistants and custom nano helpers.

### 2.2 Product functions
Conversational booking and payment; live availability, rates and alternatives; rich chat; default micro assistants; custom micro assistants and custom nano helpers with SuperAdmin verification; branding; grounded AI answers; hotel information management; multilingual support; channels; conversion tools; SuperAdmin per-hotel PMS API customisation of default nano helpers; tenant isolation; control panel; and the non-functional areas of privacy, system and AI agent audit logs, security, performance and AI quality.

### 2.3 User classes

| Class | Main activities | Technical skill |
|---|---|---|
| Guest | Ask questions, check rates, book, pay | None |
| Admin | Manage hotel information, widget, assistants, conversations and leads | Moderate |
| Owner | Set policies, branding and controls; review results | Low to moderate |
| SuperAdmin | Verify and enable custom micro assistants and custom nano helpers, manage default micro assistants and default nano helpers, platform security and releases | High |

*Owner and Admin are fixed roles. Creating users and assigning permissions is not part of the control panel.*

### 2.4 Operating environment
- Guests: current browsers on mobile and desktop.
- Control panel: current desktop browsers.
- Dependencies: the hotel's booking system (PMS), PayPlus, an email service and the AI service.

### 2.5 Design and implementation constraints
- Payment is through PayPlus; raw card data must never enter the chat, database, logs or AI prompts.
- Prices must come from live hotel data and be checked against the booking system.
- Hotel data must be isolated per tenant so each hotel sees only its own data; the SuperAdmin can access all hotels' data (except raw secrets and credentials per NF3-T01), and every task or action performed by the SuperAdmin must be logged.
- Custom micro assistants and custom nano helpers run for guests only after SuperAdmin verification and enabling.
- Supported languages: English, Sinhala, Tamil, German, French and Lithuanian.

### 2.6 Assumptions and dependencies
- Each hotel's booking system (PMS) can provide availability, room types, rates, meal plan options and packages, and can accept bookings and payment status updates.
- Hotels supply the information the assistant answers from.
- PayPlus provides a payment page and reports the payment result back. The PayPlus result is the source of truth for payment status.
- Applicable data-protection rules for the hotels' guests are followed.

### 2.7 Limitations

- **Widget placement:** the chat widget is connected directly to the hotel's IBE only. It is not installed on the hotel's other website pages.
- **Channels:** the first version works on the IBE chat only. WhatsApp, Facebook Messenger, Telegram, email and voice come later. Instagram, SMS and OTA messaging are not planned.
- **Booking changes:** guests cannot modify or cancel a booking in the chat; they contact the hotel.
- **Hotel information:** the assistant answers only from information the hotel supplies or uploads and from live hotel data. When it does not know, it says so and does not guess. AI-suggested hotel information and unanswered-question review are not included.
- **Closed-to-arrival:** closed-to-arrival rules are not checked, because the booking system (PMS) offers no way to read them. A booking the PMS refuses is handled as a booking creation failure (E1-T03).
- **Live data dependence:** prices, availability and policies come only from the hotel's booking system. If it is unavailable, the assistant cannot quote or book and tells the guest so.
- **Payment:** payment is only through PayPlus. No other gateway is supported, and card details are never entered or stored in the chat.
- **Languages:** English, Sinhala, Tamil, German, French and Lithuanian are supported. Quality in other languages is not guaranteed.
- **Verification before use:** custom micro assistants and custom nano helpers do not run for guests until the SuperAdmin verifies and enables them. Edits need new approval, and the last approved version keeps running meanwhile.
- **Hotel ownership:** a custom micro assistant or custom nano helper belongs to one hotel and cannot be shared with another.
- **CRM integration:** pushing leads to Salesforce or HubSpot is Future. In the first version leads can be viewed and exported from the control panel.
- **Marketing messages:** emails such as booking recovery and offers are sent only to guests who ticked the marketing-email checkbox at the start of the chat. Payment reminders for the guest's own unpaid booking are service messages and do not need marketing consent.

## 3. External interface requirements

| ID | Interface | Requirement |
|---|---|---|
| IF-01 | Chat widget | The widget shall be connected directly to the hotel's IBE (not the hotel website), work on mobile and desktop |
| IF-02 | Control panel | The control panel shall give the Owner and Admin control panel screens |
| IF-03 | Platform console | The SuperAdmin shall have a platform-level console for verification and enabling of custom micro assistants and custom nano helpers, management of default micro assistants and default nano helpers, and per-hotel PMS API customisation of default nano helpers, separate from the hotel control panel |
| IF-04 | Booking system (PMS) | All PMS calls shall be made through default nano helpers (using platform defaults or the hotel's SuperAdmin-configured PMS API customisation overrides). Custom nano helpers may use uploaded Python code to invoke SuperAdmin-approved hotel-specific HTTPS operations through the platform gateway for custom micro assistants, with mapped standard variables (room, rate, price, currency, policy, booking reference) |
| IF-05 | PayPlus | The system shall send guests to the PayPlus payment page and update the booking status from the payment result, which is the source of truth for payment status; the paid status is then written to the PMS through a default nano helper |
| IF-06 | Email | The system shall use the email service to send booking confirmations, transcripts, one-time codes, recovery and reminder emails to guests, and one-way alert emails to the hotel for payment problems |
| IF-07 | AI service | The system shall handle AI service delays and failures with a clear fallback and shall never send raw card data to it |
| IF-08 | CRM (Future) | Integration with Salesforce and HubSpot to push captured leads to the hotel CRM is Future and not part of the first version |

## 4. Functional requirements

### 4.1 E1: Conversational Booking and Payment

*Full booking and payment is completed inside the chat.*

| ID | Requirement | Priority |
|---|---|---|
| E1-T01 | The system shall collect the guest's name, email, phone and special requests in the chat; name, email and phone are mandatory and validated; the email is pre-filled from the start of the chat (E3-T18). | Must |
| E1-T02 | The system shall present a booking summary (dates, room, rate, extras, taxes, total) and create no reservation until the guest explicitly confirms. | Must |
| E1-T03 | The system shall create the reservation in the hotel's booking system through the default nano helper for booking and store the returned booking reference; if creation fails, the guest is told clearly and no payment is requested. | Must |
| E1-T04 | The system shall offer payment inside the chat through the PayPlus payment gateway using a Pay now button; card details are entered only on the PayPlus page. | Must |
| E1-T05 | The system shall track each payment as pending, paid, failed or expired, updated from the PayPlus result and written to the PMS, and show the status to the Admin. | Must |
| E1-T06 | The system shall explain a failed payment in plain words and offer retry or alternative options without creating a duplicate booking. | Must |
| E1-T07 | The system shall send a booking confirmation in the chat and by email with the reference number automatically within 1 minute after successful payment. | Must |
| E1-T08 | The system shall prevent duplicate bookings; booking and payment requests shall be idempotent so a retry or repeated request never creates a second reservation or payment. | Must |
| E1-T09 | The system shall let the guest resume an unfinished booking in the same conversation with collected details kept. | Should |

### 4.2 E2: Live Availability, Rates and Alternatives

| ID | Requirement | Priority |
|---|---|---|
| E2-T01 | The system shall look up live availability by dates, adults and children from the PMS. | Must |
| E2-T02 | The system shall support multi-room and group-size requests. | Should |
| E2-T03 | The system shall detect invalid dates and minimum-stay rules, explain them and suggest valid dates. | Must |
| E2-T04 | The system shall show available rooms with photos, occupancy and description. | Must |
| E2-T05 | The system shall suggest nearby dates and other room types when the requested dates or room type are sold out. It shall also offer other room types, meal plans or rate plans for the same dates when the guest does not like the ones offered, and, when the guest names a preferred room type, meal plan and rate plan, the dates in the next 14 days on which they are available. | Should |
| E2-T06 | The system shall show live rates for each room and rate plan. | Must |
| E2-T07 | The system shall get the available meal plan options (such as RO, BB, HB and FB) from the PMS APIs and display them for selection. | Must |
| E2-T08 | The system shall show the cancellation and payment policy with each rate. The policy comes from the hotel's uploaded documents. If no document covers it, the assistant says so and shows the hotel's contact details. | Must |
| E2-T09 | The system shall show taxes and fees consistent with the booking system. | Must |
| E2-T10 | The system shall build a personalised stay offer from live availability and rates. | Could |
| E2-T11 | The system shall show the hotel's packages and add-ons, taken from the PMS APIs. | Should |
| E2-T12 | The system shall let the guest accept or decline an upsell and update the booking total immediately. | Should |

### 4.3 E3: Rich Chat Experience

*The chat widget provides eight fixed interactive rich elements (`quick-reply buttons`, `room and offer carousel`, `date range picker`, `guest count selector`, `rate and meal plan selector`, `booking summary card`, `Pay now button`, and `booking confirmation card`) and a dynamic `in-chat form` (E3-T14) whose fields and controls (such as text inputs, buttons, radio buttons, count steppers, checkboxes, and selections) can adapt to the current conversation situation.*

| ID | Requirement | Priority |
|---|---|---|
| E3-T01 | The system shall provide a chat widget that is connected directly to the hotel's IBE, not to its website. No embed snippet is needed. | Must |
| E3-T02 | The system shall support starting a chat session, sending and receiving messages and showing history within the session. | Must |
| E3-T03 | The system shall show a typing indicator and clear error and retry states. | Must |
| E3-T04 | The system shall use a responsive layout for mobile and desktop. | Must |
| E3-T05 | The system shall render quick-reply buttons. | Must |
| E3-T06 | The system shall render a room and offer carousel. | Must |
| E3-T07 | The system shall render a date range picker / calendar. | Must |
| E3-T08 | The system shall let the guest request the chat transcript by email. | Should |
| E3-T09 | The system shall apply the hotel's branding to the transcript email. | Could |
| E3-T10 | The system shall save a hotel-side copy of the transcript in the control panel when the guest sends the transcript by email or when staff click "Save as transcript". | Should |
| E3-T11 | The system shall render a guest count selector for adults, children, child ages and rooms. | Must |
| E3-T12 | The system shall render a rate and meal plan selector. | Must |
| E3-T13 | The system shall render a booking summary card with confirm and edit actions. | Must |
| E3-T14 | The system shall render a validated in-chat form for guest details and situation-based data collection, dynamically adapting its fields and controls (input, button, radio button, count stepper, selection, checkbox) as needed. | Must |
| E3-T15 | The system shall render a Pay now button that opens the PayPlus payment page and shows the payment status on return. | Must |
| E3-T16 | The system shall render a booking confirmation card with reference number, stay details and email-sent notice. | Must |
| E3-T17 | The system shall support two feedback levels: (a) per-message thumbs up / down on each individual assistant answer, and (b) an entire-session "Rate this chat" modal (accessible from the widget's More options menu once the guest has sent at least one message, and at the end of the chat) that captures a 1 to 5 star rating and an optional comment (up to 500 characters); both shall be stored. | Should |
| E3-T18 | The system shall, before the first guest message, require the guest to agree to a consent notice (no policy links), then ask for the guest's email, validated by a one-time code (OTP) sent to that email before the guest can continue, with an optional marketing-email checkbox offered unticked. | Must |

### 4.4 E4: Micro Assistants and Nano Helpers

*Default micro assistants and default nano helpers are provided by the platform. Custom micro assistants are hotel-specific specialised micro assistants and custom nano helpers are the hotel's own tools. No custom micro assistant or custom nano helper runs for guests until a SuperAdmin verifies and enables it.*

**Default micro assistants.** The platform provides default micro assistants. The SuperAdmin manages them and they need no hotel verification. Every reply from them follows the E6 guardrails, and they can use any E3 rich element.

*Priority note: custom micro assistants and custom nano helpers are delivered as one package, and every Epic 4 task is Must. The build and verify screens (E13-T05) and SuperAdmin-only access to default assistants and helpers (E11-T01) are Must for the same reason. The safe-running items (hotel isolation, enable control, fallback, execution limits) and the hotel-facing build, test and review tools are all release gates for that package, because the enable and approval controls cannot work without the tools to create, submit and review.*


| ID | Requirement | Priority |
|---|---|---|
| E4-T01 | The system shall let the Admin create a custom micro assistant with name, goal and description. | Must |
| E4-T02 | The system shall let the Admin define the input the custom micro assistant collects (field, type, required or optional). | Must |
| E4-T03 | The system shall let the Admin set instructions for each custom micro assistant on tone, rules and limits. | Must |
| E4-T04 | The system shall let the Admin save and edit a custom micro assistant as an inactive draft. | Must |
| E4-T05 | The system shall let the Admin submit a custom micro assistant to the SuperAdmin for verification. | Must |
| E4-T06 | The system shall provide a test console to run a custom micro assistant with sample input before and during review. | Must |
| E4-T07 | The system shall let a custom micro assistant take over part of the chat when it matches the guest's goal, with the default micro assistant that was handling the chat continuing when it finishes. | Must |
| E4-T08 | The system shall return the chat to the default micro assistant that was handling the chat when a custom micro assistant fails, times out or cannot complete its goal. | Must |
| E4-T09 | The system shall create a new version on any edit of an approved custom micro assistant or custom nano helper, keep version history with rollback, require SuperAdmin approval, and keep the last approved version running meanwhile. | Must |
| E4-T10 | The system shall allow only the SuperAdmin to access, manage and version the default micro assistants and default nano helpers (which need no hotel verification) and deny hotel users. | Must |
| E4-T11 | The system shall let only the SuperAdmin enable or disable each custom micro assistant per hotel. | Must |
| E4-T12 | The system shall let the Admin create a custom nano helper from scratch in the control panel using the ordered fields: Helper Name (`snake_case`), Access Class, Parameters (comma-separated), Description, and Python Helper Code (`.py`) using the injected gateway client, followed by an interactive "Add Gateway Allowed API" section to add or remove multiple API entries (each with Endpoint URL (HTTPS required), HTTP Method, Request Headers, Authentication Type, and Auth Secret (Encrypted at rest)), with no Response Variable Mapping; the Admin never views or changes default nano helpers. | Must |
| E4-T13 | The system shall store custom nano helper authentication and secrets encrypted. | Must |
| E4-T14 | The system shall provide a sandboxed test console and clear error display for custom nano helpers without exposing secrets or internal details. | Must |
| E4-T15 | The system shall let the Admin submit a custom nano helper to the SuperAdmin for verification. | Must |
| E4-T16 | The system shall let only the SuperAdmin enable or disable each custom nano helper per hotel. | Must |
| E4-T17 | The system shall let the Admin attach custom nano helpers to custom micro assistants, limited to custom nano helpers enabled for that hotel, and custom micro assistants shall automatically pick up a newly approved version of an attached helper; default nano helpers are available to every custom micro assistant. | Must |
| E4-T18 | The system shall bind each custom nano helper to one hotel so no other hotel can use it. | Must |
| E4-T19 | The system shall enforce SuperAdmin-approved HTTPS endpoints only, timeouts, rate limits and response size limits on every custom nano helper call through the platform gateway. | Must |
| E4-T20 | The system shall provide default nano helpers for availability, room types, rates, meal plan, packages, booking and payment-status calls through the PMS (the paid status comes from the PayPlus result and is written to the PMS); the card payment itself happens only on the PayPlus page. | Must |
| E4-T21 | The system shall show the SuperAdmin a queue of pending custom micro assistants and custom nano helpers by hotel. | Must |
| E4-T22 | The system shall show the full definition of a custom micro assistant or custom nano helper (goal, inputs, uploaded source code, declared endpoints, parameters, test results) on a review screen. | Must |
| E4-T23 | The system shall let the SuperAdmin approve, reject or request changes with comments sent to the Admin. | Must |
| E4-T24 | The system shall run nothing for guests until approved and enabled; rejected or disabled items shall never run. | Must |
| E4-T25 | The system shall run verification checks for guardrails, no raw card data, no unapproved endpoint, permitted Python dependencies, sandbox restrictions and successful testing. | Must |
| E4-T26 | The system shall notify the Admin of the verification outcome. | Must |
| E4-T27 | The system shall run each custom nano helper invocation in an isolated, ephemeral Python sandbox with no direct network, filesystem or raw-secret access; all HTTPS calls shall use the platform gateway, and execution shall be resource- and time-limited. | Must |

### 4.5 E5: Branding and Customisation

| ID | Requirement | Priority |
|---|---|---|
| E5-T01 | The system shall let the Owner set the widget colour palette (Brand, Main Text, Secondary Text, Page Background, Surfaces, Soft Surfaces, Borders, Hover State, Selected State, Error, Success and Warning), logo and avatar. | Should |
| E5-T02 | The system shall let the Owner set welcome messages and quick buttons. | Should |
| E5-T03 | The system shall let the Owner set widget position and launcher style. | Could |

### 4.6 E6: AI Core and Answer Grounding

| ID | Requirement | Priority |
|---|---|---|
| E6-T01 | The system shall understand the guest's intent and route it to the right default micro assistant or to the right custom micro assistant. | Must |
| E6-T02 | The system shall keep conversation context and memory across turns. | Must |
| E6-T03 | The system shall fall back safely when intent is unclear or something fails. | Must |
| E6-T04 | The system shall answer only from the hotel information and live hotel data, otherwise say "I don't know". | Must |
| E6-T05 | The system shall take every price in a reply from live hotel data. | Must |
| E6-T06 | The system shall check every price against the hotel's booking system before sending and block the reply on mismatch. | Must |
| E6-T07 | The system shall block invented policies, facilities and availability claims. | Must |
| E6-T08 | The system shall block out-of-scope and unsafe topics with a polite redirect. | Must |
| E6-T09 | The system shall protect against guest attempts to manipulate the assistant. | Must |
| E6-T10 | The system shall apply the same guardrails to every reply from default and custom micro assistants and from default and custom nano helpers. | Must |

### 4.7 E7: Hotel Information Management

| ID | Requirement | Priority |
|---|---|---|
| E7-T01 | The system shall let the Admin upload documents as a hotel information source, and replace or delete them; replaced or deleted documents are no longer used for answers. | Must |

### 4.8 E8: Multilingual Support

| ID | Requirement | Priority |
|---|---|---|
| E8-T01 | The system shall detect the guest's language from the first message. | Must |
| E8-T02 | The system shall reply in the guest's language and adapt if the guest switches. | Must |
| E8-T03 | The assistant shall start in English as the fixed default language and then adapt to the guest's language; the Owner cannot change the default language. | Should |
| E8-T04 | The system shall answer from hotel information written in another language. | Should |
| E8-T05 | The system shall support English, Sinhala, Tamil, German, French and Lithuanian. | Must |

### 4.9 E9: Channel Coverage

*Phase 1 is IBE chat. Other channels are future phases.*

| ID | Requirement | Priority |
|---|---|---|
| E9-T01 | The system shall provide the IBE chat channel through E3. | Must |
| E9-T02 | The system shall share the same assistant and hotel information across all channels (foundation, delivered now). | Must |
| E9-T03 | The system shall provide a WhatsApp chat channel (Future). | Could |
| E9-T04 | The system shall provide a Facebook Messenger chat channel (Future). | Could |
| E9-T05 | The system shall provide a Telegram bot channel (Future). | Could |
| E9-T06 | The system shall answer inbound email through the assistant (Future). | Could |
| E9-T07 | The system shall provide a voice channel with speech-to-text and text-to-speech, using the same assistant and hotel information (Future, next stage). | Could |
| E9-T08 | The system shall let a guest continue the same booking across channels (Future). | Could |
| E9-T09 | The system shall show a unified inbox of conversations across channels (Future). | Could |
| E9-T10 | The system shall let the Owner enable or disable each channel in the control panel (Future). | Could |

### 4.10 E10: Conversion Tools

*Abandoned-booking recovery (via email) and lead capture at the start of the chat (email and marketing-email checkbox). CRM integration for lead capture (Salesforce, HubSpot) is Future.*

| ID | Requirement | Priority |
|---|---|---|
| E10-T01 | The system shall detect abandoned bookings where the guest reached the booking or payment step but did not finish and has been inactive in the chat session for more than 4 hours. | Should |
| E10-T02 | The system shall send a recovery email telling the guest their booking is incomplete and asking if they want to confirm it, with the stay details and a link; the link shall open the hotel's IBE page and open the chat widget launcher with the same chat session, where the guest confirms; live availability and price shall be rechecked before confirmation, and the link works while the chat session is retained (NF1-T04). | Should |
| E10-T03 | The system shall let the Owner configure recovery timing (default: first email after 4 hours of inactivity), number of reminders and an optional offer. | Should |
| E10-T04 | The system shall send a payment reminder email for an unpaid booking (a service message about the guest's own booking, not a marketing email). | Should |
| E10-T05 | The system shall check consent (the marketing-email checkbox at the start of the chat, E3-T18) before marketing emails such as recovery emails, and handle unsubscribe. | Must |
| E10-T06 | The system shall let the Admin view and export leads (guests who gave their email at the start of the chat and ticked the marketing-email checkbox). | Should |
| E10-T07 | The system shall integrate with CRM systems (Salesforce, HubSpot) to push captured leads to the hotel CRM (Future). | Could |

### 4.11 E11: PMS API Customisation

*PMS API customisation is separate from custom nano helpers and is managed exclusively by the SuperAdmin in the platform console. For each hotel property, the SuperAdmin can override the HTTP method, endpoint path and request payload or query template of any active default nano helper while leaving other hotels unaffected. Hotel users (Owner and Admin) never view or edit default nano helpers or PMS API overrides; custom nano helpers are built separately by the Admin for custom micro assistants only (E4).*

| ID | Requirement | Priority |
|---|---|---|
| E11-T01 | The system shall allow only the SuperAdmin to access and manage PMS API customisation for default nano helpers per hotel in the platform console, and deny hotel users (Owner and Admin). | Must |
| E11-T02 | The system shall let the SuperAdmin select a hotel property, view all active default nano helpers and filter between all helpers and customised overrides. | Must |
| E11-T03 | The system shall let the SuperAdmin enable or disable a per-hotel API override on any default nano helper and customise its HTTP method, endpoint path and request payload or query template (JSON with dynamic variable tokens). | Must |
| E11-T04 | The system shall let the SuperAdmin test a customised default nano helper endpoint and reset any overridden helper back to the platform default. | Must |
| E11-T05 | The system shall let the SuperAdmin save and activate a hotel's PMS API customisation configuration live so default nano helper calls for that hotel use the active overrides. | Must |
| E11-T06 | The system shall keep version history of each hotel's PMS API customisation configurations with rollback to any previous version. | Must |
| E11-T07 | The system shall isolate each hotel's PMS API customisation overrides so they apply only to the owning hotel and never affect other hotels. | Must |
| E11-T08 | The system shall apply execution limits and the tenant sandbox to all default nano helper calls, including customised PMS API overrides. | Must |

### 4.12 E12: Tenant Level Hotel Data Isolation

| ID | Requirement | Priority |
|---|---|---|
| E12-T01 | The system shall let each hotel see only its own conversations, saved transcripts, AI agent audit logs (run records), system audit logs, hotel information, bookings, leads, guest data requests, rated answer reviews and settings; the SuperAdmin can access the data of all hotels (except raw secrets and credentials per NF3-T01), and every task or action performed by the SuperAdmin shall be logged. | Must |
| E12-T02 | The system shall check hotel access on every request. | Must |
| E12-T03 | The system shall answer only from the hotel's own content. | Must |
| E12-T04 | The system shall allow custom micro assistants, custom nano helpers and PMS configurations to be used only by the owning hotel. | Must |
| E12-T05 | The system shall run default and custom nano helper calls in a sandbox with no access to other hotels' data or internal networks. | Must |
| E12-T06 | The system shall run cross-hotel access tests before every release. | Must |

### 4.13 E13: Control Panel

*Owner and Admin are fixed roles. Creating users and assigning permissions is not part of the control panel.*

| ID | Requirement | Priority |
|---|---|---|
| E13-T01 | The system shall provide hotel login for the control panel. | Must |
| E13-T02 | The system shall provide control panel sections for hotel information, custom micro assistants, custom nano helpers, widget (branding, persona), PMS settings, conversations and saved transcripts, rated answer review, bookings and payment status, guest data requests (access, export and deletion), data retention settings, AI token cap and usage (monthly quota with a daily limit; daily limit can be increased within the monthly quota, while increasing the monthly quota is Future; viewable at the hotel level by Admin, Owner and SuperAdmin; cap configured by SuperAdmin), and the system audit log, AI agent audit logs (default micro assistants and custom micro assistants). | Must |
| E13-T03 | The system shall provide sections for channels, conversion settings (recovery and leads). | Should |
| E13-T04 | The system shall provide platform-level SuperAdmin access separate from the hotel control panel; the SuperAdmin cannot be created from a hotel panel. | Must |
| E13-T05 | The system shall provide control panel screens where the Admin builds custom micro assistants and custom nano helpers and platform console screens where the SuperAdmin verifies and enables them and manages per-hotel PMS API customisation for default nano helpers. | Must |
| E13-T06 | The system shall provide a hotel dashboard in the control panel that shows the hotel's recent chat bookings and a snapshot of its current configuration. | Should |
| E13-T07 | The system shall provide a SuperAdmin safety-signal review queue that lists each time a safety check stepped in (a reply blocked after failed price rebuilds, repeated action gate refusals, reply-check blocks, a high rate of search stops, manipulation spikes) with its hotel, type, detail and status, and lets the SuperAdmin mark each signal reviewed. The queue shall never block or delay a guest reply. | Should |

## 5. Non-functional requirements
*Each target is measured and reported before go-live and reviewed every release.*

### 5.1 NF1: Guest Privacy and Data Requests

| ID | Requirement | Measure / target | Priority |
|---|---|---|---|
| NF1-T01 | The system shall show a consent notice in the widget and require agreement before the guest continues. | Shown and agreed before the first message in 100% of sessions | Must |
| NF1-T02 | The system shall let a guest request access to and export of their data. | Export in a readable file within 30 days; internal target 7 days | Must |
| NF1-T03 | The system shall let a guest request deletion of their data. | Conversations, leads and run records deleted within 30 days of a verified request (internal 7); backups purged within 35 days | Must |
| NF1-T04 | The system shall apply a retention policy and automatically purge old conversations, saved transcript copies, conversation content in run records and leads. | Default 90 days, configurable 30 to 365; leads kept at most 90 days (or less if the hotel's period is shorter); daily purge; 0 records past the limit | Must |
| NF1-T05 | The system shall mask personal data in logs. | 0 unmasked email, phone or card numbers; automated scan each release | Must |
| NF1-T06 | The system shall capture consent for marketing messages through the checkbox at the start of the chat. | Opt-in never pre-ticked; consent stored with timestamp and notice version; unsubscribe within 24 hours | Must |
| NF1-T07 | The system shall not store or log raw card data; card entry happens only on the PayPlus payment page. | 0 card numbers in database, logs or AI prompts; card entry only on PayPlus; verified by scan on every release | Must |

### 5.2 NF2: System Audit Logs and AI Agent Audit Logs
*Audit records are split in two: the system audit log (who changed what on the platform) and the AI agent audit logs (what the micro assistants did), with default and custom micro assistants logged separately.*

#### 5.2.1 System audit logs

| ID | Requirement | Measure / target | Priority |
|---|---|---|---|
| NF2-T01 | The system shall keep an audit log of admin changes to settings and hotel information. | 100% recorded with who, what, before/after, time; entries cannot be edited or deleted; retained 24 months | Must |
| NF2-T02 | The system shall log every custom micro assistant and custom nano helper submission, verification decision, enable/disable and edit, every SuperAdmin PMS API customisation activation and rollback, and every other task or action performed by the SuperAdmin (including cross-hotel data access and administrative actions), with who, target hotel (when applicable), what and when. | 100% logged with who and when, linked to the version or target object; entries cannot be edited or deleted; retained 24 months | Must |
| NF2-T03 | The system shall let the Owner, the Admin and the SuperAdmin search and filter hotel-level system audit logs in the control panel; an Owner or Admin sees only their own hotel's entries, while the SuperAdmin can select any hotel and view its hotel-level system audit log (with no separate cross-hotel system audit view). | Filter by date, user, area and event type (for the selected hotel); under 3 seconds for 30 days | Must |

#### 5.2.2 AI agent audit logs: default micro assistants

| ID | Requirement | Measure / target | Priority |
|---|---|---|---|
| NF2-T04 | The system shall store every default micro assistant run with input, default nano helper calls, output and timing. | 100% of runs stored with hotel, session, micro assistant, timestamps and per-step duration; retained 12 months; conversation content in run records is purged earlier if the hotel's retention period (NF1-T04) is shorter; a verified guest deletion request (NF1-T03) overrides the 12 months | Must |

#### 5.2.3 AI agent audit logs: custom micro assistants

| ID | Requirement | Measure / target | Priority |
|---|---|---|---|
| NF2-T05 | The system shall store every custom micro assistant run with input, custom nano helper calls, output and timing. | 100% of runs stored with hotel, session, micro assistant, verified version of the micro assistant and of each nano helper used, timestamps and per-step duration; retained 12 months; conversation content in run records is purged earlier if the hotel's retention period (NF1-T04) is shorter; a verified guest deletion request (NF1-T03) overrides the 12 months | Must |

#### 5.2.4 AI agent audit logs: search (default and custom)

| ID | Requirement | Measure / target | Priority |
|---|---|---|---|
| NF2-T06 | The system shall let hotel users and the SuperAdmin search and filter hotel-level AI agent audit logs (run records) in the control panel, with default and custom micro assistants in separate views; a hotel user sees only their own hotel's records, while the SuperAdmin can select any hotel and view its hotel-level run records (with no separate platform-level log view, and with every SuperAdmin access logged per NF2-T02). | Filter by date, intent, channel, status and micro assistant (for the selected hotel); custom view also filters by version; under 3 seconds for 30 days | Must |

### 5.3 NF3: Platform Security

| ID | Requirement | Measure / target | Priority |
|---|---|---|---|
| NF3-T01 | The system shall store keys and secrets securely. | Encrypted when stored and when sent; never shown in screens, replies or logs; can be changed at least every 90 days; automatic checks find 0 secrets in the code | Must |
| NF3-T02 | The system shall apply rate limiting and abuse protection on the chat widget. | Defaults: 30 messages/min per chat, 100 requests/min per visitor; requests over the limit refused; stricter on booking and payment | Must |
| NF3-T03 | The platform shall undergo a security review and penetration test. | Before launch and yearly; common web security risks covered; 0 open critical or high; medium fixed within 30 days | Must |
| NF3-T04 | The platform shall scan dependencies for vulnerabilities. | Every build; critical fixed in 7 days, high in 30 | Should |

### 5.4 NF4: Performance, Capacity and Reliability

| ID | Requirement | Measure / target | Priority |
|---|---|---|---|
| NF4-T01 | The system shall respond within latency targets and keep widget load overhead low. | 95% of replies within 3 s for FAQ, 5 s for booking steps, 6 s for availability and rates, 10 s for the alternatives search; the widget adds under 1 s to IBE page load | Must |
| NF4-T02 | The platform shall be load tested for concurrent chats. | 500 concurrent chats (about 2x expected peak), 95% of replies within targets, error rate under 1%; repeated before each major release | Must |
| NF4-T03 | The system shall use time limits, retries and a graceful fallback when the booking system or the AI service is down. | wait at most 8 s in total for the booking system and 8 s in total for the AI service, including up to 2 retries; clear fallback message to the guest after 8 s if one service is down and within 16 s at most if both are down; retries never create a duplicate booking or payment | Must |
| NF4-T04 | The platform shall be monitored with alerting. | 99.5% monthly availability; alert to the on-call person within 5 minutes when error rate exceeds 5% or booking system or AI service failures exceed 10% over 5 minutes | Must |
| NF4-T05 | The platform shall be backed up and recoverable. | Daily backups; recovery point 24 h, recovery time 4 h; restore tested quarterly | Should |

### 5.5 NF5: AI Quality, Testing and Release Governance

| ID | Requirement | Measure / target | Priority |
|---|---|---|---|
| NF5-T01 | The platform shall maintain an evaluation test set covering FAQ, availability, rates, booking and multilingual cases. | At least 300 cases (100 FAQ, 60 availability, 60 rates, 50 booking, 30 guardrail and manipulation); at least 25 of them in each supported language | Must |
| NF5-T02 | The platform shall run an automated regression before each release. | Under 30 minutes; software release blocked if any NF5-T03 target is missed, a cross-hotel access test fails (E12-T06) or a critical or high security finding is open (NF3-T03) | Must |
| NF5-T03 | The platform shall measure hallucination and price accuracy. | Price accuracy 100%; hallucination at most 2%; FAQ correctness 90%; intent recognition 95%; manipulation blocked 98%; booking flow 95% | Must |
| NF5-T04 | Each release shall follow a release checklist with staging and a rollback plan. | Every release passes staging; rollback within 15 minutes | Must |
| NF5-T05 | The system shall capture guest feedback ratings (thumbs / CSAT) for quality tracking. | 80% positive and CSAT 4.0 of 5; unhelpful answers reviewed weekly | Should |

## 6. Acceptance

- Each requirement is accepted when its measure or behaviour is demonstrated in staging.
- A software release (a new version going live) is blocked if any target in NF5-T03 is missed, a cross-hotel test fails (E12-T06) or a critical or high security finding is open (NF3-T03).
- Traceability: requirement IDs match the Final Epics and Tasks document and the product backlog, where each also has a user story and acceptance criteria.

## Appendix A: Rich element catalogue

Every element is rendered by the widget, works on mobile and desktop and follows the hotel's branding (E5). Default and custom micro assistants can use any element. The Final Epics and Tasks document shows which tasks use each element.

| Element | Purpose | Requirement |
|---|---|---|
| Quick-reply buttons | One-tap answers and choices | E3-T05 |
| Room and offer carousel | Swipeable cards with photo, occupancy, price and select button | E3-T06 |
| Date range picker / calendar | Pick check-in and check-out; shows unavailable and minimum-stay dates | E3-T07 |
| Guest count selector | Adults, children, child ages and rooms | E3-T11 |
| Rate and meal plan selector | Choose rate plan and meal plan, with options (such as RO / BB / HB / FB) taken from the PMS APIs | E3-T12 |
| Booking summary card | Stay details and total with confirm and edit | E3-T13 |
| In-chat form | Short validated form for several fields | E3-T14 |
| Payment button | Pay now button that opens PayPlus; shows status on return | E3-T15 |
| Booking confirmation card | Reference number and email-sent notice | E3-T16 |
| Feedback thumbs | Per-message thumbs up / down on each individual assistant answer | E3-T17 |
| Rate this chat modal | Entire-session satisfaction modal (1 to 5 star rating + optional comment up to 500 characters) opened from the widget options menu after the first guest message or at chat end | E3-T17 |
| Consent and privacy notice | Consent notice agreement, then email entry with an unticked marketing-email checkbox, before the first message | E3-T18 |