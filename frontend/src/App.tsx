import { lazy, Suspense, useCallback, useEffect, useState } from "react";
import { Layout, type NavTarget, type TextSize } from "./components/Layout";
import { SkeletonCard } from "./components/UiPrimitives";
import { setAppLanguage } from "./i18n";
import { ConsentPage } from "./pages/ConsentPage";
import { EmergencyPage } from "./pages/EmergencyPage";
import { HomePage } from "./pages/HomePage";
import { LandingPage } from "./pages/LandingPage";
import { SchemesPage } from "./pages/SchemesPage";
import { SignInPage } from "./pages/SignInPage";
import { TimelinePage } from "./pages/TimelinePage";
import { TriageChatPage } from "./pages/TriageChatPage";
import { getTrustSummary } from "./services/api";
import {
  getAshaAuth,
  getAuthState,
  getStaffAuth,
  saveStaffAuth,
  type StaffStoredAuth,
} from "./services/offlineCache";
import { flushOfflineQueue } from "./services/offlineQueue";
import type { AppLanguage, TriageResultResponse, TrustSummaryResponse } from "./types/api";

const FindHospitalsPage = lazy(() =>
  import("./pages/FindHospitalsPage").then((m) => ({ default: m.FindHospitalsPage }))
);
const ResultPage = lazy(() =>
  import("./pages/ResultPage").then((m) => ({ default: m.ResultPage }))
);
const AshaPage = lazy(() =>
  import("./pages/AshaPage").then((m) => ({ default: m.AshaPage }))
);
const AdminPage = lazy(() =>
  import("./pages/AdminPage").then((m) => ({ default: m.AdminPage }))
);
const ClinicianPage = lazy(() =>
  import("./pages/ClinicianPage").then((m) => ({ default: m.ClinicianPage }))
);
const HospitalUpdatePage = lazy(() =>
  import("./pages/HospitalUpdatePage").then((m) => ({ default: m.HospitalUpdatePage }))
);
const StudyPage = lazy(() =>
  import("./pages/StudyPage").then((m) => ({ default: m.StudyPage }))
);

type Screen =
  | "landing"
  | "home"
  | "emergency"
  | "consent"
  | "triage"
  | "result"
  | "hospitals"
  | "schemes"
  | "signin"
  | "asha"
  | "clinician"
  | "timeline"
  | "admin"
  | "hospital_update"
  | "study";

const SCREEN_TO_PATH: Partial<Record<Screen, string>> = {
  landing: "/",
  home: "/app",
  emergency: "/app/emergency",
  triage: "/app/triage",
  consent: "/app/triage",
  result: "/app/triage",
  hospitals: "/app/hospitals",
  schemes: "/app/schemes",
  signin: "/app/signin",
  asha: "/app/asha",
  clinician: "/app/clinician",
  timeline: "/app/my-cases",
  admin: "/app/admin",
  hospital_update: "/app/hospital-update",
  study: "/app/study",
};

const LEGACY_APP_PREFIXES = [
  "/admin",
  "/clinician",
  "/hospital-update",
  "/study",
  "/hospitals",
  "/emergency",
  "/schemes",
  "/signin",
  "/asha",
  "/my-cases",
  "/timeline",
  "/triage",
];

function screenFromLocation(): {
  screen: Screen;
  caseId: string;
  shareToken: string | null;
  hospitalToken: string | null;
} {
  const query = new URLSearchParams(window.location.search);
  const timelineCaseId = query.get("timeline") || "";
  const shareToken = query.get("share_token");
  const hospitalToken = query.get("token");
  let pathname = window.location.pathname;

  // Redirect legacy top-level paths (e.g. /hospitals -> /app/hospitals)
  if (LEGACY_APP_PREFIXES.some((p) => pathname === p || pathname.startsWith(`${p}/`))) {
    const redirected = `/app${pathname}${window.location.search}`;
    window.history.replaceState(null, "", redirected);
    pathname = `/app${pathname}`;
  }

  let screen: Screen = "landing";
  if (pathname === "/app" || pathname === "/app/") {
    screen = "home";
  } else if (pathname.startsWith("/app/admin")) screen = "admin";
  else if (pathname.startsWith("/app/clinician")) screen = "clinician";
  else if (pathname.startsWith("/app/hospital-update")) screen = "hospital_update";
  else if (pathname.startsWith("/app/study")) screen = "study";
  else if (pathname.startsWith("/app/hospitals")) screen = "hospitals";
  else if (pathname.startsWith("/app/emergency")) screen = "emergency";
  else if (pathname.startsWith("/app/schemes")) screen = "schemes";
  else if (pathname.startsWith("/app/signin")) screen = "signin";
  else if (pathname.startsWith("/app/asha")) screen = "asha";
  else if (pathname.startsWith("/app/my-cases") || pathname.startsWith("/app/timeline") || timelineCaseId) {
    screen = "timeline";
  } else if (pathname.startsWith("/app/triage")) {
    const consented = Boolean(getAuthState()?.consented || getAshaAuth()?.token);
    screen = consented ? "triage" : "consent";
  }
  return { screen, caseId: timelineCaseId, shareToken, hospitalToken };
}

export function App() {
  const initial = screenFromLocation();
  const [lang, setLang] = useState<AppLanguage>(() => {
    const saved = window.localStorage.getItem("arogyapath_lang");
    return saved === "en" || saved === "ta" ? saved : "ta";
  });
  const [textSize, setTextSize] = useState<TextSize>("normal");
  const [isOffline, setIsOffline] = useState<boolean>(() => !navigator.onLine);
  const [screen, setScreen] = useState<Screen>(initial.screen);
  const [pendingTarget, setPendingTarget] = useState<"triage" | "schemes">("triage");
  const [triageResult, setTriageResult] = useState<TriageResultResponse | null>(null);
  const [triageInputText, setTriageInputText] = useState("");
  const [triagePrefill, setTriagePrefill] = useState<{
    memberId?: string;
    ageYears: number | null;
    pregnant: boolean | null;
  } | null>(null);
  const [activeCaseId, setActiveCaseId] = useState<string>(initial.caseId);
  const [trustSummary, setTrustSummary] = useState<TrustSummaryResponse | null>(null);
  const [staffAuth, setStaffAuth] = useState<StaffStoredAuth | null>(() => getStaffAuth());

  const navigate = useCallback((nextScreen: Screen) => {
    setStaffAuth(getStaffAuth());
    setScreen(nextScreen);
    const targetPath = SCREEN_TO_PATH[nextScreen];
    if (targetPath && window.location.pathname !== targetPath) {
      window.history.pushState(null, "", targetPath);
    }
    window.scrollTo({ top: 0, behavior: "auto" });
  }, []);

  useEffect(() => {
    const onPopState = () => {
      const next = screenFromLocation();
      setScreen(next.screen);
    };
    window.addEventListener("popstate", onPopState);
    return () => window.removeEventListener("popstate", onPopState);
  }, []);

  useEffect(() => {
    setAppLanguage(lang);
  }, [lang]);

  useEffect(() => {
    document.documentElement.dataset.textSize = textSize;
  }, [textSize]);

  useEffect(() => {
    if (navigator.onLine) {
      getTrustSummary()
        .then(setTrustSummary)
        .catch(() => null);
    }
  }, []);

  useEffect(() => {
    const onOnline = () => {
      setIsOffline(false);
      if (getAshaAuth()?.token) {
        void flushOfflineQueue().catch(() => null);
      }
      getTrustSummary()
        .then(setTrustSummary)
        .catch(() => null);
    };
    const onOffline = () => setIsOffline(true);
    window.addEventListener("online", onOnline);
    window.addEventListener("offline", onOffline);
    return () => {
      window.removeEventListener("online", onOnline);
      window.removeEventListener("offline", onOffline);
    };
  }, []);

  function handleProtectedNavigation(target: "triage" | "schemes") {
    const auth = getAuthState();
    const ashaAuth = getAshaAuth();
    if (auth?.consented || ashaAuth?.token) {
      setTriagePrefill(null);
      navigate(target);
    } else {
      setPendingTarget(target);
      setStaffAuth(getStaffAuth());
      setScreen("consent");
      const targetPath = SCREEN_TO_PATH[target];
      if (targetPath && window.location.pathname !== targetPath) {
        window.history.pushState(null, "", targetPath);
      }
      window.scrollTo({ top: 0, behavior: "auto" });
    }
  }

  const activeNav: NavTarget =
    screen === "emergency"
      ? "emergency"
      : screen === "triage" || screen === "consent" || screen === "result"
        ? "triage"
        : screen === "hospitals"
          ? "hospitals"
          : screen === "schemes"
            ? "schemes"
            : "home";

  if (screen === "landing") {
    return (
      <LandingPage
        lang={lang}
        onToggleLanguage={() => setLang((prev) => (prev === "ta" ? "en" : "ta"))}
        trustSummary={trustSummary}
        onStartApp={() => navigate("home")}
        onOpenEmergency={() => navigate("emergency")}
        onOpenTriage={() => handleProtectedNavigation("triage")}
        onOpenHospitals={() => navigate("hospitals")}
        onOpenSchemes={() => handleProtectedNavigation("schemes")}
        onOpenSignIn={() => navigate("signin")}
      />
    );
  }

  return (
    <Layout
      lang={lang}
      onToggleLanguage={() => setLang((prev) => (prev === "ta" ? "en" : "ta"))}
      textSize={textSize}
      onChangeTextSize={setTextSize}
      isOffline={isOffline}
      activeNav={activeNav}
      dataUpdatedAt={trustSummary?.data_updated_at ?? null}
      trustSummary={trustSummary}
      onGoHome={() => navigate("home")}
      onOpenEmergency={() => navigate("emergency")}
      onOpenTriage={() => handleProtectedNavigation("triage")}
      onOpenHospitals={() => navigate("hospitals")}
      onOpenSchemes={() => handleProtectedNavigation("schemes")}
      onOpenSignIn={() => navigate("signin")}
      staffAuth={staffAuth}
      onOpenStaffDashboard={(role) => navigate(role === "admin" ? "admin" : role === "clinician" ? "clinician" : "asha")}
    >
      <Suspense fallback={<SkeletonCard count={2} />}>
        {screen === "home" ? (
          <HomePage
            trustSummary={trustSummary}
            onOpenEmergency={() => navigate("emergency")}
            onOpenTriage={() => handleProtectedNavigation("triage")}
            onOpenHospitals={() => navigate("hospitals")}
            onOpenSchemes={() => handleProtectedNavigation("schemes")}
          />
        ) : null}

        {screen === "emergency" ? <EmergencyPage lang={lang} isOffline={isOffline} /> : null}

        {screen === "hospitals" ? <FindHospitalsPage /> : null}

        {screen === "consent" ? (
          <ConsentPage
            onAccepted={() => navigate(pendingTarget)}
            onEmergency={() => navigate("emergency")}
          />
        ) : null}

        {screen === "triage" ? (
          <TriageChatPage
            lang={lang}
            prefill={triagePrefill}
            onRouteTarget={(target) => navigate(target)}
            onComplete={(res, inputText) => {
              setTriageResult(res);
              setTriageInputText(inputText);
              navigate("result");
            }}
          />
        ) : null}

        {screen === "result" && triageResult ? (
          <ResultPage
            lang={lang}
            result={triageResult}
            inputText={triageInputText}
            onStartNew={() => {
              setTriagePrefill(null);
              navigate("triage");
            }}
            onOpenEmergency={() => navigate("emergency")}
            onOpenTimeline={(cid) => {
              setActiveCaseId(cid);
              navigate("timeline");
            }}
          />
        ) : null}

        {screen === "schemes" ? <SchemesPage lang={lang} /> : null}

        {screen === "signin" ? (
          <SignInPage
            onOpenAsha={() => navigate("asha")}
            onOpenClinician={() => navigate("clinician")}
            onOpenAdmin={() => navigate("admin")}
            onAuthenticated={(auth) => {
              setStaffAuth(auth);
              if (auth.role === "admin") navigate("admin");
              else if (auth.role === "clinician") navigate("clinician");
              else if (auth.role === "asha") navigate("asha");
            }}
          />
        ) : null}

        {screen === "asha" ? (
          staffAuth && staffAuth.role !== "asha" && staffAuth.role !== "admin" ? (
            <div
              role="alert"
              data-testid="unauthorized-banner"
              className="ap-card p-6 max-w-lg mx-auto space-y-3"
            >
              <h1 className="text-xl font-extrabold text-slate-900">Access Restricted</h1>
              <p className="text-sm text-slate-700">
                Ask your administrator to add your email to the ASHA worker allowlist to access this dashboard.
              </p>
              <button
                type="button"
                onClick={() => {
                  saveStaffAuth(null);
                  setStaffAuth(null);
                  navigate("signin");
                }}
                className="min-h-[48px] px-4 rounded-xl bg-[#0B5D6B] text-white font-bold text-sm"
              >
                Back to Sign In
              </button>
            </div>
          ) : (
            <AshaPage
              isOffline={isOffline}
              onTriageMember={(prefill) => {
                setTriagePrefill(prefill);
                navigate("triage");
              }}
              onOpenTimeline={(cid) => {
                setActiveCaseId(cid);
                navigate("timeline");
              }}
            />
          )
        ) : null}

        {screen === "clinician" ? (
          !staffAuth ? (
            <SignInPage
              onOpenAsha={() => navigate("asha")}
              onOpenClinician={() => navigate("clinician")}
              onOpenAdmin={() => navigate("admin")}
              onAuthenticated={(auth) => {
                setStaffAuth(auth);
                if (auth.role === "clinician") navigate("clinician");
                else if (auth.role === "admin") navigate("admin");
                else if (auth.role === "asha") navigate("asha");
              }}
            />
          ) : staffAuth.role !== "clinician" ? (
            <div
              role="alert"
              data-testid="unauthorized-banner"
              className="ap-card p-6 max-w-lg mx-auto space-y-3"
            >
              <h1 className="text-xl font-extrabold text-slate-900">Doctor Access Required</h1>
              <p className="text-sm text-slate-700">
                Ask your administrator to add your email as a clinician to access the Doctor Dashboard.
              </p>
              <button
                type="button"
                onClick={() => {
                  saveStaffAuth(null);
                  setStaffAuth(null);
                  navigate("signin");
                }}
                className="min-h-[48px] px-4 rounded-xl bg-[#0B5D6B] text-white font-bold text-sm"
              >
                Back to Sign In
              </button>
            </div>
          ) : (
            <ClinicianPage
              auth={staffAuth}
              onSignOut={() => {
                saveStaffAuth(null);
                setStaffAuth(null);
                navigate("signin");
              }}
            />
          )
        ) : null}

        {screen === "timeline" ? (
          <TimelinePage
            caseId={activeCaseId}
            shareToken={initial.shareToken}
            lang={lang}
            onStartCheck={() => handleProtectedNavigation("triage")}
          />
        ) : null}

        {screen === "admin" ? (
          staffAuth && staffAuth.role !== "admin" && staffAuth.role !== "clinician" ? (
            <div
              role="alert"
              data-testid="unauthorized-banner"
              className="ap-card p-6 max-w-lg mx-auto space-y-3"
            >
              <h1 className="text-xl font-extrabold text-slate-900">Admin Access Required</h1>
              <p className="text-sm text-slate-700">
                Ask your administrator to add your email to access this portal.
              </p>
              <button
                type="button"
                onClick={() => {
                  saveStaffAuth(null);
                  setStaffAuth(null);
                  navigate("signin");
                }}
                className="min-h-[48px] px-4 rounded-xl bg-[#0B5D6B] text-white font-bold text-sm"
              >
                Back to Sign In
              </button>
            </div>
          ) : (
            <AdminPage />
          )
        ) : null}

        {screen === "hospital_update" && initial.hospitalToken ? (
          <HospitalUpdatePage token={initial.hospitalToken} />
        ) : null}

        {screen === "study" ? <StudyPage /> : null}
      </Suspense>
    </Layout>
  );
}

export default App;
