interface LogoProps {
  size?: number;
  showWord?: boolean;
}

/** Blue paper plane with a short dotted loop. The loop stays inside the logo; nothing runs across the page. */
export function LogoMark({ size = 36 }: { size?: number }) {
  return (
    <svg width={size * 2.55} height={size} viewBox="0 0 102 40" fill="none" aria-hidden="true">
      <path d="M2 24.2 37 4.5 29 35.5 20.5 26.8 2 24.2Z" fill="#253cff" />
      <path d="M37 4.5 20.5 26.8 19 34.6" fill="#162abb" />
      <path d="M37 4.5 20.5 26.8 2 24.2" stroke="#fff" strokeWidth="1.5" strokeLinejoin="round" opacity="0.9" />
      <path
        d="M31 33c6 3 12 3 18-1 6-4 8-10 14-12 6-2 11 2 8 7-3 4-9 0-8-5 1-4 6-6 11-5 4 1 7 4 9 7"
        stroke="#253cff"
        strokeWidth="1.8"
        strokeLinecap="round"
        strokeDasharray="0.5 4.2"
      />
    </svg>
  );
}

export function Logo({ size = 36, showWord = true }: LogoProps) {
  return (
    <span className="logo">
      <LogoMark size={size} />
      {showWord && <span className="logo-word">TripQuest</span>}
    </span>
  );
}
