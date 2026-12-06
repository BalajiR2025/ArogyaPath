import { useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { EmptyState, ErrorBanner, SkeletonCard } from "../components/UiPrimitives";
import { addCaseStep, getCaseSlipPdfUrl, getCaseTimeline } from "../services/api";
import type { AppLanguage, CaseTimelineResponse } from "../types/api";

interface TimelinePageProps {
  caseId: string;
  shareToken?: string | null;
  lang: AppLanguage;
  onStartCheck?: () => void;
}

export function TimelinePage({ caseId, shareToken, lang, onStartCheck }: TimelinePageProps) {
  const { t } = useTranslation();
  const [timeline, setTimeline] = useState<CaseTimelineResponse | null>(null);
  const [note, setNote] = useState("");
  const [loading, setLoading] = useState<boolean>(Boolean(caseId));
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    if (!caseId) {
      setLoading(false);
      return;
    }
    setLoading(true);
    try {
      const data = await getCaseTimeline(caseId, shareToken);
      setTimeline(data);
      setError(null);
    } catch {
      setError("Could not load case timeline.");
    } finally {
      setLoading(false);
    }
  }, [caseId, shareToken]);

  useEffect(() => {
    void load();
  }, [load]);

  async function handleAdvance(toState: string) {
    if (!caseId) return;
    try {
      const updated = await addCaseStep(caseId, { to_state: toState, note: note.trim() });
      setTimeline(updated);
      setNote("");
      setError(null);
    } catch {
      setError("Transition rejected.");
    }
  }

  if (!caseId) {
    return (
      <section data-testid="timeline-page" className="max-w-2xl mx-auto">
        <EmptyState
          title={t("timeline.emptyTitle")}
          description={t("timeline.emptyDesc")}
          headingLevel="h1"
          action={
            onStartCheck ? (
              <button
                type="button"
                onClick={onStartCheck}
                className="min-h-[56px] px-6 rounded-xl bg-[#0B5D6B] hover:bg-[#084752] text-white font-bold ap-motion"
              >
                {t("timeline.startCheckBtn")}
              </button>
            ) : undefined
          }
        />
      </section>
    );
  }

  return (
    <section className="space-y-6 max-w-3xl mx-auto" data-testid="timeline-page">
      <div className="ap-card p-6 flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-2xl font-extrabold text-slate-900">
          {t("timeline.heading")} #{caseId.slice(0, 8)}
        </h1>
        <a
          href={getCaseSlipPdfUrl(caseId, lang, shareToken)}
          target="_blank"
          rel="noreferrer"
          data-testid="print-slip-btn"
          className="min-h-[56px] px-5 rounded-xl bg-[#0B5D6B] hover:bg-[#084752] text-white font-bold flex items-center ap-motion"
        >
          {t("timeline.printSlipBtn")}
        </a>
      </div>

      {error ? <ErrorBanner message={error} onRetry={() => void load()} /> : null}

      {loading ? <SkeletonCard count={2} /> : null}

      {!loading && timeline ? (
        <>
          <div className="ap-card p-5 space-y-1.5">
            <p className="text-lg font-extrabold text-slate-900">
              {t("timeline.currentState")}: <span className="uppercase text-[#0B5D6B]">{timeline.current_state}</span>{" "}
              ({timeline.triage_level ?? "N/A"})
            </p>
            {timeline.recommended_facility ? (
              <p className="text-sm font-semibold text-slate-700">
                Facility: {timeline.recommended_facility.name}
              </p>
            ) : null}
          </div>

          {!shareToken && timeline.allowed_next_states.length > 0 ? (
            <div className="ap-card p-5 space-y-3">
              <h2 className="text-lg font-extrabold text-slate-900">{t("timeline.advanceTitle")}</h2>
              <input
                type="text"
                aria-label={t("timeline.notePlaceholder")}
                value={note}
                onChange={(e) => setNote(e.target.value)}
                placeholder={t("timeline.notePlaceholder")}
                className="w-full min-h-[56px] px-3.5 rounded-xl border border-slate-300 font-medium"
              />
              <div className="flex flex-wrap gap-2">
                {timeline.allowed_next_states.map((st) => (
                  <button
                    key={st}
                    type="button"
                    onClick={() => handleAdvance(st)}
                    className="min-h-[52px] px-4 rounded-xl bg-[#0B5D6B] hover:bg-[#084752] text-white font-bold text-sm ap-motion"
                  >
                    {t("timeline.advanceBtn")}: {st}
                  </button>
                ))}
              </div>
            </div>
          ) : null}

          <div className="ap-card p-5 space-y-3">
            <h2 className="text-lg font-extrabold text-slate-900">{t("timeline.stepsTitle")}</h2>
            <ol className="space-y-2.5">
              {timeline.steps.map((s) => (
                <li key={s.id} className="p-3.5 rounded-xl bg-slate-50 border border-slate-200">
                  <div className="font-extrabold text-slate-900 uppercase text-sm">{s.step_type}</div>
                  <div className="text-xs font-semibold text-slate-600">
                    {s.who} ({s.actor_role}) · {(s.completed_at || s.created_at).slice(0, 19)}
                  </div>
                  {s.note ? <p className="text-sm text-slate-800 mt-1">{s.note}</p> : null}
                </li>
              ))}
            </ol>
          </div>

          <div className="ap-card p-5 space-y-2">
            <h2 className="text-lg font-extrabold text-slate-900">{t("timeline.remindersTitle")}</h2>
            {timeline.reminders.length === 0 ? (
              <p className="text-sm text-slate-600">{t("timeline.noReminders")}</p>
            ) : (
              <ul className="space-y-2">
                {timeline.reminders.map((r) => (
                  <li key={r.id} className="p-3.5 rounded-xl bg-slate-50 border border-slate-200 text-sm">
                    <span className="font-bold uppercase text-[#0B5D6B]">[{r.status}]</span> {r.message} (Due:{" "}
                    {r.due_at.slice(0, 10)})
                  </li>
                ))}
              </ul>
            )}
          </div>
        </>
      ) : null}
    </section>
  );
}
