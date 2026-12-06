# 01 — Architecture & Verified Tech Stack

## System Context Diagram

Exported figures: [fig_system_context.svg](file:///b:/Semester-8/Project/arogyapath/docs/report-pack/figures/fig_system_context.svg) | [fig_system_context.png](file:///b:/Semester-8/Project/arogyapath/docs/report-pack/figures/fig_system_context.png)

```mermaid
flowchart LR
    Patient["Patient / Family PWA (React 19, ta/en, Leaflet OSM)"] -->|HTTPS JSON + Bearer JWT| API["FastAPI Backend (Rate Limit, Size Guard, RBAC, Consent)"]
    ASHA["ASHA Field Worker (IndexedDB Queue)"] -->|HTTPS /sync/batch| API
    ClinAdmin["Clinician / Admin Portal (/admin)"] -->|HTTPS RBAC JWT| API
    Hosp["Hospital Desk (/hospital-update)"] -->|Signed Token POST| API
    API --> Triage["Deterministic Triage Engine (Keywords, Lexicon, 45 Rules, I1-I4)"]
    Triage -.->|JSON Extract & Escalate Only| LLM["LLMProvider (Gemini / Ollama / Fake)"]
    API --> Fac["Facility Recommender (16 Caps, Tier Gated, 2,166 OSM)"]
    API --> Sch["Schemes Engine (YAML Eligibility + BM25/FAISS RAG)"]
    API --> Path["Case Pathway & Reminders (9 States + APScheduler)"]
    Triage --> DB[("SQLite Dev / Postgres 16 (16 Tables + Hash-Chained audit_log)")]
    Fac --> DB
    Sch --> DB
    Path --> DB
```
*Evidence*: `[backend/app/main.py:create_app]`, `[backend/app/core/security_middleware.py]`, `[facts.json:api_and_schema]`.

---

## Deterministic Triage Pipeline Diagram

Exported figures: [fig_triage_pipeline.svg](file:///b:/Semester-8/Project/arogyapath/docs/report-pack/figures/fig_triage_pipeline.svg) | [fig_triage_pipeline.png](file:///b:/Semester-8/Project/arogyapath/docs/report-pack/figures/fig_triage_pipeline.png)

```mermaid
flowchart TD
    In["1. Patient Input + Demographics (ta / en / Tanglish)"] --> San["2. Sanitisation + Regex PII Redaction"]
    San --> KW["3. Negation-Aware Keyword Match (21 entries, 180 phrases)"]
    KW -->|RED hit| Short["Short-Circuit RED (Bypass LLM Extraction)"]
    KW -->|No RED hit| Norm["4. Tanglish Lexicon Normalise (48 mappings)"]
    Norm --> Ext["5. LLM Closed-Ontology Extraction (70 IDs, 6s timeout)"]
    Ext -->|Error / Timeout / Bad JSON| Fallback["Invariant I2 Fallback (Rules+KW >= AMBER)"]
    Ext -->|Valid JSON| Rules["6. YAML Rule Engine (45 rules; prod approved-only)"]
    Fallback --> Rules
    Rules --> Q["7. Clarifying Questions (Max 3 of 11)"]
    Q --> Esc["8. Escalate-Only LLM Check (Cannot lower: I1)"]
    Esc --> Merge["9. I1 Max-Level & I3 No-GREEN-If-Incomplete Guards"]
    Short --> Merge
    Merge --> Audit["10. Persist Case, RuleHits & SHA-256 audit_log (I4)"]
```
*Evidence*: `[backend/app/triage/service.py:TriageService._run_pipeline]`, `[facts.json:triage]`.

---

## Request Sequences: Emergency Mode & Scheme Question

Exported figures: [fig_request_sequences.svg](file:///b:/Semester-8/Project/arogyapath/docs/report-pack/figures/fig_request_sequences.svg) | [fig_request_sequences.png](file:///b:/Semester-8/Project/arogyapath/docs/report-pack/figures/fig_request_sequences.png)

```mermaid
sequenceDiagram
    participant U as Patient Browser
    participant API as FastAPI Backend
    participant IDX as In-Memory FacilityIndex
    participant RAG as BM25 + FAISS RAG
    participant LLM as Gemini / Ollama

    rect rgb(254, 242, 242)
      U->>API: GET /emergency/nearest?lat=...&lon=...
      API->>IDX: Snapshot locked lookup (<300ms target)
      IDX-->>API: Tier-filtered 24x7 + mapped_call_to_confirm
      API-->>U: 200 JSON Recommendations + Sources
    end
    rect rgb(230, 243, 245)
      U->>API: POST /schemes/ask {question, language}
      API->>RAG: Hybrid BM25 + FAISS search
      alt Best similarity < 0.35
        RAG-->>U: Refusal + Helpline (104 / 1800-425-3993)
      else Top chunks >= 0.35
        RAG->>LLM: Strict JSON grounded prompt
        LLM-->>RAG: {supported, answer, used_chunk_ids}
        RAG-->>U: Grounded answer + doc_title, page, source_url
      end
    end
```
*Evidence*: `[backend/app/api/facilities.py]`, `[backend/app/facilities/index.py]`, `[backend/app/schemes/rag.py]`.

---

## Deployment Architecture

Exported figures: [fig_deployment.svg](file:///b:/Semester-8/Project/arogyapath/docs/report-pack/figures/fig_deployment.svg) | [fig_deployment.png](file:///b:/Semester-8/Project/arogyapath/docs/report-pack/figures/fig_deployment.png)

```mermaid
flowchart LR
    FE["frontend container (Vite :5173 / Nginx :4173)"] -->|HTTP / Proxy| BE["backend container (alembic upgrade + uvicorn :8000)"]
    BE --> PG[("postgres:16-alpine (:5432) / SQLite dev")]
    BE --> IDX["FAISS + chunks_meta.json"]
    BE -.->|Optional HTTPS| EXT["Gemini API / Ollama (:11434)"]
```
*Evidence*: `[docker-compose.yml]`, `[backend/Dockerfile]`, `[frontend/Dockerfile]`, `[docs/deployment.md]`.

---

## Exact Verified Tech Stack

Generated directly from [requirements.txt](file:///b:/Semester-8/Project/arogyapath/backend/requirements.txt), [package-lock.json](file:///b:/Semester-8/Project/arogyapath/frontend/package-lock.json), [package.json](file:///b:/Semester-8/Project/arogyapath/frontend/package.json), and [docker-compose.yml](file:///b:/Semester-8/Project/arogyapath/docker-compose.yml) `[facts.json:stack]`, `[figures/table_stack_versions.csv]`:

| Layer | Component | Verified Version / Image | Source File |
| --- | --- | --- | --- |
| Runtime | Python | `3.13.1` (spec targets `>=3.11`) | `[facts.json:stack.python_runtime]` |
| Backend Web | FastAPI | `0.141.1` | `[backend/requirements.txt:L4]` |
| Validation | Pydantic / pydantic-settings | `2.13.4` / `2.15.0` | `[backend/requirements.txt:L8-L9]` |
| ORM / Migrations | SQLAlchemy / Alembic / psycopg | `2.0.54` / `1.20.0` / `3.2.6` | `[backend/requirements.txt:L1,L7,L17]` |
| ASGI Server / HTTP | Uvicorn / httpx | `0.53.0` / `0.28.1` | `[backend/requirements.txt:L5,L18]` |
| RAG & Embeddings | faiss-cpu / sentence-transformers / pypdf | `1.16.1` / `6.3.0` / `6.19.0` | `[backend/requirements.txt:L3,L10,L16]` |
| Scheduler & PDFs | APScheduler / reportlab / qrcode / PyYAML | `3.11.3` / `4.1.0` / `7.4.2` / `6.0.3` | `[backend/requirements.txt:L2,L13-L15]` |
| Backend Testing | pytest / hypothesis | `9.1.1` / `6.170.28` | `[backend/requirements.txt:L6,L11]` |
| Database Container | PostgreSQL (Docker Compose) | `postgres:16-alpine` | `[docker-compose.yml:L3]` |
| Frontend UI | React / React DOM | `19.3.1` locked (`^19.0.0` declared) | `[facts.json:stack.frontend_dependencies]` |
| Build & Styling | Vite / TypeScript / Tailwind CSS | `6.4.6` / `5.9.3` / `4.3.5` locked | `[facts.json:stack.frontend_dev_dependencies]` |
| PWA / Maps / i18n / Icons | vite-plugin-pwa / Leaflet / i18next / lucide-react | `0.21.2` / `1.9.4` / `24.2.3` / `1.88.0` locked | `[facts.json:stack.frontend_dependencies]` |
| Frontend E2E & A11y | Playwright / `@axe-core/playwright` | `1.65.2` / `4.14.1` locked | `[facts.json:stack.frontend_dev_dependencies]` |
