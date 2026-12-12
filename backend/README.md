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
