# HotelMate IBE AI Assistant

An AI chat assistant built into the hotel Internet Booking Engine (IBE). Guests can check availability and rates, ask questions, and complete a booking and payment without leaving the chat.

## Overview

The assistant serves multiple hotels (tenants). It reads each hotel's live rooms, rates and bookings from the hotel's property management system (PMS) and takes payment through PayPlus. Hotels configure it through a control panel, and the HotelMate platform team manages and verifies the AI components that run for guests.

## Scope
 
**First version:** IBE chat channel only.
 
**Future:** WhatsApp, Facebook Messenger, Telegram, inbound email, voice, and CRM integration (Salesforce, HubSpot).

## Key Features

- **Conversational booking and payment:** full booking flow in chat, with PayPlus payment and email confirmation.
- **Live availability and rates:** real-time PMS data, alternatives for sold-out dates, meal plans, packages and upsells.
- **Rich chat elements:** quick replies, room carousel, date picker, guest selector, booking summary and payment button.
- **Micro assistants and nano helpers:** default ones are provided by the platform; hotels can build custom ones, which run only after SuperAdmin verification.
- **Grounded answers:** replies come only from hotel information and live data, and every price is checked against the PMS.
- **Multilingual:** English, Sinhala, Tamil, German, French and Lithuanian.
- **Conversion tools:** abandoned-booking recovery emails, payment reminders and lead capture.
- **Branding:** colours, logo, persona and welcome messages.
- **Privacy and audit:** consent, data export and deletion, retention policies, and system and AI agent audit logs.

## Roles
 
| Role | Responsibility |
|---|---|
| Guest | Chats, checks rates, books and pays |
| Admin | Manages hotel information, assistants, conversations and leads |
| Owner | Sets policies, branding and controls |
| SuperAdmin | Verifies and enables custom components, manages platform defaults |

## Integrations
 
- Hotel PMS (availability, rates, bookings)
- PayPlus (payment page; its result is the source of truth for payment status)
- Email service (confirmations, transcripts, one-time codes, reminders)
- AI service

## Key Constraints
 
- The widget is installed in the IBE only, not on other hotel website pages.
- Card data never enters the chat, database, logs or AI prompts.
- Hotel data is isolated per tenant.
- Custom micro assistants and nano helpers do not run until verified and enabled by the SuperAdmin.
- Guests cannot modify or cancel bookings in chat; they contact the hotel.
- If the PMS is unavailable, the assistant cannot quote or book and tells the guest so.

## Documentation

- `HotelMate_IBE_AI_Assistant_SRS.md`: full requirements specification
- `HotelMate_IBE_AI_Assistant_DFD.md`: full Design specification
- `HotelMate_IBE_AI_Assistant_Database_Design.md`: full database design
- `backend/README.md`: local backend and MongoDB replica-set setup

## License
 
This project is licensed under the terms described in the [LICENSE](LICENSE) file.

