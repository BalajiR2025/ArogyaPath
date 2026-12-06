import { lazy, Suspense, useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
const FacilityMap = lazy(() =>
  import("../components/FacilityMap").then((m) => ({ default: m.FacilityMap }))
);
import {
  AlertIcon,
  MapPinIcon,
  MicIcon,
  PhoneIcon,
  SpeakerIcon,
  WifiOffIcon,
} from "../components/Icons";
import { SkeletonCard, TierBadge } from "../components/UiPrimitives";
import {
  getEmergencyNearest,
  recommendFacilities,
  startTriageSession,
} from "../services/api";
import {
  getAuthState,
  getEmergencyContact,
  getLastFacilities,
  getLastLocation,
  saveEmergencyContact,
  saveLastFacilities,
  saveLastLocation,
} from "../services/offlineCache";
import {
  isSpeechRecognitionSupported,
  speakAloud,
  startSpeechRecognition,
} from "../services/speech";
import type { AppLanguage, FacilityNeed, FacilityRecommendation } from "../types/api";

interface EmergencyPageProps {
  lang: AppLanguage;
  isOffline: boolean;
}

function inferEmergencyNeed(text: string): FacilityNeed {
  const low = text.toLowerCase();
  if (/pregnant|bleeding.*preg|labour|delivery|கர்ப்ப|பிரசவ|karpathil|prasavam/.test(low)) {
    return "maternity";
  }
  if (/child|baby|infant|குழந்தை|kuzhanthai/.test(low)) {
    return "child";
  }
  if (/chest|heart|நெஞ்சு|மார்பு|nenju|maarbu/.test(low)) {
    return "cardiac";
  }
  if (/bleed|accident|fracture|snake|burn|ரத்த|விபத்து|பாம்பு|rathapokku|paambu/.test(low)) {
    return "trauma";
  }
  return "general";
}

function EmergencyFacilityCard({
  fac,
  coords,
  callLabel,
  directionsLabel,
  verifiedLabel,
}: {
  fac: FacilityRecommendation;
  coords: { lat: number; lon: number };
  callLabel: string;
  directionsLabel: string;
  verifiedLabel: string;
}) {
  return (
    <li className="ap-card p-5 space-y-3">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <h3 className="text-lg font-extrabold text-slate-900">{fac.name}</h3>
          <p className="text-sm font-semibold text-slate-700">
            {fac.distance_km} km (~{fac.estimated_minutes} min) · {fac.district}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-1.5">
          <TierBadge tier={fac.confidence_tier} />
          <span className="px-2.5 py-1 rounded-full bg-[#E6F3F5] text-[#084752] border border-[#99CDD6] text-xs font-bold">
            24x7
          </span>
        </div>
      </div>

      <p className="text-sm text-slate-700">{fac.reason}</p>

      {fac.hospital_reported_note ? (
        <p className="text-xs font-bold text-blue-900 bg-blue-50 border border-blue-200 rounded-xl px-3 py-2">
          Hospital-reported ({fac.hospital_reported_at?.slice(0, 16) ?? "recent"}):{" "}
          {fac.hospital_reported_note}
        </p>
      ) : null}

      <p className="text-xs text-slate-600">
        {verifiedLabel}: {fac.last_verified.slice(0, 10)}
      </p>

      <div className="flex flex-wrap gap-2 pt-1">
        {fac.phone ? (
          <a
            href={`tel:${fac.phone}`}
            className="min-h-[56px] px-4 rounded-xl bg-[#0B5D6B] hover:bg-[#084752] text-white font-bold flex items-center gap-2 ap-motion"
          >
            <PhoneIcon className="w-5 h-5" />
            <span>
              {callLabel} ({fac.phone})
            </span>
          </a>
        ) : null}
        <a
          href={`https://www.openstreetmap.org/directions?from=${coords.lat},${coords.lon}&to=${fac.lat},${fac.lon}`}
          target="_blank"
          rel="noreferrer"
          className="min-h-[56px] px-4 rounded-xl bg-slate-100 hover:bg-slate-200 text-slate-900 border border-slate-300 font-bold flex items-center gap-2 ap-motion"
        >
          <MapPinIcon className="w-5 h-5" />
          <span>{directionsLabel}</span>
        </a>
      </div>
    </li>
  );
}

export function EmergencyPage({ lang, isOffline }: EmergencyPageProps) {
  const { t } = useTranslation();
  const [coords, setCoords] = useState(() => getLastLocation());
  const [facilities, setFacilities] = useState<FacilityRecommendation[]>(
    () => getLastFacilities()?.facilities.slice(0, 3) ?? []
  );
  const [mappedConfirm, setMappedConfirm] = useState<FacilityRecommendation[]>([]);
  const [cachedDate, setCachedDate] = useState<string | null>(
    () => getLastFacilities()?.savedAt ?? null
  );
  const [loading, setLoading] = useState<boolean>(
    () => !(getLastFacilities()?.facilities.length)
  );
  const [usingCache, setUsingCache] = useState<boolean>(isOffline);
  const [contactPhone, setContactPhone] = useState(() => getEmergencyContact());
  const [storyText, setStoryText] = useState("");
  const [activeNeed, setActiveNeed] = useState<FacilityNeed | null>(null);
  const [listening, setListening] = useState(false);
  const speechSupported = isSpeechRecognitionSupported();

  useEffect(() => {
    speakAloud(
      "இது அவசர உதவி பக்கம். உடனே 108 அழைக்கவும் அல்லது கீழே உள்ள மருத்துவமனைக்கு செல்லவும்.",
      "ta"
    );
  }, []);

  const loadNearest = useCallback(async (lat: number, lon: number, need: FacilityNeed = "general") => {
    if (!navigator.onLine) {
      const cached = getLastFacilities();
      setFacilities(cached?.facilities.slice(0, 3) ?? []);
      setMappedConfirm([]);
      setCachedDate(cached?.savedAt ?? null);
      setUsingCache(true);
      setLoading(false);
      return;
    }

    try {
      const data = await getEmergencyNearest(lat, lon, need);
      const top3 = data.recommendations.slice(0, 3);
      setFacilities(top3);
      setMappedConfirm(data.mapped_call_to_confirm?.slice(0, 3) ?? []);
      const saved = saveLastFacilities(top3);
      setCachedDate(saved.savedAt);
      setUsingCache(false);
    } catch {
      const cached = getLastFacilities();
      setFacilities(cached?.facilities.slice(0, 3) ?? []);
      setCachedDate(cached?.savedAt ?? null);
      setUsingCache(true);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    let active = true;
    const initial = getLastLocation();
    void loadNearest(initial.lat, initial.lon);

    if ("geolocation" in navigator) {
      navigator.geolocation.getCurrentPosition(
        (pos) => {
          if (!active) return;
          const updated = saveLastLocation(pos.coords.latitude, pos.coords.longitude, false);
          setCoords(updated);
          void loadNearest(updated.lat, updated.lon);
        },
        () => {
          // Keep district default or saved location
        },
        { enableHighAccuracy: false, timeout: 3000 }
      );
    }
    return () => {
      active = false;
    };
  }, [loadNearest]);

  async function handleRerank(e: React.FormEvent) {
    e.preventDefault();
    if (!storyText.trim()) return;
    const need = inferEmergencyNeed(storyText);
    setActiveNeed(need);

    try {
      const auth = getAuthState();
      if (auth?.consented) {
        await startTriageSession({
          text: storyText.trim(),
          language: lang === "ta" ? "ta" : "en",
        }).catch(() => null);
      }
      const rec = await recommendFacilities({
        level: "RED",
        need,
        lat: coords.lat,
        lon: coords.lon,
        limit: 3,
      });
      const top3 = rec.recommendations.slice(0, 3);
      setFacilities(top3);
      setMappedConfirm(rec.mapped_call_to_confirm?.slice(0, 3) ?? []);
      const saved = saveLastFacilities(top3);
      setCachedDate(saved.savedAt);
      setUsingCache(false);
    } catch {
      const cached = getLastFacilities();
      setFacilities(cached?.facilities.slice(0, 3) ?? []);
      setCachedDate(cached?.savedAt ?? null);
      setUsingCache(true);
    }
  }

  function handleVoiceClick() {
    if (listening) return;
    setListening(true);
    startSpeechRecognition(lang, {
      onTranscript: (text) => setStoryText((prev) => (prev ? `${prev} ${text}` : text)),
      onError: () => setListening(false),
      onEnd: () => setListening(false),
    });
  }

  const mapsLink = `https://maps.google.com/?q=${coords.lat.toFixed(5)},${coords.lon.toFixed(5)}`;
  const smsBody = encodeURIComponent(`Emergency SOS from ArogyaPath. Location: ${mapsLink}`);
  const smsHref = contactPhone
    ? `sms:${encodeURIComponent(contactPhone)}?body=${smsBody}`
    : `sms:?body=${smsBody}`;

  return (
    <div className="space-y-6" data-testid="emergency-page">
      {/* Primary RED Emergency Hero — ONLY place strong red dominates */}
      <div className="rounded-2xl bg-[#B91C1C] text-white p-6 border-2 border-[#7F1D1D] shadow-lg space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full bg-white text-[#991B1B] font-extrabold text-xs sm:text-sm">
            <AlertIcon className="w-4 h-4" />
            <span>{t("emergency.badge")}</span>
          </div>
          <button
            type="button"
            onClick={() => speakAloud(t("emergency.speechInstruction"), lang)}
            className="min-h-[48px] px-4 rounded-xl bg-[#7F1D1D] hover:bg-[#450A0A] text-white font-bold text-sm flex items-center gap-2 border border-red-300 ap-motion"
          >
            <SpeakerIcon className="w-5 h-5" />
            <span>{t("emergency.speakBtn")}</span>
          </button>
        </div>

        <h1 className="text-2xl sm:text-3xl font-extrabold">{t("emergency.heading")}</h1>

        <a
          href="tel:108"
          data-testid="call-108-btn"
          className="w-full min-h-[72px] px-6 py-4 rounded-2xl bg-white text-[#991B1B] hover:bg-red-50 font-black text-xl sm:text-2xl flex items-center justify-center gap-3 shadow-md border-2 border-red-200 ap-motion"
        >
          <PhoneIcon className="w-8 h-8 shrink-0" />
          <span>{t("emergency.call108")}</span>
        </a>

        <div className="grid gap-3 sm:grid-cols-2">
          <a
            href={smsHref}
            data-testid="share-location-btn"
            className="min-h-[56px] px-4 py-3 rounded-xl bg-[#7F1D1D] hover:bg-[#450A0A] text-white font-bold text-sm flex items-center justify-center gap-2 border border-red-300 text-center ap-motion"
          >
            <MapPinIcon className="w-5 h-5 shrink-0" />
            <span>{t("emergency.shareLocation")}</span>
          </a>

          <div className="flex gap-2">
            <label htmlFor="sos-contact" className="sr-only">
              {t("emergency.contactPlaceholder")}
            </label>
            <input
              id="sos-contact"
              type="tel"
              value={contactPhone}
              onChange={(e) => {
                setContactPhone(e.target.value);
                saveEmergencyContact(e.target.value);
              }}
              placeholder={t("emergency.contactPlaceholder")}
              className="flex-1 min-h-[56px] px-3 rounded-xl bg-white text-slate-900 font-medium text-sm border border-red-200"
            />
          </div>
        </div>
        <p className="text-xs font-semibold text-red-100">
          {coords.isDefault ? t("emergency.locationUnavailable") : t("emergency.locationReady")}:{" "}
          {coords.lat.toFixed(4)}, {coords.lon.toFixed(4)}
        </p>
      </div>

      {usingCache || isOffline ? (
        <div
          role="status"
          data-testid="offline-cache-banner"
          className="rounded-2xl bg-amber-50 border border-amber-400 text-amber-950 p-4 font-semibold flex items-start gap-3"
        >
          <WifiOffIcon className="w-5 h-5 shrink-0 mt-0.5 text-amber-800" />
          <p className="text-sm">
            {t("emergency.offlineBanner")}{" "}
            <span>{cachedDate ? new Date(cachedDate).toLocaleString() : "N/A"}</span>
          </p>
        </div>
      ) : null}

      <section aria-labelledby="sos-facilities-heading" className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 id="sos-facilities-heading" className="text-xl font-extrabold text-slate-900">
            {t("emergency.facilitiesTitle")}
          </h2>
          {activeNeed ? (
            <span className="px-3 py-1 rounded-full bg-[#0B5D6B] text-white text-xs font-bold">
              {t("emergency.rerankActive")} {activeNeed.toUpperCase()}
            </span>
          ) : null}
        </div>

        {loading ? (
          <SkeletonCard count={2} />
        ) : facilities.length === 0 ? (
          <div className="ap-card p-5 font-semibold text-slate-800">
            {t("emergency.noCachedData")}
          </div>
        ) : (
          <>
            <Suspense fallback={<SkeletonCard count={1} />}>
              <FacilityMap
                userLat={coords.lat}
                userLon={coords.lon}
                facilities={facilities}
                emergencyTone
              />
            </Suspense>
            <ul className="space-y-3">
              {facilities.map((fac) => (
                <EmergencyFacilityCard
                  key={fac.id}
                  fac={fac}
                  coords={coords}
                  callLabel={t("emergency.callFacility")}
                  directionsLabel={t("emergency.directions")}
                  verifiedLabel={t("emergency.verifiedLabel")}
                />
              ))}
            </ul>
          </>
        )}
      </section>

      {mappedConfirm.length > 0 ? (
        <section aria-labelledby="sos-mapped-heading" className="space-y-3">
          <h2 id="sos-mapped-heading" className="text-lg font-extrabold text-amber-950">
            {t("emergency.mappedListTitle")}
          </h2>
          <ul className="space-y-3">
            {mappedConfirm.map((fac) => (
              <EmergencyFacilityCard
                key={fac.id}
                fac={fac}
                coords={coords}
                callLabel={t("emergency.callFacility")}
                directionsLabel={t("emergency.directions")}
                verifiedLabel={t("emergency.verifiedLabel")}
              />
            ))}
          </ul>
        </section>
      ) : null}

      <form onSubmit={handleRerank} className="ap-card p-5 space-y-3">
        <label htmlFor="emergency-tell-us" className="block text-base font-extrabold text-slate-900">
          {t("emergency.tellUsHeading")}
        </label>
        <div className="flex flex-col sm:flex-row gap-2">
          <input
            id="emergency-tell-us"
            type="text"
            value={storyText}
            onChange={(e) => setStoryText(e.target.value)}
            placeholder={t("emergency.tellUsPlaceholder")}
            className="flex-1 min-h-[56px] px-3.5 rounded-xl border border-slate-300 text-slate-900 font-medium"
          />
          {speechSupported ? (
            <button
              type="button"
              onClick={handleVoiceClick}
              className="min-h-[56px] px-4 rounded-xl bg-slate-800 hover:bg-slate-900 text-white font-bold flex items-center justify-center gap-2 ap-motion"
            >
              <MicIcon className="w-5 h-5" />
              <span>{listening ? t("triage.micListening") : t("triage.micStart")}</span>
            </button>
          ) : null}
        </div>
        <button
          type="submit"
          className="w-full min-h-[56px] px-4 rounded-xl bg-[#0B5D6B] hover:bg-[#084752] text-white font-extrabold ap-motion"
        >
          {t("emergency.rerankBtn")}
        </button>
      </form>
    </div>
  );
}
