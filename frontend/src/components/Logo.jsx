import { useRef, useState } from "react";

/** The X: one solid stroke (the trusted record) crossing a broken line between two points (the raw data). */
export function LogoMark({ size = 28, play = false }) {
  return (
    <svg width={size} height={size} viewBox="0 0 32 32" aria-hidden="true" className={`logo-mark ${play ? "play" : ""}`}>
      <rect x="0.5" y="0.5" width="31" height="31" rx="7" fill="#0f2233" stroke="rgb(52 211 153 / 35%)" />
      <path className="logo-line" d="M8 24 24 8" pathLength="1" stroke="#10b981" strokeWidth="4" strokeLinecap="round" />
      <path className="logo-gap" d="m8 8 5 5m6 6 5 5" stroke="#22d3ee" strokeWidth="1.6" strokeLinecap="round" opacity="0.6" />
      <g fill="#22d3ee"><circle className="logo-from" cx="8" cy="8" r="2.7" /><circle className="logo-to" cx="24" cy="24" r="2.7" /></g>
    </svg>
  );
}

/** Pointing at the logo or pressing it plays its animation: the points meet, and the solid stroke is drawn again. */
export default function Logo({ size = 28, mark }) {
  const [plays, setPlays] = useState(0);
  const last = useRef(-Infinity);
  const play = (wait) => () => {
    const now = performance.now();
    if (now - last.current < wait) return; // a touch arrives as both "enter" and "down"
    last.current = now;
    setPlays((n) => n + 1);
  };
  return (
    <span className="logo" onPointerEnter={play(1100)} onPointerDown={play(150)}>
      <LogoMark key={`mark${plays}`} size={size} play={plays > 0} />
      {!mark && (
        <span key={`name${plays}`} className={`logo-name ${plays ? "play" : ""}`} style={{ fontSize: size * 0.7 }} aria-label="DataX" role="img">
          {[..."Data"].map((letter, i) => <span key={i} style={{ "--i": i }}>{letter}</span>)}<b style={{ "--i": 4 }}>X</b>
        </span>
      )}
    </span>
  );
}
