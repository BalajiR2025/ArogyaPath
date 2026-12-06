import { ArrowRight, ShieldCheck, Stethoscope, Users } from "lucide-react";
import { useTranslation } from "react-i18next";

interface SignInPageProps {
  onOpenAsha: () => void;
  onOpenAdmin: () => void;
}

export function SignInPage({ onOpenAsha, onOpenAdmin }: SignInPageProps) {
  const { t } = useTranslation();

  return (
    <div className="space-y-6 max-w-3xl mx-auto" data-testid="signin-page">
      <div className="ap-card p-6 space-y-2">
        <div className="flex items-center gap-2.5 text-[#0B5D6B]">
          <ShieldCheck className="w-6 h-6" aria-hidden="true" />
          <h1 className="text-2xl font-extrabold text-slate-900">{t("signin.heading")}</h1>
        </div>
        <p className="text-sm text-slate-600 leading-relaxed">{t("signin.subtitle")}</p>
      </div>

      <div className="grid gap-4 md:grid-cols-2">
        <div className="ap-card p-6 flex flex-col justify-between gap-5">
          <div className="space-y-2.5">
            <span className="w-12 h-12 rounded-xl bg-[#E6F3F5] text-[#0B5D6B] flex items-center justify-center">
              <Users className="w-6 h-6" aria-hidden="true" />
            </span>
            <h2 className="text-xl font-extrabold text-slate-900">
              {t("signin.ashaCardTitle")}
            </h2>
            <p className="text-sm text-slate-600 leading-relaxed">
              {t("signin.ashaCardDesc")}
            </p>
          </div>
          <button
            type="button"
            onClick={onOpenAsha}
            data-testid="signin-asha-btn"
            className="w-full min-h-[56px] px-4 rounded-xl bg-[#0B5D6B] hover:bg-[#084752] text-white font-bold text-base flex items-center justify-center gap-2 ap-motion"
          >
            <span>{t("signin.ashaBtn")}</span>
            <ArrowRight className="w-4 h-4" aria-hidden="true" />
          </button>
        </div>

        <div className="ap-card p-6 flex flex-col justify-between gap-5">
          <div className="space-y-2.5">
            <span className="w-12 h-12 rounded-xl bg-[#E6F3F5] text-[#0B5D6B] flex items-center justify-center">
              <Stethoscope className="w-6 h-6" aria-hidden="true" />
            </span>
            <h2 className="text-xl font-extrabold text-slate-900">
              {t("signin.adminCardTitle")}
            </h2>
            <p className="text-sm text-slate-600 leading-relaxed">
              {t("signin.adminCardDesc")}
            </p>
          </div>
          <button
            type="button"
            onClick={onOpenAdmin}
            data-testid="signin-admin-btn"
            className="w-full min-h-[56px] px-4 rounded-xl bg-slate-900 hover:bg-slate-800 text-white font-bold text-base flex items-center justify-center gap-2 ap-motion"
          >
            <span>{t("signin.adminBtn")}</span>
            <ArrowRight className="w-4 h-4" aria-hidden="true" />
          </button>
        </div>
      </div>
    </div>
  );
}
