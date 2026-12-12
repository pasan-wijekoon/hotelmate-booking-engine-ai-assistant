## Local setup

```powershell
cd backend
uv sync --group dev
uv run backend
```

The start command runs the API on `0.0.0.0:8000`.

Copy `.env.example` to `.env` and configure `DATABASE_CONNECTION_URL` to point to the local MongoDB Community Server replica set.
For development, the default URI is `mongodb://127.0.0.1:27017`.
Initialize a local one-node replica set only if change streams are required:

```javascript
rs.initiate({
  _id: "rs0",
  members: [{ _id: 0, host: "127.0.0.1:27017" }]
})
```

The backend uses mock hotel and control login behavior only in development. Configure
`PMS_SERVICE_URL`, `PMS_CREDENTIAL_ENCRYPTION_KEY`, and `CONTROL_PANEL_TOKEN_SECRET`
for an integrated environment.

### Outbound gateway

All outbound HTTP goes through `backend.gateway`; importing an HTTP client anywhere
else fails the test suite. The origin of `PMS_SERVICE_URL` is allowed automatically
and other https origins go in `EGRESS_ALLOWED_ORIGINS`. Every URL must use https,
except origins listed in `EGRESS_DEVELOPMENT_PRIVATE_ORIGINS` (for example a local mock PMS). The backend
refuses to start if another http origin is configured.

### Mode registry

Every component has a caller ID and a control mode (R rules, M language, G governed,
H human), listed in `backend/gateway/registry.py`. Run each component inside its
scope; a guest-turn gateway call outside one is refused.

```python
with registry.running("booking"):
    await gate.run("booking", Helper.CREATE_RESERVATION, call, target)
```

Set `AI_SERVICE_ORIGINS` to the https origins of the AI service. They are
allow-listed, and only M and G components may call them. An AI client that does not
send through the gateway must call `check_ai_call()` before each request.

### Generate backend secrets

Create both secrets locally with Python's `secrets` module. Run these commands from
the `backend` directory in PowerShell; each prints a cryptographically random value:

```powershell
python -c "import secrets; print(secrets.token_urlsafe(48))"
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

Use the first output for `CONTROL_PANEL_TOKEN_SECRET` and the second for
`PMS_CREDENTIAL_ENCRYPTION_KEY` in `backend/.env`. The Fernet key must be generated
with `Fernet.generate_key()`; do not substitute a generic random string. Keep both
values private and store production values in your deployment secret manager.

Keep each key stable after deployment. Changing `CONTROL_PANEL_TOKEN_SECRET`
invalidates existing control-panel tokens. Changing `PMS_CREDENTIAL_ENCRYPTION_KEY`
prevents the backend from decrypting PMS credentials already stored in MongoDB;
rotate it only as part of a credential re-encryption/migration. Never commit
`backend/.env` or use the example development token in a deployed environment.
