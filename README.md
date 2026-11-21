# HotelMate Booking Engine AI Assistant

conversational AI platform for hotel booking engines — empowering guests to discover rooms, compare rate and meal plans, book seamlessly via PMS integration, and unlock personalized upselling within a governed, secure environment.

---

## Features

- **Autonomous Multi-Agent System** — 8 specialized ReAct agents coordinating dynamically via an agent catalog without rigid routing tables or keyword classifiers.
- **Direct PMS Integration** — Real-time synchronization with HotelMate Property Management System (PMS) for live room availability, dynamic rates, and instant reservations.
- **Dynamic Upselling & Packages** — Context-aware add-ons (breakfast, spa, airport transfers, room upgrades) presented naturally during checkout.
- **Enterprise AI Governance** — Built-in Agent Governance Toolkit enforcing input safety filters, tool execution validation, loop thresholds, and output compliance.
- **Secure Hosted Payments** — Out-of-band payment sessions via PayPlus hosted payment page with asynchronous polling; zero raw credit card data touches the assistant.
- **Custom Specialized Agents** — Hotel owners can build reusable specialized agents connected to external hotel services (e.g., local tours, wellness, concierge) via custom tools.
- **Full Observability & Auditing** — End-to-end tracing with Langfuse, token usage metrics, latency tracking, and immutable audit logs.
- **Guest Privacy & Compliance** — GDPR/CCPA data retention workflows, automatic chat transcript emails, and masked guest PII in staff administration panels.

---

## Architecture Overview

The platform is designed around a **7-Layer Architecture** decoupling user presentation from autonomous agent execution, governance policies, and external hotel services:

```mermaid
flowchart TD
    L1["Layer 1: Presentation (Guest Chat Widget & Admin Control Panel)"]
    L2["Layer 2: Security Gate (Origin, Rate Limit & Injection Filters)"]
    L3["Layer 3: Agentic AI Service (Microsoft Agent Framework + ReAct Agents)"]
    L4["Layer 4: Governance (Agent Governance Toolkit & Policy Engine)"]
    L5["Layer 5: Tools & Actions (PMS Connectors, Custom Tools, PayPlus Poller)"]
    L6["Layer 6: Data & External Services (PMS APIs, PayPlus, OpenRouter / Ollama, Langfuse)"]
    L7["Layer 7: Persistence (MongoDB Sessions, Config & Audit Stores)"]

    L1 --> L2 --> L3 --> L4 --> L5 --> L6
    L3 -. State & Audit .-> L7
```

---

## Tech Stack

| Layer | Technology |
|---|---|
| **Presentation** | React (Embeddable Guest Widget & Control Panel Dashboard) |
| **Agentic AI Core** | Python + Microsoft Agent Framework (ReAct pattern) |
| **LLM Reasoning** | OpenRouter cloud model or Ollama local model |
| **Governance & Safety** | Agent Governance Toolkit (Rule-based Pre/Post Filters) |
| **Database** | MongoDB (Chat Sessions, Configuration & Audit Stores) |
| **Knowledge Base** | Vector DB / Embedding Store (Hotel Information RAG) |
| **Observability** | Langfuse (Agent Runs, Tool Calls & Traceability) |
| **External Integrations** | HotelMate PMS REST APIs & PayPlus Hosted Gateway |

---

## Core ReAct Agents

The assistant relies on eight independent, collaborative ReAct (Reasoning + Acting) agents:

| Agent | Responsibility | Key Tools |
|---|---|---|
| **Welcome Agent** | Greets guests, reads the dynamic agent catalog, and initiates routing | `inspect_catalog`, `handoff` |
| **Hotel Information Agent** | Answers questions regarding hotel amenities, policies, and location | `query_hotel_rag`, `get_amenities` |
| **Availability Check Agent** | Verifies real-time room availability for requested dates and occupancy | `check_pms_availability` |
| **Rate Plan Selection Agent** | Compares non-refundable, flexible, and promotional rate options | `get_rate_plans` |
| **Meal Plan Selection Agent** | Details and attaches meal packages (room-only, B&B, half-board, all-inclusive) | `get_meal_plans` |
| **Upselling Agent** | Recommends contextually relevant extras (airport pickup, spa vouchers) | `get_packages`, `quote_package` |
| **Booking Agent** | Collects reservation guest details and registers bookings in the PMS | `create_pms_reservation` |
| **Payment Agent** | Generates secure PayPlus payment sessions and monitors transaction confirmation | `create_payplus_session`, `poll_payment_status` |

---

## Getting Started

> Run all commands from inside `backend` or `frontend` — not from the repo root.

### Prerequisites

- **Python**: 3.11 or higher
- **Node.js**: 18.x or higher
- **MongoDB**: 6.0+ instance
- **Ollama**: Installed and running locally (`ollama run mistral` or preferred model)

---

### Backend (Agentic AI Service)

```bash
cd backend
python -m venv .venv

# On Linux/macOS:
source .venv/bin/activate
# On Windows (PowerShell):
.venv\Scripts\Activate.ps1

pip install -r requirements.txt
python main.py
```

Create a `.env` file in `backend/` using `.env.example` as reference:

```env
PORT=8000
NODE_ENV=development

# Database
MONGO_URI=mongodb://localhost:27017/hotelmate_ai

# LLM Reasoning (choose exactly one mode)
LLM_LOCAL=true
LLM_CLOUD=false
OPENROUTER_API_KEY=
OPENROUTER_MODEL=google/gemma-4-26b-a4b-it:free
OLLAMA_BASE_URL=http://localhost:11434
OLLAMA_CHAT_MODEL=mistral

# PMS Integration
HotelMate_PMS_BASE_URL=https://api.hotelmate.example.com
HotelMate_PMS_ACCESS_TOKEN=your_hotelmate_pms_token

# Observability
LANGFUSE_PUBLIC_KEY=your_langfuse_public_key
LANGFUSE_SECRET_KEY=your_langfuse_secret_key
LANGFUSE_HOST=http://localhost:3000

```

The Payment agent currently creates hosted PayPlus sessions through
`POST /api/payplus/payment-session`. It does not accept card details, process
webhooks, poll payment status, or create the PMS booking after payment; those
flows require additional provider contracts and orchestration.

---

### Frontend (Widget & Control Panel)

```bash
cd frontend
npm install
npm run dev
```

Platform targets:
- Development Server: `npm run dev`
- Production Build: `npm run build`
- Preview Build: `npm run preview`


> ```
---

## Documentation

Comprehensive design and requirement specifications are maintained under [`documentations/`](documentations/):

- **Software Requirements Specification**: [`documentations/Hotelmate_Booking_Engine_AI_Assistant_SRS.md`](documentations/Hotelmate_Booking_Engine_AI_Assistant_SRS.md)
- **Data Flow & Technical Design**: [`documentations/Hotelmate_Booking_Engine_AI_Assistant_DFD.md`](documentations/Hotelmate_Booking_Engine_AI_Assistant_DFD.md)
- **Architecture Diagrams**: [`documentations/assets/DFD/`](documentations/assets/DFD/)

---

## License

This project is licensed under the terms of the [MIT License](License).


---

## Troubleshooting LLM Issues

If you experience chat delays, timeouts, or error messages when sending messages, use this checklist to diagnose and resolve LLM connectivity issues.

### Quick Diagnosis

1. **Check LLM Health Status**
   ```bash
   curl http://localhost:5000/api/health/llm
   ```
   This endpoint returns the current LLM configuration and connectivity status.

2. **Review Backend Logs**
   When the backend starts, it validates LLM connectivity and logs the results:
   ```
   ✅ Openrouter LLM is healthy and responding
   ```
   or
   ```
   ❌ Openrouter configuration error: llm_auth: OpenRouter authentication failed
   ```

### Common Error Codes & Solutions

| Error Code | Meaning | Solution |
|---|---|---|
| `llm_auth` | API authentication failed | Check `OPENROUTER_API_KEY` in `backend/.env`<br>Get your key from [openrouter.ai/keys](https://openrouter.ai/keys) |
| `llm_rate_limit` | Too many requests | Wait 1-2 minutes and try again<br>Consider upgrading to paid tier for higher limits |
| `llm_unavailable` | Network/connectivity issue | Check internet connection<br>Verify OpenRouter is accessible<br>Try switching to `LLM_LOCAL=true` |
| `llm_timeout` | Request took too long | OpenRouter may be slow; retry<br>Check your network latency |
| `llm_server_error` | OpenRouter service issue | Wait a few minutes<br>Check [OpenRouter status page](https://status.openrouter.ai/) |
| `worker_error` | Backend processing error | Check backend logs for details<br>Restart the backend service |

### Configuration Checklist

#### For Cloud LLM (OpenRouter)

1. **Verify .env configuration** (`backend/.env`):
   ```env
   LLM_LOCAL=false
   LLM_CLOUD=true
   OPENROUTER_API_KEY=sk-or-v1-...  # Your actual API key
   OPENROUTER_MODEL=google/gemma-4-26b-a4b-it:free
   OPENROUTER_BASE_URL=https://openrouter.ai/api/v1
   ```

2. **Validate API key**:
   - Visit [openrouter.ai/keys](https://openrouter.ai/keys)
   - Ensure your key is active and has available credits
   - Check rate limits for free tier models

3. **Test connectivity**:
   ```bash
   curl https://openrouter.ai/api/v1/models \
     -H "Authorization: Bearer YOUR_API_KEY"
   ```

#### For Local LLM (Ollama)

1. **Verify .env configuration** (`backend/.env`):
   ```env
   LLM_LOCAL=true
   LLM_CLOUD=false
   OLLAMA_BASE_URL=http://localhost:11434
   OLLAMA_CHAT_MODEL=mistral
   ```

2. **Check Ollama is running**:
   ```bash
   ollama list
   ollama ps
   ```

3. **Ensure model is available**:
   ```bash
   ollama pull mistral  # or your configured model
   ```

4. **Test Ollama API**:
   ```bash
   curl http://localhost:11434/api/tags
   ```

### Error Message Examples

**User sees**: "Service configuration error. Please contact support."
- **Cause**: OpenRouter API key is missing or invalid
- **Fix**: Set `OPENROUTER_API_KEY` in `backend/.env`

**User sees**: "AI service temporarily unavailable. Please try again shortly."
- **Cause**: Network connectivity issue or OpenRouter is down
- **Fix**: Check internet connection; verify OpenRouter status

**User sees**: "Too many requests right now. Please wait a moment and try again."
- **Cause**: Rate limit exceeded (common with free tier)
- **Fix**: Wait 1-2 minutes; consider paid tier for higher limits

**User sees**: "The AI is taking longer than usual. Please try again."
- **Cause**: Timeout after 60 seconds (OpenRouter free tier can be slow)
- **Fix**: Retry the request; consider using a paid model for faster responses

### Advanced Debugging

1. **Enable detailed logging**:
   Logs are written to console by default. Look for lines like:
   ```
   [ERROR] backend.coordinator.llm: OpenRouter HTTP 401 error: ...
   [ERROR] backend.coordinator.coordinator_agent: LLM error for session ...: llm_auth
   ```

2. **Inspect worker process errors**:
   If chat sessions fail to start, check for:
   ```
   [ERROR] Unable to start chat worker for session ...
   ```

3. **Monitor network requests**:
   Use browser DevTools Network tab to inspect:
   - POST `/api/chat/stream` - Should return SSE events
   - Look for `event: error` with specific error codes

### Switching Between Cloud and Local

To switch from OpenRouter to Ollama (or vice versa):

1. **Edit `backend/.env`**:
   ```env
   # For cloud (OpenRouter):
   LLM_LOCAL=false
   LLM_CLOUD=true
   
   # OR for local (Ollama):
   LLM_LOCAL=true
   LLM_CLOUD=false
   ```

2. **Restart the backend**:
   ```bash
   # Stop current process (Ctrl+C)
   python main.py
   ```

3. **Verify health**:
   ```bash
   curl http://localhost:5000/api/health/llm
   ```

### Getting Help

If issues persist after following this guide:

1. Check the backend console logs for detailed error messages
2. Test LLM connectivity using the health endpoint
3. Verify your configuration matches the examples above
4. Review [OpenRouter documentation](https://openrouter.ai/docs) for API-specific issues

**Note**: The system does NOT automatically fall back between cloud and local modes. Only the configured LLM provider (as set in `.env`) will be used.

