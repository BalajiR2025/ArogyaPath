# ArogyaPath

Care navigation research prototype for rural and underserved patients across 20 northern Tamil Nadu districts (`SERVICE_DISTRICTS`: `Chennai`, `Tiruvallur`, `Kancheepuram`, `Chengalpattu`, `Ranipet`, `Vellore`, `Tirupathur`, `Tiruvannamalai`, `Villupuram`, `Kallakurichi`, `Cuddalore`, `Krishnagiri`, `Dharmapuri`, `Salem`, `Namakkal`, `Erode`, `Tiruppur`, `Coimbatore`, `Nilgiris`, `Perambalur`).
Decision-support research prototype only — **not a medical device**. All patient, triage, scheme, and evaluation cohorts are synthetic (no real patient data), and bundled clinical/scheme YAML rules remain unapproved drafts.

**Facility Data & Attribution:** Real facility directory entries (`backend/app/facilities/seed/facilities_districts.csv`, `2,166` mapped facilities) are derived from OpenStreetMap via the Overpass API — **Map data © OpenStreetMap contributors** ([https://www.openstreetmap.org/copyright](https://www.openstreetmap.org/copyright)), made available under the Open Database License (ODbL).

See [PROJECT_SPEC.md](./PROJECT_SPEC.md) for the full specification and [RELEASE_CHECKLIST.md](./RELEASE_CHECKLIST.md) before any pilot or production release.

## Safety Invariants

- **I1**: The LLM can never lower a triage level (`final = max(rules, keywords, llm)`).
- **I2**: Any LLM error, timeout, or invalid JSON falls back to rules + keywords only, with `AMBER` at minimum.
- **I3**: `GREEN` is returned only when extraction is complete, no rule fired, and no clarifying question is open.
- **I4**: Every triage result stores rule IDs, versions, inputs, and a timestamp in the append-only SHA-256 hash-chained `audit_log`.
- **I5**: No real patient data anywhere; all patient, triage, and evaluation records are synthetic (`facilities_districts.csv` contains public OpenStreetMap directory records under ODbL).

## Architecture & Visual Preview

```mermaid
flowchart LR
    PWA["React PWA (ta/en)\nSOS 108 • Triage • Schemes\nASHA • /admin • /study"] --> API["FastAPI Backend\nRate Limit • Size Guard • RBAC\nAudit Hash Chain • Retention"]
    API --> Triage["Deterministic Rules + Keywords\n+ Escalate-Only LLM"]
    API --> Fac["Capability-Filtered Facilities\n+ OSM Leaflet Map"]
    API --> Sch["YAML Eligibility +\nFAISS/BM25 Grounded RAG"]
```

Additional UI screens and outputs:
- Primary patient PWA (`/`): 1-tap SOS (`tel:108`), Tamil/English & `A`/`A+`/`A++` controls, symptom triage wizard, facility Leaflet map, scheme readiness card PDF, and persistent emergency disclaimer footer.
- Clinician & Admin portal (`/admin`), Hospital Self-Report (`/hospital-update?token=...`), ASHA offline queue, and non-PII Usability Study (`/study`).
- Evaluation figures (`evaluation/results/fig_script_gap.pdf`) and 6 `booktabs` LaTeX tables under `evaluation/results/`.

## Documentation

- [Architecture](./docs/architecture.md)
- [Safety Case](./docs/safety-case.md)
- [Ethics & Limitations](./docs/ethics-and-limitations.md)
- [Data Sources](./docs/data-sources.md)
- [5-Minute Demo Script](./docs/demo-script.md)
- [Deployment Guide (Render / Railway)](./docs/deployment.md)
- [Dependency Audit Summary](./docs/dependency-audit.md)
- [Evaluation Guide](./evaluation/README.md)

## Quick Setup & Commands

```bash
cp .env.example .env
# PowerShell: Copy-Item .env.example .env
```

- **Fetch quantised ONNX models & build scheme index (~152 MB):**
  ```bash
  make models
  make index
  ```
- **Seed synthetic demo database, facilities, scheme index, and 5 scenarios:**
  ```bash
  make demo
  # or: cd backend && python scripts/seed_demo.py --ephemeral-passwords
  ```
- **Run full stack (Docker Compose):**
  ```bash
  make dev
  # or: docker compose up --build
  ```
  `VITE_API_BASE_URL` (default `http://127.0.0.1:8000`) is passed as a build arg to the frontend Dockerfile so the nginx-served PWA reaches the backend. Override it in `.env` if deploying behind a different host.
- **Run all tests (backend pytest, frontend lint & build, Playwright E2E, evaluation tests):**
  ```bash
  cd backend && pytest
  cd ../evaluation && pytest tests
  cd ../frontend && npm run lint && npm run build && npx playwright test
  ```
- **Run evaluation pipeline (dev split + LaTeX tables + 3.5" PDF figure):**
  ```bash
  make eval
  # or: python -m evaluation.run_eval
  ```
