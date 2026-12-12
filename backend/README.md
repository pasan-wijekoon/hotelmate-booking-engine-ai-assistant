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
