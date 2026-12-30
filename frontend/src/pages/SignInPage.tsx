import { ArrowRight, ShieldCheck, Stethoscope, Users } from "lucide-react";
import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { BrandMark } from "../components/BrandMark";
import { getAuthConfig, loginStaffUser, loginWithGoogle } from "../services/api";
import { saveStaffAuth, type StaffStoredAuth } from "../services/offlineCache";
import type { AuthConfigResponse } from "../types/api";

declare global {
  interface Window {
    google?: {
      accounts: {
        id: {
          initialize: (cfg: { client_id: string; callback: (res: { credential?: string }) => void }) => void;
          renderButton: (el: HTMLElement, opts: Record<string, unknown>) => void;
        };
      };
    };
  }
}

interface SignInPageProps {
  onOpenAsha: () => void;
  onOpenClinician: () => void;
  onOpenAdmin: () => void;
  onAuthenticated: (auth: StaffStoredAuth) => void;
}

export function SignInPage({
  onOpenAsha,
  onOpenClinician,
  onOpenAdmin,
  onAuthenticated,
}: SignInPageProps) {
  const { t } = useTranslation();
  const [config, setConfig] = useState<AuthConfigResponse>({
    password_login_enabled: true,
    google_client_id: null,
  });
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [noRoleMsg, setNoRoleMsg] = useState<string | null>(null);

  useEffect(() => {
    getAuthConfig()
      .then(setConfig)
      .catch(() => null);
  }, []);

  useEffect(() => {
    if (!config.google_client_id) return;
    const container = document.getElementById("google-signin-btn");
    if (!container || !window.google?.accounts?.id) return;
    window.google.accounts.id.initialize({
      client_id: config.google_client_id,
      callback: (resp) => {
        if (!resp.credential) return;
        setError(null);
        setNoRoleMsg(null);
        loginWithGoogle(resp.credential)
          .then((res) => {
            const stored: StaffStoredAuth = {
              token: res.access_token,
              userId: res.user_id,
              username: res.username,
              email: res.email,
              role: res.role as StaffStoredAuth["role"],
              displayLabel: res.display_label,
              council: res.council,
              registrationNumber: res.registration_number,
              verifiedByAdmin: res.verified_by_admin,
            };
            saveStaffAuth(stored);
            if (stored.role === "patient") {
              setNoRoleMsg("Ask your administrator to add your email for staff dashboard access.");
              return;
            }
            onAuthenticated(stored);
          })
          .catch(() => setError("Google sign-in failed or account is disabled."));
      },
    });
    window.google.accounts.id.renderButton(container, { theme: "outline", size: "large" });
  }, [config.google_client_id, onAuthenticated]);

  async function handlePasswordLogin(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setNoRoleMsg(null);
    try {
      const res = await loginStaffUser(username.trim(), password);
      const stored: StaffStoredAuth = {
        token: res.access_token,
        userId: res.user_id,
        username: res.username,
        email: res.email,
        role: res.role as StaffStoredAuth["role"],
        displayLabel: res.display_label,
        council: res.council,
        registrationNumber: res.registration_number,
        verifiedByAdmin: res.verified_by_admin,
      };
      saveStaffAuth(stored);
      if (stored.role === "patient") {
        setNoRoleMsg("Ask your administrator to add your email for staff dashboard access.");
        return;
      }
      onAuthenticated(stored);
    } catch {
      setError("Invalid credentials or password login is disabled.");
    }
  }

  return (
    <div className="space-y-6 max-w-3xl mx-auto" data-testid="signin-page">
      <div className="ap-card p-6 space-y-2">
        <div className="flex items-center gap-2.5 text-[#0B5D6B]">
          <BrandMark className="w-8 h-8 shrink-0" />
          <ShieldCheck className="w-6 h-6" aria-hidden="true" />
          <h1 className="text-2xl font-extrabold text-slate-900">{t("signin.heading")}</h1>
        </div>
        <p className="text-sm text-slate-600 leading-relaxed">{t("signin.subtitle")}</p>
      </div>

      {noRoleMsg ? (
        <div
          role="status"
          data-testid="no-staff-role-banner"
          className="p-4 rounded-xl bg-amber-50 border border-amber-400 text-amber-950 font-semibold text-sm"
        >
          {noRoleMsg}
        </div>
      ) : null}

      {error ? (
        <div role="alert" className="p-4 rounded-xl bg-red-50 border border-red-400 text-red-950 font-semibold text-sm">
          {error}
        </div>
      ) : null}

      <div className="ap-card p-6 space-y-4">
        <h2 className="text-lg font-extrabold text-slate-900">Staff Sign In</h2>
        {config.google_client_id ? (
          <div id="google-signin-btn" className="min-h-[44px]" />
        ) : (
          <p className="text-xs text-slate-600">
            Google sign-in is disabled until GOOGLE_CLIENT_ID is configured.
          </p>
        )}

        {config.password_login_enabled ? (
          <form onSubmit={handlePasswordLogin} className="space-y-3 pt-2 border-t border-slate-200">
            <div className="grid gap-3 sm:grid-cols-2">
              <input
                aria-label="Staff username or email"
                type="text"
                placeholder="Username or email"
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                className="min-h-[48px] px-3 rounded-xl border border-slate-300 text-sm"
                required
              />
              <input
                aria-label="Staff password"
                type="password"
                placeholder="Password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                className="min-h-[48px] px-3 rounded-xl border border-slate-300 text-sm"
                required
              />
            </div>
            <button
              type="submit"
              data-testid="signin-password-btn"
              className="w-full min-h-[48px] px-4 rounded-xl bg-[#0B5D6B] hover:bg-[#084752] text-white font-bold text-sm"
            >
              Sign in (Dev Password Mode)
            </button>
          </form>
        ) : null}
      </div>

      <div className="grid gap-4 md:grid-cols-3">
        <button
          type="button"
          onClick={onOpenAsha}
          data-testid="signin-asha-btn"
          className="ap-card p-5 text-left hover:border-[#0B5D6B] flex flex-col gap-3"
        >
          <span className="w-10 h-10 rounded-xl bg-[#E6F3F5] text-[#0B5D6B] flex items-center justify-center">
            <Users className="w-5 h-5" aria-hidden="true" />
          </span>
          <span className="font-extrabold text-slate-900">{t("signin.ashaCardTitle")}</span>
          <span className="text-xs font-bold text-[#0B5D6B] flex items-center gap-1">
            {t("signin.ashaBtn")} <ArrowRight className="w-3.5 h-3.5" aria-hidden="true" />
          </span>
        </button>

        <button
          type="button"
          onClick={onOpenClinician}
          data-testid="signin-clinician-btn"
          className="ap-card p-5 text-left hover:border-[#0B5D6B] flex flex-col gap-3"
        >
          <span className="w-10 h-10 rounded-xl bg-[#E6F3F5] text-[#0B5D6B] flex items-center justify-center">
            <Stethoscope className="w-5 h-5" aria-hidden="true" />
          </span>
          <span className="font-extrabold text-slate-900">Doctor Dashboard</span>
          <span className="text-xs font-bold text-[#0B5D6B] flex items-center gap-1">
            Open /clinician <ArrowRight className="w-3.5 h-3.5" aria-hidden="true" />
          </span>
        </button>

        <button
          type="button"
          onClick={onOpenAdmin}
          data-testid="signin-admin-btn"
          className="ap-card p-5 text-left hover:border-[#0B5D6B] flex flex-col gap-3"
        >
          <span className="w-10 h-10 rounded-xl bg-[#E6F3F5] text-[#0B5D6B] flex items-center justify-center">
            <ShieldCheck className="w-5 h-5" aria-hidden="true" />
          </span>
          <span className="font-extrabold text-slate-900">{t("signin.adminCardTitle")}</span>
          <span className="text-xs font-bold text-[#0B5D6B] flex items-center gap-1">
            {t("signin.adminBtn")} <ArrowRight className="w-3.5 h-3.5" aria-hidden="true" />
          </span>
        </button>
      </div>
    </div>
  );
}
