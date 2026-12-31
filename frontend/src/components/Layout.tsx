import {
  FileCheck2,
  Hospital,
  LogIn,
  PhoneCall,
  Stethoscope,
  WifiOff,
} from "lucide-react";
import { useState, type ReactNode } from "react";
import { useTranslation } from "react-i18next";
import type { StaffStoredAuth } from "../services/offlineCache";
import type { AppLanguage, TrustSummaryResponse } from "../types/api";
import { BrandMark } from "./BrandMark";
import { PrivacyModal } from "./UiPrimitives";

export type TextSize = "normal" | "large" | "xlarge";
export type NavTarget = "home" | "emergency" | "triage" | "hospitals" | "schemes";

interface LayoutProps {
  lang: AppLanguage;
  onToggleLanguage: () => void;
  textSize: TextSize;
  onChangeTextSize: (size: TextSize) => void;
  isOffline: boolean;
  activeNav?: NavTarget;
  dataUpdatedAt?: string | null;
  trustSummary?: TrustSummaryResponse | null;
  onGoHome: () => void;
  onOpenEmergency: () => void;
  onOpenTriage: () => void;
  onOpenHospitals: () => void;
  onOpenSchemes: () => void;
  onOpenSignIn: () => void;
  staffAuth?: StaffStoredAuth | null;
  onOpenStaffDashboard?: (role: "admin" | "clinician" | "asha") => void;
  children: ReactNode;
}

export function Layout({
  lang,
  onToggleLanguage,
  textSize,
  onChangeTextSize,
  isOffline,
  activeNav = "home",
  dataUpdatedAt,
  trustSummary,
  onGoHome,
  onOpenEmergency,
  onOpenTriage,
  onOpenHospitals,
  onOpenSchemes,
  onOpenSignIn,
  staffAuth = null,
  onOpenStaffDashboard,
  children,
}: LayoutProps) {
  const { t } = useTranslation();
  const [privacyOpen, setPrivacyOpen] = useState(false);

  const formattedUpdateDate = (dataUpdatedAt || "2026-12-06").slice(0, 10);

  return (
    <div className="min-h-screen flex flex-col bg-[#F7FAFC] text-[#0F172A]">
      <a
        href="#main-content"
        className="sr-only focus:not-sr-only focus:fixed focus:top-2 focus:left-2 focus:z-50 focus:px-4 focus:py-2 focus:rounded-lg focus:bg-[#0B5D6B] focus:text-white focus:font-bold"
      >
        Skip to content
      </a>

      <header className="sticky top-0 z-30 bg-white/95 backdrop-blur border-b border-slate-200 shadow-xs">
        <div className="max-w-5xl mx-auto px-4 py-2.5 flex flex-wrap items-center justify-between gap-2">
          <button
            type="button"
            onClick={onGoHome}
            data-testid="brand-home-btn"
            className="min-h-[48px] flex items-center gap-2.5 text-left rounded-xl pr-2 hover:bg-slate-50 ap-motion"
          >
            <BrandMark className="w-10 h-10 shrink-0" />
            <div className="min-w-0">
              <div className="text-base sm:text-lg font-extrabold tracking-tight text-[#0B5D6B] leading-tight truncate">
                {t("app.title")}
              </div>
              <div className="hidden sm:block text-xs font-medium text-slate-600 truncate">
                {t("app.subtitle")}
              </div>
            </div>
          </button>

          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={onOpenEmergency}
              data-testid="header-sos-btn"
              className="min-h-[48px] px-3.5 rounded-xl bg-[#B91C1C] hover:bg-[#991B1B] text-white font-extrabold text-sm flex items-center gap-1.5 shadow-sm ap-motion"
            >
              <PhoneCall className="w-4 h-4 shrink-0" aria-hidden="true" />
              <span>{t("app.emergency108")}</span>
            </button>

            <div
              role="group"
              aria-label={t("app.textSizeLabel")}
              className="hidden sm:flex rounded-xl overflow-hidden border border-slate-300 bg-slate-50"
            >
              {(
                [
                  ["normal", t("app.textSizeNormal")],
                  ["large", t("app.textSizeLarge")],
                  ["xlarge", t("app.textSizeXLarge")],
                ] as const
              ).map(([sizeKey, label]) => (
                <button
                  key={sizeKey}
                  type="button"
                  onClick={() => onChangeTextSize(sizeKey)}
                  aria-pressed={textSize === sizeKey}
                  className={`min-h-[48px] min-w-[44px] px-2.5 font-bold text-sm ap-motion ${
                    textSize === sizeKey
                      ? "bg-[#0B5D6B] text-white"
                      : "bg-white text-slate-800 hover:bg-slate-100"
                  }`}
                >
                  {label}
                </button>
              ))}
            </div>

            <button
              type="button"
              onClick={onToggleLanguage}
              title={t("app.langLabel")}
              data-testid="lang-toggle"
              className="min-h-[48px] px-3.5 rounded-xl bg-[#E6F3F5] hover:bg-[#D4ECF0] text-[#084752] font-extrabold text-sm border border-[#99CDD6] ap-motion"
            >
              {lang === "ta" ? "English" : "தமிழ்"}
            </button>

            {staffAuth && staffAuth.role !== "patient" && onOpenStaffDashboard ? (
              <button
                type="button"
                onClick={() => onOpenStaffDashboard(staffAuth.role as "admin" | "clinician" | "asha")}
                data-testid={
                  staffAuth.role === "asha"
                    ? "asha-mode-btn"
                    : staffAuth.role === "clinician"
                      ? "clinician-dashboard-link"
                      : "admin-dashboard-link"
                }
                className="inline-flex min-h-[48px] px-3 rounded-xl border border-[#99CDD6] bg-[#E6F3F5] hover:bg-[#D4ECF0] text-[#084752] font-bold text-sm items-center ap-motion"
              >
                {staffAuth.role === "admin"
                  ? "Admin Dashboard"
                  : staffAuth.role === "clinician"
                    ? "Doctor Dashboard"
                    : "ASHA Dashboard"}
              </button>
            ) : null}

            <button
              type="button"
              onClick={onOpenSignIn}
              data-testid="header-signin-btn"
              className="min-h-[48px] px-3 rounded-xl text-slate-700 hover:text-[#0B5D6B] hover:bg-slate-100 font-semibold text-sm flex items-center gap-1.5 ap-motion"
            >
              <LogIn className="w-4 h-4 shrink-0" aria-hidden="true" />
              <span>{t("app.signIn")}</span>
            </button>
          </div>
        </div>

        {/* Desktop secondary nav */}
        <nav
          aria-label="Primary navigation"
          className="hidden md:block border-t border-slate-100 bg-slate-50/70"
        >
          <div className="max-w-5xl mx-auto px-4 flex items-center gap-1 py-1.5 text-sm font-semibold">
            {(
              [
                { id: "home", label: t("app.home"), onClick: onGoHome },
                { id: "triage", label: t("nav.symptoms"), onClick: onOpenTriage },
                { id: "hospitals", label: t("nav.hospitals"), onClick: onOpenHospitals },
                { id: "schemes", label: t("nav.schemes"), onClick: onOpenSchemes },
              ] as const
            ).map((item) => {
              const active = activeNav === item.id;
              return (
                <button
                  key={item.id}
                  type="button"
                  onClick={item.onClick}
                  className={`min-h-[44px] px-3.5 rounded-lg ap-motion ${
                    active
                      ? "bg-[#E6F3F5] text-[#084752] font-bold"
                      : "text-slate-700 hover:bg-slate-200/60"
                  }`}
                >
                  {item.label}
                </button>
              );
            })}
          </div>
        </nav>

        {isOffline ? (
          <div
            role="status"
            data-testid="global-offline-banner"
            className="bg-amber-900 text-white px-4 py-2 text-sm font-semibold flex items-center justify-center gap-2"
          >
            <WifiOff className="w-4 h-4 shrink-0" aria-hidden="true" />
            <span>{t("app.offlineStatus")}</span>
          </div>
        ) : null}
      </header>

      <main
        id="main-content"
        className="flex-1 max-w-5xl w-full mx-auto px-4 py-6 pb-24 md:pb-8"
      >
        {children}
      </main>

      <footer
        data-testid="disclaimer-footer"
        className="bg-white border-t border-slate-200 px-4 py-5 pb-20 md:pb-5 text-sm text-slate-700"
      >
        <div className="max-w-5xl mx-auto flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
          <div className="space-y-1">
            <p className="font-semibold text-slate-900">{t("app.disclaimer")}</p>
            <p className="text-xs font-semibold text-[#084752]" data-testid="footer-review-status">
              {trustSummary && trustSummary.approved_rule_count > 0 && trustSummary.reviewers.length > 0
                ? lang === "ta"
                  ? `${trustSummary.approved_rule_count} / ${trustSummary.total_rule_count} விதிகள் மருத்துவர் ஒப்புதல் பெற்றவை (${trustSummary.reviewers
                      .map((r) => (r.registration_number ? `${r.name} (${r.registration_number})` : r.name))
                      .join(", ")})`
                  : `${trustSummary.approved_rule_count} of ${trustSummary.total_rule_count} rules clinician-approved (${trustSummary.reviewers
                      .map((r) => (r.registration_number ? `${r.name} (${r.registration_number})` : r.name))
                      .join(", ")})`
                : lang === "ta"
                  ? "மருத்துவ விதி ஆய்வு நடைபெற்று வருகிறது"
                  : "Clinical review in progress"}
            </p>
            <p className="text-xs text-slate-600">
              {t("app.osmAttribution")} · {t("app.dataUpdated")}: {formattedUpdateDate}
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-3">
            <button
              type="button"
              onClick={() => setPrivacyOpen(true)}
              data-testid="privacy-link"
              className="text-xs font-bold text-[#0B5D6B] underline hover:text-[#084752] min-h-[44px] px-1"
            >
              {t("app.privacyLink")}
            </button>
          </div>
        </div>
      </footer>

      {/* Mobile bottom navigation bar: SOS, Symptoms, Hospitals, Schemes */}
      <nav
        aria-label="Mobile quick navigation"
        data-testid="mobile-bottom-nav"
        className="md:hidden fixed bottom-0 left-0 right-0 z-30 bg-white border-t border-slate-200 shadow-[0_-2px_10px_rgba(15,23,42,0.06)] grid grid-cols-4"
      >
        <button
          type="button"
          onClick={onOpenEmergency}
          className={`min-h-[56px] flex flex-col items-center justify-center gap-0.5 text-xs font-extrabold ${
            activeNav === "emergency" ? "bg-red-50 text-[#B91C1C]" : "text-[#B91C1C]"
          }`}
        >
          <PhoneCall className="w-5 h-5" aria-hidden="true" />
          <span>{t("nav.sos")}</span>
        </button>
        <button
          type="button"
          onClick={onOpenTriage}
          className={`min-h-[56px] flex flex-col items-center justify-center gap-0.5 text-xs font-bold ${
            activeNav === "triage" ? "text-[#0B5D6B] bg-[#E6F3F5]/60" : "text-slate-700"
          }`}
        >
          <Stethoscope className="w-5 h-5" aria-hidden="true" />
          <span>{t("nav.symptoms")}</span>
        </button>
        <button
          type="button"
          onClick={onOpenHospitals}
          className={`min-h-[56px] flex flex-col items-center justify-center gap-0.5 text-xs font-bold ${
            activeNav === "hospitals" ? "text-[#0B5D6B] bg-[#E6F3F5]/60" : "text-slate-700"
          }`}
        >
          <Hospital className="w-5 h-5" aria-hidden="true" />
          <span>{t("nav.hospitals")}</span>
        </button>
        <button
          type="button"
          onClick={onOpenSchemes}
          className={`min-h-[56px] flex flex-col items-center justify-center gap-0.5 text-xs font-bold ${
            activeNav === "schemes" ? "text-[#0B5D6B] bg-[#E6F3F5]/60" : "text-slate-700"
          }`}
        >
          <FileCheck2 className="w-5 h-5" aria-hidden="true" />
          <span>{t("nav.schemes")}</span>
        </button>
      </nav>

      <PrivacyModal open={privacyOpen} onClose={() => setPrivacyOpen(false)} />
    </div>
  );
}
