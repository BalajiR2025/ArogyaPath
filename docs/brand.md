# ArogyaPath Brand Guidelines

## 1. Logo Concept — Pulse Path
The ArogyaPath emblem combines a smooth care-navigation path inside a rounded squircle frame that transitions into a steady heartbeat pulse and a destination dot. It contains **no** red cross, Star of Life, caduceus, or third-party hospital emblem.

## 2. Brand Assets (`frontend/public/brand/`)
| File | Purpose |
| --- | --- |
| `logo-icon.svg` | Primary vector icon mark (64x64 viewBox) |
| `logo-horizontal.svg` | Primary horizontal lockup (`ArogyaPath` + `அறோக்யபாதை`, `review: needed`) |
| `logo-mono.svg` | Single-colour dark (`#0F172A`) lockup for print/monochrome |
| `logo-reversed.svg` | Reversed white/mint lockup for dark backgrounds (`#0F172A`) |
| `logo-icon-64.png`, `logo-horizontal.png`, `logo-reversed.png` | Raster exports |
| `favicon.ico` | Multi-size (16, 32, 48 px) browser favicon |
| `icon-192.png`, `icon-512.png` | Standard PWA home-screen icons |
| `icon-512-maskable.png` | Full-bleed `#0B5D6B` maskable PWA icon with 68% safe-zone mark |
| `og-image.png` | 1200x630 Open Graph social sharing image |

## 3. Colour Palette (from `frontend/src/design/tokens.ts`)
- **Primary Clinical Teal:** `#0B5D6B` (hover `#084752`, soft `#E6F3F5`)
- **Care Destination Accent:** `#10B981` (light backgrounds) / `#34D399` (dark backgrounds)
- **Dark Ink:** `#0F172A`
- **Canvas:** `#F7FAFC`
- **Emergency / RED (SOS & RED triage only):** `#B91C1C` — never used inside the logo.

## 4. Typography
- **English:** `Plus Jakarta Sans`, `Inter`, sans-serif (wordmark weight `800`, tight tracking `-0.02em`)
- **Tamil:** `Noto Sans Tamil`, sans-serif (`அறோக்யபாதை` — marked `review: needed`)

## 5. Clear Space & Minimum Size
- **Clear space:** Maintain at least `0.25x` of the icon width (`16 px` around a `64 px` icon) on all sides with no text or borders intruding.
- **Minimum size:**
  - Icon-only mark: `16 px × 16 px` minimum (favicon / compact badges).
  - Horizontal lockup: `140 px` wide minimum so both English and Tamil wordmarks remain legible.
- **Do not:** Recolour the mark in emergency red, stretch/skew proportions, add drop shadows to the icon, or place the primary teal mark directly on dark `#0F172A` surfaces (use `logo-reversed.svg` instead).
