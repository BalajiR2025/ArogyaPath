import { CheckCircle2, Info, X } from "lucide-react";

export function Toast({
  message,
  tone = "info",
  onDismiss,
}: {
  message: string | null;
  tone?: "info" | "success" | "danger";
  onDismiss?: () => void;
}) {
  if (!message) return null;
  const styles =
    tone === "success"
      ? "bg-emerald-900 text-white border-emerald-700"
      : tone === "danger"
        ? "bg-[#991B1B] text-white border-[#B91C1C]"
        : "bg-slate-900 text-white border-slate-700";

  return (
    <div
      role="status"
      aria-live="polite"
      className={`fixed bottom-20 sm:bottom-6 right-4 z-50 max-w-sm px-4 py-3 rounded-xl border shadow-lg flex items-center gap-2.5 text-sm font-semibold ${styles}`}
    >
      {tone === "success" ? (
        <CheckCircle2 className="w-4 h-4 shrink-0" aria-hidden="true" />
      ) : (
        <Info className="w-4 h-4 shrink-0" aria-hidden="true" />
      )}
      <span className="flex-1">{message}</span>
      {onDismiss ? (
        <button type="button" onClick={onDismiss} aria-label="Dismiss" className="p-1 opacity-80 hover:opacity-100">
          <X className="w-4 h-4" aria-hidden="true" />
        </button>
      ) : null}
    </div>
  );
}
