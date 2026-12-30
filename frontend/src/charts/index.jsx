import { ChartColumn, Table2 } from "lucide-react";
import { useId, useLayoutEffect, useRef, useState } from "react";
import {
  Area, AreaChart, Bar, BarChart, CartesianGrid, LabelList, Legend, ReferenceLine, ResponsiveContainer,
  Tooltip, XAxis, YAxis,
} from "recharts";
import { Card, IconButton, Table } from "../components/ui.jsx";
import { num, short, tick } from "../services/format.js";

// Recharts itself skips animation when the person prefers reduced motion.
const motion = { isAnimationActive: "auto", animationDuration: 550, animationEasing: "ease-out" };
const SERIES = ["var(--series-1)", "var(--series-2)", "var(--series-3)"];
const axis = { tick: { fill: "var(--muted)", fontSize: 12 }, tickLine: false, axisLine: { stroke: "var(--line)" } };
const grid = <CartesianGrid vertical={false} stroke="var(--line)" />;
const trim = (text, n = 20) => (String(text).length > n ? `${String(text).slice(0, n - 1)}…` : text);

function Tip({ active, payload, label, title, format = num }) {
  if (!active || !payload?.length) return null;
  return (
    <div className="chart-tip">
      <strong>{title ? title(payload[0].payload) : label}</strong>
      {payload.map((p) => (
        <div key={p.dataKey}><i style={{ background: p.color || p.fill }} /><span>{p.name}</span><b>{format(p.value)}</b></div>
      ))}
    </div>
  );
}

/** Any chart with a switch to the same numbers as a table. */
export function ChartCard({ title, hint, rows, columns, actions, children, className }) {
  const [table, setTable] = useState(false);
  return (
    <Card title={title} hint={hint} className={className} actions={<>{actions}{rows?.length > 0 && (
      <IconButton icon={table ? ChartColumn : Table2} label={table ? "Show as chart" : "Show as table"} onClick={() => setTable(!table)} />
    )}</>}>
      {table ? <div className="chart-table"><Table columns={columns} rows={rows} rowKey={(_, i) => i} /></div> : children}
    </Card>
  );
}

/** Horizontal bars with the value at the tip: one series (value, label) or several (series). */
export function RankedBars({ data, name, value, label, series = [{ key: value, label }], format = num, max, labelWidth = 132 }) {
  return (
    <ResponsiveContainer width="100%" height={Math.max(110, data.length * (series.length > 1 ? 46 : 30) + (series.length > 1 ? 44 : 12))}>
      <BarChart data={data} layout="vertical" margin={{ left: 0, right: 56, top: 0, bottom: 0 }} barGap={2} accessibilityLayer>
        <XAxis type="number" hide domain={[0, max || "dataMax"]} />
        <YAxis type="category" dataKey={name} width={labelWidth} {...axis} axisLine={false} tickFormatter={(t) => trim(t, Math.floor(labelWidth / 7))} interval={0} />
        <Tooltip cursor={{ fill: "var(--hover)" }} content={<Tip format={format} />} />
        {series.length > 1 && <Legend itemSorter={null} iconType="square" iconSize={10} formatter={(v) => <span className="legend">{v}</span>} />}
        {series.map((s, i) => (
          <Bar key={s.key} dataKey={s.key} name={s.label} fill={s.color || SERIES[i]} barSize={14} radius={[0, 4, 4, 0]} {...motion}>
            <LabelList dataKey={s.key} position="right" formatter={format} fill="var(--text)" fontSize={12} />
          </Bar>
        ))}
      </BarChart>
    </ResponsiveContainer>
  );
}

/** Vertical bars for bins or categories. series: [{ key, label }] */
export function Columns({ data, x, series, stacked, height = 240, format = short, title, domain, reference }) {
  return (
    <ResponsiveContainer width="100%" height={height}>
      <BarChart data={data} margin={{ left: 0, right: 8, top: 12, bottom: 0 }} barGap={2} barCategoryGap={data.length > 12 ? 2 : "24%"} accessibilityLayer>
        {grid}
        <XAxis dataKey={x} {...axis} minTickGap={18} interval={data.length > 12 ? "equidistantPreserveStart" : "preserveEnd"} tickFormatter={(t) => (typeof t === "number" ? tick(t) : trim(t, 14))} />
        <YAxis {...axis} axisLine={false} width={46} tickFormatter={format} domain={domain} allowDecimals={false} />
        <Tooltip cursor={{ fill: "var(--hover)" }} content={<Tip title={title} format={format === short ? num : format} />} />
        {series.length > 1 && <Legend itemSorter={null} iconType="square" iconSize={10} formatter={(v) => <span className="legend">{v}</span>} />}
        {series.map((s, i) => (
          <Bar key={s.key} dataKey={s.key} name={s.label} fill={s.color || SERIES[i]} stackId={stacked ? "s" : undefined} maxBarSize={24}
            stroke={stacked ? "var(--surface)" : undefined} strokeWidth={stacked ? 1 : 0}
            radius={!stacked || i === series.length - 1 ? [3, 3, 0, 0] : 0} {...motion} />
        ))}
        {reference && <ReferenceLine x={reference.x} stroke="var(--muted)" strokeWidth={1.5} strokeDasharray="6 4" label={{ value: reference.label, fill: "var(--muted)", fontSize: 12, position: "insideTopRight" }} />}
      </BarChart>
    </ResponsiveContainer>
  );
}

export function Histogram({ bins, label = "Rows", height = 220 }) {
  return <Columns data={bins} x="from" series={[{ key: "count", label }]} height={height} title={(b) => `${num(b.from)} to ${num(b.to)}`} />;
}

export function ScoreTrend({ data, height = 240 }) {
  const id = useId();
  const least = Math.min(...data.map((d) => d.score));
  const step = least >= 95 ? 5 : 10;
  const low = Math.max(0, Math.floor((least - 1) / step) * step);
  return (
    <ResponsiveContainer width="100%" height={height}>
      <AreaChart data={data} margin={{ left: 0, right: 24, top: 12, bottom: 0 }} accessibilityLayer>
        <defs><linearGradient id={id} x1="0" y1="0" x2="0" y2="1"><stop stopColor={SERIES[0]} stopOpacity={0.32} /><stop offset="1" stopColor={SERIES[0]} stopOpacity={0} /></linearGradient></defs>
        {grid}
        <XAxis dataKey="label" {...axis} minTickGap={24} tickFormatter={(t) => trim(t, 14)} padding={{ left: 12 }} />
        <YAxis {...axis} axisLine={false} width={40} domain={[low, 100]} ticks={[low, (low + 100) / 2, 100]} />
        <Tooltip cursor={{ stroke: "var(--line-strong)" }} content={<Tip title={(d) => (d.when ? `${d.when}, version ${d.version}` : d.label)} />} />
        <Area dataKey="score" name="Quality score" stroke={SERIES[0]} strokeWidth={2} fill={`url(#${id})`} baseValue={low} {...motion}
          dot={{ r: 4, fill: SERIES[0], stroke: "var(--surface)", strokeWidth: 2, fillOpacity: 1 }} activeDot={{ r: 6 }} />
      </AreaChart>
    </ResponsiveContainer>
  );
}

/** Many small distributions side by side, for spotting shapes. Each has its own scale. */
export function MiniHistogram({ bins }) {
  return (
    <ResponsiveContainer width="100%" height={92}>
      <BarChart data={bins} margin={{ left: 0, right: 0, top: 4, bottom: 0 }} barCategoryGap={1}>
        <XAxis dataKey="from" hide />
        <Tooltip cursor={{ fill: "var(--hover)" }} content={<Tip title={(b) => `${num(b.from)} to ${num(b.to)}`} />} />
        <Bar dataKey="count" name="Rows" fill={SERIES[1]} radius={[2, 2, 0, 0]} {...motion} />
      </BarChart>
    </ResponsiveContainer>
  );
}

export function RocCurve({ points }) {
  return (
    <ResponsiveContainer width="100%" height={260}>
      <AreaChart data={points} margin={{ left: 0, right: 12, top: 8, bottom: 18 }} accessibilityLayer>
        {grid}
        <XAxis type="number" dataKey="fpr" domain={[0, 1]} ticks={[0, 0.25, 0.5, 0.75, 1]} {...axis}
          label={{ value: "False positive rate", position: "insideBottom", offset: -10, fill: "var(--muted)", fontSize: 12 }} />
        <YAxis type="number" domain={[0, 1]} ticks={[0, 0.5, 1]} {...axis} axisLine={false} width={52}
          label={{ value: "True positive rate", angle: -90, position: "insideLeft", dy: 55, dx: 4, fill: "var(--muted)", fontSize: 12 }} />
        <ReferenceLine segment={[{ x: 0, y: 0 }, { x: 1, y: 1 }]} stroke="var(--muted)" strokeWidth={1.5} strokeDasharray="6 4"
          label={{ value: "Random ranking 0.5", fill: "var(--muted)", fontSize: 12, position: "insideBottomRight" }} />
        <Tooltip content={<Tip title={(p) => `False positive rate ${num(p.fpr)}`} />} />
        <Area dataKey="tpr" name="True positive rate" stroke={SERIES[0]} strokeWidth={2} fill={SERIES[0]} fillOpacity={0.1} {...motion} />
      </AreaChart>
    </ResponsiveContainer>
  );
}

/** Tukey box plot: box Q1-Q3, line at the median, whiskers to the furthest values inside the bounds. */
export function BoxPlot({ stats }) {
  // Drawn at the width it has, so its text stays readable on a phone.
  const box = useRef(null);
  const [width, setWidth] = useState(700);
  useLayoutEffect(() => {
    const watch = new ResizeObserver(([e]) => setWidth(Math.max(240, Math.round(e.contentRect.width))));
    watch.observe(box.current);
    return () => watch.disconnect();
  }, []);
  const values = [stats.min, stats.max, stats.lower, stats.upper];
  const low = Math.min(...values), high = Math.max(...values);
  const pad = (high - low) * 0.04 || 1;
  const x = (v) => 24 + ((width - 48) * (v - low + pad)) / (high - low + 2 * pad);
  const bounds = [["Lower bound", stats.lower, 14], ["Upper bound", stats.upper, 31]];  // on separate lines, so they never collide
  return (
    <div ref={box}>
    <svg className="boxplot" width={width} height="148" role="img"
      aria-label={`${stats.column}: median ${num(stats.median)}, quartiles ${num(stats.q1)} to ${num(stats.q3)}, bounds ${num(stats.lower)} to ${num(stats.upper)}, ${stats.outliers} outliers`}>
      {bounds.map(([label, v, y]) => (
        <g key={label}>
          <line x1={x(v)} x2={x(v)} y1={y + 5} y2="120" className="bound" />
          <text x={x(v)} y={y} textAnchor={x(v) < 90 ? "start" : x(v) > width - 90 ? "end" : "middle"}>{label} {num(v)}</text>
        </g>
      ))}
      <line x1={x(stats.whisker_low)} x2={x(stats.whisker_high)} y1="80" y2="80" className="whisker" />
      {[stats.whisker_low, stats.whisker_high].map((v, i) => <line key={i} x1={x(v)} x2={x(v)} y1="69" y2="91" className="whisker" />)}
      <rect x={x(stats.q1)} y="60" width={Math.max(2, x(stats.q3) - x(stats.q1))} height="40" rx="3" className="box" />
      <line x1={x(stats.median)} x2={x(stats.median)} y1="60" y2="100" className="median" />
      {stats.outlier_values.map((v, i) => <circle key={i} cx={x(v)} cy="80" r="4.5" className="outlier"><title>{num(v)}</title></circle>)}
      <text x="24" y="142">{num(low)}</text><text x={width - 24} y="142" textAnchor="end">{num(high)}</text>
    </svg></div>
  );
}
