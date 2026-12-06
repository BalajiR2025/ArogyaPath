# Captioned UI Screenshots (`docs/report-pack/figures/screens/`)

Captured against the production Vite preview build across 11 screen views in Tamil (`ta`) and English (`en`) at mobile (`390px`) and desktop (`1280px`) viewports (`0` horizontal overflow failures, verified via Playwright).

| File Prefix | Screen View | Viewports & Languages | Caption / Notes |
| --- | --- | --- | --- |
| `01_home_*` | Home Page | `ta`/`en`, `390px`/`1280px` | Hero ("How can we help you today?"), primary 1-tap Red Emergency SOS card, 3 service cards, 3-step guide, truthful Trust section, and footer. |
| `02_emergency_*` | Emergency Mode | `ta`/`en`, `390px`/`1280px` | Prominent `tel:108` CTA, SMS location share, symptom rerank input, Leaflet OSM map, and tier-badged hospital cards. |
| `03_find_hospitals_*` | Find Hospitals | `ta`/`en`, `390px`/`1280px` | District/class/speciality/scheme/`24x7` filters, Leaflet OSM map with contributors attribution, and `Verified`/`Official Listed`/`Mapped — Call to confirm` cards. |
| `04_consent_*` | Consent Gate | `ta`/`en`, `390px`/`1280px` | Pseudonymous consent explanation with 1-tap SOS escape button before symptom triage or schemes. |
| `04b_symptoms_*` | Symptom Check | `ta`/`en`, `390px`/`1280px` | Age-group selection step inside multi-step card triage flow with progress bar. |
| `05_result_*` | Triage Result | `ta`/`en`, `390px`/`1280px` | Severity triad badge (`RED`/`AMBER`/`GREEN`), TTS read-aloud, OSM map, capability/tier-badged facilities, and expandable "Why This Result" rule provenance. |
| `06_schemes_*` | Schemes Page | `ta`/`en`, `390px`/`1280px` | Household eligibility checker form and grounded document Q&A input. |
| `07_my_cases_*` | My Cases Empty State | `ta`/`en`, `390px`/`1280px` | Accessible empty-state illustration when no active timeline case ID is loaded. |
| `08_sign_in_*` | Sign In Page | `ta`/`en`, `390px`/`1280px` | Quiet staff portal chooser separating ASHA Field Worker and Clinician/Administrator entry without gating patients. |
| `09_asha_*` | ASHA Login | `ta`/`en`, `390px`/`1280px` | ASHA worker credential form for offline-capable household/member tracking. |
| `10_admin_portal_*` | Admin & Clinician Portal | `ta`/`en`, `390px`/`1280px` | Authenticated rule lifecycle, rule testing, version diff, scheme document upload, facility verification, and audit-chain tabs. |
