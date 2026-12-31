import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { CheckCircleIcon, DocumentIcon, InfoIcon } from "../components/Icons";
import { Badge, Button, Chip } from "../components/ui";
import {
  askSchemeQuestion,
  checkSchemeEligibility,
  getSchemeCardPdfUrl,
  getSchemeCatalog,
  getSchemeChecklist,
  searchFacilityDirectory,
  submitSchemeAskFeedback,
} from "../services/api";
import type {
  AppLanguage,
  EligibilityVerdict,
  FacilityDetailResponse,
  SchemeAskResponse,
  SchemeAudience,
  SchemeCatalogItem,
  SchemeChecklistResponse,
  SchemeSector,
} from "../types/api";

interface SchemesPageProps {
  lang: AppLanguage;
}

const AUDIENCE_OPTIONS: Array<{ value: "" | SchemeAudience; labelEn: string; labelTa: string }> = [
  { value: "", labelEn: "All groups", labelTa: "அனைவரும்" },
  { value: "low_income", labelEn: "Low income", labelTa: "குறைந்த வருமானம்" },
  { value: "maternity", labelEn: "Maternity", labelTa: "மகப்பேறு" },
  { value: "senior", labelEn: "Senior", labelTa: "மூத்த குடிமக்கள்" },
  { value: "children", labelEn: "Children", labelTa: "குழந்தைகள்" },
  { value: "employees", labelEn: "Employees", labelTa: "தொழிலாளர்கள்" },
  { value: "anyone", labelEn: "Anyone", labelTa: "யார் வேண்டுமானாலும்" },
];

const SUGGESTION_CHIPS_EN = [
  "What does CMCHIS cover?",
  "Am I eligible for maternity benefit?",
  "What is the cover range of Arogya Sanjeevani?",
];

const SUGGESTION_CHIPS_TA = [
  "CMCHIS திட்டத்தில் என்ன சிகிச்சைகள் கிடைக்கும்?",
  "மகப்பேறு நிதியுதவி பெற தகுதி என்ன?",
  "ஆரோக்கிய சஞ்சீவனி காப்பீட்டின் கவரேஜ் எவ்வளவு?",
];

export function SchemesPage({ lang }: SchemesPageProps) {
  const { t } = useTranslation();
  const [stateName, setStateName] = useState("Tamil Nadu");
  const [rationCard, setRationCard] = useState("PHH");
  const [incomeBand, setIncomeBand] = useState("below_72k");
  const [pregnant, setPregnant] = useState(false);
  const [ageGroup, setAgeGroup] = useState("adult");

  const [verdicts, setVerdicts] = useState<EligibilityVerdict[]>([]);
  const [schemeHospitals, setSchemeHospitals] = useState<Record<string, FacilityDetailResponse[]>>({});
  const [loadingHospitalsFor, setLoadingHospitalsFor] = useState<string | null>(null);
  const [question, setQuestion] = useState("");
  const [askResponse, setAskResponse] = useState<SchemeAskResponse | null>(null);
  const [feedbackSent, setFeedbackSent] = useState<"yes" | "no" | null>(null);
  const [checklist, setChecklist] = useState<SchemeChecklistResponse | null>(null);
  const [loadingElig, setLoadingElig] = useState(false);
  const [loadingAsk, setLoadingAsk] = useState(false);

  const [sectorFilter, setSectorFilter] = useState<"all" | SchemeSector>("all");
  const [audienceFilter, setAudienceFilter] = useState<"" | SchemeAudience>("");
  const [catalogItems, setCatalogItems] = useState<SchemeCatalogItem[]>([]);
  const [infoNotice, setInfoNotice] = useState("");
  const [showCompare, setShowCompare] = useState(false);

  useEffect(() => {
    let cancelled = false;
    getSchemeCatalog({ sector: sectorFilter, audience: audienceFilter })
      .then((res) => {
        if (cancelled) return;
        setCatalogItems(res.items);
        setInfoNotice(lang === "ta" ? res.info_notice_ta : res.info_notice_en);
      })
      .catch(() => {
        if (!cancelled) setCatalogItems([]);
      });
    return () => {
      cancelled = true;
    };
  }, [sectorFilter, audienceFilter, lang]);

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

  async function runAsk(qText: string) {
    if (!qText.trim()) return;
    setLoadingAsk(true);
    setFeedbackSent(null);
    try {
      const res = await askSchemeQuestion(qText.trim(), lang);
      setAskResponse(res);
    } finally {
      setLoadingAsk(false);
    }
  }

  async function handleAskSubmit(e: React.FormEvent) {
    e.preventDefault();
    await runAsk(question);
  }

  async function handleFeedback(helpful: boolean) {
    if (!question.trim()) return;
    setFeedbackSent(helpful ? "yes" : "no");
    try {
      await submitSchemeAskFeedback(question.trim(), helpful);
    } catch {
      // non-fatal
    }
  }

  async function handleViewChecklist(schemeId: string) {
    const res = await getSchemeChecklist(schemeId);
    setChecklist(res);
  }

  const chips = lang === "ta" ? SUGGESTION_CHIPS_TA : SUGGESTION_CHIPS_EN;

  return (
    <div className="space-y-6" data-testid="schemes-page">
      <h1 className="text-2xl font-extrabold text-slate-900 flex items-center gap-2.5">
        <DocumentIcon className="w-7 h-7 text-[#0B5D6B]" />
        <span>{t("schemes.heading")}</span>
      </h1>

      <form onSubmit={handleEligibilitySubmit} className="ap-card p-6 space-y-4">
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
                      {t("schemes.sourceLabel")}:{" "}
                      {v.source_url.startsWith("http") ? (
                        <a
                          href={v.source_url}
                          target="_blank"
                          rel="noreferrer"
                          className="underline text-[#0B5D6B]"
                        >
                          {v.source_url}
                        </a>
                      ) : (
                        v.source_url
                      )}{" "}
                      • {t("schemes.verifiedLabel")}: {v.last_verified}
                      {v.proposed_source_url && !v.source_url.startsWith("http") ? (
                        <>
                          {" "}
                          • Proposed source:{" "}
                          <a
                            href={v.proposed_source_url}
                            target="_blank"
                            rel="noreferrer"
                            className="underline text-[#0B5D6B]"
                          >
                            {v.proposed_source_url}
                          </a>
                        </>
                      ) : null}
                    </p>
                    <p
                      data-testid="verdict-provenance-label"
                      className={`text-xs font-bold mt-1 ${
                        v.rule_status === "approved" ? "text-emerald-900" : "text-amber-900"
                      }`}
                    >
                      {v.provenance_label}
                    </p>
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    <span
                      data-testid="rule-status-badge"
                      className={`px-2.5 py-1 rounded-full text-xs font-bold border ${
                        v.rule_status === "approved"
                          ? "bg-emerald-50 text-emerald-900 border-emerald-300"
                          : "bg-amber-50 text-amber-900 border-amber-300"
                      }`}
                    >
                      {v.provenance_label}
                    </span>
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
                </div>

                {v.missing_fields.length > 0 ? (
                  <p className="text-sm font-semibold text-amber-900" data-testid="missing-fields-prompt">
                    {t("schemes.missingLabel")}: {v.missing_fields.join(", ")} — please enter{" "}
                    {v.missing_fields.map((f) => f.replace(/_/g, " ")).join(", ")} above to check eligibility.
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
                  {v.hospital_scheme_name ? (
                    <button
                      type="button"
                      data-testid={`hospitals-for-${v.scheme_id}`}
                      onClick={async () => {
                        setLoadingHospitalsFor(v.scheme_id);
                        try {
                          const res = await searchFacilityDirectory({
                            scheme: v.hospital_scheme_name ?? undefined,
                            limit: 5,
                          });
                          setSchemeHospitals((prev) => ({ ...prev, [v.scheme_id]: res.facilities }));
                        } finally {
                          setLoadingHospitalsFor(null);
                        }
                      }}
                      className="min-h-[56px] px-4 rounded-xl bg-emerald-50 hover:bg-emerald-100 text-emerald-950 border border-emerald-300 font-bold"
                    >
                      {loadingHospitalsFor === v.scheme_id
                        ? "Loading hospitals..."
                        : `Hospitals near me (${v.hospital_scheme_name})`}
                    </button>
                  ) : null}
                </div>
                {schemeHospitals[v.scheme_id] ? (
                  <div className="pt-2 border-t border-slate-200 space-y-1.5 text-xs">
                    <div className="font-bold text-slate-800">
                      Hospitals accepting {v.hospital_scheme_name}:
                    </div>
                    {schemeHospitals[v.scheme_id].length === 0 ? (
                      <p className="text-slate-600">No matching hospitals found in directory.</p>
                    ) : (
                      <ul className="space-y-1">
                        {schemeHospitals[v.scheme_id].map((h) => (
                          <li key={h.id} className="flex flex-wrap justify-between gap-2 bg-slate-50 px-3 py-1.5 rounded-lg">
                            <span className="font-semibold text-slate-900">
                              {h.name} ({h.district})
                            </span>
                            {h.phone ? (
                              <a href={`tel:${h.phone}`} className="font-bold text-[#0B5D6B] underline">
                                {h.phone}
                              </a>
                            ) : null}
                          </li>
                        ))}
                      </ul>
                    )}
                  </div>
                ) : null}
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

      <section className="ap-card p-6 space-y-4" data-testid="schemes-catalog-section">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-xl font-extrabold text-slate-900">
              {lang === "ta"
                ? "அரசு & தனியார் மருத்துவத் திட்டங்கள் (தகவல் பட்டியல்)"
                : "Government & Private Health Programmes"}
            </h2>
            {infoNotice ? (
              <p className="text-xs font-semibold text-slate-600 mt-1" data-testid="schemes-info-notice">
                {infoNotice}
              </p>
            ) : null}
          </div>
          <button
            type="button"
            data-testid="toggle-compare-btn"
            onClick={() => setShowCompare((prev) => !prev)}
            className="min-h-[44px] px-4 rounded-xl border-2 border-[#0B5D6B] text-[#0B5D6B] font-bold text-sm hover:bg-teal-50"
          >
            {showCompare
              ? lang === "ta"
                ? "பட்டியல் காட்டு"
                : "Show cards"
              : lang === "ta"
                ? "அருகருகே ஒப்பிடு"
                : "Side-by-side comparison"}
          </button>
        </div>

        <div className="flex flex-wrap gap-2" role="group" aria-label="Scheme sector filter">
          {(["all", "government", "private"] as const).map((sec) => (
            <button
              key={sec}
              type="button"
              data-testid={`sector-filter-${sec}`}
              onClick={() => setSectorFilter(sec)}
              className={`min-h-[44px] px-4 rounded-xl font-bold text-sm border-2 ${
                sectorFilter === sec
                  ? "bg-[#0B5D6B] text-white border-[#0B5D6B]"
                  : "bg-white text-slate-800 border-slate-300"
              }`}
            >
              {sec === "all"
                ? lang === "ta"
                  ? "அனைத்தும்"
                  : "All"
                : sec === "government"
                  ? lang === "ta"
                    ? "அரசு"
                    : "Government"
                  : lang === "ta"
                    ? "தனியார்"
                    : "Private"}
            </button>
          ))}
        </div>

        <div className="flex flex-wrap gap-2" role="group" aria-label="Who is it for filter">
          {AUDIENCE_OPTIONS.map((opt) => (
            <button
              key={opt.value || "all-groups"}
              type="button"
              data-testid={`audience-filter-${opt.value || "all"}`}
              onClick={() => setAudienceFilter(opt.value)}
              className={`min-h-[40px] px-3 rounded-full font-semibold text-xs border ${
                audienceFilter === opt.value
                  ? "bg-slate-900 text-white border-slate-900"
                  : "bg-slate-50 text-slate-700 border-slate-300"
              }`}
            >
              {lang === "ta" ? opt.labelTa : opt.labelEn}
            </button>
          ))}
        </div>

        {showCompare ? (
          <div className="overflow-x-auto" data-testid="schemes-comparison-table">
            <table className="w-full text-left border-collapse text-sm">
              <thead>
                <tr className="border-b-2 border-slate-300 bg-slate-50">
                  <th className="p-2.5 font-extrabold">Plan / Programme</th>
                  <th className="p-2.5 font-extrabold">Sector</th>
                  <th className="p-2.5 font-extrabold">Provider</th>
                  <th className="p-2.5 font-extrabold">Cover Range</th>
                  <th className="p-2.5 font-extrabold">Eligibility</th>
                  <th className="p-2.5 font-extrabold">Waiting Periods</th>
                  <th className="p-2.5 font-extrabold">Exclusions</th>
                </tr>
              </thead>
              <tbody>
                {catalogItems.map((it) => (
                  <tr key={it.id} className="border-b border-slate-200 align-top">
                    <td className="p-2.5 font-bold">
                      {lang === "ta" && it.name_ta ? it.name_ta : it.name}
                    </td>
                    <td className="p-2.5">{it.scheme_sector} ({it.scheme_sub_type})</td>
                    <td className="p-2.5">{it.provider}</td>
                    <td className="p-2.5">{it.cover_range}</td>
                    <td className="p-2.5">{it.eligibility}</td>
                    <td className="p-2.5">{it.waiting_periods}</td>
                    <td className="p-2.5">{it.exclusions}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <ul className="grid gap-4 sm:grid-cols-2" data-testid="schemes-catalog-list">
            {catalogItems.map((it) => (
              <li
                key={it.id}
                data-testid={`catalog-card-${it.id}`}
                className="rounded-2xl border border-[#E2E8F0] bg-white p-5 space-y-2.5 shadow-xs"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <Badge tone={it.scheme_sector === "government" ? "teal" : "info"}>
                    {it.scheme_sector} · {it.scheme_sub_type.replace(/_/g, " ")}
                  </Badge>
                  <span className="text-xs text-slate-500">Verified: {it.last_verified}</span>
                </div>
                <h3 className="text-base font-extrabold text-slate-900">
                  {lang === "ta" && it.name_ta ? it.name_ta : it.name}
                </h3>
                <p className="text-xs font-semibold text-slate-600">{it.provider}</p>
                <p className="text-sm text-slate-800">
                  {lang === "ta" && it.what_it_covers_ta ? it.what_it_covers_ta : it.what_it_covers}
                </p>
                <dl className="text-xs space-y-1 text-slate-700 pt-1">
                  <div>
                    <dt className="inline font-bold">Cover range: </dt>
                    <dd className="inline">{it.cover_range}</dd>
                  </div>
                  <div>
                    <dt className="inline font-bold">Eligibility: </dt>
                    <dd className="inline">{it.eligibility}</dd>
                  </div>
                  <div>
                    <dt className="inline font-bold">Waiting periods: </dt>
                    <dd className="inline">{it.waiting_periods}</dd>
                  </div>
                  <div>
                    <dt className="inline font-bold">Exclusions: </dt>
                    <dd className="inline">{it.exclusions}</dd>
                  </div>
                  <div>
                    <dt className="inline font-bold">Documents: </dt>
                    <dd className="inline">{it.documents_required.join(", ")}</dd>
                  </div>
                </dl>
                <div className="flex flex-wrap gap-3 pt-1 text-xs font-bold">
                  {it.brochure_url ? (
                    <a
                      href={it.brochure_url}
                      target="_blank"
                      rel="noreferrer"
                      className="text-[#0B5D6B] underline"
                    >
                      Official brochure
                    </a>
                  ) : null}
                  {it.source_url !== "TO VERIFY" ? (
                    <a
                      href={it.source_url}
                      target="_blank"
                      rel="noreferrer"
                      className="text-slate-700 underline"
                    >
                      Official source
                    </a>
                  ) : null}
                </div>
              </li>
            ))}
          </ul>
        )}
      </section>

      <form
        onSubmit={handleAskSubmit}
        className="bg-white rounded-2xl border border-[#E2E8F0] p-6 space-y-4 shadow-[0_1px_3px_rgba(15,23,42,0.06),0_8px_24px_-6px_rgba(11,93,107,0.08)]"
      >
        <label htmlFor="scheme-ask-input" className="block text-xl font-extrabold text-slate-900">
          {t("schemes.askTitle")}
        </label>

        <div className="flex flex-wrap gap-2" data-testid="scheme-suggestion-chips">
          {chips.map((chip) => (
            <Chip
              key={chip}
              onClick={() => {
                setQuestion(chip);
                void runAsk(chip);
              }}
            >
              {chip}
            </Chip>
          ))}
        </div>

        <input
          id="scheme-ask-input"
          type="text"
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
          placeholder={t("schemes.askPlaceholder")}
          className="w-full min-h-[56px] px-4 rounded-xl border border-slate-300 text-slate-900 font-medium focus:outline-none focus:ring-2 focus:ring-[#0284C7]"
        />
        <Button
          type="submit"
          variant="primary"
          size="lg"
          fullWidth
          disabled={loadingAsk || !question.trim()}
          data-testid="scheme-ask-btn"
        >
          {t("schemes.askBtn")}
        </Button>

        {askResponse ? (
          <div
            data-testid="scheme-ask-result"
            className={`p-4 rounded-xl border-2 space-y-3 ${
              askResponse.refused
                ? "bg-amber-50 border-amber-500 text-amber-950"
                : "bg-slate-50 border-slate-300 text-slate-900"
            }`}
          >
            <p className="font-bold whitespace-pre-line">{askResponse.answer}</p>
            <div className="flex flex-wrap items-center gap-2 text-xs font-semibold">
              {askResponse.retrieval_notice ? (
                <span
                  data-testid="scheme-retrieval-notice"
                  className="px-2.5 py-0.5 rounded-full bg-amber-100 border border-amber-400 text-amber-950"
                >
                  {askResponse.retrieval_notice}
                </span>
              ) : null}
              <span className="text-slate-600">
                Confidence: {((askResponse.confidence ?? askResponse.best_similarity) * 100).toFixed(0)}%
              </span>
            </div>
            <p className="text-sm font-semibold">
              {t("schemes.helplineLabel")}: {askResponse.helpline}
            </p>
            {askResponse.citations.length > 0 ? (
              <div>
                <h3 className="text-sm font-extrabold">{t("schemes.citationsTitle")}</h3>
                <ul className="list-disc pl-5 text-sm space-y-1">
                  {askResponse.citations.map((c) => (
                    <li key={c.chunk_id}>
                      {c.doc_title} (p.{c.page}) — {c.source_url} ({c.last_verified.slice(0, 10)})
                    </li>
                  ))}
                </ul>
              </div>
            ) : null}

            {askResponse.refused && askResponse.closest_schemes && askResponse.closest_schemes.length > 0 ? (
              <div className="pt-2 border-t border-amber-300 space-y-1">
                <p className="text-xs font-extrabold">
                  {lang === "ta" ? "தொடர்புடைய திட்டங்கள்:" : "Closest schemes:"}
                </p>
                <ul className="list-disc pl-5 text-xs space-y-0.5">
                  {askResponse.closest_schemes.map((s) => (
                    <li key={s.id}>
                      {s.name} ({s.scheme_sector})
                    </li>
                  ))}
                </ul>
              </div>
            ) : null}

            <div className="flex flex-wrap items-center gap-2 pt-2 border-t border-slate-200">
              <span className="text-xs font-bold text-slate-700">
                {lang === "ta" ? "இது உதவியதா?" : "Did this help?"}
              </span>
              <button
                type="button"
                data-testid="scheme-helpful-yes"
                onClick={() => void handleFeedback(true)}
                className={`px-3 py-1 rounded-lg text-xs font-bold border ${
                  feedbackSent === "yes"
                    ? "bg-emerald-700 text-white border-emerald-700"
                    : "bg-white text-slate-800 border-slate-300"
                }`}
              >
                {lang === "ta" ? "ஆம்" : "Yes"}
              </button>
              <button
                type="button"
                data-testid="scheme-helpful-no"
                onClick={() => void handleFeedback(false)}
                className={`px-3 py-1 rounded-lg text-xs font-bold border ${
                  feedbackSent === "no"
                    ? "bg-rose-700 text-white border-rose-700"
                    : "bg-white text-slate-800 border-slate-300"
                }`}
              >
                {lang === "ta" ? "இல்லை" : "No"}
              </button>
              {feedbackSent ? (
                <span className="text-xs font-semibold text-emerald-800">
                  {lang === "ta" ? "நன்றி!" : "Thank you for your feedback."}
                </span>
              ) : null}
            </div>
          </div>
        ) : null}
      </form>
    </div>
  );
}
