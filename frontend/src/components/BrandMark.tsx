interface BrandMarkProps {
  className?: string;
  variant?: "default" | "mono" | "reversed";
}

/** Original ArogyaPath "Pulse Path" logo mark (no red cross / protected emblems). */
export function BrandMark({ className = "w-9 h-9", variant = "default" }: BrandMarkProps) {
  const stroke = variant === "mono" ? "#0F172A" : variant === "reversed" ? "#FFFFFF" : "#0B5D6B";
  const accent = variant === "mono" ? "#0F172A" : variant === "reversed" ? "#34D399" : "#10B981";
  return (
    <svg
      viewBox="0 0 64 64"
      fill="none"
      aria-hidden="true"
      data-testid="brand-mark-svg"
      className={className}
    >
      <rect x="6" y="6" width="52" height="52" rx="14" stroke={stroke} strokeWidth="4.5" />
      <path
        d="M12 42 C18 42, 20 34, 24 34 L28 20 L34 45 L39 27 L43 34 C46 34, 48 26, 52 24"
        stroke={stroke}
        strokeWidth="4.5"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
      <circle cx="52" cy="24" r="4" fill={accent} />
    </svg>
  );
}

/** Calm geometric care-navigation illustration for Home hero (zero stock imagery). */
export function HeroCareIllustration({ className = "w-full max-w-[220px] h-auto" }: BrandMarkProps) {
  return (
    <svg viewBox="0 0 240 160" fill="none" aria-hidden="true" className={className}>
      <rect x="8" y="12" width="224" height="136" rx="20" fill="#E6F3F5" />
      <circle cx="184" cy="46" r="24" fill="#CBE7EC" />
      <rect x="28" y="34" width="124" height="86" rx="14" fill="#FFFFFF" stroke="#99CDD6" strokeWidth="2" />
      <path
        d="M44 82 C54 82, 58 70, 66 70 L74 52 L84 96 L94 64 L102 76 C110 76, 118 64, 130 60"
        stroke="#0B5D6B"
        strokeWidth="3.5"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
      <circle cx="130" cy="60" r="5" fill="#10B981" />
      <rect x="150" y="70" width="52" height="52" rx="14" fill="#0B5D6B" />
      <path
        d="M158 102 C163 102, 165 96, 168 96 L172 84 L177 107 L181 90 L185 96 C188 96, 190 90, 194 88"
        stroke="#FFFFFF"
        strokeWidth="3.2"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
      <circle cx="194" cy="88" r="3.5" fill="#34D399" />
      <rect x="42" y="104" width="56" height="6" rx="3" fill="#CBE7EC" />
    </svg>
  );
}

/** Gentle empty-state illustration for hospital search and case history. */
export function EmptyCareIllustration({ className = "w-24 h-24" }: BrandMarkProps) {
  return (
    <svg viewBox="0 0 96 96" fill="none" aria-hidden="true" className={className}>
      <circle cx="48" cy="48" r="44" fill="#E6F3F5" />
      <rect x="26" y="26" width="44" height="44" rx="12" fill="#FFFFFF" stroke="#0B5D6B" strokeWidth="3.5" />
      <path
        d="M32 54 C36 54, 38 48, 41 48 L45 38 L50 58 L54 44 L57 48 C60 48, 62 43, 65 41"
        stroke="#0B5D6B"
        strokeWidth="3.2"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
      <circle cx="65" cy="41" r="3.5" fill="#10B981" />
    </svg>
  );
}
