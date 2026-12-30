import { X } from "lucide-react";
import { useEffect, type ReactNode } from "react";

export function Modal({
  open,
  onClose,
  title,
  children,
  drawerOnMobile = false,
}: {
  open: boolean;
  onClose: () => void;
  title: string;
  children: ReactNode;
  drawerOnMobile?: boolean;
}) {
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  if (!open) return null;

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label={title}
      className={`fixed inset-0 z-50 flex ${
        drawerOnMobile ? "items-end sm:items-center" : "items-center"
      } justify-center bg-slate-900/50 p-0 sm:p-4`}
    >
      <div
        className={`w-full max-w-lg bg-white border border-slate-200 shadow-xl p-5 space-y-4 max-h-[85vh] overflow-y-auto ${
          drawerOnMobile ? "rounded-t-2xl sm:rounded-2xl" : "rounded-2xl mx-4"
        }`}
      >
        <div className="flex items-center justify-between gap-3 border-b border-slate-100 pb-3">
          <h2 className="text-lg font-extrabold text-slate-900">{title}</h2>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close"
            className="min-h-[44px] min-w-[44px] rounded-xl border border-slate-200 hover:bg-slate-100 flex items-center justify-center text-slate-700"
          >
            <X className="w-5 h-5" aria-hidden="true" />
          </button>
        </div>
        {children}
      </div>
    </div>
  );
}
