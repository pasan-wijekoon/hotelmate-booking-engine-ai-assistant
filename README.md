# HotelMate Booking Engine AI Assistant

HotelMate is a React chat widget and control panel backed by a FastAPI service. The assistant can answer hotel questions using indexed hotel documents and query PMS data. The repository also contains booking and payment workflow code, but guest reservation writes and payment completion must remain disabled until the PMS contracts are verified (see ADR-035).

## Current capabilities

- Guest chat streams status, reply, UI, completion, and error events over server-sent events.
- A Coordinator uses a catalog of seven built-in agents and hotel-specific specialized agents. Specialized agent records are stored in MongoDB; tool source files are stored on the backend filesystem.
- Hotel information files can be uploaded, approved, and indexed in a local ChromaDB collection using Ollama embeddings.
- The PMS supplies room, rate, meal-plan, hotel, login, and payment-session data through HTTP APIs.
- A payment tool can request a hosted PayPlus checkout URL through the PMS. Raw card data is not accepted by this service. Payment status and booking completion are not confirmed features until the PMS contracts are verified.
- The control panel supports PMS-backed login, hotel information, widget configuration, specialized agents, and chat session review.
- Langfuse tracing is optional and disabled by default. MongoDB holds sessions, agent state, configuration, and audit/guardrail records.

## Architecture

```mermaid
flowchart LR
    Browser[React guest widget and control panel] --> API[FastAPI routes]
    API --> Runtime[Per-chat Coordinator process]
    Runtime --> LLM[NVIDIA NIM chat API]
    Runtime --> Tools[Governed tools]
    Tools --> PMS[HotelMate PMS APIs]
    Tools --> RAG[ChromaDB hotel index]
    RAG --> Embed[Ollama embeddings]
    API --> Mongo[(MongoDB)]
    Runtime -. optional sanitized traces .-> LF[Langfuse]
    PMS --> PayPlus[Hosted PayPlus checkout]
```

The Coordinator is the single guest-facing reply writer. It reasons over a catalog and invokes tools; specialized agents are runtime-created from live MongoDB records. Governance checks include prompt-injection detection, tool and state validation, bounded execution, masking, and reply fact checks. See the [DFD](documentations/Hotelmate_Booking_Engine_AI_Assistant_DFD.md) and [ADR](documentations/Hotelmate_Booking_Engine_AI_Assistant_ADR.md) for detail.

## Technology

| Area | Implementation |
|---|---|
| Frontend | React 19, TypeScript, Vite |
| Backend | Python 3.12+, FastAPI, Microsoft Agent Framework |
| Chat model | NVIDIA NIM, OpenAI-compatible API |
| Hotel information retrieval | ChromaDB with Ollama embeddings |
| Persistence | MongoDB with Beanie/PyMongo |
| Integrations | HotelMate PMS; hosted PayPlus checkout created by PMS |
| Optional observability | Langfuse |

## Requirements

- Python 3.12 or newer and `uv`
- Node.js compatible with the Vite version in `frontend/package-lock.json`
- MongoDB
- NVIDIA NIM API key for chat
- Ollama and the configured embedding model for hotel-information indexing
- PMS API URL and access token for PMS-backed features

## Run locally

### Backend

```powershell
cd backend
uv sync
Copy-Item .env.example .env
uv run start
```

The backend defaults to `127.0.0.1:8000`; set `HOST` and `PORT` in `backend/.env` as needed. `backend/pyproject.toml` is the dependency source of truth. Configure `NVIDIA_API_KEY`, `MONGODB_URL`, `MONGODB_DB_NAME`, and PMS settings in `.env`. See [backend/.env.example](backend/.env.example).

### Frontend

```powershell
cd frontend
npm ci
Copy-Item .env.example .env
npm run dev
```

The frontend reads `VITE_BACKEND_API_BASE_URL` and `VITE_PMS_API_BASE_URL`. Available scripts are `dev`, `build`, `lint`, and `preview`.

## API and integration notes

- Chat stream: `POST /api/chat/stream` (SSE).
- LLM health: `GET /api/health/llm`.
- The payment adapter calls PMS `GET /api/hotelipg` and `POST /api/payplus/payment-session`; the PMS response must provide an HTTPS checkout URL in `data.link`.
- Do not treat a redirect as authoritative payment confirmation. Do not report a completed reservation based on the unverified reservation endpoints. See [ADR-035](documentations/Hotelmate_Booking_Engine_AI_Assistant_ADR.md#adr-035-map-guest-tools-to-verified-pms-api-contracts).

## Documentation

- [SRS](documentations/Hotelmate_Booking_Engine_AI_Assistant_SRS.md): target requirements with current implementation status.
- [DFD](documentations/Hotelmate_Booking_Engine_AI_Assistant_DFD.md): current architecture, data flows, and explicitly marked target flows.
- [ADR](documentations/Hotelmate_Booking_Engine_AI_Assistant_ADR.md): decisions, proposals, and contract constraints.
- [Database design](documentations/Hotelmate_Database_Design.md)
- [DFD diagrams](documentations/assets/DFD/)

## License

See [License](License).
