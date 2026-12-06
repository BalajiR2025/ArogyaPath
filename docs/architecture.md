# ArogyaPath Architecture

ArogyaPath is a bilingual (Tamil / English / Romanised Tanglish) rural care-navigation research prototype built with a React TypeScript PWA frontend, a FastAPI + SQLAlchemy 2 backend, a deterministic triage safety engine, capability-aware facility routing, and grounded scheme RAG/eligibility modules.

## 1. System Architecture

```mermaid
flowchart LR
    Patient["Patient / Family / ASHA PWA\n(React + Vite + Tailwind + i18next + Leaflet)"] -->|HTTPS + SecurityHeaders| API["FastAPI Backend\n(Rate Limit, Size Guard, RBAC, Consent)"]
    Admin["Clinician / Admin Portal\n(/admin & /hospital-update)"] --> API
    Study["Usability Study (/study)\nNon-PII Task Timing + SUS"]

    API --> Triage["Deterministic Triage Pipeline\n(Keywords -> Normalise -> Rules -> Questions -> I1-I3)"]
    Triage -. "JSON Extraction & Escalate-Only" .-> LLM["LLMProvider Interface\n(Gemini / Ollama)"]
    API --> Facilities["Facility Recommender\n(24x7 & Capability Filter -> Road Est -> Scheme Tie-break)"]
    API --> Schemes["Scheme Eligibility (YAML) +\nHybrid BM25 + FAISS RAG"]
    API --> Pathway["Care Pathway State Machine\n& Reminder Scheduler"]

    Triage --> DB[("SQLite / PostgreSQL\n16 Tables + Hash-Chained audit_log")]
    Facilities --> DB
    Schemes --> DB
    Pathway --> DB
```

## 2. Deterministic Triage Pipeline (M3)

```mermaid
flowchart TD
    In["Patient Input (ta / en / Tanglish)"] --> San["Input Sanitisation + PII Redaction"]
    San --> KW["1. Negation-Aware Keyword Short-Circuit"]
    KW -->|RED hit| Out["Final = RED (Call 108) + Audit Log"]
    KW -->|No RED hit| Norm["2. Tanglish Lexicon Normalisation (+ optional LLM fallback)"]
    Norm --> Ext["3. LLM Closed-Ontology Extraction (timeout / JSON-validated)"]
    Ext --> Rules["4. YAML Red-Flag Rule Engine (approved-only in prod)"]
    Rules --> Q["5. Deterministic Clarifying Questions (max 3)"]
    Q --> Esc["6. Escalate-Only LLM Check (cannot lower level)"]
    Esc --> Inv["7. Safety Guards: I1 max-level, I2 AMBER on LLM fail, I3 no GREEN if incomplete"]
    Inv --> Out
```

## 3. Repository Layout

- `backend/app/api/`: FastAPI routers (`auth`, `consents`, `triage`, `facilities`, `schemes`, `pathway`, `asha`, `admin*`).
- `backend/app/core/`: Settings, DB engine/session, PBKDF2/JWT auth, consent guard, hash-chained `AuditRepository`, ASGI rate-limit/size/security-headers middleware, and triage retention purge job.
- `backend/app/triage/`: Closed 70+ item symptom ontology, Tanglish lexicon, keyword matcher, YAML rule engine, clarifying question selector, and `TriageService`.
- `backend/app/llm/`: `LLMProvider` abstraction (`GeminiProvider`, `OllamaProvider`, `FakeProvider`), regex PII redactor, versioned prompts.
- `backend/app/facilities/`: CSV importer, capability need mapper, in-memory `FacilityIndex`, recommender, and `nearest_first` baseline.
- `backend/app/schemes/`: YAML eligibility engine, PDF/TXT chunker + FAISS/BM25 hybrid RAG, and QR readiness card PDF generator.
- `backend/app/pathway/`: Case state machine, discharge reminders, ASHA offline-sync batch API, and printable summary slip PDF.
- `frontend/`: Offline-first PWA (`EmergencyPage`, `TriageChatPage`, `ResultPage`, `SchemesPage`, `AshaPage`, `TimelinePage`, `AdminPage`, `HospitalUpdatePage`, `StudyPage`).
- `evaluation/`: Datasets, strict CSV validators, metrics (`RED` recall, weighted $\kappa$, bootstrap CIs, McNemar), test-split guard, prompt-hash LLM cache, LaTeX tables, and PDF figures.
