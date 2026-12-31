import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  ClipboardList,
  FileCheck2,
  Globe2,
  Hospital,
  LockOpen,
  Mic,
  PhoneCall,
  ShieldCheck,
  Stethoscope,
  UserCheck,
  WifiOff,
} from "lucide-react";
import { useState } from "react";
import { BrandMark } from "../components/BrandMark";
import type { AppLanguage, TrustSummaryResponse } from "../types/api";

interface LandingPageProps {
  lang: AppLanguage;
  onToggleLanguage: () => void;
  trustSummary: TrustSummaryResponse | null;
  onStartApp: () => void;
  onOpenEmergency: () => void;
  onOpenTriage: () => void;
  onOpenHospitals: () => void;
  onOpenSchemes: () => void;
  onOpenSignIn: () => void;
}

export function LandingPage({
  lang,
  onToggleLanguage,
  trustSummary,
  onStartApp,
  onOpenEmergency,
  onOpenTriage,
  onOpenHospitals,
  onOpenSchemes,
  onOpenSignIn,
}: LandingPageProps) {
  const [showPrivacy, setShowPrivacy] = useState(false);
  const isTa = lang === "ta";

  const hasApprovedReviewers =
    Boolean(trustSummary) &&
    (trustSummary?.approved_rule_count ?? 0) > 0 &&
    (trustSummary?.reviewers.length ?? 0) > 0;

  const reviewerText = hasApprovedReviewers
    ? trustSummary!.reviewers
        .map((r) => `${r.name}, ${r.registration_number}`)
        .join("; ")
    : "";

  return (
    <div className="min-h-screen flex flex-col bg-[#F7FAFC] text-[#0F172A]" data-testid="landing-page">
      {/* Persistent thin red Emergency 108 bar */}
      <div
        role="region"
        aria-label={isTa ? "அவசர 108" : "Emergency 108"}
        className="sticky top-0 z-40 bg-[#B91C1C] text-white text-xs sm:text-sm font-bold px-4 py-2 shadow-sm"
        data-testid="landing-emergency-bar"
      >
        <div className="max-w-5xl mx-auto flex items-center justify-between gap-2">
          <span className="truncate">
            {isTa
              ? "அவசர நிலையா? உடனடியாக 108-ஐ அழைக்கவும்"
              : "Medical emergency? Call 108 immediately"}
          </span>
          <div className="flex items-center gap-2 shrink-0">
            <a
              href="tel:108"
              className="px-2.5 py-1 rounded-lg bg-white text-[#991B1B] font-extrabold inline-flex items-center gap-1 hover:bg-red-50 ap-motion"
            >
              <PhoneCall className="w-3.5 h-3.5" aria-hidden="true" />
              <span>108</span>
            </a>
            <button
              type="button"
              onClick={onOpenEmergency}
              data-testid="landing-bar-emergency-btn"
              className="px-2.5 py-1 rounded-lg border border-white/70 hover:bg-[#991B1B] text-white font-bold ap-motion"
            >
              {isTa ? "அவசர உதவி" : "Emergency Mode"}
            </button>
          </div>
        </div>
      </div>

      {/* Slim header */}
      <header className="bg-white border-b border-slate-200">
        <div className="max-w-5xl mx-auto px-4 py-3 flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2.5 min-w-0">
            <BrandMark className="w-9 h-9 shrink-0" />
            <div>
              <div className="text-lg font-extrabold tracking-tight text-[#0B5D6B] leading-tight">
                {isTa ? "ஆரோக்கியப்பாதை" : "ArogyaPath"}
              </div>
              <div className="text-[11px] font-medium text-slate-600">
                {isTa ? "ArogyaPath" : "அறோக்யபாதை"}
              </div>
            </div>
          </div>

          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={onToggleLanguage}
              data-testid="lang-toggle"
              className="min-h-[44px] px-3 rounded-xl border border-slate-300 bg-slate-50 hover:bg-slate-100 text-slate-900 font-bold text-sm ap-motion"
            >
              {isTa ? "English" : "தமிழ்"}
            </button>
            <button
              type="button"
              onClick={onOpenSignIn}
              data-testid="landing-signin-btn"
              className="min-h-[44px] px-3 rounded-xl text-slate-700 hover:bg-slate-100 font-semibold text-sm ap-motion"
            >
              {isTa ? "பணியாளர் உள்நுழைவு" : "Staff Sign in"}
            </button>
          </div>
        </div>
      </header>

      <main id="main-content" className="flex-1 max-w-5xl w-full mx-auto px-4 py-8 space-y-10">
        {/* Hero */}
        <section className="ap-card p-6 sm:p-10 bg-gradient-to-br from-white via-white to-[#E6F3F5]/70 space-y-6">
          <div className="max-w-3xl space-y-3">
            <h1 className="text-2xl sm:text-4xl font-extrabold text-slate-900 leading-tight break-words">
              {isTa
                ? "அறிகுறியிலிருந்து சரியான மருத்துவமனை மற்றும் அரசு திட்டம் வரை தெளிவான வழிகாட்டி."
                : "Clear guidance from symptoms to the right hospital and health scheme."}
            </h1>
            <p className="text-base sm:text-lg text-slate-700 leading-relaxed">
              {isTa
                ? "அவசர அறிகுறிகளை உடனடியாக அறியவும், அருகிலுள்ள மருத்துவமனையைக் கண்டறியவும், மருத்துவக் காப்பீட்டுத் திட்டங்களைப் பார்க்கவும் — உள்நுழைவு தேவையில்லை."
                : "Check how urgent symptoms are, find nearby hospitals in northern Tamil Nadu, and check government or private health schemes — no login required."}
            </p>
          </div>

          <div className="flex flex-wrap gap-3">
            <button
              type="button"
              onClick={onOpenEmergency}
              data-testid="landing-emergency-btn"
              className="min-h-[56px] px-6 rounded-xl bg-[#B91C1C] hover:bg-[#991B1B] text-white font-extrabold text-base inline-flex items-center gap-2 shadow-sm ap-motion"
            >
              <AlertTriangle className="w-5 h-5" aria-hidden="true" />
              <span>{isTa ? "இப்போது அவசர உதவி பெறுங்கள்" : "Get emergency help now"}</span>
            </button>

            <button
              type="button"
              onClick={onStartApp}
              data-testid="landing-start-btn"
              className="min-h-[56px] px-7 rounded-xl bg-[#0B5D6B] hover:bg-[#084752] text-white font-extrabold text-base inline-flex items-center gap-2 shadow-sm ap-motion"
            >
              <span>{isTa ? "தொடங்கவும்" : "Start"}</span>
              <ArrowRight className="w-5 h-5" aria-hidden="true" />
            </button>
          </div>
        </section>

        {/* What do you need today? */}
        <section aria-labelledby="landing-need-heading" className="space-y-4">
          <h2 id="landing-need-heading" className="text-2xl font-extrabold text-slate-900">
            {isTa ? "இன்று உங்களுக்கு என்ன உதவி தேவை?" : "What do you need today?"}
          </h2>
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            <button
              type="button"
              onClick={onOpenEmergency}
              data-testid="landing-card-emergency"
              className="ap-card p-5 text-left border-2 border-[#FCA5A5] bg-[#FEF2F2]/60 hover:bg-[#FEF2F2] space-y-2 ap-motion"
            >
              <AlertTriangle className="w-6 h-6 text-[#B91C1C]" aria-hidden="true" />
              <div className="text-lg font-extrabold text-[#7F1D1D]">
                {isTa ? "அவசர உதவி (108)" : "Emergency help"}
              </div>
              <p className="text-sm text-[#7F1D1D]/90">
                {isTa
                  ? "உடனடி 108 அழைப்பு மற்றும் அருகிலுள்ள 24x7 அவசர மருத்துவமனைகள்."
                  : "One-tap 108 call and nearest 24x7 emergency hospitals."}
              </p>
            </button>

            <button
              type="button"
              onClick={onOpenTriage}
              data-testid="landing-card-triage"
              className="ap-card p-5 text-left hover:border-[#0B5D6B] space-y-2 ap-motion"
            >
              <Stethoscope className="w-6 h-6 text-[#0B5D6B]" aria-hidden="true" />
              <div className="text-lg font-extrabold text-slate-900">
                {isTa ? "என் அறிகுறிகளைச் சரிபார்" : "Check my symptoms"}
              </div>
              <p className="text-sm text-slate-600">
                {isTa
                  ? "தமிழ், Tanglish அல்லது ஆங்கிலத்தில் தட்டச்சு செய்து அல்லது பேசி அவசர நிலையை அறியுங்கள்."
                  : "Type or speak in Tamil, Tanglish, or English for urgency guidance."}
              </p>
            </button>

            <button
              type="button"
              onClick={onOpenHospitals}
              data-testid="landing-card-hospitals"
              className="ap-card p-5 text-left hover:border-[#0B5D6B] space-y-2 ap-motion"
            >
              <Hospital className="w-6 h-6 text-[#0B5D6B]" aria-hidden="true" />
              <div className="text-lg font-extrabold text-slate-900">
                {isTa ? "மருத்துவமனைகளைக் கண்டறி" : "Find hospitals"}
              </div>
              <p className="text-sm text-slate-600">
                {isTa
                  ? "20 மாவட்டங்களில் உள்ள அரசு, தனியார் மருத்துவமனைகள் மற்றும் கிளினிக்குகளைத் தேடுங்கள்."
                  : "Search hospitals and clinics across 20 districts by speciality and 24x7 status."}
              </p>
            </button>

            <button
              type="button"
              onClick={onOpenSchemes}
              data-testid="landing-card-schemes"
              className="ap-card p-5 text-left hover:border-[#0B5D6B] space-y-2 ap-motion"
            >
              <FileCheck2 className="w-6 h-6 text-[#0B5D6B]" aria-hidden="true" />
              <div className="text-lg font-extrabold text-slate-900">
                {isTa ? "அரசு & தனியார் திட்டங்கள்" : "Government and private schemes"}
              </div>
              <p className="text-sm text-slate-600">
                {isTa
                  ? "CMCHIS, MRMBS, PM-JAY மற்றும் தனியார் காப்பீட்டு விவரங்களை ஒப்பிட்டுப் பாருங்கள்."
                  : "Check eligibility, compare factual plans, and ask scheme questions."}
              </p>
            </button>

            <button
              type="button"
              onClick={onOpenSignIn}
              data-testid="landing-card-staff"
              className="ap-card p-5 text-left hover:border-[#0B5D6B] space-y-2 ap-motion sm:col-span-2 lg:col-span-1"
            >
              <UserCheck className="w-6 h-6 text-[#0B5D6B]" aria-hidden="true" />
              <div className="text-lg font-extrabold text-slate-900">
                {isTa ? "நான் சுகாதாரப் பணியாளர் / மருத்துவர்" : "I am a health worker or doctor"}
              </div>
              <p className="text-sm text-slate-600">
                {isTa
                  ? "ஆஷா (ASHA) பணியாளர், மருத்துவர் மற்றும் நிர்வாகி உள்நுழைவு."
                  : "Sign in to ASHA household mode, clinician review, or admin tools."}
              </p>
            </button>
          </div>
        </section>

        {/* How it works */}
        <section aria-labelledby="landing-how-heading" className="ap-card p-6 space-y-4">
          <h2 id="landing-how-heading" className="text-xl font-extrabold text-slate-900">
            {isTa ? "இது எப்படி செயல்படுகிறது (3 படிகள்)" : "How it works"}
          </h2>
          <ol className="grid gap-4 sm:grid-cols-3">
            <li className="p-4 rounded-xl bg-slate-50 border border-slate-200 space-y-1.5">
              <div className="text-xs font-extrabold text-[#0B5D6B] uppercase">
                {isTa ? "படி 1" : "Step 1"}
              </div>
              <div className="font-bold text-slate-900">
                {isTa ? "அறிகுறிகளைப் பகிரவும்" : "Share symptoms"}
              </div>
              <p className="text-sm text-slate-600">
                {isTa
                  ? "தமிழ், Tanglish அல்லது ஆங்கிலத்தில் எளிய சொற்களில் உள்ளிடவும்."
                  : "Describe what is happening in plain words or voice."}
              </p>
            </li>
            <li className="p-4 rounded-xl bg-slate-50 border border-slate-200 space-y-1.5">
              <div className="text-xs font-extrabold text-[#0B5D6B] uppercase">
                {isTa ? "படி 2" : "Step 2"}
              </div>
              <div className="font-bold text-slate-900">
                {isTa ? "பாதுகாப்பான அவசர மதிப்பீடு" : "Deterministic safety check"}
              </div>
              <p className="text-sm text-slate-600">
                {isTa
                  ? "மருத்துவ விதிகள் அவசர அறிகுறிகளை (RED/AMBER/GREEN) உடனே சரிபார்க்கின்றன."
                  : "Clinical rules check danger signs immediately (RED, AMBER, or GREEN)."}
              </p>
            </li>
            <li className="p-4 rounded-xl bg-slate-50 border border-slate-200 space-y-1.5">
              <div className="text-xs font-extrabold text-[#0B5D6B] uppercase">
                {isTa ? "படி 3" : "Step 3"}
              </div>
              <div className="font-bold text-slate-900">
                {isTa ? "மருத்துவமனை & திட்ட வழிகாட்டி" : "Right hospital & scheme path"}
              </div>
              <p className="text-sm text-slate-600">
                {isTa
                  ? "அருகிலுள்ள தகுந்த மருத்துவமனை மற்றும் காப்பீட்டு உதவியைப் பெறுங்கள்."
                  : "Get nearby capable facilities and scheme document checklists."}
              </p>
            </li>
          </ol>
        </section>

        {/* Built for everyone */}
        <section aria-labelledby="landing-everyone-heading" className="space-y-4">
          <h2 id="landing-everyone-heading" className="text-xl font-extrabold text-slate-900">
            {isTa ? "அனைவருக்காகவும் உருவாக்கப்பட்டது" : "Built for everyone"}
          </h2>
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <div className="ap-card p-4 flex items-start gap-3">
              <Globe2 className="w-5 h-5 text-[#0B5D6B] shrink-0 mt-0.5" aria-hidden="true" />
              <div className="text-sm font-semibold text-slate-800">
                {isTa
                  ? "தமிழ், ஆங்கிலம் மற்றும் Tanglish ஆதரவு"
                  : "Tamil, English, and Tanglish support"}
              </div>
            </div>
            <div className="ap-card p-4 flex items-start gap-3">
              <Mic className="w-5 h-5 text-[#0B5D6B] shrink-0 mt-0.5" aria-hidden="true" />
              <div className="text-sm font-semibold text-slate-800">
                {isTa ? "குரல் உள்ளீடு மற்றும் எளிய பொத்தான்கள்" : "Voice input and quick-reply chips"}
              </div>
            </div>
            <div className="ap-card p-4 flex items-start gap-3">
              <WifiOff className="w-5 h-5 text-[#0B5D6B] shrink-0 mt-0.5" aria-hidden="true" />
              <div className="text-sm font-semibold text-slate-800">
                {isTa
                  ? "மெதுவான இணையம் / ஆஃப்லைன் அவசர சேமிப்பு"
                  : "Works on poor internet & offline SOS"}
              </div>
            </div>
            <div className="ap-card p-4 flex items-start gap-3">
              <LockOpen className="w-5 h-5 text-[#0B5D6B] shrink-0 mt-0.5" aria-hidden="true" />
              <div className="text-sm font-semibold text-slate-800">
                {isTa ? "நோயாளிகளுக்கு உள்நுழைவு தேவையில்லை" : "No login needed for patients"}
              </div>
            </div>
          </div>
        </section>

        {/* Truthful trust & safety */}
        <section
          aria-labelledby="landing-trust-heading"
          className="ap-card p-6 border-2 border-[#99CDD6] bg-[#E6F3F5]/40 space-y-3"
          data-testid="landing-trust-section"
        >
          <div className="flex items-center gap-2 text-[#0B5D6B]">
            <ShieldCheck className="w-6 h-6 shrink-0" aria-hidden="true" />
            <h2 id="landing-trust-heading" className="text-xl font-extrabold text-slate-900">
              {isTa ? "நம்பகத்தன்மை மற்றும் பாதுகாப்பு" : "Trust and safety"}
            </h2>
          </div>
          <p className="text-sm text-slate-800 leading-relaxed">
            {isTa
              ? "ஆரோக்கியப்பாதை ஒரு ஆராய்ச்சி வழிகாட்டி முன்மாதிரி மட்டுமே; இது மருத்துவ சாதனம் அல்ல மற்றும் நோய் கண்டறியாது."
              : "ArogyaPath is a decision-support research prototype only. It is not a medical device and does not diagnose conditions or prescribe medicines."}
          </p>
          <div className="flex items-start gap-2 text-sm font-bold text-[#084752]">
            {hasApprovedReviewers ? (
              <CheckCircle2 className="w-5 h-5 text-emerald-700 shrink-0 mt-0.5" aria-hidden="true" />
            ) : (
              <ClipboardList className="w-5 h-5 text-[#0B5D6B] shrink-0 mt-0.5" aria-hidden="true" />
            )}
            <span>
              {hasApprovedReviewers
                ? isTa
                  ? `${trustSummary?.approved_rule_count ?? 0} / ${trustSummary?.total_rule_count ?? 0} விதிகள் மருத்துவர் ஒப்புதல் பெற்றவை (${reviewerText})`
                  : `${trustSummary?.approved_rule_count ?? 0} of ${trustSummary?.total_rule_count ?? 0} rules clinician-approved (${reviewerText})`
                : isTa
                  ? "மருத்துவ விதி ஆய்வு நடைபெற்று வருகிறது (Clinical review in progress)"
                  : "Clinical review in progress"}
            </span>
          </div>
        </section>
      </main>

      <footer className="border-t border-slate-200 bg-white px-4 py-6 text-xs text-slate-600">
        <div className="max-w-5xl mx-auto flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <p>
            {isTa
              ? "ஆராய்ச்சி முன்மாதிரி மட்டுமே — அவசர நிலையில் எப்போதும் 108-ஐ அழைக்கவும்."
              : "Research prototype only — in any emergency, always call 108."}
          </p>
          <div className="flex flex-wrap items-center gap-4 font-semibold">
            <span>Map data © OpenStreetMap contributors</span>
            <button
              type="button"
              onClick={() => setShowPrivacy((p) => !p)}
              className="underline text-[#0B5D6B]"
            >
              {isTa ? "தனியுரிமை" : "Privacy"}
            </button>
          </div>
        </div>
        {showPrivacy ? (
          <div className="max-w-5xl mx-auto mt-3 p-3 rounded-xl bg-slate-50 border border-slate-200 text-slate-700">
            {isTa
              ? "நோயாளிகள் உள்நுழைவு இன்றி பயன்படுத்தலாம்; மருத்துவ மற்றும் தனிப்பட்ட தகவல்கள் சேமிக்கப்படுவதில்லை."
              : "Patients can use symptom check, emergency mode, hospital search, and schemes without signing in. No real patient identity is stored for anonymous triage."}
          </div>
        ) : null}
      </footer>
    </div>
  );
}
