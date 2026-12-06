import {
  Clock,
  ExternalLink,
  Filter,
  Hospital,
  MapPin,
  Phone,
  RotateCcw,
} from "lucide-react";
import { lazy, Suspense, useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
const FacilityMap = lazy(() =>
  import("../components/FacilityMap").then((m) => ({ default: m.FacilityMap }))
);
import { EmptyState, ErrorBanner, SkeletonCard, TierBadge } from "../components/UiPrimitives";
import { searchFacilityDirectory } from "../services/api";
import type { FacilityDetailResponse } from "../types/api";

const DISTRICTS = ["Chennai", "Tiruvallur", "Kancheepuram", "Chengalpattu", "Ranipet"];
const FACILITY_CLASSES = [
  "medical_college",
  "multispeciality_hospital",
  "general_hospital",
  "nursing_home",
  "chc",
  "phc",
  "clinic",
];
const SPECIALITIES = [
  "emergency",
  "trauma",
  "maternity",
  "cemonc",
  "paediatric",
  "icu",
  "cardiology",
  "neurology",
  "respiratory",
  "toxicology",
  "surgery",
  "dialysis",
  "blood_bank",
  "general_medicine",
  "opd_clinic",
];
const SCHEMES = ["CMCHIS", "PMJAY", "MUDHALVAR"];

export function FindHospitalsPage() {
  const { t } = useTranslation();

  const [district, setDistrict] = useState("");
  const [facilityClass, setFacilityClass] = useState("");
  const [speciality, setSpeciality] = useState("");
  const [scheme, setScheme] = useState("");
  const [only24x7, setOnly24x7] = useState(false);

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [total, setTotal] = useState(0);
  const [facilities, setFacilities] = useState<FacilityDetailResponse[]>([]);

  const loadDirectory = useCallback(
    async (opts?: {
      district?: string;
      facilityClass?: string;
      speciality?: string;
      scheme?: string;
      only24x7?: boolean;
    }) => {
      setLoading(true);
      setError("");
      try {
        const res = await searchFacilityDirectory({
          district: (opts?.district ?? district) || undefined,
          facility_class: (opts?.facilityClass ?? facilityClass) || undefined,
          speciality: (opts?.speciality ?? speciality) || undefined,
          scheme: (opts?.scheme ?? scheme) || undefined,
          is_24x7: (opts?.only24x7 ?? only24x7) ? true : undefined,
          limit: 40,
        });
        setTotal(res.total);
        setFacilities(res.facilities);
      } catch {
        setError(t("hospitals.errorMsg"));
      } finally {
        setLoading(false);
      }
    },
    [district, facilityClass, speciality, scheme, only24x7, t]
  );

  useEffect(() => {
    void loadDirectory();
  }, [loadDirectory]);

  function handleReset() {
    setDistrict("");
    setFacilityClass("");
    setSpeciality("");
    setScheme("");
    setOnly24x7(false);
    void loadDirectory({
      district: "",
      facilityClass: "",
      speciality: "",
      scheme: "",
      only24x7: false,
    });
  }

  return (
    <div className="space-y-6" data-testid="find-hospitals-page">
      <div className="ap-card p-6 space-y-2">
        <div className="flex items-center gap-2.5 text-[#0B5D6B]">
          <Hospital className="w-6 h-6" aria-hidden="true" />
          <h1 className="text-2xl font-extrabold text-slate-900">
            {t("hospitals.heading")}
          </h1>
        </div>
        <p className="text-sm text-slate-600">{t("hospitals.subtitle")}</p>
      </div>

      {/* Filters card */}
      <form
        onSubmit={(e) => {
          e.preventDefault();
          void loadDirectory();
        }}
        className="ap-card p-5 space-y-4"
      >
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <label className="space-y-1 block text-sm font-bold text-slate-800">
            <span>{t("hospitals.districtLabel")}</span>
            <select
              value={district}
              onChange={(e) => setDistrict(e.target.value)}
              data-testid="filter-district"
              className="w-full min-h-[48px] px-3 rounded-xl border border-slate-300 bg-white font-medium text-slate-900"
            >
              <option value="">{t("hospitals.allDistricts")}</option>
              {DISTRICTS.map((d) => (
                <option key={d} value={d}>
                  {d}
                </option>
              ))}
            </select>
          </label>

          <label className="space-y-1 block text-sm font-bold text-slate-800">
            <span>{t("hospitals.classLabel")}</span>
            <select
              value={facilityClass}
              onChange={(e) => setFacilityClass(e.target.value)}
              data-testid="filter-class"
              className="w-full min-h-[48px] px-3 rounded-xl border border-slate-300 bg-white font-medium text-slate-900"
            >
              <option value="">{t("hospitals.allClasses")}</option>
              {FACILITY_CLASSES.map((fc) => (
                <option key={fc} value={fc}>
                  {fc.replace(/_/g, " ")}
                </option>
              ))}
            </select>
          </label>

          <label className="space-y-1 block text-sm font-bold text-slate-800">
            <span>{t("hospitals.specialityLabel")}</span>
            <select
              value={speciality}
              onChange={(e) => setSpeciality(e.target.value)}
              data-testid="filter-speciality"
              className="w-full min-h-[48px] px-3 rounded-xl border border-slate-300 bg-white font-medium text-slate-900"
            >
              <option value="">{t("hospitals.allSpecialities")}</option>
              {SPECIALITIES.map((sp) => (
                <option key={sp} value={sp}>
                  {sp.replace(/_/g, " ")}
                </option>
              ))}
            </select>
          </label>

          <label className="space-y-1 block text-sm font-bold text-slate-800">
            <span>{t("hospitals.schemeLabel")}</span>
            <select
              value={scheme}
              onChange={(e) => setScheme(e.target.value)}
              data-testid="filter-scheme"
              className="w-full min-h-[48px] px-3 rounded-xl border border-slate-300 bg-white font-medium text-slate-900"
            >
              <option value="">{t("hospitals.allSchemes")}</option>
              {SCHEMES.map((sc) => (
                <option key={sc} value={sc}>
                  {sc}
                </option>
              ))}
            </select>
          </label>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-3 pt-1">
          <label className="inline-flex items-center gap-2.5 text-sm font-bold text-slate-800 cursor-pointer min-h-[44px]">
            <input
              type="checkbox"
              checked={only24x7}
              onChange={(e) => setOnly24x7(e.target.checked)}
              data-testid="filter-24x7"
              className="w-5 h-5 accent-[#0B5D6B]"
            />
            <span>{t("hospitals.only24x7")}</span>
          </label>

          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={handleReset}
              className="min-h-[48px] px-4 rounded-xl border border-slate-300 bg-white hover:bg-slate-50 text-slate-800 font-bold text-sm inline-flex items-center gap-1.5 ap-motion"
            >
              <RotateCcw className="w-4 h-4" aria-hidden="true" />
              <span>{t("hospitals.resetBtn")}</span>
            </button>
            <button
              type="submit"
              data-testid="filter-submit-btn"
              className="min-h-[48px] px-5 rounded-xl bg-[#0B5D6B] hover:bg-[#084752] text-white font-bold text-sm inline-flex items-center gap-1.5 ap-motion"
            >
              <Filter className="w-4 h-4" aria-hidden="true" />
              <span>{t("hospitals.searchBtn")}</span>
            </button>
          </div>
        </div>
      </form>

      {error ? (
        <ErrorBanner message={error} onRetry={() => void loadDirectory()} />
      ) : null}

      {loading ? <SkeletonCard count={3} /> : null}

      {!loading && !error && facilities.length === 0 ? (
        <EmptyState
          title={t("hospitals.emptyTitle")}
          description={t("hospitals.emptyDesc")}
          action={
            <button
              type="button"
              onClick={handleReset}
              className="min-h-[56px] px-6 rounded-xl bg-[#0B5D6B] hover:bg-[#084752] text-white font-bold text-sm ap-motion"
            >
              {t("hospitals.resetBtn")}
            </button>
          }
        />
      ) : null}

      {!loading && facilities.length > 0 ? (
        <div className="space-y-5">
          <div className="text-sm font-bold text-slate-700" data-testid="hospitals-count">
            {t("hospitals.resultsCount", { shown: facilities.length, total })}
          </div>

          <Suspense fallback={<SkeletonCard count={1} />}>
            <FacilityMap
              facilities={facilities.map((f) => ({
                id: f.id,
                name: f.name,
                lat: f.lat,
                lon: f.lon,
                confidence_tier: f.confidence_tier,
                district: f.district,
              }))}
            />
          </Suspense>

          <div className="grid gap-4 md:grid-cols-2">
            {facilities.map((fac) => (
              <article key={fac.id} className="ap-card p-5 space-y-3 flex flex-col justify-between">
                <div className="space-y-2.5">
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <div>
                      <h2 className="text-lg font-extrabold text-slate-900 leading-snug">
                        {fac.name}
                      </h2>
                      <p className="text-xs font-semibold text-slate-600 mt-0.5">
                        {fac.facility_class.replace(/_/g, " ")} · {fac.district}
                        {fac.pincode ? ` (${fac.pincode})` : ""}
                      </p>
                    </div>
                    <TierBadge tier={fac.confidence_tier} />
                  </div>

                  {fac.address ? (
                    <p className="text-sm text-slate-700 flex items-start gap-1.5">
                      <MapPin className="w-4 h-4 text-slate-500 shrink-0 mt-0.5" aria-hidden="true" />
                      <span>{fac.address}</span>
                    </p>
                  ) : null}

                  <div className="flex flex-wrap gap-1.5">
                    {fac.is_24x7 ? (
                      <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-xs font-bold bg-[#E6F3F5] text-[#084752] border border-[#99CDD6]">
                        <Clock className="w-3 h-3" aria-hidden="true" />
                        <span>{t("hospitals.open24Badge")}</span>
                      </span>
                    ) : null}
                    {fac.capabilities.map((cap) => (
                      <span
                        key={cap}
                        className="px-2.5 py-0.5 rounded-full text-xs font-semibold bg-slate-100 text-slate-800 border border-slate-200"
                      >
                        {cap.replace(/_/g, " ")}
                      </span>
                    ))}
                    {fac.schemes_accepted.map((sc) => (
                      <span
                        key={sc}
                        className="px-2.5 py-0.5 rounded-full text-xs font-bold bg-emerald-50 text-emerald-900 border border-emerald-200"
                      >
                        {sc}
                      </span>
                    ))}
                  </div>
                </div>

                <div className="pt-2 border-t border-slate-100 space-y-2">
                  <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-slate-600">
                    <span>
                      {t("emergency.verifiedLabel")}: {fac.last_verified.slice(0, 10)}
                    </span>
                    {fac.sources.length > 0 ? (
                      <a
                        href={fac.sources[0].url}
                        target="_blank"
                        rel="noreferrer"
                        className="inline-flex items-center gap-1 font-semibold text-[#0B5D6B] underline"
                      >
                        <span>{fac.sources[0].name}</span>
                        <ExternalLink className="w-3 h-3" aria-hidden="true" />
                      </a>
                    ) : null}
                  </div>
                  <div className="grid grid-cols-2 gap-2">
                    {fac.phone ? (
                      <a
                        href={`tel:${fac.phone}`}
                        className="min-h-[48px] px-3 rounded-xl bg-[#0B5D6B] hover:bg-[#084752] text-white font-bold text-sm flex items-center justify-center gap-1.5 ap-motion"
                      >
                        <Phone className="w-4 h-4" aria-hidden="true" />
                        <span>{t("emergency.callFacility")}</span>
                      </a>
                    ) : (
                      <span className="min-h-[48px] px-3 rounded-xl bg-slate-100 text-slate-500 font-semibold text-xs flex items-center justify-center">
                        —
                      </span>
                    )}
                    <a
                      href={`https://www.openstreetmap.org/?mlat=${fac.lat}&mlon=${fac.lon}#map=16/${fac.lat}/${fac.lon}`}
                      target="_blank"
                      rel="noreferrer"
                      className="min-h-[48px] px-3 rounded-xl bg-slate-100 hover:bg-slate-200 text-slate-900 border border-slate-300 font-bold text-sm flex items-center justify-center gap-1.5 ap-motion"
                    >
                      <MapPin className="w-4 h-4" aria-hidden="true" />
                      <span>{t("emergency.directions")}</span>
                    </a>
                  </div>
                </div>
              </article>
            ))}
          </div>
        </div>
      ) : null}
    </div>
  );
}
