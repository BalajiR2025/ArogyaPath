import { useState } from "react";
import { useTranslation } from "react-i18next";
import { MicIcon, StethoscopeIcon } from "../components/Icons";
import { answerTriageQuestions, ApiHttpError, startTriageSession } from "../services/api";
import { getAuthState, saveAuthState } from "../services/offlineCache";
import { enqueueTriageCase, newClientUuid } from "../services/offlineQueue";
import { evaluateOfflineTriage } from "../services/offlineTriage";
import {
  isSpeechRecognitionSupported,
  startSpeechRecognition,
} from "../services/speech";
import type { AppLanguage, TriageResultResponse } from "../types/api";

interface TriageChatPageProps {
  lang: AppLanguage;
  prefill?: {
    memberId?: string;
    ageYears: number | null;
    pregnant: boolean | null;
  } | null;
  onComplete: (result: TriageResultResponse, inputText: string) => void;
}

type WizardStep = "age" | "pregnant" | "symptoms" | "clarify";

export function TriageChatPage({ lang, prefill, onComplete }: TriageChatPageProps) {
  const { t } = useTranslation();
  const [step, setStep] = useState<WizardStep>(prefill ? "symptoms" : "age");
  const [ageYears, setAgeYears] = useState<number | null>(prefill?.ageYears ?? null);
  const [pregnant, setPregnant] = useState<boolean | null>(prefill?.pregnant ?? null);
  const [symptomText, setSymptomText] = useState("");
  const [listening, setListening] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [sessionResult, setSessionResult] = useState<TriageResultResponse | null>(null);
  const [askedCount, setAskedCount] = useState(0);

  const speechAvailable = isSpeechRecognitionSupported();

  const stepNumber = step === "age" ? 1 : step === "pregnant" ? 2 : step === "symptoms" ? 3 : 4;
  const totalSteps = sessionResult && sessionResult.open_questions.length > 0 ? 4 : 3;

  function formatTriageError(err: unknown): string {
    if (err instanceof ApiHttpError) {
      if (err.status === 401) {
        saveAuthState(null);
        return t("triage.errorSessionExpired");
      }
      if (err.status === 403) {
        const current = getAuthState();
        if (current) {
          saveAuthState({ ...current, consented: false });
        }
        return t("triage.errorConsentMissing");
      }
      if (err.status === 422) {
        return t("triage.errorInvalidInput");
      }
      if (err.status === 502 || err.status === 504) {
        return t("triage.error");
      }
      if (err.status >= 500) {
        return t("triage.errorServer");
      }
      return t("triage.errorServer");
    }
    return t("triage.error");
  }

  function handleSelectAge(years: number) {
    setAgeYears(years);
    if (years < 12 || years >= 60) {
      setPregnant(false);
      setStep("symptoms");
    } else {
      setStep("pregnant");
    }
  }

  function handleSelectPregnant(value: boolean | null) {
    setPregnant(value);
    setStep("symptoms");
  }

  function handleMic() {
    if (!speechAvailable || listening) return;
    setListening(true);
    startSpeechRecognition(lang, {
      onTranscript: (text) => setSymptomText((prev) => (prev ? `${prev} ${text}` : text)),
      onError: () => setListening(false),
      onEnd: () => setListening(false),
    });
  }

  async function handleSubmitSymptoms(e: React.FormEvent) {
    e.preventDefault();
    if (!symptomText.trim()) return;
    setLoading(true);
    setError(null);

    if (!navigator.onLine) {
      const clientId = newClientUuid();
      const offlineRes = evaluateOfflineTriage({
        clientId,
        text: symptomText.trim(),
        language: lang,
        ageYears,
        pregnant,
      });
      await enqueueTriageCase({
        client_id: clientId,
        member_id: prefill?.memberId ?? null,
        language: lang,
        raw_input: symptomText.trim(),
        final_level: offlineRes.level,
        reasons: offlineRes.reasons,
        rule_hits: offlineRes.rule_hits.map((h) => ({ rule_id: h.rule_id, version: h.version })),
        created_at: offlineRes.created_at,
      });
      setLoading(false);
      onComplete(offlineRes, symptomText.trim());
      return;
    }

    try {
      const res = await startTriageSession({
        text: symptomText.trim(),
        language: lang === "ta" ? "ta" : "en",
        age_years: ageYears,
        sex: pregnant === true ? "f" : "unknown",
        pregnant,
        member_id: prefill?.memberId ?? null,
      });
      if (res.level === "RED" || res.open_questions.length === 0) {
        onComplete(res, symptomText.trim());
        return;
      }
      setSessionResult(res);
      setAskedCount(1);
      setStep("clarify");
    } catch (err) {
      setError(formatTriageError(err));
    } finally {
      setLoading(false);
    }
  }

  async function handleAnswerQuestion(questionId: string, answer: boolean) {
    if (!sessionResult) return;
    setLoading(true);
    setError(null);
    try {
      const updated = await answerTriageQuestions(sessionResult.session_id, [
        { question_id: questionId, answer },
      ]);
      if (updated.level === "RED" || updated.open_questions.length === 0) {
        onComplete(updated, symptomText.trim());
        return;
      }
      setSessionResult(updated);
      setAskedCount((c) => Math.min(3, c + 1));
    } catch (err) {
      setError(formatTriageError(err));
    } finally {
      setLoading(false);
    }
  }

  const currentQuestion = sessionResult?.open_questions[0] ?? null;

  return (
    <section
      aria-labelledby="triage-heading"
      data-testid="triage-page"
      className="ap-card max-w-2xl mx-auto p-6 sm:p-8 space-y-5"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h1 id="triage-heading" className="text-2xl font-extrabold text-slate-900 flex items-center gap-2.5">
          <StethoscopeIcon className="w-7 h-7 text-[#0B5D6B]" />
          <span>{t("triage.heading")}</span>
        </h1>
        <span className="px-3 py-1 rounded-full bg-[#E6F3F5] text-[#084752] border border-[#99CDD6] text-xs font-bold">
          {t("triage.progress", { current: stepNumber, total: totalSteps })}
        </span>
      </div>

      <div className="w-full h-2.5 rounded-full bg-slate-200 overflow-hidden" aria-hidden="true">
        <div
          className="h-full bg-[#0B5D6B] ap-motion"
          style={{ width: `${Math.round((stepNumber / totalSteps) * 100)}%` }}
        />
      </div>

      {error ? (
        <div role="alert" className="p-4 rounded-2xl bg-red-50 border border-red-300 text-red-950 font-semibold space-y-3">
          <p>{error}</p>
          <a
            href="tel:108"
            data-testid="triage-error-call-108"
            className="inline-flex min-h-[56px] px-5 py-2 rounded-xl bg-[#B91C1C] hover:bg-[#991B1B] text-white font-bold items-center justify-center ap-motion"
          >
            {t("emergency.call108")}
          </a>
        </div>
      ) : null}

      {step === "age" ? (
        <div className="space-y-4" data-testid="step-age">
          <p className="text-lg font-extrabold text-slate-900">{t("triage.agePrompt")}</p>
          <div className="grid gap-3 sm:grid-cols-2">
            {[
              { label: t("triage.ageUnder5"), years: 3 },
              { label: t("triage.age5to17"), years: 12 },
              { label: t("triage.age18to59"), years: 30 },
              { label: t("triage.age60plus"), years: 65 },
            ].map((item) => (
              <button
                key={item.years}
                type="button"
                onClick={() => handleSelectAge(item.years)}
                className="min-h-[64px] px-5 py-3 rounded-xl bg-[#0B5D6B] hover:bg-[#084752] text-white font-bold text-base text-left ap-motion"
              >
                {item.label}
              </button>
            ))}
          </div>
        </div>
      ) : null}

      {step === "pregnant" ? (
        <div className="space-y-4" data-testid="step-pregnant">
          <p className="text-lg font-extrabold text-slate-900">{t("triage.pregnantPrompt")}</p>
          <div className="grid gap-3 sm:grid-cols-3">
            <button
              type="button"
              onClick={() => handleSelectPregnant(true)}
              className="min-h-[60px] px-4 rounded-xl bg-[#0B5D6B] hover:bg-[#084752] text-white font-bold text-base ap-motion"
            >
              {t("triage.yes")}
            </button>
            <button
              type="button"
              onClick={() => handleSelectPregnant(false)}
              className="min-h-[60px] px-4 rounded-xl bg-slate-800 hover:bg-slate-900 text-white font-bold text-base ap-motion"
            >
              {t("triage.no")}
            </button>
            <button
              type="button"
              onClick={() => handleSelectPregnant(null)}
              className="min-h-[60px] px-4 rounded-xl bg-slate-100 hover:bg-slate-200 text-slate-900 font-bold text-base border border-slate-300 ap-motion"
            >
              {t("triage.notApplicable")}
            </button>
          </div>
        </div>
      ) : null}

      {step === "symptoms" ? (
        <form onSubmit={handleSubmitSymptoms} className="space-y-4" data-testid="step-symptoms">
          <label htmlFor="symptom-input" className="block text-lg font-extrabold text-slate-900">
            {t("triage.symptomPrompt")}
          </label>

          {speechAvailable ? (
            <button
              type="button"
              onClick={handleMic}
              data-testid="voice-mic-btn"
              className="w-full min-h-[56px] px-5 rounded-xl bg-slate-800 hover:bg-slate-900 text-white font-bold text-base flex items-center justify-center gap-2.5 ap-motion"
            >
              <MicIcon className="w-5 h-5" />
              <span>{listening ? t("triage.micListening") : t("triage.micStart")}</span>
            </button>
          ) : (
            <div
              role="status"
              data-testid="voice-fallback-notice"
              className="p-3.5 rounded-xl bg-amber-50 border border-amber-300 text-amber-950 font-semibold text-sm"
            >
              {t("triage.micUnavailable")}
            </div>
          )}

          <textarea
            id="symptom-input"
            rows={4}
            value={symptomText}
            onChange={(e) => setSymptomText(e.target.value)}
            placeholder={t("triage.symptomPlaceholder")}
            className="w-full p-4 rounded-xl border border-slate-300 text-slate-900 text-base font-medium focus:border-[#0B5D6B]"
            required
          />

          <button
            type="submit"
            disabled={loading || !symptomText.trim()}
            data-testid="submit-symptoms-btn"
            className="w-full min-h-[56px] px-5 rounded-xl bg-[#0B5D6B] hover:bg-[#084752] text-white font-extrabold text-lg disabled:opacity-50 ap-motion"
          >
            {loading ? t("triage.submitting") : t("triage.submitSymptoms")}
          </button>
        </form>
      ) : null}

      {step === "clarify" && currentQuestion ? (
        <div className="space-y-4" data-testid="step-clarify">
          <div className="text-xs font-bold text-[#084752] bg-[#E6F3F5] px-3 py-1.5 rounded-full inline-block border border-[#99CDD6]">
            {t("triage.questionProgress", { current: askedCount, total: 3 })}
          </div>
          <p className="text-sm font-semibold text-slate-600">{t("triage.clarifyHint")}</p>
          <div className="p-4 rounded-2xl bg-slate-50 border border-slate-200 text-lg font-extrabold text-slate-900">
            {lang === "ta" ? currentQuestion.question_ta : currentQuestion.question_en}
          </div>
          <div className="grid gap-3 sm:grid-cols-2">
            <button
              type="button"
              disabled={loading}
              onClick={() => handleAnswerQuestion(currentQuestion.id, true)}
              data-testid="clarify-yes-btn"
              className="min-h-[56px] px-5 rounded-xl bg-[#B91C1C] hover:bg-[#991B1B] text-white font-extrabold text-lg ap-motion"
            >
              {t("triage.yes")}
            </button>
            <button
              type="button"
              disabled={loading}
              onClick={() => handleAnswerQuestion(currentQuestion.id, false)}
              data-testid="clarify-no-btn"
              className="min-h-[56px] px-5 rounded-xl bg-[#0B5D6B] hover:bg-[#084752] text-white font-extrabold text-lg ap-motion"
            >
              {t("triage.no")}
            </button>
          </div>
        </div>
      ) : null}
    </section>
  );
}
