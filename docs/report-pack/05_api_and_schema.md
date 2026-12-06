# 05 — API Reference & Database Schema

All endpoint definitions, authentication/RBAC requirements, table schemas, column types, foreign keys, and indexes below are introspected directly from the live FastAPI `app.routes` and SQLAlchemy `Base.metadata.sorted_tables` by [`generate_facts.py`](file:///b:/Semester-8/Project/arogyapath/docs/report-pack/generate_facts.py) and stored verbatim in [`facts.json`](file:///b:/Semester-8/Project/arogyapath/docs/report-pack/facts.json).

- **Total HTTP endpoints:** `47` [`facts.json:api_and_schema.endpoint_count`]
- **Total database tables:** `16` [`facts.json:api_and_schema.table_count`]
- **Alembic migration chain (`5` revisions):** `0001_initial_schema` → `0002_reminder_sent_at` → `0003_facility_hospital_note` → `0004_real_facilities_schema` → `0005_clinician_registration_number` [`facts.json:stack.alembic_migrations`]

---

## 1. Deviations from `PROJECT_SPEC.md` (API & Schema)

1. **Google Sign-In / Allowlist & `DELETE /me` (`NOT_BUILT`):** `PROJECT_SPEC.md` remains the baseline spec implemented here without a later Google ID token `/auth/google` endpoint, `role_allowlist` table, or `DELETE /me` endpoint. Auth uses `POST /auth/anonymous` and `POST /auth/login` (Argon2id/PBKDF2/SHA256 depending on configured password hasher) plus JWT bearer tokens [`facts.json:api_and_schema.endpoints`].
2. **Real Facilities Schema Extensions (`0004_real_facilities_schema`, `0005_clinician_registration_number`):** `facilities` expanded to `23` columns (`facility_class`, `confidence_tier`, `address`, `pincode`, `sources_json`, `hospital_note`, `hospital_reported_at`, `verified_by`, `verified_at`), and `users` added `registration_number` shown on approved rules [`facts.json:api_and_schema.tables`]. Public directory (`GET /facilities/directory`), trust summary (`GET /trust-summary`), clinician verify (`POST /admin/facilities/{facility_id}/verify`), and signed hospital self-update links (`/facilities/hospital-update/{token}`) were added beyond the original `PROJECT_SPEC.md` minimum [`facts.json:api_and_schema.endpoints`].

---

## 2. Complete HTTP API Inventory (`47` Endpoints)

| Method | Path | Auth / RBAC Gate | Purpose |
|---|---|---|---|
| `GET` | `/admin/audit` | Bearer JWT (roles: `admin`, `clinician`) | Filter append-only audit log entries by case, rule, actor, action, and date range. |
| `GET` | `/admin/audit-log` | Bearer JWT (roles: `admin`) | List append-only audit log entries for admin review. |
| `GET` | `/admin/audit-log/verify` | Bearer JWT (roles: `admin`) | Verify the cryptographic hash chain across the entire audit_log table (admin only). |
| `GET` | `/admin/audit/verify` | Bearer JWT (roles: `admin`, `clinician`) | Verify the cryptographic hash chain for the admin/clinician portal. |
| `GET` | `/admin/facilities` | Bearer JWT (roles: `admin`, `clinician`) | List all facilities with freshness color and hospital-reported status. |
| `PUT` | `/admin/facilities/{facility_id}` | Bearer JWT (roles: `admin`, `clinician`) | Update facility capabilities and phone, always setting last_verified and writing audit log. |
| `POST` | `/admin/facilities/{facility_id}/hospital-token` | Bearer JWT (roles: `admin`, `clinician`) | Issue a signed public link for a hospital to report 24x7 status and bed notes. |
| `POST` | `/admin/facilities/{facility_id}/verify` | Bearer JWT (roles: `admin`, `clinician`) | Mark a facility verified with verified_by, verified_at, tier=verified, and audit log. |
| `GET` | `/admin/rules` | Bearer JWT (roles: `admin`, `clinician`) | List triage rules with lifecycle status and version. |
| `PUT` | `/admin/rules` | Bearer JWT (roles: `admin`) | Create a new draft version row for a rule (admins edit drafts, never overwrite). |
| `GET` | `/admin/rules/export.csv` | Bearer JWT (roles: `admin`, `clinician`) | Export all approved rules with reviewer names and dates as CSV. |
| `POST` | `/admin/rules/test` | Bearer JWT (roles: `admin`, `clinician`) | Dry-run sample text through a candidate YAML rule without persisting. |
| `PUT` | `/admin/rules/{rule_code}` | Bearer JWT (roles: `admin`) | Create a new draft version row for a rule (admins edit drafts, never overwrite). |
| `GET` | `/admin/rules/{rule_id_or_code}/versions` | Bearer JWT (roles: `admin`, `clinician`) | Return full version history for a rule plus a unified diff between two versions. |
| `POST` | `/admin/rules/{rule_id}/approve` | Bearer JWT (roles: `clinician`) | Clinician-only approval transitioning in_review -> approved. |
| `POST` | `/admin/rules/{rule_id}/retire` | Bearer JWT (roles: `admin`, `clinician`) | Retire a rule version. |
| `POST` | `/admin/rules/{rule_id}/submit` | Bearer JWT (roles: `admin`, `clinician`) | Move a rule from draft to in_review. |
| `GET` | `/admin/schemes/docs` | Bearer JWT (roles: `admin`, `clinician`) | List indexed official scheme documents and chunk counts. |
| `POST` | `/admin/schemes/docs` | Bearer JWT (roles: `admin`, `clinician`) | Upload a scheme PDF/text, record source_url & date, and rebuild the FAISS index. |
| `GET` | `/admin/status` | Bearer JWT (roles: `admin`) | Return admin portal status for authenticated admin callers. |
| `POST` | `/auth/anonymous` | Public (no auth required) | Issue a short-lived patient token bound to a random pseudonymous anon_id. |
| `POST` | `/auth/login` | Public (no auth required) | Authenticate a staff or registered user with username and password. |
| `GET` | `/cases/{case_id}/slip.pdf` | Bearer JWT (owner/ASHA/clinician/admin) or signed `share_token` | Render a one-page Tamil/English referral slip PDF with read-only timeline QR. |
| `POST` | `/cases/{case_id}/steps` | Bearer JWT (any authenticated principal) | Advance a case along the pathway state machine and return updated timeline. |
| `GET` | `/cases/{case_id}/timeline` | Bearer JWT (owner/ASHA/clinician/admin) or signed `share_token` | Return case pathway steps, triage summary, and follow-up reminders. |
| `POST` | `/consents` | Bearer JWT (any authenticated principal) | Record a subject's consent decision with purpose, text_version, and timestamp. |
| `GET` | `/emergency/nearest` | Public (no auth required) | Return nearest 24x7 emergency-capable facilities from the in-memory index (<300 ms). |
| `GET` | `/facilities/directory` | Public (no auth required) | Filter facilities for Find Hospitals (district, class, speciality, scheme, 24x7, tier). |
| `GET` | `/facilities/hospital-update/{token}` | Signed hospital-update token | Public signed-token read endpoint for a hospital's self-update page. |
| `POST` | `/facilities/hospital-update/{token}` | Signed hospital-update token | Public signed-token update recording hospital-reported 24x7 and bed note. |
| `GET` | `/facilities/recommend` | Public (no auth required) | Filter facilities by tier (RED: verified/listed), capability, & 24x7; mapped appear below. |
| `GET` | `/facilities/{facility_id}` | Public (no auth required) | Return full details, provenance sources, tier, and staleness status for a facility. |
| `GET` | `/health` | Public (no auth required) | Verify application and database liveness. |
| `GET` | `/households` | Bearer JWT (roles: `admin`, `asha`) | Return ONLY households owned by the authenticated ASHA worker. |
| `POST` | `/households` | Bearer JWT (roles: `admin`, `asha`) | Create a synthetic household assigned to the authenticated ASHA worker. |
| `POST` | `/households/{household_id}/members` | Bearer JWT (roles: `admin`, `asha`) | Add a synthetic member to a household owned by this ASHA worker. |
| `POST` | `/schemes/ask` | Public (no auth required) | Answer a Tamil or English scheme question using grounded hybrid RAG. |
| `POST` | `/schemes/eligibility` | Public (no auth required) | Deterministically evaluate household eligibility across all active schemes. |
| `GET` | `/schemes/{scheme_id}/card.pdf` | Public (no auth required) | Generate a one-page printable Tamil/English readiness card PDF with QR code. |
| `GET` | `/schemes/{scheme_id}/checklist` | Public (no auth required) | Return required documents, application instructions, and verification metadata. |
| `POST` | `/sync/batch` | Bearer JWT (roles: `admin`, `asha`) | Idempotently ingest offline-created households, members, and triage cases. |
| `POST` | `/triage/sessions` | Bearer JWT + recorded `triage_navigation` consent | Consent-gate stub preserved for backwards compatibility. |
| `POST` | `/triage/start` | Bearer JWT + recorded `triage_navigation` consent | Run keyword short-circuit, normalise, extract, rules, questions, and escalate check. |
| `POST` | `/triage/{session_id}/answer` | Bearer JWT + recorded `triage_navigation` consent | Record yes/no clarifying answers and recompute triage result. |
| `GET` | `/triage/{session_id}/result` | Bearer JWT + recorded `triage_navigation` consent | Return the persisted triage result, rule IDs/versions, and audit metadata. |
| `GET` | `/trust-summary` | Public (no auth required) | Return truthful clinician review status and facility data update timestamp. |
| `GET` | `/version` | Public (no auth required) | Expose non-secret runtime version and safety mode metadata. |

*(Source: [`facts.json:api_and_schema.endpoints`](file:///b:/Semester-8/Project/arogyapath/docs/report-pack/facts.json))*

---

## 3. Database Schema (`16` Tables)

All tables below come from SQLAlchemy `Base.metadata.sorted_tables` [`facts.json:api_and_schema.tables`].

### 3.1 `audit_log` (`8` columns)
- **Indexes:** `ix_audit_log_action`, `ix_audit_log_actor_id`
| Column | Type | Nullable | Constraints |
|---|---|---|---|
| `id` | `INTEGER` | NO | PK |
| `actor_id` | `VARCHAR(64)` | NO | — |
| `actor_role` | `VARCHAR(24)` | NO | — |
| `action` | `VARCHAR(64)` | NO | — |
| `payload_json` | `TEXT` | NO | — |
| `prev_hash` | `VARCHAR(64)` | NO | — |
| `payload_hash` | `VARCHAR(64)` | NO | — |
| `created_at` | `DATETIME` | NO | — |

### 3.2 `consents` (`7` columns)
- **Indexes:** `ix_consents_subject_id`, `ix_consents_subject_purpose`
| Column | Type | Nullable | Constraints |
|---|---|---|---|
| `id` | `VARCHAR(36)` | NO | PK |
| `subject_id` | `VARCHAR(64)` | NO | — |
| `subject_type` | `VARCHAR(16)` | NO | — |
| `purpose` | `VARCHAR(64)` | NO | — |
| `text_version` | `VARCHAR(32)` | NO | — |
| `granted` | `BOOLEAN` | NO | — |
| `created_at` | `DATETIME` | NO | — |

### 3.3 `facilities` (`23` columns)
- **Indexes:** `ix_facilities_confidence_tier`, `ix_facilities_district`, `ix_facilities_facility_class`, `ix_facilities_lat_lon`, `ix_facilities_pincode`
| Column | Type | Nullable | Constraints |
|---|---|---|---|
| `id` | `VARCHAR(36)` | NO | PK |
| `code` | `VARCHAR(64)` | NO | — |
| `name` | `VARCHAR(160)` | NO | — |
| `facility_type` | `VARCHAR(48)` | NO | — |
| `facility_class` | `VARCHAR(32)` | NO | — |
| `confidence_tier` | `VARCHAR(16)` | NO | — |
| `district` | `VARCHAR(64)` | NO | — |
| `address` | `TEXT` | YES | — |
| `pincode` | `VARCHAR(12)` | YES | — |
| `phone` | `VARCHAR(32)` | YES | — |
| `lat` | `FLOAT` | NO | — |
| `lon` | `FLOAT` | NO | — |
| `is_24x7` | `BOOLEAN` | NO | — |
| `accepts_108` | `BOOLEAN` | NO | — |
| `schemes_supported_json` | `JSON` | YES | — |
| `sources_json` | `JSON` | YES | — |
| `source_url` | `VARCHAR(512)` | YES | — |
| `hospital_note` | `TEXT` | YES | — |
| `hospital_reported_at` | `DATETIME` | YES | — |
| `verified_by` | `VARCHAR(128)` | YES | — |
| `verified_at` | `DATETIME` | YES | — |
| `last_verified` | `DATETIME` | NO | — |
| `created_at` | `DATETIME` | NO | — |

### 3.4 `facility_capabilities` (`6` columns)
- **Indexes:** `ix_facility_capabilities_capability_code`, `ix_facility_capabilities_facility_id`
| Column | Type | Nullable | Constraints |
|---|---|---|---|
| `id` | `VARCHAR(36)` | NO | PK |
| `facility_id` | `VARCHAR(36)` | NO | FK -> `facilities.id` |
| `capability_code` | `VARCHAR(64)` | NO | — |
| `available` | `BOOLEAN` | NO | — |
| `notes` | `TEXT` | YES | — |
| `last_verified` | `DATETIME` | NO | — |

### 3.5 `schemes` (`10` columns)
- **Indexes:** none
| Column | Type | Nullable | Constraints |
|---|---|---|---|
| `id` | `VARCHAR(36)` | NO | PK |
| `code` | `VARCHAR(64)` | NO | — |
| `name` | `VARCHAR(200)` | NO | — |
| `name_ta` | `VARCHAR(200)` | YES | — |
| `level` | `VARCHAR(24)` | NO | — |
| `summary` | `TEXT` | NO | — |
| `documents_required_json` | `JSON` | YES | — |
| `source_url` | `VARCHAR(512)` | NO | — |
| `last_verified` | `DATETIME` | NO | — |
| `created_at` | `DATETIME` | NO | — |

### 3.6 `scheme_chunks` (`9` columns)
- **Indexes:** `ix_scheme_chunks_scheme_id`
| Column | Type | Nullable | Constraints |
|---|---|---|---|
| `id` | `VARCHAR(36)` | NO | PK |
| `scheme_id` | `VARCHAR(36)` | NO | FK -> `schemes.id` |
| `chunk_index` | `INTEGER` | NO | — |
| `doc_title` | `VARCHAR(200)` | NO | — |
| `source_url` | `VARCHAR(512)` | NO | — |
| `content` | `TEXT` | NO | — |
| `embedding_id` | `VARCHAR(64)` | YES | — |
| `last_verified` | `DATETIME` | NO | — |
| `created_at` | `DATETIME` | NO | — |

### 3.7 `scheme_rules` (`8` columns)
- **Indexes:** `ix_scheme_rules_scheme_id`, `ix_scheme_rules_status`
| Column | Type | Nullable | Constraints |
|---|---|---|---|
| `id` | `VARCHAR(36)` | NO | PK |
| `scheme_id` | `VARCHAR(36)` | NO | FK -> `schemes.id` |
| `version` | `INTEGER` | NO | — |
| `status` | `VARCHAR(24)` | NO | — |
| `yaml_body` | `TEXT` | NO | — |
| `source_url` | `VARCHAR(512)` | NO | — |
| `last_verified` | `DATETIME` | NO | — |
| `created_at` | `DATETIME` | NO | — |

### 3.8 `users` (`8` columns)
- **Indexes:** `ix_users_role`, `ix_users_username`
| Column | Type | Nullable | Constraints |
|---|---|---|---|
| `id` | `VARCHAR(36)` | NO | PK |
| `username` | `VARCHAR(64)` | NO | — |
| `role` | `VARCHAR(20)` | NO | — |
| `password_hash` | `VARCHAR(255)` | NO | — |
| `display_label` | `VARCHAR(100)` | YES | — |
| `registration_number` | `VARCHAR(64)` | YES | — |
| `is_active` | `BOOLEAN` | NO | — |
| `created_at` | `DATETIME` | NO | — |

### 3.9 `households` (`11` columns)
- **Indexes:** `ix_households_asha_user_id`, `ix_households_household_code`
| Column | Type | Nullable | Constraints |
|---|---|---|---|
| `id` | `VARCHAR(36)` | NO | PK |
| `household_code` | `VARCHAR(64)` | NO | — |
| `asha_user_id` | `VARCHAR(36)` | YES | FK -> `users.id` |
| `district` | `VARCHAR(64)` | NO | — |
| `block` | `VARCHAR(64)` | YES | — |
| `village_or_ward` | `VARCHAR(64)` | YES | — |
| `income_band` | `VARCHAR(32)` | YES | — |
| `ration_card_type` | `VARCHAR(32)` | YES | — |
| `metadata_json` | `JSON` | YES | — |
| `created_at` | `DATETIME` | NO | — |
| `updated_at` | `DATETIME` | NO | — |

### 3.10 `members` (`8` columns)
- **Indexes:** `ix_members_household_id`
| Column | Type | Nullable | Constraints |
|---|---|---|---|
| `id` | `VARCHAR(36)` | NO | PK |
| `household_id` | `VARCHAR(36)` | NO | FK -> `households.id` |
| `pseudonym` | `VARCHAR(64)` | NO | — |
| `age_years` | `INTEGER` | YES | — |
| `sex` | `VARCHAR(16)` | YES | — |
| `pregnancy_status` | `VARCHAR(32)` | YES | — |
| `chronic_flags_json` | `JSON` | YES | — |
| `created_at` | `DATETIME` | NO | — |

### 3.11 `rules` (`10` columns)
- **Indexes:** `ix_rules_rule_code`, `ix_rules_status`
| Column | Type | Nullable | Constraints |
|---|---|---|---|
| `id` | `VARCHAR(36)` | NO | PK |
| `rule_code` | `VARCHAR(64)` | NO | — |
| `version` | `INTEGER` | NO | — |
| `status` | `VARCHAR(24)` | NO | — |
| `severity` | `VARCHAR(16)` | NO | — |
| `title` | `VARCHAR(160)` | NO | — |
| `yaml_body` | `TEXT` | NO | — |
| `approved_by_user_id` | `VARCHAR(36)` | YES | FK -> `users.id` |
| `approved_at` | `DATETIME` | YES | — |
| `created_at` | `DATETIME` | NO | — |

### 3.12 `cases` (`10` columns)
- **Indexes:** `ix_cases_created_by_user_id`, `ix_cases_member_id`, `ix_cases_status`, `ix_cases_subject_id`
| Column | Type | Nullable | Constraints |
|---|---|---|---|
| `id` | `VARCHAR(36)` | NO | PK |
| `subject_id` | `VARCHAR(64)` | NO | — |
| `member_id` | `VARCHAR(36)` | YES | FK -> `members.id` |
| `created_by_user_id` | `VARCHAR(36)` | YES | FK -> `users.id` |
| `language` | `VARCHAR(16)` | NO | — |
| `current_triage_level` | `VARCHAR(16)` | YES | — |
| `status` | `VARCHAR(24)` | NO | — |
| `recommended_facility_id` | `VARCHAR(36)` | YES | FK -> `facilities.id` |
| `created_at` | `DATETIME` | NO | — |
| `updated_at` | `DATETIME` | NO | — |

### 3.13 `pathway_steps` (`7` columns)
- **Indexes:** `ix_pathway_steps_case_id`
| Column | Type | Nullable | Constraints |
|---|---|---|---|
| `id` | `VARCHAR(36)` | NO | PK |
| `case_id` | `VARCHAR(36)` | NO | FK -> `cases.id` |
| `step_type` | `VARCHAR(32)` | NO | — |
| `status` | `VARCHAR(24)` | NO | — |
| `notes` | `TEXT` | YES | — |
| `completed_at` | `DATETIME` | YES | — |
| `created_at` | `DATETIME` | NO | — |

### 3.14 `reminders` (`8` columns)
- **Indexes:** `ix_reminders_case_id`, `ix_reminders_due_at`
| Column | Type | Nullable | Constraints |
|---|---|---|---|
| `id` | `VARCHAR(36)` | NO | PK |
| `case_id` | `VARCHAR(36)` | NO | FK -> `cases.id` |
| `due_at` | `DATETIME` | NO | — |
| `channel` | `VARCHAR(24)` | NO | — |
| `message` | `TEXT` | NO | — |
| `status` | `VARCHAR(24)` | NO | — |
| `sent_at` | `DATETIME` | YES | — |
| `created_at` | `DATETIME` | NO | — |

### 3.15 `triage_sessions` (`17` columns)
- **Indexes:** `ix_triage_sessions_case_id`, `ix_triage_sessions_final_level`, `ix_triage_sessions_subject_id`
| Column | Type | Nullable | Constraints |
|---|---|---|---|
| `id` | `VARCHAR(36)` | NO | PK |
| `case_id` | `VARCHAR(36)` | NO | FK -> `cases.id` |
| `subject_id` | `VARCHAR(64)` | NO | — |
| `raw_input` | `TEXT` | NO | — |
| `normalized_input` | `TEXT` | YES | — |
| `language` | `VARCHAR(16)` | NO | — |
| `extracted_symptoms_json` | `JSON` | YES | — |
| `questions_asked_json` | `JSON` | YES | — |
| `keyword_level` | `VARCHAR(16)` | YES | — |
| `rules_level` | `VARCHAR(16)` | YES | — |
| `llm_level` | `VARCHAR(16)` | YES | — |
| `final_level` | `VARCHAR(16)` | NO | — |
| `llm_status` | `VARCHAR(24)` | NO | — |
| `extraction_complete` | `BOOLEAN` | NO | — |
| `open_question_count` | `INTEGER` | NO | — |
| `reasons_json` | `JSON` | YES | — |
| `created_at` | `DATETIME` | NO | — |

### 3.16 `rule_hits` (`9` columns)
- **Indexes:** `ix_rule_hits_case_id`, `ix_rule_hits_rule_id`, `ix_rule_hits_triage_session_id`
| Column | Type | Nullable | Constraints |
|---|---|---|---|
| `id` | `VARCHAR(36)` | NO | PK |
| `triage_session_id` | `VARCHAR(36)` | NO | FK -> `triage_sessions.id` |
| `case_id` | `VARCHAR(36)` | NO | FK -> `cases.id` |
| `rule_id` | `VARCHAR(36)` | YES | FK -> `rules.id` |
| `rule_code` | `VARCHAR(64)` | NO | — |
| `rule_version` | `INTEGER` | NO | — |
| `severity` | `VARCHAR(16)` | NO | — |
| `matched_facts_json` | `JSON` | YES | — |
| `created_at` | `DATETIME` | NO | — |
