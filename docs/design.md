# ArogyaPath Design Rationale

## 1. Visual & Colour System
- **Primary Clinical Teal (`#0B5D6B`)** with soft surface tints (`#E6F3F5`) establishes calm, trustworthy healthcare navigation without copying any existing hospital or government emblem.
- **Single Emergency Red (`#B91C1C`)** is reserved strictly for `Call 108` / SOS and `RED` triage states so emergency actions stand out unmistakably.
- **WCAG AA Contrast:** All text/surface pairings meet `>= 4.5:1` contrast, with a consistent `#0284C7` focus ring across all interactive controls.

## 2. Typography & 8 px Spacing Grid
- **English:** `Plus Jakarta Sans` & `Inter` for clean geometric legibility.
- **Tamil:** `Noto Sans Tamil` at `1.6` line-height so compound Tamil characters remain airy and readable on `390 px` mobile screens.
- **Spacing & Targets:** Components align to an `8 px` spacing grid (`p-4`/`p-6`/`gap-4`), `16 px` card radii, and `48–56 px` touch targets for primary patient actions.

## 3. Unified UI Component Primitives (`frontend/src/components/ui/`)
- `Button` (`primary`, `secondary`, `emergency`, `subtle`, `ghost`; `lg`/`md`/`sm`)
- `Card` (1 px `#E2E8F0` border + soft elevation)
- `Input`, `Select`, `Textarea` (consistent labels, focus rings, validation text)
- `Badge` & `Chip` (consistent status, severity, tier, and quick-reply pills)
- `Tabs`, `Modal` (including mobile bottom-sheet `drawerOnMobile` for Find Hospitals filters), `Toast`, and `DataTable` (search, column sorting, pagination for staff portals).

## 4. Patient & Staff Flows
- **Patient Pages:** Fixed mobile bottom navigation (`pb-24` clearance so controls and footers are never overlapped), mobile filter drawer on Find Hospitals so the clustered map and hospital cards lead the viewport, plain-language Tamil/English copy without technical jargon, and one-tap `108` SOS everywhere.
- **Staff Portals (ASHA, Clinician, Admin):** Unified teal/slate theme, KPI summary cards, tabbed sections, and consistent status badges.
