import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  ClipboardList,
  FileCheck2,
  Hospital,
  MessageSquareHeart,
  ShieldCheck,
  Stethoscope,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import { HeroCareIllustration } from "../components/BrandMark";
import type { TrustSummaryResponse } from "../types/api";

interface HomePageProps {
  trustSummary: TrustSummaryResponse | null;
  onOpenEmergency: () => void;
  onOpenTriage: () => void;
  onOpenHospitals: () => void;
  onOpenSchemes: () => void;
}

export function HomePage({
  trustSummary,
  onOpenEmergency,
  onOpenTriage,
  onOpenHospitals,
  onOpenSchemes,
}: HomePageProps) {
  const { t } = useTranslation();

  const hasApprovedReviewers =
    Boolean(trustSummary) &&
    (trustSummary?.approved_rule_count ?? 0) > 0 &&
    (trustSummary?.reviewers.length ?? 0) > 0;

  const reviewerText = hasApprovedReviewers
    ? trustSummary!.reviewers
        .map((r) => `${r.name}, ${r.registration_number}`)
        .join("; ")
    : "";

  return (
    <div className="space-y-8" data-testid="home-page">
      {/* Hero section */}
      <section className="ap-card p-6 sm:p-8 bg-gradient-to-br from-white via-white to-[#E6F3F5]/60">
        <div className="grid gap-6 md:grid-cols-[1.4fr_0.9fr] items-center">
          <div className="space-y-3">
            <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-bold bg-[#E6F3F5] text-[#084752] border border-[#99CDD6]">
              <ShieldCheck className="w-3.5 h-3.5" aria-hidden="true" />
              <span>{t("home.heroEyebrow")}</span>
            </span>
            <h1 className="text-2xl sm:text-4xl font-extrabold tracking-tight text-[#0F172A] leading-snug">
              {t("home.heroHeading")}
            </h1>
            <p className="text-base text-slate-700 leading-relaxed max-w-2xl">
              {t("home.heroSub")}
            </p>
          </div>
          <div className="flex justify-center md:justify-end">
            <HeroCareIllustration className="w-48 sm:w-56 h-auto" />
          </div>
        </div>
      </section>

      {/* Primary Emergency SOS Card — ALWAYS FIRST and ONE TAP */}
      <section aria-label={t("home.sosTitle")}>
        <button
          type="button"
          onClick={onOpenEmergency}
          data-testid="home-sos-btn"
          className="w-full min-h-[32vh] p-6 sm:p-8 rounded-2xl bg-[#B91C1C] hover:bg-[#991B1B] text-white shadow-lg border-2 border-[#7F1D1D] flex flex-col sm:flex-row items-center justify-between gap-4 text-center sm:text-left ap-motion"
        >
          <div className="flex flex-col sm:flex-row items-center gap-4">
            <span className="w-14 h-14 rounded-2xl bg-white/15 flex items-center justify-center shrink-0">
              <AlertTriangle className="w-8 h-8 text-white" aria-hidden="true" />
            </span>
            <div className="space-y-1">
              <div className="text-xl sm:text-2xl font-black tracking-tight">
                {t("home.sosTitle")}
              </div>
              <div className="text-sm sm:text-base font-medium text-red-50 max-w-xl">
                {t("home.sosDesc")}
              </div>
            </div>
          </div>
          <span className="inline-flex items-center gap-2 px-4 py-2.5 rounded-xl bg-white text-[#991B1B] font-extrabold text-sm shrink-0">
            <span>108 SOS</span>
            <ArrowRight className="w-4 h-4" aria-hidden="true" />
          </span>
        </button>
      </section>

      {/* Three Service Cards */}
      <section aria-labelledby="services-heading" className="space-y-3">
        <h2 id="services-heading" className="text-lg font-extrabold text-slate-900">
          {t("home.servicesHeading")}
        </h2>
        <div className="grid gap-4 md:grid-cols-3">
          <button
            type="button"
            onClick={onOpenTriage}
            data-testid="home-triage-btn"
            className="ap-card p-6 min-h-[140px] flex flex-col justify-between text-left hover:border-[#0B5D6B] hover:shadow-md ap-motion group"
          >
            <div className="space-y-3">
              <span className="w-12 h-12 rounded-xl bg-[#E6F3F5] text-[#0B5D6B] flex items-center justify-center">
                <Stethoscope className="w-6 h-6" aria-hidden="true" />
              </span>
              <div className="text-lg font-extrabold text-slate-900 group-hover:text-[#0B5D6B]">
                {t("home.triageTitle")}
              </div>
              <p className="text-sm text-slate-600 leading-relaxed">
                {t("home.triageDesc")}
              </p>
            </div>
            <span className="pt-4 inline-flex items-center gap-1.5 text-sm font-bold text-[#0B5D6B]">
              <span>{t("home.triageTitle")}</span>
              <ArrowRight className="w-4 h-4" aria-hidden="true" />
            </span>
          </button>

          <button
            type="button"
            onClick={onOpenHospitals}
            data-testid="home-hospitals-btn"
            className="ap-card p-6 min-h-[140px] flex flex-col justify-between text-left hover:border-[#0B5D6B] hover:shadow-md ap-motion group"
          >
            <div className="space-y-3">
              <span className="w-12 h-12 rounded-xl bg-[#E6F3F5] text-[#0B5D6B] flex items-center justify-center">
                <Hospital className="w-6 h-6" aria-hidden="true" />
              </span>
              <div className="text-lg font-extrabold text-slate-900 group-hover:text-[#0B5D6B]">
                {t("home.hospitalsTitle")}
              </div>
              <p className="text-sm text-slate-600 leading-relaxed">
                {t("home.hospitalsDesc")}
              </p>
            </div>
            <span className="pt-4 inline-flex items-center gap-1.5 text-sm font-bold text-[#0B5D6B]">
              <span>{t("home.hospitalsTitle")}</span>
              <ArrowRight className="w-4 h-4" aria-hidden="true" />
            </span>
          </button>

          <button
            type="button"
            onClick={onOpenSchemes}
            data-testid="home-schemes-btn"
            className="ap-card p-6 min-h-[140px] flex flex-col justify-between text-left hover:border-[#0B5D6B] hover:shadow-md ap-motion group"
          >
            <div className="space-y-3">
              <span className="w-12 h-12 rounded-xl bg-[#E6F3F5] text-[#0B5D6B] flex items-center justify-center">
                <FileCheck2 className="w-6 h-6" aria-hidden="true" />
              </span>
              <div className="text-lg font-extrabold text-slate-900 group-hover:text-[#0B5D6B]">
                {t("home.schemesTitle")}
              </div>
              <p className="text-sm text-slate-600 leading-relaxed">
                {t("home.schemesDesc")}
              </p>
            </div>
            <span className="pt-4 inline-flex items-center gap-1.5 text-sm font-bold text-[#0B5D6B]">
              <span>{t("home.schemesTitle")}</span>
              <ArrowRight className="w-4 h-4" aria-hidden="true" />
            </span>
          </button>
        </div>
      </section>

      {/* How It Works (3 steps) */}
      <section aria-labelledby="how-heading" className="space-y-3">
        <h2 id="how-heading" className="text-lg font-extrabold text-slate-900">
          {t("home.howTitle")}
        </h2>
        <div className="grid gap-4 md:grid-cols-3">
          <div className="ap-card p-5 space-y-2">
            <span className="w-10 h-10 rounded-xl bg-[#E6F3F5] text-[#0B5D6B] flex items-center justify-center">
              <MessageSquareHeart className="w-5 h-5" aria-hidden="true" />
            </span>
            <h3 className="text-base font-extrabold text-slate-900">{t("home.step1Title")}</h3>
            <p className="text-sm text-slate-600 leading-relaxed">{t("home.step1Desc")}</p>
          </div>
          <div className="ap-card p-5 space-y-2">
            <span className="w-10 h-10 rounded-xl bg-[#E6F3F5] text-[#0B5D6B] flex items-center justify-center">
              <ClipboardList className="w-5 h-5" aria-hidden="true" />
            </span>
            <h3 className="text-base font-extrabold text-slate-900">{t("home.step2Title")}</h3>
            <p className="text-sm text-slate-600 leading-relaxed">{t("home.step2Desc")}</p>
          </div>
          <div className="ap-card p-5 space-y-2">
            <span className="w-10 h-10 rounded-xl bg-[#E6F3F5] text-[#0B5D6B] flex items-center justify-center">
              <CheckCircle2 className="w-5 h-5" aria-hidden="true" />
            </span>
            <h3 className="text-base font-extrabold text-slate-900">{t("home.step3Title")}</h3>
            <p className="text-sm text-slate-600 leading-relaxed">{t("home.step3Desc")}</p>
          </div>
        </div>
      </section>

      {/* Truthful Why You Can Trust This section */}
      <section
        aria-labelledby="trust-heading"
        data-testid="trust-section"
        className="ap-card p-6 bg-[#E6F3F5]/45 border-[#99CDD6] space-y-3"
      >
        <div className="flex items-start gap-3">
          <span className="w-11 h-11 rounded-xl bg-[#0B5D6B] text-white flex items-center justify-center shrink-0">
            <ShieldCheck className="w-6 h-6" aria-hidden="true" />
          </span>
          <div className="space-y-1">
            <h2 id="trust-heading" className="text-lg font-extrabold text-slate-900">
              {t("home.trustTitle")}
            </h2>
            <p className="text-sm font-bold text-[#084752]" data-testid="trust-review-status">
              {hasApprovedReviewers
                ? `${trustSummary!.approved_rule_count} of ${trustSummary!.total_rule_count ?? trustSummary!.approved_rule_count} rules clinician-approved (${reviewerText})`
                : t("home.trustInProgress")}
            </p>
            <p className="text-sm text-slate-700 leading-relaxed">
              {t("home.trustSafetyNote")}
            </p>
          </div>
        </div>
      </section>
    </div>
  );
}
