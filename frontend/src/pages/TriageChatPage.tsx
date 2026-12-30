import { useState } from "react";
import { useTranslation } from "react-i18next";
import { MicIcon, StethoscopeIcon } from "../components/Icons";
import {
  answerTriageQuestions,
  ApiHttpError,
  routeFirstMessage,
  startTriageSession,
  undoLastTriageAnswer,
} from "../services/api";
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
  onRouteTarget?: (target: "schemes" | "hospitals") => void;
  onComplete: (result: TriageResultResponse, inputText: string) => void;
}

type WizardStep = "age" | "pregnant" | "symptoms" | "clarify";

interface ChatBubble {
  id: string;
  sender: "user" | "assistant";
  text: string;
}

export function TriageChatPage({
  lang,
  prefill,
  onRouteTarget,
  onComplete,
}: TriageChatPageProps) {
  const { t } = useTranslation();
  const [step, setStep] = useState<WizardStep>(prefill ? "symptoms" : "age");
  const [ageYears, setAgeYears] = useState<number | null>(prefill?.ageYears ?? null);
  const [pregnant, setPregnant] = useState<boolean | null>(prefill?.pregnant ?? null);
  const [symptomText, setSymptomText] = useState("");
  const [freeReplyText, setFreeReplyText] = useState("");
  const [listening, setListening] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [neutralNotice, setNeutralNotice] = useState<string | null>(null);
  const [sessionResult, setSessionResult] = useState<TriageResultResponse | null>(null);
  const [chatBubbles, setChatBubbles] = useState<ChatBubble[]>([]);
  const [whyOpen, setWhyOpen] = useState(false);

  const speechAvailable = isSpeechRecognitionSupported();
  const maxQ = sessionResult?.max_questions ?? 8;
  const askedCount = sessionResult ? (sessionResult.questions_asked_count ?? 0) + 1 : 1;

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

  function handleMic(target: "initial" | "reply") {
    if (!speechAvailable || listening) return;
    setListening(true);
    startSpeechRecognition(lang, {
      onTranscript: (text) => {
        if (target === "initial") {
          setSymptomText((prev) => (prev ? `${prev} ${text}` : text));
        } else {
          setFreeReplyText((prev) => (prev ? `${prev} ${text}` : text));
        }
      },
      onError: () => setListening(false),
      onEnd: () => setListening(false),
    });
  }

  function questionDisplayText(q: TriageResultResponse["open_questions"][number]): string {
    if (q.rephrased_text && q.rephrased_text.trim()) return q.rephrased_text;
    return lang === "ta" ? q.question_ta : q.question_en;
  }

  async function handleSubmitSymptoms(e: React.FormEvent) {
    e.preventDefault();
    const trimmed = symptomText.trim();
    if (!trimmed) return;
    setLoading(true);
    setError(null);
    setNeutralNotice(null);

    if (!navigator.onLine) {
      const clientId = newClientUuid();
      const offlineRes = evaluateOfflineTriage({
        clientId,
        text: trimmed,
        language: lang,
        ageYears,
        pregnant,
      });
      await enqueueTriageCase({
        client_id: clientId,
        member_id: prefill?.memberId ?? null,
        language: lang,
        raw_input: trimmed,
        final_level: offlineRes.level,
        reasons: offlineRes.reasons,
        rule_hits: offlineRes.rule_hits.map((h) => ({ rule_id: h.rule_id, version: h.version })),
        created_at: offlineRes.created_at,
      });
      setLoading(false);
      onComplete(offlineRes, trimmed);
      return;
    }

    try {
      // First-message intent check (falls through gracefully if route endpoint is unmocked)
      const routed = await routeFirstMessage(trimmed, lang === "ta" ? "ta" : "en").catch(() => null);
      if (routed && routed.intent === "scheme_question" && onRouteTarget) {
        onRouteTarget("schemes");
        return;
      }
      if (routed && routed.intent === "hospital_search" && onRouteTarget) {
        onRouteTarget("hospitals");
        return;
      }
      if (routed && (routed.intent === "general_health_info" || routed.intent === "other")) {
        setNeutralNotice(
          lang === "ta"
            ? routed.neutral_reply_ta || routed.neutral_reply_en || ""
            : routed.neutral_reply_en || ""
        );
        return;
      }

      const res = await startTriageSession({
        text: trimmed,
        language: lang === "ta" ? "ta" : "en",
        age_years: ageYears,
        sex: pregnant === true ? "f" : "unknown",
        pregnant,
        member_id: prefill?.memberId ?? null,
      });
      if (res.level === "RED" || res.open_questions.length === 0) {
        onComplete(res, trimmed);
        return;
      }
      const firstQ = res.open_questions[0];
      setChatBubbles([
        { id: "u_0", sender: "user", text: trimmed },
        { id: `q_${firstQ.id}`, sender: "assistant", text: questionDisplayText(firstQ) },
      ]);
      setSessionResult(res);
      setWhyOpen(false);
      setStep("clarify");
    } catch (err) {
      setError(formatTriageError(err));
    } finally {
      setLoading(false);
    }
  }

  async function submitAnswerPayload(
    questionId: string,
    payload: { answer?: boolean | null; free_text?: string | null; duration_hours?: number | null },
    userBubbleText: string
  ) {
    if (!sessionResult) return;
    setLoading(true);
    setError(null);
    setWhyOpen(false);
    try {
      const updated = await answerTriageQuestions(sessionResult.session_id, [
        { question_id: questionId, ...payload },
      ]);
      if (updated.level === "RED" || updated.open_questions.length === 0) {
        onComplete(updated, symptomText.trim());
        return;
      }
      const nextQ = updated.open_questions[0];
      const nextPrompt = nextQ.clarification_retry
        ? `${lang === "ta" ? "சற்று தெளிவாகக் கூறவும்: " : "Could you clarify: "}${questionDisplayText(nextQ)}`
        : questionDisplayText(nextQ);
      setChatBubbles((prev) => [
        ...prev,
        { id: `u_${Date.now()}`, sender: "user", text: userBubbleText },
        { id: `a_${Date.now()}`, sender: "assistant", text: nextPrompt },
      ]);
      setFreeReplyText("");
      setSessionResult(updated);
    } catch (err) {
      setError(formatTriageError(err));
    } finally {
      setLoading(false);
    }
  }

  async function handleUndoLast() {
    if (!sessionResult) return;
    setLoading(true);
    setError(null);
    setWhyOpen(false);
    try {
      const reverted = await undoLastTriageAnswer(sessionResult.session_id);
      const q = reverted.open_questions[0];
      setChatBubbles((prev) => {
        const sliced = prev.length > 2 ? prev.slice(0, -2) : prev;
        if (!q) return sliced;
        return [...sliced.slice(0, -1), { id: `a_${Date.now()}`, sender: "assistant", text: questionDisplayText(q) }];
      });
      setSessionResult(reverted);
    } catch (err) {
      setError(formatTriageError(err));
    } finally {
      setLoading(false);
    }
  }

  const currentQuestion = sessionResult?.open_questions[0] ?? null;
  const understoodEntries = Object.entries(sessionResult?.understood_summary || {});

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

      {neutralNotice ? (
        <div
          role="status"
          data-testid="intent-neutral-reply"
          className="p-4 rounded-2xl bg-[#E6F3F5] border border-[#99CDD6] text-[#084752] font-semibold text-sm"
        >
          {neutralNotice}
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
              onClick={() => handleMic("initial")}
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
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div
              data-testid="clarify-progress-badge"
              className="text-xs font-bold text-[#084752] bg-[#E6F3F5] px-3 py-1.5 rounded-full border border-[#99CDD6]"
            >
              {t("triage.questionProgress", { current: askedCount, total: maxQ })}
            </div>
            {sessionResult?.can_undo ? (
              <button
                type="button"
                disabled={loading}
                onClick={() => void handleUndoLast()}
                data-testid="undo-answer-btn"
                className="min-h-[40px] px-3 rounded-xl border border-slate-300 bg-white hover:bg-slate-50 text-slate-800 text-xs font-bold"
              >
                Undo last answer
              </button>
            ) : null}
          </div>

          <div className="space-y-2.5 max-h-[260px] overflow-y-auto p-1" data-testid="chat-bubbles">
            {chatBubbles.map((b) => (
              <div
                key={b.id}
                className={`flex ${b.sender === "user" ? "justify-end" : "justify-start"}`}
              >
                <div
                  className={`max-w-[85%] px-4 py-3 rounded-2xl text-sm font-semibold leading-relaxed ${
                    b.sender === "user"
                      ? "bg-[#0B5D6B] text-white rounded-br-sm"
                      : "bg-slate-100 text-slate-900 border border-slate-200 rounded-bl-sm"
                  }`}
                >
                  {b.text}
                </div>
              </div>
            ))}
          </div>

          <div>
            <button
              type="button"
              data-testid="why-asked-btn"
              onClick={() => setWhyOpen((o) => !o)}
              className="text-xs font-bold text-[#0B5D6B] underline min-h-[36px]"
            >
              Why am I being asked this?
            </button>
            {whyOpen ? (
              <div
                data-testid="why-asked-panel"
                className="mt-1.5 p-3 rounded-xl bg-slate-50 border border-slate-200 text-xs text-slate-700"
              >
                Checking feature <strong>{currentQuestion.ontology_id.replace(/_/g, " ")}</strong>
                {currentQuestion.informs_rules && currentQuestion.informs_rules.length > 0
                  ? ` (informs rule${currentQuestion.informs_rules.length > 1 ? "s" : ""}: ${currentQuestion.informs_rules.join(", ")})`
                  : ""}
                .
              </div>
            ) : null}
          </div>

          {currentQuestion.answer_type === "duration" ? (
            <div className="grid gap-2 sm:grid-cols-3">
              {[
                { label: "< 6 hours", hours: 4 },
                { label: "1 day", hours: 24 },
                { label: "3+ days", hours: 72 },
              ].map((d) => (
                <button
                  key={d.hours}
                  type="button"
                  disabled={loading}
                  onClick={() =>
                    void submitAnswerPayload(currentQuestion.id, { duration_hours: d.hours }, d.label)
                  }
                  className="min-h-[48px] px-3 rounded-xl bg-[#E6F3F5] border border-[#99CDD6] text-[#084752] font-bold text-sm"
                >
                  {d.label}
                </button>
              ))}
            </div>
          ) : null}

          <div className="grid gap-3 sm:grid-cols-2">
            <button
              type="button"
              disabled={loading}
              onClick={() =>
                void submitAnswerPayload(currentQuestion.id, { answer: true }, t("triage.yes"))
              }
              data-testid="clarify-yes-btn"
              className="min-h-[56px] px-5 rounded-xl bg-[#B91C1C] hover:bg-[#991B1B] text-white font-extrabold text-lg ap-motion"
            >
              {t("triage.yes")}
            </button>
            <button
              type="button"
              disabled={loading}
              onClick={() =>
                void submitAnswerPayload(currentQuestion.id, { answer: false }, t("triage.no"))
              }
              data-testid="clarify-no-btn"
              className="min-h-[56px] px-5 rounded-xl bg-[#0B5D6B] hover:bg-[#084752] text-white font-extrabold text-lg ap-motion"
            >
              {t("triage.no")}
            </button>
          </div>

          <form
            onSubmit={(e) => {
              e.preventDefault();
              if (!freeReplyText.trim()) return;
              void submitAnswerPayload(
                currentQuestion.id,
                { free_text: freeReplyText.trim() },
                freeReplyText.trim()
              );
            }}
            className="flex flex-wrap gap-2 pt-2 border-t border-slate-200"
          >
            <input
              type="text"
              aria-label="Reply in your own words"
              data-testid="clarify-free-text-input"
              value={freeReplyText}
              onChange={(e) => setFreeReplyText(e.target.value)}
              placeholder="Or type / speak your answer..."
              className="flex-1 min-w-[200px] min-h-[48px] px-3 rounded-xl border border-slate-300 text-sm"
            />
            {speechAvailable ? (
              <button
                type="button"
                onClick={() => handleMic("reply")}
                className="min-h-[48px] px-3 rounded-xl bg-slate-800 text-white font-bold text-sm"
              >
                <MicIcon className="w-4 h-4" />
              </button>
            ) : null}
            <button
              type="submit"
              disabled={loading || !freeReplyText.trim()}
              data-testid="clarify-free-text-send"
              className="min-h-[48px] px-4 rounded-xl bg-slate-900 text-white font-bold text-sm disabled:opacity-50"
            >
              Send
            </button>
          </form>

          {understoodEntries.length > 0 ? (
            <div
              data-testid="understood-summary-live"
              className="p-3 rounded-xl bg-slate-50 border border-slate-200 text-xs text-slate-700"
            >
              <strong className="text-slate-900">Understood so far: </strong>
              {understoodEntries
                .map(([k, v]) => `${k.replace(/_/g, " ")} (${v})`)
                .join(", ")}
            </div>
          ) : null}
        </div>
      ) : null}
    </section>
  );
}
