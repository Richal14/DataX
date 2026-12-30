import { BoxSelect, Download, GitCompareArrows, TreePine } from "lucide-react";
import { useState } from "react";
import { BoxPlot, ChartCard, Columns, RankedBars } from "../charts/index.jsx";
import { DatasetPage, RecordTable } from "../components/data.jsx";
import { Button, Card, CheckList, Empty, ErrorNotice, Field, Loading, Notice, Select, Stat, Stats, Table, Tabs } from "../components/ui.jsx";
import { useToast } from "../hooks/useToast.jsx";
import { useAction, useResource } from "../hooks/useResource.js";
import { api } from "../services/api.js";
import { num, pct, plural, share } from "../services/format.js";

const reasons = { label: "Why it was flagged", className: "prose", render: (r) => r._reasons.map((x, i) => <p key={i}>{x.reason}</p>) };
const flagsOf = (records) => Object.fromEntries(records.map((r) => [r._row, r._reasons.map((x) => x.column)]));
const shownNote = (result) => (result.flagged_rows > result.records_shown ? `First ${num(result.records_shown)} of ${num(result.flagged_rows)}. Export the flags for all rows.` : undefined);

function Controls({ params, options, busy, error, onRun }) {
  const [form, setForm] = useState({
    k: params.k, auto: params.contamination === "auto", contamination: params.contamination === "auto" ? 0.05 : params.contamination,
    n_estimators: params.n_estimators, random_state: params.random_state,
    iqr_columns: params.iqr_columns || options.default, forest_columns: params.forest_columns || options.default,
  });
  const set = (change) => setForm({ ...form, ...change });
  const submit = (e) => {
    e.preventDefault();
    const { auto, ...body } = form;
    onRun({ ...body, k: Number(form.k), contamination: auto ? "auto" : Number(form.contamination), n_estimators: Number(form.n_estimators), random_state: Number(form.random_state) });
  };
  return (
    <form className="stack" onSubmit={submit}>
      <Card title="IQR rule"><div className="form">
        <Field label="Multiplier k" help="1.5 is customary. A larger k flags fewer values."><input type="number" min="0.1" max="10" step="0.1" required value={form.k} onChange={(e) => set({ k: e.target.value })} /></Field>
        <CheckList legend="Columns" options={options.numeric} selected={form.iqr_columns} onChange={(iqr_columns) => set({ iqr_columns })} />
      </div></Card>
      <Card title="Isolation Forest"><div className="form">
        <Field label="Contamination" help="The share of rows to flag. It is your assumption, not a finding.">
          <input type="number" min="0.001" max="0.5" step="0.001" required disabled={form.auto} value={form.contamination} onChange={(e) => set({ contamination: e.target.value })} /></Field>
        <label className="check"><input type="checkbox" checked={form.auto} onChange={(e) => set({ auto: e.target.checked })} />Use the algorithm's default cutoff instead</label>
        <div className="form-row">
          <Field label="Trees"><input type="number" min="10" max="1000" required value={form.n_estimators} onChange={(e) => set({ n_estimators: e.target.value })} /></Field>
          <Field label="Random seed"><input type="number" min="0" required value={form.random_state} onChange={(e) => set({ random_state: e.target.value })} /></Field>
        </div>
        <CheckList legend="Features" options={[...options.numeric, ...options.categorical.map((value) => ({ value, note: "encoded" }))]}
          selected={form.forest_columns} onChange={(forest_columns) => set({ forest_columns })} />
      </div></Card>
      <ErrorNotice error={error} />
      <Button type="submit" variant="primary" busy={busy}>Run detection</Button>
    </form>
  );
}

function IqrView({ iqr }) {
  const [name, setName] = useState(null);
  const active = iqr.columns.find((c) => c.column === name) || iqr.columns.find((c) => c.outliers) || iqr.columns[0];
  if (!iqr.columns.length) return <Card><Empty title="No column could be screened">{iqr.skipped.map((s) => `${s.column}: ${s.reason}`).join(". ") || "This dataset has no numeric measurement columns."}</Empty></Card>;
  const affected = iqr.columns.filter((c) => c.outliers).sort((a, b) => b.outliers - a.outliers);
  return (
    <>
      {affected.length > 0 && <ChartCard title="Affected columns" hint={`Values outside the bounds, in ${affected.length} of ${iqr.columns.length} screened columns`} rows={affected}
        columns={[{ key: "column", label: "Column" }, { key: "outliers", label: "Flagged values", align: "right" }]}>
        <RankedBars data={affected.slice(0, 12)} name="column" series={[{ key: "outliers", label: "Flagged values", color: "var(--series-3)" }]} /></ChartCard>}
      <Card title="Box plot" hint="Points lie outside the bounds Q1 − k × IQR and Q3 + k × IQR" actions={
        <Select aria-label="Column" value={active.column} onChange={(e) => setName(e.target.value)} options={iqr.columns.map((c) => c.column)} />}><BoxPlot stats={active} />
        {active.outliers > active.outlier_values.length && <p className="hint">{active.outlier_values.length} of {num(active.outliers)} outliers drawn, including both extremes.</p>}</Card>
      <Card title="Bounds by column" flush><Table rows={iqr.columns} rowKey={(c) => c.column} selected={active.column} onRow={(c) => setName(c.column)} columns={[
        { key: "column", label: "Column", render: (c) => <code>{c.column}</code> },
        ...["q1", "median", "q3", "iqr", "lower", "upper"].map((key) => ({ key, label: { q1: "Q1", median: "Median", q3: "Q3", iqr: "IQR", lower: "Lower bound", upper: "Upper bound" }[key], align: "right", sort: (c) => c[key], render: (c) => num(c[key]) })),
        { key: "outliers", label: "Flagged", align: "right", sort: (c) => c.outliers, render: (c) => `${num(c.outliers)} (${pct(c.outlier_pct)})` },
      ]} /></Card>
      {iqr.skipped.length > 0 && <Notice>Not screened: {iqr.skipped.map((s) => `${s.column} (${s.reason})`).join("; ")}.</Notice>}
      <Card title="Rows with statistical outliers" hint={shownNote(iqr)} flush>
        <RecordTable columns={iqr.columns.map((c) => c.column)} rows={iqr.records} page={12} lead={[reasons]} flags={flagsOf(iqr.records)} empty="No value lies outside the bounds." /></Card>
    </>
  );
}

function ForestView({ forest }) {
  if (!forest.available) return <Card><Empty title="Isolation Forest did not run">{forest.message}</Empty></Card>;
  const bins = forest.score_distribution;
  const features = [...forest.features.numeric, ...forest.features.encoded];
  return (
    <>
      <ChartCard title="Anomaly scores" hint={`Higher is easier to isolate. Rows above ${num(forest.threshold, 3)} are flagged.`} rows={bins}
        columns={[{ key: "from", label: "Score from", align: "right" }, { key: "to", label: "To", align: "right" }, { key: "normal", label: "Normal", align: "right" }, { key: "anomaly", label: "Potential anomaly", align: "right" }]}>
        <Columns data={bins} x="from" stacked series={[{ key: "normal", label: "Normal", color: "var(--series-2)" }, { key: "anomaly", label: "Potential anomaly", color: "var(--series-3)" }]} title={(b) => `Score ${b.from} to ${b.to}`} />
      </ChartCard>
      <Card title="How the model was fitted"><ul className="list">
        <li><div>Features<p><code>{features.join(", ")}</code>{forest.features.dropped_constant.length > 0 && `. Left out as constant: ${forest.features.dropped_constant.join(", ")}`}</p></div></li>
        <li><div>Preprocessing<p>{forest.preprocessing.join(" ")} {num(forest.imputed_cells)} cells were imputed for the model only; the data is unchanged.</p></div></li>
        <li><div>Settings<p>{forest.config.n_estimators} trees, contamination {forest.config.contamination}, seed {forest.config.random_state}</p></div></li>
      </ul></Card>
      <Card title="Potential anomalies" hint={shownNote(forest)} flush>
        <RecordTable columns={features} rows={forest.records} page={12} flags={flagsOf(forest.records)} empty="No row was flagged."
          lead={[{ label: "Score", render: (r) => num(r._score, 3) }, { ...reasons, label: "What stands out" }]} /></Card>
    </>
  );
}

function CompareView({ result }) {
  const c = result.comparison;
  if (!c) return <Card><Empty title="Nothing to compare">{result.isolation_forest.message}</Empty></Card>;
  const rows = [{ name: "Both methods", rows: c.both }, { name: "IQR only", rows: c.iqr_only }, { name: "Forest only", rows: c.forest_only }];
  const both = new Set(c.both_rows);
  const shared = result.isolation_forest.records.filter((r) => both.has(r._row));
  return (
    <>
      <ChartCard title="Agreement between the methods" rows={rows} hint={c.agreement === null ? "Neither method flagged a row" : `${share(c.agreement)} of all flagged rows were flagged by both`}
        columns={[{ key: "name", label: "Flagged by" }, { key: "rows", label: "Rows", align: "right" }]}><Columns data={rows} x="name" series={[{ key: "rows", label: "Rows" }]} height={200} /></ChartCard>
      <Card title="What each method measures"><Table rows={[
        ["Looks at", "One column at a time", "All chosen features together"], ["Flags", "Values outside fixed bounds", "Rows that random splits isolate quickly"],
        ["Finds", "Extreme single values", "Unusual combinations, even of ordinary values"], ["Number flagged depends on", "The data and k", "Contamination, which you set"],
      ].map(([a, b, d], id) => ({ id, a, b, d }))} columns={[{ key: "a", label: "" }, { key: "b", label: "IQR (statistical outlier)" }, { key: "d", label: "Isolation Forest (model-detected anomaly)" }]} /></Card>
      <Card title="Rows flagged by both" hint="A sensible place to start reviewing" flush><RecordTable rows={shared} page={12} flags={flagsOf(shared)} empty="No row was flagged by both methods."
        columns={result.isolation_forest.features.numeric} lead={[{ label: "Score", render: (r) => num(r._score, 3) }, { ...reasons, label: "What stands out" }]} /></Card>
    </>
  );
}

function Detection({ dataset, dataKey }) {
  const run = useResource(`anomaly:${dataKey}`, () => api.get(`/anomalies/${dataset.id}`));
  const options = useResource(`features:${dataKey}`, () => api.get(`/anomalies/${dataset.id}/columns`));
  const [tab, setTab] = useState("iqr");
  const action = useAction();
  const toast = useToast();
  const failure = run.error || options.error;
  if (failure) return <ErrorNotice error={failure} onRetry={() => { run.reload(); options.reload(); }} />;
  if (run.loading || options.loading) return <Loading />;
  const { iqr, isolation_forest: forest, comparison } = run.data.result;
  const start = async (body) => {
    const next = await action.run(() => api.post(`/anomalies/${dataset.id}`, body));
    if (next) { run.setData(next); toast("Detection finished with the new settings."); }
  };
  return (
    <>
      <Stats>
        <Stat label="Statistical outliers" value={num(iqr.flagged_rows)} note={`rows outside IQR bounds, k = ${iqr.k}`} />
        <Stat label="Model-detected anomalies" value={num(forest.flagged_rows)} note={forest.available ? "rows, Isolation Forest" : "Model did not run"} />
        <Stat label="Flagged by both" value={comparison ? num(comparison.both) : "–"} note={comparison ? `of ${plural(comparison.either, "flagged row")}` : undefined} />
      </Stats>
      <div className="split">
        <Controls key={dataKey} params={run.data.params} options={options.data} busy={action.busy} error={action.error} onRun={start} />
        <div className="stack">
          <Tabs label="Method" value={tab} onChange={setTab} tabs={[{ value: "iqr", label: "IQR outliers", count: iqr.flagged_rows }, { value: "forest", label: "Isolation Forest", count: forest.flagged_rows }, { value: "compare", label: "Compare" }]} />
          <Notice>{{ iqr: iqr.note, forest: forest.note || "The model needs varying numeric or encoded features.", compare: comparison?.note || "Both methods must run before they can be compared." }[tab]}</Notice>
          {tab === "iqr" ? <IqrView iqr={iqr} /> : tab === "forest" ? <ForestView forest={forest} /> : <CompareView result={run.data.result} />}
        </div>
      </div>
    </>
  );
}

export default function Anomalies() {
  const { error, busy, run } = useAction();
  return <DatasetPage title="Anomaly Detection" intro="Two independent screens for unusual rows: bounds per column, and a model over whole rows."
    shows={[[BoxSelect, "Outliers by column", "Values outside the usual range, on a box plot"], [TreePine, "Unusual rows", "Combinations that an Isolation Forest finds rare"], [GitCompareArrows, "Agreement", "The rows that both methods flag"]]}
    actions={(d) => <Button icon={Download} busy={busy} disabled={d.status === "processing"} onClick={() => run(() => api.download(`/anomalies/${d.id}/flags.csv`))}>Export flags</Button>}>
    {(dataset, key) => <><ErrorNotice error={error} /><Detection key={dataset.id} dataset={dataset} dataKey={key} /></>}</DatasetPage>;
}
