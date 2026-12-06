/**
 * Original ArogyaPath design system tokens.
 * Palette obeys WCAG AA (>= 4.5:1 text contrast) with deep clinical teal primary,
 * soft off-white canvas, and a single strong red reserved solely for Emergency / RED.
 */

export const COLORS = {
  // Brand & Primary Clinical Trust
  primary: "#0B5D6B",
  primaryHover: "#084752",
  primarySoft: "#E6F3F5",
  primaryBorder: "#99CDD6",

  // Neutral Surfaces & Text
  canvas: "#F7FAFC",
  surface: "#FFFFFF",
  surfaceSubtle: "#F1F5F9",
  ink: "#0F172A",
  inkBody: "#1E293B",
  inkMuted: "#475569",
  border: "#E2E8F0",
  borderStrong: "#CBD5E1",

  // Focus & Links
  focusRing: "#0284C7",

  // Emergency / RED (used strictly and exclusively for SOS / RED triage)
  emergency: "#B91C1C",
  emergencyHover: "#991B1B",
  emergencySoft: "#FEF2F2",
  emergencyBorder: "#FCA5A5",

  // AMBER Severity
  amberInk: "#78350F",
  amberSoft: "#FFFBEB",
  amberBorder: "#F59E0B",

  // GREEN Severity
  greenInk: "#065F46",
  greenSoft: "#ECFDF5",
  greenBorder: "#10B981",

  // Confidence Tiers
  tierListedInk: "#1E40AF",
  tierListedSoft: "#EFF6FF",
  tierListedBorder: "#93C5FD",
} as const;

export const TYPOGRAPHY = {
  fontFamily:
    "'Plus Jakarta Sans', 'Inter', 'Noto Sans Tamil', system-ui, -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif",
  tamilLineHeight: "1.6",
  minTargetPx: 56,
} as const;

export const SPACING = {
  unitPx: 8,
  cardRadiusPx: 16,
  controlRadiusPx: 12,
  cardShadow: "0 1px 3px rgba(15, 23, 42, 0.06), 0 8px 24px -6px rgba(11, 93, 107, 0.08)",
  cardShadowElevated: "0 4px 12px rgba(15, 23, 42, 0.08), 0 12px 32px -8px rgba(11, 93, 107, 0.14)",
} as const;

export type SeverityTone = "RED" | "AMBER" | "GREEN";

export const SEVERITY_TOKENS: Record<
  SeverityTone,
  { bg: string; border: string; text: string; badgeBg: string; badgeText: string }
> = {
  RED: {
    bg: "#FEF2F2",
    border: "#B91C1C",
    text: "#7F1D1D",
    badgeBg: "#B91C1C",
    badgeText: "#FFFFFF",
  },
  AMBER: {
    bg: "#FFFBEB",
    border: "#D97706",
    text: "#78350F",
    badgeBg: "#B45309",
    badgeText: "#FFFFFF",
  },
  GREEN: {
    bg: "#ECFDF5",
    border: "#059669",
    text: "#064E3B",
    badgeBg: "#047857",
    badgeText: "#FFFFFF",
  },
};
