# Free-Tier Deployment Guide (Render or Railway)

ArogyaPath separates the FastAPI backend (`backend/Dockerfile`) and React PWA frontend (`frontend/Dockerfile`) so both deploy cleanly on free-tier container hosts (Render Web Service + Static/Docker Site or Railway).

---

## 1. Required Environment Variables

Configure these via your host's secret/environment panel — **never commit secrets to git**:

| Variable | Required | Example / Default | Purpose |
| --- | --- | --- | --- |
| `ENVIRONMENT` | Yes | `production` | Enforces approved-only rules (`allow_draft_rules` ignored in prod) |
| `ALLOW_DRAFT_RULES` | Yes | `false` | Must be `false` in production |
| `DATABASE_URL` | Yes | `postgresql+psycopg://user:pass@host:5432/arogyapath` | Managed PostgreSQL connection URL |
| `JWT_SECRET` | Yes | `openssl rand -hex 32` | HMAC-SHA256 signing key for auth & hospital tokens |
| `LLM_PROVIDER` | Yes | `gemini` (or `none`) | `gemini`, `ollama`, or `none` (rules+keywords only) |
| `GEMINI_API_KEY` | If Gemini | *(secret)* | Google Gemini API key |
| `GEMINI_MODEL` | Optional | `gemini-2.0-flash` | Gemini model ID |
| `CORS_ORIGINS` | Yes | `["https://arogyapath-ui.onrender.com"]` | JSON array of allowed frontend origins |
| `PUBLIC_APP_URL` | Yes | `https://arogyapath-ui.onrender.com` | Base URL for shareable timelines & hospital self-report links |
| `RATE_LIMIT_ENABLED` | Optional | `true` | Sliding-window rate limit on public endpoints |
| `MAX_REQUEST_BYTES` | Optional | `1048576` | 1 MiB JSON request size limit (`10485760` for scheme PDF upload) |
| `TRIAGE_RETENTION_DAYS` | Optional | `30` | Days before raw text/location are purged from `triage_sessions` |
| `RETENTION_PURGE_ENABLED` | Optional | `true` | Runs startup retention cleanup |
| `PORT` | Host-set | `8000` | Injected automatically by Render/Railway |

Frontend build-time / Vite variable (when hosting frontend separately from API origin):
- `VITE_API_BASE_URL=https://arogyapath-api.onrender.com`

---

## 2. Deploy on Render (Free Tier)

1. **PostgreSQL**: Create a free Render PostgreSQL instance and copy its Internal Database URL (`postgresql://...` -> change scheme to `postgresql+psycopg://...`).
2. **Backend Web Service**:
   - Root Directory: `backend`
   - Runtime: `Docker` (`backend/Dockerfile`)
   - Health Check Path: `/health`
   - Set environment variables from Section 1.
   - `backend/Dockerfile` automatically runs `alembic upgrade head` before starting `uvicorn`.
   - Run one-off shell after first deploy to seed accounts/facilities/index (with `SEED_*_PASSWORD` set temporarily in shell):
     ```bash
     python scripts/seed_users.py
     python -m app.facilities.importer
     python -m app.schemes.indexer
     ```
3. **Frontend Static Site (or Docker Web Service)**:
   - Option A (Static Site): Root Directory `frontend`, Build Command `npm ci && npm run build`, Publish Directory `dist`, Rewrite `/* -> /index.html`, env `VITE_API_BASE_URL=https://<backend>.onrender.com`.
   - Option B (Docker): Root Directory `frontend`, `frontend/Dockerfile` (`nginx.conf` handles SPA fallback and security headers).

---

## 3. Deploy on Railway

1. Create a Railway project with a **PostgreSQL** service.
2. Add service from repo -> Root Directory `backend` -> Railway detects `backend/Dockerfile`.
   - Reference `${{Postgres.DATABASE_URL}}` (converted to `postgresql+psycopg://...` if needed) and configure variables in Section 1.
   - Healthcheck Path: `/health`.
3. Add second service -> Root Directory `frontend` -> Railway detects `frontend/Dockerfile` (or static build with `VITE_API_BASE_URL`).

---

## 4. Post-Deploy Verification

```bash
curl -fsS https://<your-backend-host>/health
# {"status":"ok","service":"arogyapath-backend","database":"ok"}

curl -fsS https://<your-backend-host>/version
# {"service":"arogyapath-backend","version":"0.1.0","environment":"production",...}
```
