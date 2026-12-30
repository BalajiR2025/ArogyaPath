import type { HTMLAttributes, ReactNode } from "react";

interface CardProps extends HTMLAttributes<HTMLDivElement> {
  elevated?: boolean;
  children: ReactNode;
}

export function Card({ elevated = false, className = "", children, ...rest }: CardProps) {
  return (
    <div
      className={`bg-white rounded-2xl border border-[#E2E8F0] ${elevated ? "shadow-md" : "shadow-[0_1px_3px_rgba(15,23,42,0.06),0_8px_24px_-6px_rgba(11,93,107,0.08)]"} ${className}`}
      {...rest}
    >
      {children}
    </div>
  );
}
