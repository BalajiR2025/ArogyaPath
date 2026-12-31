import { lazy, Suspense, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
const FacilityMap = lazy(() =>
  import("../components/FacilityMap").then((m) => ({ default: m.FacilityMap }))
);
import {
  MapPinIcon,
  PhoneIcon,
  SpeakerIcon,
} from "../components/Icons";
import { SeverityBadge, SkeletonCard, TierBadge } from "../components/UiPrimitives";
import { SEVERITY_TOKENS } from "../design/tokens";
import { recommendFacilities } from "../services/api";
import { getLastLocation } from "../services/offlineCache";
import { speakAloud } from "../services/speech";
import type {
  AppLanguage,
  FacilityNeed,
  FacilityRecommendation,
  TriageResultResponse,
} from "../types/api";

interface ResultPageProps {
  lang: AppLanguage;
  result: TriageResultResponse;
  inputText: string;
  onStartNew: () => void;
  onOpenEmergency: () => void;
  onOpenTimeline?: (caseId: string) => void;
}

function inferNeedFromRuleHits(result: TriageResultResponse): FacilityNeed {
  const ids = result.rule_hits.map((r) => r.rule_id);
  if (ids.some((id) => id.startsWith("PREG_"))) return "maternity";
  if (ids.some((id) => id.startsWith("PED_"))) return "child";
  if (ids.some((id) => id.startsWith("CHEST_"))) return "cardiac";
  if (ids.some((id) => id.startsWith("BLEED_"))) return "trauma";
  if (ids.some((id) => id.startsWith("TOX_"))) return "toxicology";
  return "general";
}

export function ResultPage({
  lang,
  result,
  inputText,
  onStartNew,
  onOpenEmergency,
  onOpenTimeline,
}: ResultPageProps) {
  const { t } = useTranslation();
  const [facilities, setFacilities] = useState<FacilityRecommendation[]>([]);
  const [mappedConfirm, setMappedConfirm] = useState<FacilityRecommendation[]>([]);
  const [loadingFac, setLoadingFac] = useState(true);
  const [whyOpen, setWhyOpen] = useState(false);
  const coords = getLastLocation();

  useEffect(() => {
    setLoadingFac(true);
    const need = inferNeedFromRuleHits(result);
    recommendFacilities({
      level: result.level,
      need,
      lat: coords.lat,
      lon: coords.lon,
      limit: 5,
    })
      .then((res) => {
        setFacilities(res.recommendations);
        setMappedConfirm(res.mapped_call_to_confirm ?? []);
      })
      .catch(() => {
        setFacilities([]);
        setMappedConfirm([]);
      })
      .finally(() => setLoadingFac(false));
  }, [result, coords.lat, coords.lon]);

  const isRed = result.level === "RED";
  const isAmber = result.level === "AMBER";
  const tone = SEVERITY_TOKENS[result.level];

  const levelHeading = isRed
    ? t("result.levelRed")
    : isAmber
      ? t("result.levelAmber")
      : t("result.levelGreen");

  const actionText = isRed
    ? t("result.actionRed")
    : isAmber
      ? t("result.actionAmber")
      : t("result.actionGreen");

  const advice = result.advice ?? null;
  const primaryReason = advice?.level_and_why || result.reasons[0] || actionText;
  const need = inferNeedFromRuleHits(result);
  const facilityTypeLabel: Record<FacilityNeed, string> = {
    cardiac: "24x7 Cardiac / ICU & Emergency Hospital",
    maternity: "24x7 Maternity / CEmONC Facility",
    child: "24x7 Paediatric Emergency Hospital",
    trauma: "Trauma, Surgery & Blood Bank Hospital",
    toxicology: "24x7 Emergency & Toxicology Hospital",
    neurology: "Stroke / Neurology Emergency Hospital",
    respiratory: "24x7 Respiratory & ICU Hospital",
    surgery: "Surgical & Emergency Hospital",
    opd: "Primary Health Centre (PHC) / OPD Clinic",
    general: isRed
      ? "24x7 Emergency Hospital"
      : isAmber
        ? "CHC / General Hospital / Clinic"
        : "PHC / Local Clinic (if symptoms worsen)",
  };
  const understoodEntries = Object.entries(result.understood_summary || {});

  return (
    <div className="space-y-6" data-testid="result-page">
      {result.llm_status === "offline_rules_keywords" ? (
        <div
          role="status"
          data-testid="offline-triage-banner"
          className="p-4 rounded-2xl bg-amber-50 border border-amber-400 text-amber-950 font-semibold text-sm"
        >
          {t("result.offlineTriageBanner")}
        </div>
      ) : null}

      {isRed ? (
        <a
          href="tel:108"
          data-testid="result-call-108-btn"
          className="w-full min-h-[72px] px-6 py-4 rounded-2xl bg-[#B91C1C] hover:bg-[#991B1B] text-white font-black text-xl sm:text-2xl flex items-center justify-center gap-3 shadow-lg border-2 border-[#7F1D1D] ap-motion"
        >
          <PhoneIcon className="w-8 h-8" />
          <span>{t("emergency.call108")}</span>
        </a>
      ) : null}

      <section
        className="rounded-2xl border-2 p-6 space-y-4 shadow-sm"
        style={{
          backgroundColor: tone.bg,
          borderColor: tone.border,
          color: tone.text,
        }}
      >
        <div className="flex flex-wrap items-center justify-between gap-3">
          <SeverityBadge level={result.level} label={levelHeading} />

          <button
            type="button"
            onClick={() => speakAloud(`${levelHeading}. ${primaryReason}. ${advice?.what_to_do_now || actionText}`, lang)}
            className="min-h-[48px] px-4 rounded-xl bg-slate-900 hover:bg-slate-800 text-white font-bold text-sm flex items-center gap-2 ap-motion"
          >
            <SpeakerIcon className="w-4 h-4" />
            <span>{t("result.readAloud")}</span>
          </button>
        </div>

        <h1 className="text-xl sm:text-2xl font-extrabold leading-snug" data-testid="result-level-and-why">
          {primaryReason}
        </h1>
        {advice?.what_i_understood ? (
          <div
            data-testid="result-what-i-understood"
            className="p-3.5 rounded-xl bg-white/85 border border-current/15 text-sm"
          >
            <div className="font-extrabold uppercase text-xs tracking-wide opacity-80">
              {lang === "ta" ? "நான் புரிந்துகொண்டது" : "What I understood"}
            </div>
            <p className="font-semibold mt-1">{advice.what_i_understood}</p>
          </div>
        ) : null}
        <div className="grid gap-3 sm:grid-cols-2 text-sm pt-2">
          <div className="p-3.5 rounded-xl bg-white/80 border border-current/15" data-testid="result-what-to-do-now">
            <div className="font-extrabold uppercase text-xs tracking-wide opacity-80">
              {lang === "ta" ? "இப்போது என்ன செய்ய வேண்டும்" : "What to do now"}
            </div>
            <p className="font-semibold mt-1">{advice?.what_to_do_now || actionText}</p>
          </div>
          <div className="p-3.5 rounded-xl bg-white/80 border border-current/15" data-testid="result-when-to-go">
            <div className="font-extrabold uppercase text-xs tracking-wide opacity-80">
              {lang === "ta" ? "எப்போது மருத்துவமனைக்குச் செல்ல வேண்டும்" : "When to go to a hospital"}
            </div>
            <p className="font-semibold mt-1">
              {advice?.when_to_go_to_hospital ||
                (isRed
                  ? "Immediately — call 108 or go to the nearest 24x7 emergency hospital now."
                  : isAmber
                    ? "Today (within a few hours) for clinician examination, or 108 immediately if worsening."
                    : "If fever persists, pain worsens, or any warning sign develops.")}
            </p>
          </div>
          <div className="p-3.5 rounded-xl bg-white/80 border border-current/15" data-testid="result-warning-signs">
            <div className="font-extrabold uppercase text-xs tracking-wide opacity-80">
              {lang === "ta" ? "கவனிக்க வேண்டிய அபாய அறிகுறிகள்" : "Warning signs to watch"}
            </div>
            <p className="font-semibold mt-1">
              {advice?.warning_signs ||
                "Chest pain, trouble breathing, fainting, fits, heavy bleeding, or sudden confusion."}
            </p>
          </div>
          <div className="p-3.5 rounded-xl bg-white/80 border border-current/15" data-testid="result-facility-type">
            <div className="font-extrabold uppercase text-xs tracking-wide opacity-80">
              {lang === "ta" ? "தேட வேண்டிய மருத்துவமனை வகை" : "Recommended facility types"}
            </div>
            <p className="font-semibold mt-1">{advice?.facility_type || facilityTypeLabel[need]}</p>
          </div>
          {result.level === "GREEN" && advice?.home_care ? (
            <div
              className="p-3.5 rounded-xl bg-white/85 border border-current/15 sm:col-span-2"
              data-testid="result-home-care"
            >
              <div className="font-extrabold uppercase text-xs tracking-wide opacity-80">
                {lang === "ta" ? "வீட்டுப் பராமரிப்பு ஆலோசனை" : "Home care"}
              </div>
              <p className="font-semibold mt-1">{advice.home_care}</p>
            </div>
          ) : null}
        </div>
        {understoodEntries.length > 0 ? (
          <div
            data-testid="result-understood-summary"
            className="p-3 rounded-xl bg-white/75 border border-current/15 text-xs"
          >
            <strong>What was understood: </strong>
            {understoodEntries.map(([k, v]) => `${k.replace(/_/g, " ")}: ${v}`).join(" · ")}
          </div>
        ) : null}
      </section>

      <section aria-labelledby="res-facilities-heading" className="space-y-4">
        <h2 id="res-facilities-heading" className="text-xl font-extrabold text-slate-900">
          {t("result.facilitiesTitle")}
        </h2>

        {loadingFac ? (
          <SkeletonCard count={2} />
        ) : (
          <>
            <Suspense fallback={<SkeletonCard count={1} />}>
              <FacilityMap
                userLat={coords.lat}
                userLon={coords.lon}
                facilities={facilities}
                emergencyTone={isRed}
              />
            </Suspense>
            <ul className="space-y-3">
              {facilities.map((fac) => (
                <li key={fac.id} className="ap-card p-5 space-y-2.5">
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <div>
                      <h3 className="text-lg font-extrabold text-slate-900">{fac.name}</h3>
                      <p className="text-sm font-semibold text-slate-700">
                        {fac.distance_km} km (~{fac.estimated_minutes} min{fac.travel_time_estimated === false ? "" : " est."}) · {fac.district}
                      </p>
                    </div>
                    <div className="flex flex-wrap items-center gap-1.5">
                      <TierBadge tier={fac.confidence_tier} />
                      <span className="text-xs font-semibold px-2.5 py-1 rounded-full bg-slate-100 border border-slate-200 text-slate-700">
                        {fac.last_verified.slice(0, 10)}
                      </span>
                    </div>
                  </div>
                  <p className="text-sm text-slate-700">{fac.reason}</p>
                  {fac.hospital_reported_note ? (
                    <p className="text-xs font-bold text-blue-900 bg-blue-50 border border-blue-200 rounded-xl px-3 py-1.5">
                      Hospital-reported ({fac.hospital_reported_at?.slice(0, 16) ?? "recent"}):{" "}
                      {fac.hospital_reported_note}
                    </p>
                  ) : null}
                  <div className="flex flex-wrap gap-2 pt-1">
                    {fac.phone ? (
                      <a
                        href={`tel:${fac.phone}`}
                        className="min-h-[52px] px-4 rounded-xl bg-[#0B5D6B] hover:bg-[#084752] text-white font-bold flex items-center gap-2 ap-motion"
                      >
                        <PhoneIcon className="w-4 h-4" />
                        <span>{t("emergency.callFacility")}</span>
                      </a>
                    ) : null}
                    <a
                      href={`https://www.openstreetmap.org/directions?from=${coords.lat},${coords.lon}&to=${fac.lat},${fac.lon}`}
                      target="_blank"
                      rel="noreferrer"
                      className="min-h-[52px] px-4 rounded-xl bg-slate-100 hover:bg-slate-200 text-slate-900 border border-slate-300 font-bold flex items-center gap-2 ap-motion"
                    >
                      <MapPinIcon className="w-4 h-4" />
                      <span>{t("emergency.directions")}</span>
                    </a>
                  </div>
                </li>
              ))}
            </ul>
          </>
        )}
      </section>

      {mappedConfirm.length > 0 ? (
        <section aria-labelledby="res-mapped-heading" className="space-y-3">
          <h2 id="res-mapped-heading" className="text-lg font-extrabold text-amber-950">
            {t("result.mappedFallbackTitle")}
          </h2>
          <ul className="space-y-3">
            {mappedConfirm.map((fac) => (
              <li key={fac.id} className="ap-card p-4 space-y-2 border-amber-200">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <h3 className="text-base font-extrabold text-slate-900">{fac.name}</h3>
                    <p className="text-xs font-semibold text-slate-600">
                      {fac.distance_km} km · {fac.district}
                    </p>
                  </div>
                  <TierBadge tier="mapped" />
                </div>
                <div className="flex flex-wrap gap-2">
                  {fac.phone ? (
                    <a
                      href={`tel:${fac.phone}`}
                      className="min-h-[44px] px-3.5 rounded-xl bg-[#0B5D6B] text-white font-bold text-sm flex items-center gap-1.5"
                    >
                      <PhoneIcon className="w-4 h-4" />
                      <span>{fac.phone}</span>
                    </a>
                  ) : null}
                </div>
              </li>
            ))}
          </ul>
        </section>
      ) : null}

      <section className="ap-card overflow-hidden">
        <button
          type="button"
          onClick={() => setWhyOpen((v) => !v)}
          aria-expanded={whyOpen}
          className="w-full min-h-[56px] px-5 py-3 text-left font-extrabold text-slate-900 flex items-center justify-between bg-slate-50 hover:bg-slate-100 ap-motion"
        >
          <span>{t("result.whyTitle")}</span>
          <span className="text-lg">{whyOpen ? "−" : "+"}</span>
        </button>
        {whyOpen ? (
          <div className="p-5 space-y-2 text-sm text-slate-700 border-t border-slate-200">
            <p>
              <strong>Input:</strong> {inputText}
            </p>
            <p>
              <strong>{t("result.rulesLabel")}:</strong>{" "}
              {result.rule_hits.length > 0
                ? result.rule_hits.map((h) => `${h.rule_id} (v${h.version}, ${h.level})`).join(", ")
                : t("result.noRulesFired")}
            </p>
            <p>
              <strong>{t("result.llmLabel")}:</strong> {result.llm_status} (used:{" "}
              {String(result.llm_used)})
            </p>
            <p>
              <strong>{t("result.latencyLabel")}:</strong> {result.latency_ms.total_ms ?? 0} ms
            </p>
          </div>
        ) : null}
      </section>

      <div className="flex flex-wrap gap-3">
        <button
          type="button"
          onClick={onStartNew}
          className="flex-1 min-h-[56px] px-4 rounded-xl bg-[#0B5D6B] hover:bg-[#084752] text-white font-bold ap-motion"
        >
          {t("result.checkAnother")}
        </button>
        <button
          type="button"
          onClick={onOpenEmergency}
          className="flex-1 min-h-[56px] px-4 rounded-xl bg-[#B91C1C] hover:bg-[#991B1B] text-white font-bold ap-motion"
        >
          {t("result.goSos")}
        </button>
        {onOpenTimeline && result.llm_status !== "offline_rules_keywords" ? (
          <button
            type="button"
            onClick={() => onOpenTimeline(result.case_id)}
            data-testid="view-timeline-btn"
            className="flex-1 min-h-[56px] px-4 rounded-xl bg-slate-900 hover:bg-slate-800 text-white font-bold ap-motion"
          >
            {t("result.viewTimeline")}
          </button>
        ) : null}
      </div>
    </div>
  );
}
