import type { InputHTMLAttributes, SelectHTMLAttributes, TextareaHTMLAttributes } from "react";

const FIELD_BASE =
  "w-full min-h-[48px] px-3.5 rounded-xl border border-slate-300 bg-white text-slate-900 font-medium text-sm focus:outline-none focus:ring-2 focus:ring-[#0284C7] focus:border-[#0284C7] disabled:bg-slate-100";

interface FieldWrapperProps {
  label?: string;
  htmlFor?: string;
  error?: string | null;
}

export function Input({
  label,
  id,
  error,
  className = "",
  ...rest
}: InputHTMLAttributes<HTMLInputElement> & FieldWrapperProps) {
  return (
    <div className="space-y-1.5">
      {label ? (
        <label htmlFor={id} className="block text-sm font-bold text-slate-800">
          {label}
        </label>
      ) : null}
      <input id={id} className={`${FIELD_BASE} ${className}`} {...rest} />
      {error ? <p className="text-xs font-semibold text-[#B91C1C]">{error}</p> : null}
    </div>
  );
}

export function Select({
  label,
  id,
  error,
  className = "",
  children,
  ...rest
}: SelectHTMLAttributes<HTMLSelectElement> & FieldWrapperProps) {
  return (
    <div className="space-y-1.5">
      {label ? (
        <label htmlFor={id} className="block text-sm font-bold text-slate-800">
          {label}
        </label>
      ) : null}
      <select id={id} className={`${FIELD_BASE} ${className}`} {...rest}>
        {children}
      </select>
      {error ? <p className="text-xs font-semibold text-[#B91C1C]">{error}</p> : null}
    </div>
  );
}

export function Textarea({
  label,
  id,
  error,
  className = "",
  ...rest
}: TextareaHTMLAttributes<HTMLTextAreaElement> & FieldWrapperProps) {
  return (
    <div className="space-y-1.5">
      {label ? (
        <label htmlFor={id} className="block text-sm font-bold text-slate-800">
          {label}
        </label>
      ) : null}
      <textarea
        id={id}
        className={`w-full p-3.5 rounded-xl border border-slate-300 bg-white text-slate-900 font-medium text-sm focus:outline-none focus:ring-2 focus:ring-[#0284C7] focus:border-[#0284C7] ${className}`}
        {...rest}
      />
      {error ? <p className="text-xs font-semibold text-[#B91C1C]">{error}</p> : null}
    </div>
  );
}
