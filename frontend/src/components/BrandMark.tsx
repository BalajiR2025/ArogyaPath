interface BrandMarkProps {
  className?: string;
}

/** Original ArogyaPath geometric pathway-cross emblem in clinical teal. */
export function BrandMark({ className = "w-9 h-9" }: BrandMarkProps) {
  return (
    <svg
      viewBox="0 0 40 40"
      fill="none"
      aria-hidden="true"
      className={className}
    >
      <rect width="40" height="40" rx="12" fill="#0B5D6B" />
      <path
        d="M9 26.5C13.5 26.5 15 15 20 15C25 15 26.5 24 31 24"
        stroke="#99CDD6"
        strokeWidth="2.5"
        strokeLinecap="round"
      />
      <path
        d="M20 9.5V30.5M12.5 20H27.5"
        stroke="#FFFFFF"
        strokeWidth="3.2"
        strokeLinecap="round"
      />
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
      <path d="M52 74H68L77 58L89 92L99 70L108 74H128" stroke="#0B5D6B" strokeWidth="3.2" strokeLinecap="round" strokeLinejoin="round" />
      <circle cx="176" cy="96" r="26" fill="#0B5D6B" />
      <path d="M176 84V108M164 96H188" stroke="#FFFFFF" strokeWidth="4" strokeLinecap="round" />
      <rect x="42" y="102" width="56" height="8" rx="4" fill="#CBE7EC" />
    </svg>
  );
}

/** Gentle empty-state illustration for hospital search and case history. */
export function EmptyCareIllustration({ className = "w-24 h-24" }: BrandMarkProps) {
  return (
    <svg viewBox="0 0 96 96" fill="none" aria-hidden="true" className={className}>
      <circle cx="48" cy="48" r="44" fill="#E6F3F5" />
      <rect x="26" y="28" width="44" height="40" rx="10" fill="#FFFFFF" stroke="#99CDD6" strokeWidth="2.5" />
      <path d="M48 39V57M39 48H57" stroke="#0B5D6B" strokeWidth="3.5" strokeLinecap="round" />
    </svg>
  );
}
