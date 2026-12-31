import {
  Clock,
  ExternalLink,
  Filter,
  Hospital,
  MapPin,
  Phone,
  RotateCcw,
  SlidersHorizontal,
} from "lucide-react";
import { lazy, Suspense, useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
const FacilityMap = lazy(() =>
  import("../components/FacilityMap").then((m) => ({ default: m.FacilityMap }))
);
import { EmptyState, ErrorBanner, SkeletonCard, TierBadge } from "../components/UiPrimitives";
import { Badge, Button, Card, Modal } from "../components/ui";
import { listFacilityDistricts, searchFacilityDirectory } from "../services/api";
import type { FacilityDetailResponse } from "../types/api";

const DEFAULT_DISTRICTS = [
  "Chennai",
  "Tiruvallur",
  "Kancheepuram",
  "Chengalpattu",
  "Ranipet",
  "Vellore",
  "Tirupathur",
  "Tiruvannamalai",
  "Villupuram",
  "Kallakurichi",
  "Cuddalore",
  "Krishnagiri",
  "Dharmapuri",
  "Salem",
  "Namakkal",
  "Erode",
  "Tiruppur",
  "Coimbatore",
  "Nilgiris",
  "Perambalur",
];
const PAGE_SIZE = 40;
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
const SCHEMES = ["CMCHIS", "PM-JAY", "Nammai Kaakkum", "MRMBS", "ESIC"];

export function FindHospitalsPage() {
  const { t } = useTranslation();

  const [districts, setDistricts] = useState<string[]>(DEFAULT_DISTRICTS);
  const [district, setDistrict] = useState("");
  const [facilityClass, setFacilityClass] = useState("");
  const [speciality, setSpeciality] = useState("");
  const [scheme, setScheme] = useState("");
  const [only24x7, setOnly24x7] = useState(false);
  const [onlyMajor, setOnlyMajor] = useState(false);
  const [page, setPage] = useState(0);
  const [mobileFiltersOpen, setMobileFiltersOpen] = useState(false);

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [total, setTotal] = useState(0);
  const [facilities, setFacilities] = useState<FacilityDetailResponse[]>([]);

  useEffect(() => {
    listFacilityDistricts()
      .then((list) => {
        if (Array.isArray(list) && list.length > 0) setDistricts(list);
      })
      .catch(() => {
        // Keep default district list offline
      });
  }, []);

  const loadDirectory = useCallback(
    async (opts?: {
      district?: string;
      facilityClass?: string;
      speciality?: string;
      scheme?: string;
      only24x7?: boolean;
      onlyMajor?: boolean;
      page?: number;
    }) => {
      setLoading(true);
      setError("");
      const nextPage = opts?.page ?? page;
      try {
        const res = await searchFacilityDirectory({
          district: (opts?.district ?? district) || undefined,
          facility_class: (opts?.facilityClass ?? facilityClass) || undefined,
          speciality: (opts?.speciality ?? speciality) || undefined,
          scheme: (opts?.scheme ?? scheme) || undefined,
          is_24x7: (opts?.only24x7 ?? only24x7) ? true : undefined,
          is_major: (opts?.onlyMajor ?? onlyMajor) ? true : undefined,
          limit: PAGE_SIZE,
          offset: nextPage * PAGE_SIZE,
        });
        setTotal(res.total);
        setFacilities(res.facilities);
      } catch {
        setError(t("hospitals.errorMsg"));
      } finally {
        setLoading(false);
      }
    },
    [district, facilityClass, speciality, scheme, only24x7, onlyMajor, page, t]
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
    setOnlyMajor(false);
    setPage(0);
    void loadDirectory({
      district: "",
      facilityClass: "",
      speciality: "",
      scheme: "",
      only24x7: false,
      onlyMajor: false,
      page: 0,
    });
  }

  const activeFilterCount =
    [district, facilityClass, speciality, scheme].filter(Boolean).length +
    (only24x7 ? 1 : 0) +
    (onlyMajor ? 1 : 0);

  const renderFilterForm = (forDrawer = false) => (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        setMobileFiltersOpen(false);
        void loadDirectory();
      }}
      className={forDrawer ? "space-y-4" : "space-y-4"}
    >
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <label className="space-y-1 block text-sm font-bold text-slate-800">
          <span>{t("hospitals.districtLabel")}</span>
          <select
            value={district}
            onChange={(e) => {
              setDistrict(e.target.value);
              setPage(0);
            }}
            data-testid={forDrawer ? undefined : "filter-district"}
            className="w-full min-h-[48px] px-3 rounded-xl border border-slate-300 bg-white font-medium text-slate-900"
          >
            <option value="">{t("hospitals.allDistricts")}</option>
            {districts.map((d) => (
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
            onChange={(e) => {
              setFacilityClass(e.target.value);
              setPage(0);
            }}
            data-testid={forDrawer ? undefined : "filter-class"}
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
            onChange={(e) => {
              setSpeciality(e.target.value);
              setPage(0);
            }}
            data-testid={forDrawer ? undefined : "filter-speciality"}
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
            onChange={(e) => {
              setScheme(e.target.value);
              setPage(0);
            }}
            data-testid={forDrawer ? undefined : "filter-scheme"}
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
        <div className="flex flex-wrap items-center gap-4">
          <label className="inline-flex items-center gap-2.5 text-sm font-bold text-slate-800 cursor-pointer min-h-[44px]">
            <input
              type="checkbox"
              checked={only24x7}
              onChange={(e) => {
                setOnly24x7(e.target.checked);
                setPage(0);
              }}
              data-testid={forDrawer ? undefined : "filter-24x7"}
              className="w-5 h-5 accent-[#0B5D6B]"
            />
            <span>{t("hospitals.only24x7")}</span>
          </label>
          <label className="inline-flex items-center gap-2.5 text-sm font-bold text-slate-800 cursor-pointer min-h-[44px]">
            <input
              type="checkbox"
              checked={onlyMajor}
              onChange={(e) => {
                setOnlyMajor(e.target.checked);
                setPage(0);
              }}
              data-testid={forDrawer ? undefined : "filter-major"}
              className="w-5 h-5 accent-[#0B5D6B]"
            />
            <span>Major hospitals only</span>
          </label>
        </div>

        <div className="flex items-center gap-2">
          <Button
            variant="subtle"
            onClick={() => {
              handleReset();
              setMobileFiltersOpen(false);
            }}
          >
            <RotateCcw className="w-4 h-4" aria-hidden="true" />
            <span>{t("hospitals.resetBtn")}</span>
          </Button>
          <Button
            type="submit"
            variant="primary"
            data-testid={forDrawer ? undefined : "filter-submit-btn"}
          >
            <Filter className="w-4 h-4" aria-hidden="true" />
            <span>{t("hospitals.searchBtn")}</span>
          </Button>
        </div>
      </div>
    </form>
  );

  return (
    <div className="space-y-6" data-testid="find-hospitals-page">
      <Card className="p-6 space-y-2">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2.5 text-[#0B5D6B]">
            <Hospital className="w-6 h-6" aria-hidden="true" />
            <h1 className="text-2xl font-extrabold text-slate-900">
              {t("hospitals.heading")}
            </h1>
          </div>
          <Button
            variant="secondary"
            size="sm"
            onClick={() => setMobileFiltersOpen(true)}
            data-testid="mobile-filters-btn"
            className="md:hidden"
          >
            <SlidersHorizontal className="w-4 h-4" aria-hidden="true" />
            <span>{t("hospitals.searchBtn")}</span>
            {activeFilterCount > 0 ? <Badge tone="teal">{activeFilterCount}</Badge> : null}
          </Button>
        </div>
        <p className="text-sm text-slate-600">{t("hospitals.subtitle")}</p>
      </Card>

      {/* Desktop inline filters */}
      <Card className="hidden md:block p-5">
        {renderFilterForm(false)}
      </Card>

      {/* Mobile filter drawer */}
      <Modal
        open={mobileFiltersOpen}
        onClose={() => setMobileFiltersOpen(false)}
        title={t("hospitals.searchBtn")}
        drawerOnMobile
      >
        {renderFilterForm(true)}
      </Modal>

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
                        {fac.is_major ? " · Major hospital" : ""}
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
                    {fac.capabilities.length > 0 ? (
                      fac.capabilities.map((cap) => (
                        <span
                          key={cap}
                          className="px-2.5 py-0.5 rounded-full text-xs font-semibold bg-slate-100 text-slate-800 border border-slate-200"
                        >
                          {cap.replace(/_/g, " ")}
                        </span>
                      ))
                    ) : (
                      <span
                        data-testid="capabilities-unconfirmed"
                        className="px-2.5 py-0.5 rounded-full text-xs font-semibold bg-amber-50 text-amber-900 border border-amber-200"
                      >
                        Capabilities not confirmed, please call
                      </span>
                    )}
                    {fac.schemes_accepted.map((sc) => (
                      <span
                        key={sc}
                        data-testid={`accepts-scheme-${sc}`}
                        className="px-2.5 py-0.5 rounded-full text-xs font-bold bg-emerald-50 text-emerald-900 border border-emerald-200"
                      >
                        Accepts {sc}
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

          {total > PAGE_SIZE ? (
            <div
              className="flex flex-wrap items-center justify-between gap-3 pt-2"
              data-testid="hospitals-pagination"
            >
              <button
                type="button"
                disabled={page === 0}
                onClick={() => setPage((p) => Math.max(0, p - 1))}
                data-testid="hospitals-prev-btn"
                className="min-h-[44px] px-4 rounded-xl border border-slate-300 bg-white font-bold text-sm disabled:opacity-40"
              >
                Previous
              </button>
              <span className="text-sm font-semibold text-slate-700">
                Page {page + 1} of {Math.ceil(total / PAGE_SIZE)}
              </span>
              <button
                type="button"
                disabled={(page + 1) * PAGE_SIZE >= total}
                onClick={() => setPage((p) => p + 1)}
                data-testid="hospitals-next-btn"
                className="min-h-[44px] px-4 rounded-xl border border-slate-300 bg-white font-bold text-sm disabled:opacity-40"
              >
                Next
              </button>
            </div>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}
