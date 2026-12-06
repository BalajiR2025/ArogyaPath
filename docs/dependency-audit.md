# Dependency Security Audit Summary

**Audit Date:** 2026-12-05

## 1. Frontend (`npm audit` in `frontend/`)

Executed `npm audit --json` against `frontend/package-lock.json` (544 total packages: 11 prod, 534 dev).

- **Critical:** `0`
- **High:** `0`
- **Moderate:** `4`
- **Low / Info:** `0`

| Package | Scope | Severity | Advisory | Summary & Disposition |
| --- | --- | --- | --- | --- |
| `i18next` (`^24.2.3`) | Runtime (`prod`) | Moderate (CVSS 5.9) | `GHSA-6jcc-5g8w-32mx` (`<26.3.4`) | Prototype/inherited built-in pollution via `deepExtend`. In ArogyaPath, translation bundles (`ta.json`, `en.json`) are static local files with zero untrusted user JSON passed to `i18next.addResources` / `deepExtend`. Remediation: upgrade `i18next` to `>=26.3.4` (`27.2.11` is major semver). |
| `workbox-build` (`>=7.4.0`) | Build-time (`devDependencies` via `vite-plugin-pwa`) | Moderate | Transitive via `glob` | Only executes locally/CI during `vite build` service-worker precache generation; not shipped in browser runtime bundle. |
| `glob` (`<=14.0.5`) | Build-time (`devDependencies`) | Moderate | `GHSA-3g3m-2fjr-6pw4`, `GHSA-c6wh-w8c3-cv3g` | Only used by `workbox-build` during static build. |
| `minimatch` (`7.0.0 - 11.0.7`) | Build-time (`devDependencies`) | Moderate | `GHSA-g3hv-75wg-m249`, `GHSA-c859-jr93-m5j4` | Transitive dependency of `glob` during static build. |

## 2. Backend (`backend/requirements.txt` & `pip check`)

- All backend Python dependencies listed in `PROJECT_SPEC.md` and `fastapi` / `python-multipart` are pinned in [requirements.txt](file:///b:/Semester-8/Project/arogyapath/backend/requirements.txt).
- `pip-audit` is **not** installed in the local Python environment (`No module named pip_audit`); per project engineering policy (no unapproved third-party packages), `pip-audit` was not installed automatically.
- `python -m pip check` reported zero conflicts among ArogyaPath's packages (only two unrelated host-environment packages outside `backend/requirements.txt`: `datasets` and `ortools`).
- **Action before production release**: Install and run `pip-audit -r backend/requirements.txt` inside the target CI/container build environment and resolve any reported CVEs.
