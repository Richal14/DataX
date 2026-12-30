/** The X: one solid stroke (the trusted record) crossing a broken line between two points (the raw data). */
export function LogoMark({ size = 28 }) {
  return (
    <svg width={size} height={size} viewBox="0 0 32 32" aria-hidden="true" className="logo-mark">
      <rect x="0.5" y="0.5" width="31" height="31" rx="7" fill="#0f2233" stroke="rgb(52 211 153 / 35%)" />
      <path d="M8 24 24 8" stroke="#10b981" strokeWidth="4" strokeLinecap="round" />
      <path d="m8 8 5 5m6 6 5 5" stroke="#22d3ee" strokeWidth="1.6" strokeLinecap="round" opacity="0.6" />
      <g fill="#22d3ee"><circle cx="8" cy="8" r="2.7" /><circle cx="24" cy="24" r="2.7" /></g>
    </svg>
  );
}

export default function Logo({ size = 28, mark }) {
  return (
    <span className="logo">
      <LogoMark size={size} />
      {!mark && <span style={{ fontSize: size * 0.7 }}>Data<b>X</b></span>}
    </span>
  );
}
