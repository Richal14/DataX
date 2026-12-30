import { ArrowRight, ChartColumn, Scale, Shuffle, Sigma, Upload } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { ChartCard, Columns, RankedBars } from "../charts/index.jsx";
import { PageHead, SampleButton } from "../components/data.jsx";
import { Button, Card, Empty, ErrorNotice, Field, Loading, Notice, Select, Stat, Stats, Status, Table, Tabs } from "../components/ui.jsx";
import { useDatasets } from "../hooks/useDatasets.jsx";
import { useToast } from "../hooks/useToast.jsx";
import { useAction, useResource } from "../hooks/useResource.js";
import { api } from "../services/api.js";
import { ago, num, pct, pValue } from "../services/format.js";

const LABEL = { high: "High", moderate: "Moderate", low: "Low", none: "Stable" };
const Severity = ({ value }) => <Status value={value === "none" ? "good" : value} label={LABEL[value]} />;

function Setup({ datasets, onResult }) {
  const [mode, setMode] = useState("datasets");
  const [current, setCurrent] = useState(String(datasets[0].id));
  const [reference, setReference] = useState("");
  const [column, setColumn] = useState("");
  const [cutoff, setCutoff] = useState("");
  const setup = useResource(mode === "time" ? `time:${current}` : null, () => api.get(`/pipeline/setup/${current}`));
  const { busy, error, run } = useAction();
  const toast = useToast();
  const options = datasets.map((d) => ({ value: d.id, label: `${d.name} (v${d.version})` }));
  const times = setup.data?.columns.filter((c) => c.can_be_time).map((c) => c.name) || [];
  const time = times.includes(column) ? column : times[0] || "";
  const submit = async (e) => {
    e.preventDefault();
    const body = mode === "datasets" ? { reference_dataset_id: Number(reference) } : { time_column: time, cutoff: cutoff.trim() || null };
    const result = await run(() => api.post("/drift", { current_dataset_id: Number(current), ...body }));
    if (result) { onResult(result); toast(`Comparison finished: ${result.result.drifted} of ${result.result.features.length} features drifted.`); }
  };
  return (
    <Card title="New comparison">
      <form className="form" onSubmit={submit}>
        <Tabs label="Comparison type" value={mode} onChange={setMode} tabs={[{ value: "datasets", label: "Two datasets" }, { value: "time", label: "Two periods" }]} />
        {mode === "datasets" && <Field label="Reference" help="The baseline that counts as normal">
          <Select required placeholder="Choose a dataset" value={reference} onChange={(e) => setReference(e.target.value)} options={options.filter((o) => String(o.value) !== current)} /></Field>}
        <Field label={mode === "datasets" ? "Current" : "Dataset"}><Select value={current} onChange={(e) => { setCurrent(e.target.value); if (e.target.value === reference) setReference(""); }} options={options} /></Field>
        {mode === "datasets" && datasets.length < 2 && <Notice>This needs two datasets. <Link to="/datasets">Upload another</Link>, or compare two periods.</Notice>}
        {mode === "time" && (setup.error ? <ErrorNotice error={setup.error} onRetry={setup.reload} /> : setup.loading ? <p className="muted">Reading columns</p>
          : times.length ? <>
            <Field label="Time column"><Select value={time} onChange={(e) => setColumn(e.target.value)} options={times} /></Field>
            <Field label="Current period starts" help="A date such as 2024-06-30. Leave empty to split at the median."><input value={cutoff} maxLength={40} onChange={(e) => setCutoff(e.target.value)} /></Field>
          </> : <Notice>This dataset has no date or time column to split on.</Notice>)}
        <ErrorNotice error={error} />
        <Button type="submit" variant="primary" icon={Shuffle} busy={busy} disabled={mode === "datasets" ? !reference : !time}>Compare</Button>
      </form>
    </Card>
  );
}

function Feature({ feature: f, names }) {
  const stats = f.kind === "numeric" ? ["mean", "median", "std", "min", "max"] : ["count", "distinct"];
  return (
    <ChartCard title={<code>{f.column}</code>} hint={f.explanation} actions={<Severity value={f.severity} />} rows={f.distribution}
      columns={[{ key: "label", label: f.kind === "numeric" ? "Range" : "Value" }, { key: "reference", label: "Reference %", align: "right", render: (r) => num(r.reference) }, { key: "current", label: "Current %", align: "right", render: (r) => num(r.current) }]}>
      <div className="stack">
        <Columns data={f.distribution} x="label" format={(v) => pct(v, 0)} series={[{ key: "reference", label: "Reference" }, { key: "current", label: "Current" }]} />
        <Table rows={[{ id: "Reference", name: names[0], ...f.reference, missing: f.missing_pct.reference }, { id: "Current", name: names[1], ...f.current, missing: f.missing_pct.current }]}
          columns={[{ key: "id", label: "Sample", render: (r) => <span title={r.name}>{r.id}</span> }, ...stats.map((s) => ({ key: s, label: s[0].toUpperCase() + s.slice(1), align: "right", render: (r) => num(r[s]) })), { key: "missing", label: "Missing", align: "right", render: (r) => pct(r.missing) }]} />
        <p className="hint">PSI {f.psi.toFixed(3)}. {f.test} statistic {num(f.statistic, 3)}, p {pValue(f.p_value)}, adjusted p {pValue(f.p_adjusted)}. {f.caution}</p>
      </div>
    </ChartCard>
  );
}

function Result({ entry }) {
  const r = entry.result;
  const [name, setName] = useState(r.features[0]?.column);
  const feature = r.features.find((f) => f.column === name);
  const { only_in_reference: gone, only_in_current: added } = r.schema_changes;
  return (
    <div className="stack">
      <div className="compare">
        <div className="compare-side"><span className="hint">Reference</span><h3>{entry.params.reference_name}</h3><span className="muted">{num(r.reference_rows)} rows</span></div>
        <ArrowRight size={22} />
        <div className="compare-side now"><span className="hint">Current</span><h3>{entry.params.current_name}{r.split && ` from ${r.split.cutoff}`}</h3><span className="muted">{num(r.current_rows)} rows</span></div>
      </div>
      <Stats>
        <Stat label="Features with drift" value={`${r.drifted} of ${r.features.length}`} note="moderate or high" />
        {["high", "moderate", "low", "none"].map((level) => <Stat key={level} label={LABEL[level]} value={num(r.severity_counts[level])} />)}
      </Stats>
      <Notice>{r.note}</Notice>
      {[...r.warnings, r.split?.excluded_rows && `${num(r.split.excluded_rows)} rows without an unambiguous date were left out.`,
        gone.length && `Only in the reference: ${gone.join(", ")}.`, added.length && `Only in the current data: ${added.join(", ")}.`]
        .filter(Boolean).map((w) => <Notice key={w} tone="warning">{w}</Notice>)}
      {r.features.length > 0 && <ChartCard title="How far each feature moved" hint="Population stability index. 0.10 counts as moderate and 0.25 as high." rows={r.features}
        columns={[{ key: "column", label: "Feature" }, { key: "psi", label: "PSI", align: "right", render: (f) => f.psi.toFixed(3) }]}>
        <RankedBars data={[...r.features].sort((a, b) => b.psi - a.psi).slice(0, 12)} name="column" value="psi" label="PSI" format={(v) => v.toFixed(3)} /></ChartCard>}
      <Card title="Features" hint={r.method} flush>
        <Table rows={r.features} rowKey={(f) => f.column} selected={name} onRow={(f) => setName(f.column)} empty="No column could be compared." columns={[
          { key: "column", label: "Feature", sort: (f) => f.column, render: (f) => <button type="button" className="text-btn" onClick={() => setName(f.column)}><code>{f.column}</code></button> },
          { key: "severity", label: "Severity", render: (f) => <Severity value={f.severity} /> },
          { key: "psi", label: "PSI", align: "right", sort: (f) => f.psi, render: (f) => f.psi.toFixed(3) },
          { key: "test", label: "Test" }, { key: "p", label: "Adjusted p", align: "right", render: (f) => pValue(f.p_adjusted) },
        ]} />
      </Card>
      {feature && <Feature key={feature.column} feature={feature} names={[entry.params.reference_name, entry.params.current_name]} />}
      {r.skipped.length > 0 && <p className="hint">Not compared: {r.skipped.map((s) => `${s.column} (${s.reason})`).join("; ")}.</p>}
    </div>
  );
}

export default function Drift() {
  const { datasets, loading, error, reload } = useDatasets();
  const usable = datasets.filter((d) => d.status !== "processing");
  const [runId, setRunId] = useState(null);
  const history = useResource("drift-runs", () => api.get("/drift"));
  const shown = runId ?? history.data?.[0]?.id ?? null;
  const entry = useResource(shown ? `drift:${shown}` : null, () => api.get(`/drift/${shown}`));
  return (
    <>
      <PageHead title="Data Drift">Compare a current sample with a reference to see which distributions have moved.</PageHead>
      {error ? <ErrorNotice error={error} onRetry={reload} /> : loading ? <Loading /> : !usable.length ? (
        <Card><Empty icon={Shuffle} title="No datasets to compare" shows={[[Scale, "Severity", "High, moderate, low or stable for each feature"], [ChartColumn, "Distributions", "Before and after, side by side"], [Sigma, "Evidence", "PSI and a significance test"]]}
          action={<><Link className="btn btn-primary" to="/datasets"><Upload size={16} />Upload datasets</Link><SampleButton files={["synthetic_orders_reference.json", "synthetic_orders_current.json"]} onLoaded={() => {}}>Load two synthetic samples</SampleButton></>}>Drift needs a reference and a current dataset, or one dataset with dates.</Empty></Card>
      ) : (
        <div className="split">
          <div className="stack">
            <Setup datasets={usable} onResult={(r) => { setRunId(r.id); history.reload(); }} />
            {history.data?.length > 0 && <Card title="Earlier comparisons"><ul className="list">{history.data.map((h) => (
              <li key={h.id}><div><button type="button" className="text-btn" aria-pressed={h.id === shown} onClick={() => setRunId(h.id)}>{h.dataset_name}</button>
                <p>against {h.reference_name}. {h.drifted} of {h.features} drifted</p></div><time>{ago(h.created_at)}</time></li>
            ))}</ul></Card>}
          </div>
          {entry.error || history.error ? <ErrorNotice error={entry.error || history.error} /> : entry.loading || history.loading ? <Loading /> : entry.data ? <Result key={entry.data.id} entry={entry.data} />
            : <Card><Empty icon={Shuffle} title="No comparison yet">Choose what to compare. Results show each feature's before and after distribution, PSI and a significance test.</Empty></Card>}
        </div>
      )}
    </>
  );
}
