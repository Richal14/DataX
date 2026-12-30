import { Gauge, ListChecks, Plus, SlidersHorizontal, Trash2 } from "lucide-react";
import { useState } from "react";
import { ChartCard, ScoreTrend } from "../charts/index.jsx";
import { DatasetPage, ScoreBar } from "../components/data.jsx";
import { Button, Card, ErrorNotice, Field, IconButton, Loading, Select, Table } from "../components/ui.jsx";
import { Ring } from "../components/visual.jsx";
import { useToast } from "../hooks/useToast.jsx";
import { useAction, useResource } from "../hooks/useResource.js";
import { api } from "../services/api.js";
import { dateTime, num, score, share } from "../services/format.js";

export const DIMENSIONS = {
  completeness: "Cells that have a value", uniqueness: "Rows that are not repeats",
  validity: "Values that fit their type and your rules", consistency: "Text written in one notation",
};

export function WeightEditor({ weights, onChange }) {
  const total = Object.values(weights).reduce((a, b) => a + b, 0);
  const balanced = Math.abs(total - 1) < 1e-6;
  const normalise = () => {
    const entries = Object.entries(weights);
    const scaled = entries.map(([k, v]) => [k, Math.round((total ? v / total : 1 / entries.length) * 100) / 100]);
    const rest = 1 - scaled.reduce((a, [, v]) => a + v, 0);
    const largest = scaled.reduce((a, b) => (b[1] > a[1] ? b : a));
    largest[1] = Math.round((largest[1] + rest) * 100) / 100;
    onChange(Object.fromEntries(scaled));
  };
  return (
    <div className="stack">
      {Object.keys(DIMENSIONS).map((d) => (
        <div className="weight" key={d}>
          <label htmlFor={`w-${d}`} title={DIMENSIONS[d]}>{d[0].toUpperCase() + d.slice(1)}</label>
          <input id={`w-${d}`} type="range" min="0" max="1" step="0.01" value={weights[d]} style={{ "--fill": `${100 * weights[d]}%` }} onChange={(e) => onChange({ ...weights, [d]: Number(e.target.value) })} />
          <input aria-label={`${d} weight`} type="number" min="0" max="1" step="0.01" value={weights[d]} onChange={(e) => onChange({ ...weights, [d]: Math.min(1, Math.max(0, Number(e.target.value))) })} />
        </div>
      ))}
      <div className="row between"><span className={balanced ? "muted" : ""}>Sum {total.toFixed(2)}{!balanced && ". Weights must sum to 1."}</span>
        {!balanced && <Button variant="ghost" onClick={normalise}>Scale to 1</Button>}</div>
    </div>
  );
}
export const isBalanced = (weights) => Math.abs(Object.values(weights).reduce((a, b) => a + b, 0) - 1) < 1e-6;

const toRows = (rules) => Object.entries(rules || {}).map(([column, r]) => ({ column, min: r.min ?? "", max: r.max ?? "", pattern: r.pattern ?? "", allowed: (r.allowed || []).join(", "), unique: Boolean(r.unique) }));
const toRules = (rows) => Object.fromEntries(rows.filter((r) => r.column).map((r) => [r.column, {
  min: r.min === "" ? null : Number(r.min), max: r.max === "" ? null : Number(r.max), pattern: r.pattern || null,
  allowed: r.allowed.trim() ? r.allowed.split(",").map((a) => a.trim()).filter(Boolean) : null, unique: r.unique,
}]));

function RuleEditor({ columns, rows, setRows }) {
  const edit = (i, change) => setRows(rows.map((r, j) => (j === i ? { ...r, ...change } : r)));
  return (
    <div className="stack">
      {rows.map((r, i) => (
        <div key={i} className="stack" style={{ paddingBottom: 14, borderBottom: "1px solid var(--line)" }}>
          <div className="row" style={{ flexWrap: "nowrap" }}>
            <Select aria-label="Column" placeholder="Choose a column" value={r.column} onChange={(e) => edit(i, { column: e.target.value })}
              options={columns.filter((c) => c === r.column || !rows.some((x) => x.column === c))} />
            <IconButton icon={Trash2} label="Remove rule" onClick={() => setRows(rows.filter((_, j) => j !== i))} />
          </div>
          <div className="form-row">
            <Field label="Minimum"><input type="number" step="any" value={r.min} onChange={(e) => edit(i, { min: e.target.value })} /></Field>
            <Field label="Maximum"><input type="number" step="any" value={r.max} onChange={(e) => edit(i, { max: e.target.value })} /></Field>
          </div>
          <Field label="Allowed values" help="Separate with commas"><input value={r.allowed} onChange={(e) => edit(i, { allowed: e.target.value })} /></Field>
          <Field label="Pattern" help="Regular expression (RE2) that the whole value must match"><input value={r.pattern} onChange={(e) => edit(i, { pattern: e.target.value })} /></Field>
          <label className="check"><input type="checkbox" checked={r.unique} onChange={(e) => edit(i, { unique: e.target.checked })} />Values must be unique</label>
        </div>
      ))}
      <Button icon={Plus} onClick={() => setRows([...rows, { column: "", min: "", max: "", pattern: "", allowed: "", unique: false }])}>Add a rule</Button>
    </div>
  );
}

function Assessment({ dataset, dataKey }) {
  const quality = useResource(`quality:${dataKey}`, () => api.get(`/quality/${dataset.id}`));
  const history = useResource(`history:${dataKey}`, () => api.get(`/quality/${dataset.id}/history`));
  if (quality.error) return <ErrorNotice error={quality.error} onRetry={quality.reload} />;
  if (quality.loading) return <Loading />;
  return <Scorecard key={dataKey} dataset={dataset} entry={quality.data} history={history.data || []}
    onResult={(entry) => { quality.setData(entry); history.reload(); }} />;
}

function Scorecard({ dataset, entry, history, onResult }) {
  const q = entry.result;
  const [weights, setWeights] = useState(q.weights);
  const [rules, setRules] = useState(() => toRows(q.rules));
  const { busy, error, run } = useAction();
  const toast = useToast();
  const apply = async () => {
    const next = await run(() => api.post(`/quality/${dataset.id}`, { weights, rules: toRules(rules) }));
    if (next) { onResult(next); toast(`Score recalculated: ${score(next.result.score)} of 100.`); }
  };
  const trend = history.map((h, i) => ({ ...h, label: `#${i + 1}`, when: dateTime(h.created_at) }));
  return (
    <div className="stack">
      <Card>
        <div className="score-panel">
          <Ring value={q.score} size={148} width={12} label="Quality score" caption="of 100" />
          <div className="stack" style={{ flex: "1 1 340px" }}>
            <div className="ring-row">{q.dimensions.map((d) => (
              <div key={d.name} className="dimension"><Ring value={100 * d.score} size={68} label={d.name} />
                <div><h3>{d.name[0].toUpperCase() + d.name.slice(1)}</h3><p>{DIMENSIONS[d.name]}</p></div></div>))}</div>
            <div className="row between"><code className="formula">{q.formula}</code></div>
            <p className="hint">{q.disclaimer}</p>
          </div>
        </div>
      </Card>
    <div className="split-wide">
      <div className="stack">
        <Card title="Weights" hint="How much each dimension counts"><WeightEditor weights={weights} onChange={setWeights} /></Card>
        <Card title="Validity rules" hint="Saved with this dataset and used in Diagnostics">
          <RuleEditor columns={q.columns.map((c) => c.column)} rows={rules} setRows={setRules} />
        </Card>
        <ErrorNotice error={error} />
        <Button variant="primary" busy={busy} disabled={!isBalanced(weights)} onClick={apply}>Recalculate score</Button>
      </div>
      <div className="stack">
        <Card title="Why this score" flush>
          <Table rows={q.dimensions} rowKey={(d) => d.name} columns={[
            { key: "name", label: "Dimension", render: (d) => <><strong>{d.name[0].toUpperCase() + d.name.slice(1)}</strong><div className="hint">{DIMENSIONS[d.name]}</div></> },
            { key: "score", label: "Score", render: (d) => <ScoreBar value={100 * d.score} label={d.name} /> },
            { key: "weight", label: "Weight", align: "right", render: (d) => d.weight.toFixed(2) },
            { key: "contribution", label: "Points", align: "right", render: (d) => d.contribution.toFixed(1) },
            { key: "points_lost", label: "Lost", align: "right", render: (d) => d.points_lost.toFixed(1) },
            { key: "explanation", label: "Explanation" },
          ]} />
        </Card>
        <Card title="Column scores" hint="Completeness, validity and consistency, reweighted. Uniqueness describes whole rows." flush>
          <Table rows={[...q.columns].sort((a, b) => a.score - b.score)} rowKey={(c) => c.column} columns={[
            { key: "column", label: "Column", sort: (c) => c.column, render: (c) => <code>{c.column}</code> },
            { key: "score", label: "Score", sort: (c) => c.score, render: (c) => <ScoreBar value={c.score} label={c.column} /> },
            { key: "missing", label: "Missing", align: "right", sort: (c) => c.missing, render: (c) => num(c.missing) },
            { key: "invalid", label: "Invalid", align: "right", sort: (c) => c.invalid, render: (c) => <span title={Object.entries(c.invalid_reasons).map(([r, n]) => `${n} ${r}`).join("; ")}>{num(c.invalid)}</span> },
            { key: "inconsistent", label: "Inconsistent", align: "right", sort: (c) => c.inconsistent, render: (c) => <span title={c.inconsistent_reason}>{num(c.inconsistent)}</span> },
            { key: "completeness", label: "Complete", align: "right", render: (c) => share(c.completeness) },
          ]} />
        </Card>
        {trend.length > 1 && <ChartCard title="Score history" hint="Every assessment of this dataset, including other weights and versions" rows={trend}
          columns={[{ key: "when", label: "Assessed" }, { key: "version", label: "Version" }, { key: "score", label: "Score", align: "right" }]}><ScoreTrend data={trend} /></ChartCard>}
      </div>
    </div>
    </div>
  );
}

export default function Quality() {
  return <DatasetPage title="Quality Assessment" intro="A weighted score you configure, with the evidence behind every point lost."
    shows={[[Gauge, "One score", "Completeness, uniqueness, validity and consistency"], [ListChecks, "The reasons", "Which cells cost points, column by column"], [SlidersHorizontal, "Your priorities", "Weights and rules you can change"]]}>
    {(dataset, key) => <Assessment dataset={dataset} dataKey={key} />}</DatasetPage>;
}
