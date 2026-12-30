import { animate } from "motion/react";
import { useEffect, useId, useLayoutEffect, useRef } from "react";
import { Link } from "react-router-dom";
import { num, score } from "../services/format.js";

const still = () => document.hidden || matchMedia("(prefers-reduced-motion: reduce)").matches;

/** A number that counts up once. The true value is always in the markup and is what assistive technology reads. */
export function Count({ value, format = num }) {
  const ref = useRef(null);
  const show = useRef(format);
  useEffect(() => { show.current = format; });
  useLayoutEffect(() => {
    const node = ref.current;
    if (typeof value !== "number" || value === 0 || still()) return undefined;
    const settle = () => { node.textContent = show.current(value); };
    const run = animate(0, value, { duration: 0.8, ease: [0.22, 1, 0.36, 1], onUpdate: (v) => { node.textContent = show.current(Number.isInteger(value) ? Math.round(v) : v); }, onComplete: settle });
    const guard = setTimeout(settle, 1200); // in case the tab is hidden midway
    return () => { run.stop(); clearTimeout(guard); settle(); };
  }, [value]);
  return <><span ref={ref} aria-hidden="true">{format(value)}</span><span className="visually-hidden">{format(value)}</span></>;
}

/** 0-100 as a ring. One hue on purpose: DataX does not claim where "good" begins. */
export function Ring({ value, size = 76, width = 7, label, caption }) {
  const id = useId();
  const radius = (size - width) / 2;
  const round = 2 * Math.PI * radius;
  const arc = useRef(null);
  useEffect(() => {
    if (still()) return undefined;
    const run = arc.current.animate([{ strokeDashoffset: round }, { strokeDashoffset: round * (1 - (value ?? 0) / 100) }], { duration: 900, easing: "cubic-bezier(0.22,1,0.36,1)" });
    return () => run.cancel();
  }, [value, round]);
  return (
    <div className="ring" role="img" aria-label={`${label} ${score(value)} of 100`}>
      <svg width={size} height={size} aria-hidden="true">
        <defs><linearGradient id={id} x1="0" y1="0" x2="1" y2="1"><stop stopColor="var(--cyan)" /><stop offset="0.6" stopColor="var(--series-1)" /></linearGradient></defs>
        <circle cx={size / 2} cy={size / 2} r={radius} fill="none" stroke="var(--hover)" strokeWidth={width} />
        <circle ref={arc} cx={size / 2} cy={size / 2} r={radius} fill="none" stroke={`url(#${id})`} strokeWidth={width} strokeLinecap="round"
          strokeDasharray={round} strokeDashoffset={round * (1 - (value ?? 0) / 100)} />
      </svg>
      <div aria-hidden="true"><strong style={{ fontSize: size * (size > 100 ? 0.25 : 0.24) }}>{score(value)}</strong>{caption && <span>{caption}</span>}</div>
    </div>
  );
}

/** Tiny line of real earlier values. Draws nothing with fewer than two points. */
export function Spark({ values, label }) {
  const id = useId();
  const points = values.filter((v) => typeof v === "number");
  if (points.length < 2) return null;
  const low = Math.min(...points), span = Math.max(...points) - low;
  const xy = points.map((v, i) => [(100 * i) / (points.length - 1), span ? 26 - (22 * (v - low)) / span : 15]);
  const line = xy.map(([x, y], i) => `${i ? "L" : "M"}${x} ${y}`).join("");
  return (
    <div className="spark" role="img" aria-label={`${label}: ${points.map((v) => num(v)).join(", ")}`} title={`${label}: ${points.map((v) => num(v)).join(" → ")}`}>
      <svg viewBox="0 0 100 30" preserveAspectRatio="none" aria-hidden="true">
        <defs><linearGradient id={id} x1="0" y1="0" x2="0" y2="1"><stop stopColor="var(--series-1)" stopOpacity="0.35" /><stop offset="1" stopColor="var(--series-1)" stopOpacity="0" /></linearGradient></defs>
        <path d={`${line}L100 30L0 30Z`} fill={`url(#${id})`} />
        <path d={line} fill="none" stroke="var(--series-1)" strokeWidth="2" vectorEffect="non-scaling-stroke" strokeLinejoin="round" />
      </svg>
    </div>
  );
}

export function Metric({ icon: Icon, label, value, format, unit, note, trend, to }) {
  const Box = to ? Link : "div";
  return (
    <Box className="metric" {...(to && { to })}>
      <header><span>{label}</span><Icon size={17} /></header>
      <strong>{value === null || value === undefined ? "–" : <Count value={value} format={format} />}{unit && value !== null && value !== undefined && <small>{unit}</small>}</strong>
      {note && <p>{note}</p>}
      {trend && <Spark {...trend} />}
    </Box>
  );
}

const PARTS = ["completeness", "validity", "consistency"];
/** Column by dimension. Shade grows with the share of values that fall short; every cell also prints its figure. */
export function Heatmap({ columns, limit = 14 }) {
  const rows = [...columns].sort((a, b) => a.score - b.score);
  const cell = (value) => {
    const lost = 1 - value;
    return lost > 0 ? { background: `rgb(var(--heat) / ${Math.round(14 + 61 * Math.min(1, Math.sqrt(lost)))}%)` } : { background: "var(--brand-soft)" };
  };
  return (
    <>
      <div className="heat" role="table" aria-label="Column quality by dimension">
        <div className="heat-head" role="row"><span role="columnheader" style={{ textAlign: "left" }}>Column</span>{PARTS.map((p) => <span key={p} role="columnheader">{p[0].toUpperCase() + p.slice(1)}</span>)}</div>
        {rows.slice(0, limit).map((c) => (
          <div key={c.column} role="row"><code role="rowheader" title={c.column}>{c.column}</code>
            {PARTS.map((p) => <i key={p} role="cell" style={cell(c[p])} title={`${c.column}, ${p}: ${(100 * c[p]).toFixed(2)}%`}>{c[p] === 1 ? "100" : (Math.floor(1000 * c[p]) / 10).toFixed(1)}</i>)}</div>
        ))}
      </div>
      <div className="heat-key hint"><span>Fewer issues</span><b /><span>more</span></div>
      {rows.length > limit && <p className="hint">{limit} lowest of {rows.length} columns.</p>}
    </>
  );
}
