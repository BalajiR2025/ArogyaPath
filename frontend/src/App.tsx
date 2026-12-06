import { lazy, Suspense, useCallback, useEffect, useState } from "react";
import { Layout, type NavTarget, type TextSize } from "./components/Layout";
import { SkeletonCard } from "./components/UiPrimitives";
import { setAppLanguage } from "./i18n";
import { ConsentPage } from "./pages/ConsentPage";
import { EmergencyPage } from "./pages/EmergencyPage";
import { HomePage } from "./pages/HomePage";
import { SchemesPage } from "./pages/SchemesPage";
import { SignInPage } from "./pages/SignInPage";
import { TimelinePage } from "./pages/TimelinePage";
import { TriageChatPage } from "./pages/TriageChatPage";
import { getTrustSummary } from "./services/api";
import { getAshaAuth, getAuthState } from "./services/offlineCache";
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
const HospitalUpdatePage = lazy(() =>
  import("./pages/HospitalUpdatePage").then((m) => ({ default: m.HospitalUpdatePage }))
);
const StudyPage = lazy(() =>
  import("./pages/StudyPage").then((m) => ({ default: m.StudyPage }))
);

type Screen =
  | "home"
  | "emergency"
  | "consent"
  | "triage"
  | "result"
  | "hospitals"
  | "schemes"
  | "signin"
  | "asha"
  | "timeline"
  | "admin"
  | "hospital_update"
  | "study";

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
  const pathname = window.location.pathname;

  let screen: Screen = "home";
  if (pathname.startsWith("/admin")) screen = "admin";
  else if (pathname.startsWith("/hospital-update")) screen = "hospital_update";
  else if (pathname.startsWith("/study")) screen = "study";
  else if (pathname.startsWith("/hospitals")) screen = "hospitals";
  else if (pathname.startsWith("/emergency")) screen = "emergency";
  else if (pathname.startsWith("/schemes")) screen = "schemes";
  else if (pathname.startsWith("/signin")) screen = "signin";
  else if (pathname.startsWith("/asha")) screen = "asha";
  else if (pathname.startsWith("/my-cases") || pathname.startsWith("/timeline") || timelineCaseId) {
    screen = "timeline";
  } else if (pathname.startsWith("/triage")) {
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

  const navigate = useCallback((nextScreen: Screen) => {
    setScreen(nextScreen);
    window.scrollTo({ top: 0, behavior: "auto" });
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
      navigate("consent");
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

  return (
    <Layout
      lang={lang}
      onToggleLanguage={() => setLang((prev) => (prev === "ta" ? "en" : "ta"))}
      textSize={textSize}
      onChangeTextSize={setTextSize}
      isOffline={isOffline}
      activeNav={activeNav}
      dataUpdatedAt={trustSummary?.data_updated_at ?? null}
      onGoHome={() => navigate("home")}
      onOpenEmergency={() => navigate("emergency")}
      onOpenTriage={() => handleProtectedNavigation("triage")}
      onOpenHospitals={() => navigate("hospitals")}
      onOpenSchemes={() => handleProtectedNavigation("schemes")}
      onOpenSignIn={() => navigate("signin")}
      onOpenAsha={() => navigate("asha")}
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
            onOpenAdmin={() => navigate("admin")}
          />
        ) : null}

        {screen === "asha" ? (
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
        ) : null}

        {screen === "timeline" ? (
          <TimelinePage
            caseId={activeCaseId}
            shareToken={initial.shareToken}
            lang={lang}
            onStartCheck={() => handleProtectedNavigation("triage")}
          />
        ) : null}

        {screen === "admin" ? <AdminPage /> : null}

        {screen === "hospital_update" && initial.hospitalToken ? (
          <HospitalUpdatePage token={initial.hospitalToken} />
        ) : null}

        {screen === "study" ? <StudyPage /> : null}
      </Suspense>
    </Layout>
  );
}

export default App;
