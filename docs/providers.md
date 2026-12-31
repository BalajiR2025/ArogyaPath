# External LLM Providers: Free-Tier Limits, Quota Scope & Terms

Last verified: **2026-12-31**

> [!IMPORTANT]
> **Privacy & Synthetic-Only Rule:** Before any text leaves the server, `scrub_for_external_llm` strips names, phone numbers, emails, addresses, and ID-like digit strings. Set `ALLOW_EXTERNAL_LLM=false` in `.env` to disable all external LLM network calls.

## 1. Provider Summary

| Provider | Free-Tier Limits (Current Docs) | How Quotas Are Counted | Terms on Multiple Keys / Accounts | Official Docs |
|---|---|---|---|---|
| **Groq** (`console.groq.com`) | `openai/gpt-oss-120b` & `openai/gpt-oss-20b`: **10 RPM**, **100 RPD**, **8,000 TPM**, **200,000 TPD** (Developer tier raises to 1,000 RPM / 500,000 RPD / 250,000 TPM). | **Per Organization** — all API keys in the same Groq organization/workspace share one rate-limit and spend bucket. | Creating multiple free/personal accounts to circumvent rate limits violates Groq's Terms of Service; Groq has no obligation to provision multiple accounts. | [Groq Rate Limits](https://console.groq.com/docs/rate-limits) · [Groq Terms](https://groq.com/terms-of-use/) |
| **Gemini** (`ai.google.dev`) | Model-dependent (e.g. Flash ~5–15 RPM, ~250–1,000 RPD; resets midnight PT). **Free Tier trains on prompts/outputs** unless on a Paid billing tier. | **Per Google Cloud / AI Studio Project** — multiple API keys under the same project share one singular RPM/TPM/RPD pool. | Artificially creating multiple free-tier projects or dummy accounts to bypass rate limits violates fair-use policies; scaling requires upgrading a project to a paid tier or separate authorized projects. | [Gemini Rate Limits](https://ai.google.dev/gemini-api/docs/rate-limits) · [Gemini Terms](https://ai.google.dev/gemini-api/terms) |

## 2. Per-Task Routing & Key-Pool Behaviour in ArogyaPath
- **Triage & intake** (symptom extraction, question phrasing, escalation check): routes to **Groq** (`openai/gpt-oss-120b`, falling back to `openai/gpt-oss-20b` if missing from `/models`).
- **RAG & schemes** (query rewrite, grounded scheme answers): routes to **Gemini** (`GEMINI_MODEL`, default `gemini-2.0-flash`).
- **Key pool (`1` to `5` keys per provider):** configured via `GROQ_API_KEY`..`GROQ_API_KEY_5` and `GEMINI_API_KEY`..`GEMINI_API_KEY_5` (aliases `groq-1`..`groq-5`, `gemini-1`..`gemini-5`). Keys from the **same** project/organization share that project/org's quota; pooling helps when distinct authorized workspaces/projects are configured or when one key is invalid (`401`/`403`) or cooling down (`429`).
- **Cross-provider fallback:** configurable per task (`allow_cross_provider_fallback`), applied only to scrubbed text, with deterministic rules + keywords (`AMBER` minimum, `I2`) as the final fallback.
- **Vendor ceiling:** the current active ceiling is **two vendors** (Groq + Gemini). Additional OpenAI-compatible entries (`openrouter`, `mistral`) are included in `backend/app/llm/providers.yaml` with `enabled: false` by default and require explicit opt-in and key configuration if ever enabled.
