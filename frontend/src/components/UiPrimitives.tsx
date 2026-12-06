import {
  AlertCircle,
  AlertTriangle,
  CheckCircle2,
  Clock,
  ShieldCheck,
  X,
} from "lucide-react";
import type { ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { SEVERITY_TOKENS } from "../design/tokens";
import type { FacilityConfidenceTier, TriageLevel } from "../types/api";
import { EmptyCareIllustration } from "./BrandMark";

export function SeverityBadge({
  level,
  label,
}: {
  level: TriageLevel;
  label?: string;
}) {
  const tone = SEVERITY_TOKENS[level];
  const Icon =
    level === "RED" ? AlertTriangle : level === "AMBER" ? Clock : CheckCircle2;
  return (
    <span
      className="inline-flex items-center gap-2 px-3.5 py-1.5 rounded-full text-sm font-extrabold border"
      style={{
        backgroundColor: tone.badgeBg,
        color: tone.badgeText,
        borderColor: tone.border,
      }}
    >
      <Icon className="w-4 h-4 shrink-0" aria-hidden="true" />
      <span>{label ?? level}</span>
    </span>
  );
}

export function TierBadge({ tier }: { tier?: FacilityConfidenceTier }) {
  const { t } = useTranslation();
  if (tier === "verified") {
    return (
      <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-bold bg-emerald-50 text-emerald-900 border border-emerald-400">
        <ShieldCheck className="w-3.5 h-3.5 shrink-0" aria-hidden="true" />
        <span>{t("hospitals.tierVerified")}</span>
      </span>
    );
  }
  if (tier === "listed") {
    return (
      <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-bold bg-blue-50 text-blue-900 border border-blue-300">
        <CheckCircle2 className="w-3.5 h-3.5 shrink-0" aria-hidden="true" />
        <span>{t("hospitals.tierListed")}</span>
      </span>
    );
  }
  return (
    <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-bold bg-amber-50 text-amber-950 border border-amber-400">
      <AlertCircle className="w-3.5 h-3.5 shrink-0" aria-hidden="true" />
      <span>{t("hospitals.tierMapped")}</span>
    </span>
  );
}

export function SkeletonCard({ count = 3 }: { count?: number }) {
  return (
    <div className="space-y-3" aria-busy="true" aria-live="polite">
      {Array.from({ length: count }).map((_, idx) => (
        <div
          key={idx}
          className="ap-card p-5 space-y-3 animate-pulse"
        >
          <div className="h-5 w-2/3 bg-slate-200 rounded-md" />
          <div className="h-4 w-1/2 bg-slate-200 rounded-md" />
          <div className="h-10 w-full bg-slate-100 rounded-xl" />
        </div>
      ))}
    </div>
  );
}

export function EmptyState({
  title,
  description,
  action,
  headingLevel = "h3",
}: {
  title: string;
  description: string;
  action?: ReactNode;
  headingLevel?: "h1" | "h2" | "h3";
}) {
  const Heading = headingLevel;
  return (
    <div className="ap-card p-8 text-center flex flex-col items-center gap-3">
      <EmptyCareIllustration className="w-20 h-20" />
      <Heading className="text-lg font-extrabold text-slate-900">{title}</Heading>
      <p className="text-sm text-slate-600 max-w-md">{description}</p>
      {action ? <div className="pt-2">{action}</div> : null}
    </div>
  );
}

export function ErrorBanner({
  message,
  onRetry,
  retryLabel = "Retry",
}: {
  message: string;
  onRetry?: () => void;
  retryLabel?: string;
}) {
  return (
    <div
      role="alert"
      className="p-4 rounded-2xl bg-red-50 border border-red-300 text-red-950 flex flex-wrap items-center justify-between gap-3"
    >
      <div className="flex items-center gap-2.5 text-sm font-semibold">
        <AlertTriangle className="w-5 h-5 text-red-700 shrink-0" aria-hidden="true" />
        <span>{message}</span>
      </div>
      {onRetry ? (
        <button
          type="button"
          onClick={onRetry}
          className="min-h-[44px] px-4 rounded-xl bg-white text-red-900 border border-red-300 font-bold text-sm hover:bg-red-100 ap-motion"
        >
          {retryLabel}
        </button>
      ) : null}
    </div>
  );
}

export function PrivacyModal({
  open,
  onClose,
}: {
  open: boolean;
  onClose: () => void;
}) {
  const { t } = useTranslation();
  if (!open) return null;
  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="privacy-modal-title"
      className="fixed inset-0 z-50 bg-slate-900/50 backdrop-blur-[1px] flex items-center justify-center p-4"
    >
      <div className="ap-card max-w-lg w-full p-6 space-y-4">
        <div className="flex items-start justify-between gap-3">
          <h2 id="privacy-modal-title" className="text-xl font-extrabold text-slate-900">
            {t("privacy.title")}
          </h2>
          <button
            type="button"
            onClick={onClose}
            aria-label={t("privacy.close")}
            className="min-h-[44px] min-w-[44px] rounded-xl border border-slate-200 flex items-center justify-center text-slate-700 hover:bg-slate-100"
          >
            <X className="w-5 h-5" />
          </button>
        </div>
        <ul className="space-y-2.5 text-sm text-slate-700 leading-relaxed list-disc pl-5">
          <li>{t("privacy.body1")}</li>
          <li>{t("privacy.body2")}</li>
          <li>{t("privacy.body3")}</li>
        </ul>
        <button
          type="button"
          onClick={onClose}
          className="w-full min-h-[56px] rounded-xl bg-[#0B5D6B] hover:bg-[#084752] text-white font-bold text-base ap-motion"
        >
          {t("privacy.close")}
        </button>
      </div>
    </div>
  );
}
