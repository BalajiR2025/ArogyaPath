import { useState } from "react";
import { useTranslation } from "react-i18next";
import { CheckCircleIcon, DocumentIcon, InfoIcon } from "../components/Icons";
import {
  askSchemeQuestion,
  checkSchemeEligibility,
  getSchemeCardPdfUrl,
  getSchemeChecklist,
} from "../services/api";
import type {
  AppLanguage,
  EligibilityVerdict,
  SchemeAskResponse,
  SchemeChecklistResponse,
} from "../types/api";

interface SchemesPageProps {
  lang: AppLanguage;
}

export function SchemesPage({ lang }: SchemesPageProps) {
  const { t } = useTranslation();
  const [stateName, setStateName] = useState("Tamil Nadu");
  const [rationCard, setRationCard] = useState("PHH");
  const [incomeBand, setIncomeBand] = useState("below_72k");
  const [pregnant, setPregnant] = useState(false);
  const [ageGroup, setAgeGroup] = useState("adult");

  const [verdicts, setVerdicts] = useState<EligibilityVerdict[]>([]);
  const [question, setQuestion] = useState("");
  const [askResponse, setAskResponse] = useState<SchemeAskResponse | null>(null);
  const [checklist, setChecklist] = useState<SchemeChecklistResponse | null>(null);
  const [loadingElig, setLoadingElig] = useState(false);
  const [loadingAsk, setLoadingAsk] = useState(false);

  async function handleEligibilitySubmit(e: React.FormEvent) {
    e.preventDefault();
    setLoadingElig(true);
    try {
      const res = await checkSchemeEligibility({
        state: stateName,
        ration_card_type: rationCard,
        income_band: incomeBand,
        pregnant,
        age_group: ageGroup,
      });
      setVerdicts(res);
    } finally {
      setLoadingElig(false);
    }
  }

  async function handleAskSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!question.trim()) return;
    setLoadingAsk(true);
    try {
      const res = await askSchemeQuestion(question.trim(), lang);
      setAskResponse(res);
    } finally {
      setLoadingAsk(false);
    }
  }

  async function handleViewChecklist(schemeId: string) {
    const res = await getSchemeChecklist(schemeId);
    setChecklist(res);
  }

  return (
    <div className="space-y-6" data-testid="schemes-page">
      <h1 className="text-2xl font-extrabold text-slate-900 flex items-center gap-2.5">
        <DocumentIcon className="w-7 h-7 text-[#0B5D6B]" />
        <span>{t("schemes.heading")}</span>
      </h1>

      <form
        onSubmit={handleEligibilitySubmit}
        className="ap-card p-6 space-y-4"
      >
        <h2 className="text-xl font-extrabold text-slate-900">{t("schemes.wizardTitle")}</h2>

        <div className="grid gap-4 sm:grid-cols-2">
          <div>
            <label htmlFor="sch-state" className="block text-sm font-bold text-slate-800 mb-1">
              {t("schemes.stateLabel")}
            </label>
            <select
              id="sch-state"
              value={stateName}
              onChange={(e) => setStateName(e.target.value)}
              className="w-full min-h-[56px] px-3 rounded-xl border-2 border-slate-400 bg-white font-semibold"
            >
              <option value="Tamil Nadu">{t("schemes.stateTN")}</option>
              <option value="Other">{t("schemes.stateOther")}</option>
            </select>
          </div>

          <div>
            <label htmlFor="sch-ration" className="block text-sm font-bold text-slate-800 mb-1">
              {t("schemes.rationLabel")}
            </label>
            <select
              id="sch-ration"
              value={rationCard}
              onChange={(e) => setRationCard(e.target.value)}
              className="w-full min-h-[56px] px-3 rounded-xl border-2 border-slate-400 bg-white font-semibold"
            >
              <option value="PHH">{t("schemes.rationPHH")}</option>
              <option value="AAY">{t("schemes.rationAAY")}</option>
              <option value="NPHH">{t("schemes.rationNPHH")}</option>
              <option value="NONE">{t("schemes.rationNone")}</option>
            </select>
          </div>

          <div>
            <label htmlFor="sch-income" className="block text-sm font-bold text-slate-800 mb-1">
              {t("schemes.incomeLabel")}
            </label>
            <select
              id="sch-income"
              value={incomeBand}
              onChange={(e) => setIncomeBand(e.target.value)}
              className="w-full min-h-[56px] px-3 rounded-xl border-2 border-slate-400 bg-white font-semibold"
            >
              <option value="below_72k">{t("schemes.incomeLow")}</option>
              <option value="72k_120k">{t("schemes.incomeMid")}</option>
              <option value="above_120k">{t("schemes.incomeHigh")}</option>
            </select>
          </div>

          <div>
            <label htmlFor="sch-age" className="block text-sm font-bold text-slate-800 mb-1">
              {t("schemes.ageGroupLabel")}
            </label>
            <select
              id="sch-age"
              value={ageGroup}
              onChange={(e) => setAgeGroup(e.target.value)}
              className="w-full min-h-[56px] px-3 rounded-xl border-2 border-slate-400 bg-white font-semibold"
            >
              <option value="under_5">{t("triage.ageUnder5")}</option>
              <option value="child">{t("triage.age5to17")}</option>
              <option value="adult">{t("triage.age18to59")}</option>
              <option value="over_60">{t("triage.age60plus")}</option>
            </select>
          </div>
        </div>

        <label className="flex items-center gap-3 min-h-[56px] px-3 rounded-xl border-2 border-slate-300 cursor-pointer font-bold">
          <input
            type="checkbox"
            checked={pregnant}
            onChange={(e) => setPregnant(e.target.checked)}
            className="w-6 h-6"
          />
          <span>{t("schemes.pregnantLabel")}</span>
        </label>

        <button
          type="submit"
          disabled={loadingElig}
          data-testid="check-eligibility-btn"
          className="w-full min-h-[56px] px-5 rounded-xl bg-[#0B5D6B] hover:bg-[#084752] text-white font-bold text-lg ap-motion"
        >
          {t("schemes.checkBtn")}
        </button>
      </form>

      {verdicts.length > 0 ? (
        <ul className="space-y-3" data-testid="eligibility-results">
          {verdicts.map((v) => {
            const statusLabel =
              v.status === "eligible"
                ? t("schemes.statusEligible")
                : v.status === "not_eligible"
                  ? t("schemes.statusNotEligible")
                  : t("schemes.statusCannotTell");
            const badgeStyle =
              v.status === "eligible"
                ? "bg-emerald-100 text-emerald-950 border-emerald-500"
                : v.status === "not_eligible"
                  ? "bg-slate-200 text-slate-900 border-slate-400"
                  : "bg-amber-100 text-amber-950 border-amber-500";
            return (
              <li
                key={v.scheme_id}
                className="bg-white rounded-2xl border-2 border-slate-300 p-4 space-y-3"
              >
                <div className="flex flex-wrap justify-between items-start gap-2">
                  <div>
                    <h3 className="text-lg font-extrabold text-slate-900">
                      {lang === "ta" && v.scheme_name_ta ? v.scheme_name_ta : v.scheme_name}
                    </h3>
                    <p className="text-xs font-semibold text-slate-600">
                      {t("schemes.sourceLabel")}: {v.source_url} • {t("schemes.verifiedLabel")}:{" "}
                      {v.last_verified}
                    </p>
                  </div>
                  <span
                    className={`inline-flex items-center gap-1.5 px-3 py-1 rounded-full border font-bold text-sm ${badgeStyle}`}
                  >
                    {v.status === "eligible" ? (
                      <CheckCircleIcon className="w-4 h-4" />
                    ) : (
                      <InfoIcon className="w-4 h-4" />
                    )}
                    <span>{statusLabel}</span>
                  </span>
                </div>

                {v.missing_fields.length > 0 ? (
                  <p className="text-sm font-semibold text-amber-900">
                    {t("schemes.missingLabel")}: {v.missing_fields.join(", ")}
                  </p>
                ) : null}

                <div className="flex flex-wrap gap-2">
                  <button
                    type="button"
                    onClick={() => handleViewChecklist(v.scheme_id)}
                    className="min-h-[56px] px-4 rounded-xl bg-slate-900 hover:bg-slate-800 text-white font-bold"
                  >
                    {t("schemes.checklistBtn")}
                  </button>
                  <a
                    href={getSchemeCardPdfUrl(v.scheme_id, lang)}
                    target="_blank"
                    rel="noreferrer"
                    className="min-h-[56px] px-4 rounded-xl bg-[#0B5D6B] hover:bg-[#084752] text-white font-bold flex items-center ap-motion"
                  >
                    {t("schemes.downloadCardBtn")}
                  </a>
                </div>
              </li>
            );
          })}
        </ul>
      ) : null}

      {checklist ? (
        <section
          aria-label={t("schemes.checklistTitle")}
          className="bg-emerald-50 rounded-2xl border-2 border-emerald-700 p-4 space-y-2"
        >
          <div className="flex items-center justify-between">
            <h3 className="text-lg font-extrabold text-emerald-950">
              {t("schemes.checklistTitle")} — {checklist.scheme_name}
            </h3>
            <button
              type="button"
              onClick={() => setChecklist(null)}
              className="min-h-[56px] px-4 rounded-xl bg-white border border-emerald-700 font-bold text-emerald-950"
            >
              {t("schemes.close")}
            </button>
          </div>
          <ul className="list-disc pl-6 space-y-1 text-slate-900 font-medium">
            {checklist.documents_required.map((doc) => (
              <li key={doc}>{doc}</li>
            ))}
          </ul>
          <p className="text-sm text-slate-700">
            {t("schemes.sourceLabel")}: {checklist.source_url} ({checklist.last_verified})
          </p>
        </section>
      ) : null}

      <form
        onSubmit={handleAskSubmit}
        className="bg-white rounded-2xl border-2 border-slate-300 p-5 space-y-3 shadow-sm"
      >
        <label htmlFor="scheme-ask-input" className="block text-xl font-extrabold text-slate-900">
          {t("schemes.askTitle")}
        </label>
        <input
          id="scheme-ask-input"
          type="text"
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
          placeholder={t("schemes.askPlaceholder")}
          className="w-full min-h-[56px] px-3 rounded-xl border-2 border-slate-400 text-slate-900 font-medium"
        />
        <button
          type="submit"
          disabled={loadingAsk || !question.trim()}
          data-testid="scheme-ask-btn"
          className="w-full min-h-[56px] px-5 rounded-xl bg-slate-900 hover:bg-slate-800 text-white font-extrabold text-lg disabled:opacity-50"
        >
          {t("schemes.askBtn")}
        </button>

        {askResponse ? (
          <div
            data-testid="scheme-ask-result"
            className={`p-4 rounded-xl border-2 space-y-2 ${
              askResponse.refused
                ? "bg-amber-50 border-amber-500 text-amber-950"
                : "bg-slate-50 border-slate-300 text-slate-900"
            }`}
          >
            <p className="font-bold">{askResponse.answer}</p>
            <p className="text-sm font-semibold">
              {t("schemes.helplineLabel")}: {askResponse.helpline}
            </p>
            {askResponse.citations.length > 0 ? (
              <div>
                <h4 className="text-sm font-extrabold">{t("schemes.citationsTitle")}</h4>
                <ul className="list-disc pl-5 text-sm space-y-1">
                  {askResponse.citations.map((c) => (
                    <li key={c.chunk_id}>
                      {c.doc_title} (p.{c.page}) — {c.source_url} ({c.last_verified.slice(0, 10)})
                    </li>
                  ))}
                </ul>
              </div>
            ) : null}
          </div>
        ) : null}
      </form>
    </div>
  );
}
