import { useState } from "react";
import { useTranslation } from "react-i18next";
import { AlertIcon, CheckCircleIcon, InfoIcon } from "../components/Icons";
import { ErrorBanner } from "../components/UiPrimitives";
import { recordConsent } from "../services/api";

interface ConsentPageProps {
  onAccepted: () => void;
  onEmergency: () => void;
}

export function ConsentPage({ onAccepted, onEmergency }: ConsentPageProps) {
  const { t } = useTranslation();
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleAccept() {
    setSubmitting(true);
    setError(null);
    try {
      await recordConsent();
      onAccepted();
    } catch {
      setError(t("consent.error"));
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <section
      aria-labelledby="consent-heading"
      data-testid="consent-page"
      className="ap-card max-w-2xl mx-auto p-6 sm:p-8 space-y-5"
    >
      <div className="inline-flex items-center gap-2 px-3 py-1.5 rounded-full bg-[#E6F3F5] text-[#084752] border border-[#99CDD6] font-bold text-xs sm:text-sm">
        <InfoIcon className="w-4 h-4" />
        <span>{t("consent.badge")}</span>
      </div>

      <h1 id="consent-heading" className="text-2xl font-extrabold text-slate-900">
        {t("consent.heading")}
      </h1>

      <div className="space-y-3 text-base text-slate-700 leading-relaxed">
        <p className="font-semibold text-slate-900">{t("consent.body1")}</p>
        <p className="font-bold text-[#991B1B] bg-red-50 border border-red-200 rounded-xl p-3.5">
          {t("consent.body2")}
        </p>
        <p className="text-sm text-slate-600">{t("consent.body3")}</p>
      </div>

      {error ? <ErrorBanner message={error} onRetry={handleAccept} /> : null}

      <div className="flex flex-col gap-3 pt-2">
        <button
          type="button"
          onClick={handleAccept}
          disabled={submitting}
          data-testid="consent-accept-btn"
          className="w-full min-h-[56px] px-5 py-3 rounded-xl bg-[#0B5D6B] hover:bg-[#084752] text-white font-bold text-base flex items-center justify-center gap-2 disabled:opacity-60 ap-motion"
        >
          <CheckCircleIcon className="w-5 h-5" />
          <span>{t("consent.acceptBtn")}</span>
        </button>

        <button
          type="button"
          onClick={onEmergency}
          className="w-full min-h-[56px] px-5 py-3 rounded-xl bg-[#B91C1C] hover:bg-[#991B1B] text-white font-bold text-base flex items-center justify-center gap-2 ap-motion"
        >
          <AlertIcon className="w-5 h-5" />
          <span>{t("consent.emergencyBtn")}</span>
        </button>
      </div>
    </section>
  );
}
