import type { ButtonHTMLAttributes, ReactNode } from "react";

export type BadgeTone = "neutral" | "teal" | "success" | "warning" | "danger" | "info";

const TONE_CLASSES: Record<BadgeTone, string> = {
  neutral: "bg-slate-100 text-slate-800 border-slate-300",
  teal: "bg-[#E6F3F5] text-[#084752] border-[#99CDD6]",
  success: "bg-emerald-50 text-emerald-900 border-emerald-400",
  warning: "bg-amber-50 text-amber-950 border-amber-400",
  danger: "bg-[#FEF2F2] text-[#7F1D1D] border-[#FCA5A5]",
  info: "bg-blue-50 text-blue-900 border-blue-300",
};

export function Badge({
  tone = "neutral",
  className = "",
  children,
}: {
  tone?: BadgeTone;
  className?: string;
  children: ReactNode;
}) {
  return (
    <span
      className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-bold border ${TONE_CLASSES[tone]} ${className}`}
    >
      {children}
    </span>
  );
}

export function Chip({
  active = false,
  className = "",
  children,
  ...rest
}: ButtonHTMLAttributes<HTMLButtonElement> & { active?: boolean; children: ReactNode }) {
  return (
    <button
      type="button"
      className={`min-h-[40px] px-3.5 py-1.5 rounded-full text-xs font-bold border ap-motion focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#0284C7] ${
        active
          ? "bg-[#0B5D6B] text-white border-[#0B5D6B]"
          : "bg-white hover:bg-slate-50 text-slate-800 border-slate-300"
      } ${className}`}
      {...rest}
    >
      {children}
    </button>
  );
}
