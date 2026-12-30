import type { ButtonHTMLAttributes, ReactNode } from "react";

export type ButtonVariant = "primary" | "secondary" | "emergency" | "ghost" | "subtle";
export type ButtonSize = "lg" | "md" | "sm";

interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: ButtonVariant;
  size?: ButtonSize;
  fullWidth?: boolean;
  children: ReactNode;
}

const VARIANT_CLASSES: Record<ButtonVariant, string> = {
  primary: "bg-[#0B5D6B] hover:bg-[#084752] text-white border border-transparent shadow-sm",
  secondary: "bg-white hover:bg-slate-50 text-[#0B5D6B] border-2 border-[#0B5D6B]",
  emergency: "bg-[#B91C1C] hover:bg-[#991B1B] text-white border border-transparent shadow-sm",
  subtle: "bg-slate-100 hover:bg-slate-200 text-slate-900 border border-slate-300",
  ghost: "bg-transparent hover:bg-slate-100 text-slate-700 border border-transparent",
};

const SIZE_CLASSES: Record<ButtonSize, string> = {
  lg: "min-h-[56px] px-5 text-base font-extrabold rounded-xl",
  md: "min-h-[48px] px-4 text-sm font-bold rounded-xl",
  sm: "min-h-[40px] px-3 text-xs font-bold rounded-lg",
};

export function Button({
  variant = "primary",
  size = "md",
  fullWidth = false,
  className = "",
  type = "button",
  children,
  ...rest
}: ButtonProps) {
  return (
    <button
      type={type}
      className={`inline-flex items-center justify-center gap-2 ap-motion focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#0284C7] focus-visible:ring-offset-2 disabled:opacity-50 disabled:pointer-events-none ${VARIANT_CLASSES[variant]} ${SIZE_CLASSES[size]} ${fullWidth ? "w-full" : ""} ${className}`}
      {...rest}
    >
      {children}
    </button>
  );
}
