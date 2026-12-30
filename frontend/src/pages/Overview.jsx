import { Activity, CircleDashed, ChartNoAxesCombined, CopyMinus, Gauge, Shuffle, Stethoscope, Upload, Workflow } from "lucide-react";
import { Link } from "react-router-dom";
import { ChartCard, Columns, MiniHistogram, RankedBars, ScoreTrend } from "../charts/index.jsx";
import { Analysing, PageHead, SampleButton } from "../components/data.jsx";
import { Card, Empty, ErrorNotice, Loading, Notice, Status, Tag } from "../components/ui.jsx";
import { Heatmap, Metric } from "../components/visual.jsx";
import { useDatasets, useSelectedDataset } from "../hooks/useDatasets.jsx";
import { useResource } from "../hooks/useResource.js";
import { api } from "../services/api.js";
import { ago, dateTime, eventName, num, pct, plural, score, short } from "../services/format.js";

const LEVELS = [{ key: "high", label: "High", color: "var(--critical-fill)" }, { key: "moderate", label: "Moderate", color: "var(--warning-fill)" },
  { key: "low", label: "Low or none", color: "var(--series-2)" }];

function Focus({ entry, data, dataset, dataKey }) {
  const quality = useResource(`quality:${dataKey}`, () => api.get(`/quality/${dataset.id}`));
  const profile = useResource(`profile:${dataKey}`, () => api.get(`/profiling/${dataset.id}`));
  const drift = data.drift.find((d) => d.dataset_id === dataset.id);
  const comparison = useResource(drift ? `drift:${drift.run_id}` : null, () => api.get(`/drift/${drift.run_id}`));
  const risk = data.risk.find((r) => r.dataset_id === dataset.id);
  const at = (page) => `${page}?dataset=${dataset.id}`;
  const trend = data.quality_trend.filter((t) => t.dataset_id === dataset.id).map((t, i) => ({ ...t, label: `#${i + 1}`, when: dateTime(t.created_at) }));
  const past = (key) => ({ values: entry.history.map((h) => h[key]), label: "By version" });
  const numeric = profile.data?.result.column_profiles.filter((c) => c.numeric?.histogram.length > 1).slice(0, 6) || [];
  const moved = comparison.data ? [...comparison.data.result.features].sort((a, b) => b.psi - a.psi).slice(0, 8) : [];
  const riskBars = risk && (risk.groups.length ? risk.groups.map((g) => ({ name: g.name, runs: g.elevated_runs })) : risk.distribution.map((b) => ({ name: `${b.from}–${b.to}`, runs: b.count })));
  const flagged = [{ name: "IQR bounds", rows: entry.iqr_rows }, { name: "Isolation Forest", rows: entry.forest_rows }];
  return (
    <>
      <div className="metrics">
        <Metric icon={Gauge} label="Data quality score" value={entry.score} format={score} unit="/ 100" to={at("/quality")} trend={{ values: trend.map((t) => t.score), label: "By assessment" }} />
        <Metric icon={CircleDashed} label="Missing values" value={entry.missing_cells} format={short} note={`${pct(entry.missing_pct)} of cells`} to={at("/profiling")} trend={past("missing_cells")} />
        <Metric icon={CopyMinus} label="Duplicate records" value={entry.duplicate_rows} format={short} note={`of ${plural(entry.rows, "row")}`} to={at("/diagnostics")} trend={past("duplicate_rows")} />
        <Metric icon={Activity} label="Potential anomalies" value={entry.anomalous_rows} format={short} note="rows to review" to={at("/anomalies")} trend={past("anomalous_rows")} />
        <Metric icon={Shuffle} label="Data drift alerts" value={drift ? drift.high + drift.moderate : null} note={drift ? `of ${drift.high + drift.moderate + drift.low + drift.none} features` : "Not compared yet"} to="/drift" />
        <Metric icon={Workflow} label="Pipeline risk" value={risk ? risk.elevated : null} format={short} note={risk ? `of ${plural(risk.runs, "run")} at or above threshold` : "No run history scored"} to="/pipeline?tab=model" />
      </div>
      <div className="grid-lead">
        <ChartCard title="Data quality score trend" hint="One point per assessment. Changing weights or rules also moves the score." rows={trend}
          columns={[{ key: "when", label: "Assessed" }, { key: "version", label: "Version" }, { key: "score", label: "Score", align: "right" }]}>
          <ScoreTrend data={trend} height={trend.length < 2 ? 290 : 316} />
          {trend.length < 2 && <p className="hint">The line begins after a second assessment, such as an approved repair.</p>}
        </ChartCard>
        <Card title="Column quality" hint="Share of values that pass, in percent">
          {quality.error ? <ErrorNotice error={quality.error} onRetry={quality.reload} /> : quality.loading ? <Loading /> : <Heatmap columns={quality.data.result.columns} limit={8} />}
        </Card>
      </div>
      <div className="grid2">
        <ChartCard title="Missing values by column" hint="Share of rows" rows={entry.missing_columns}
          columns={[{ key: "column", label: "Column" }, { key: "missing", label: "Missing", align: "right" }, { key: "pct", label: "Share", align: "right", render: (r) => pct(r.pct) }]}>
          {entry.missing_columns.length ? <RankedBars data={entry.missing_columns} name="column" value="pct" label="Missing" format={pct} />
            : <Empty title="No missing values">Every cell in {entry.name} has a value.</Empty>}
        </ChartCard>
        <ChartCard title="Anomaly distribution" hint="Rows flagged by each method. Candidates for review, not confirmed errors." rows={flagged} columns={[{ key: "name", label: "Method" }, { key: "rows", label: "Rows", align: "right" }]}>
          <RankedBars data={flagged} name="name" series={[{ key: "rows", label: "Rows", color: "var(--series-3)" }]} />
          <div className="finding-meta" style={{ marginTop: 14 }}><span>Flagged by either method <b>{num(entry.anomalous_rows)}</b></span><Link to={at("/anomalies")}>See the rows and reasons</Link></div>
        </ChartCard>
      </div>
      {(profile.loading || profile.error || numeric.length > 0) && (
        <Card title="Numerical feature distributions" hint="Rows per value range. Each chart has its own scale." actions={<Link className="btn btn-ghost" to={at("/profiling")}>All columns</Link>}>
          {profile.error ? <ErrorNotice error={profile.error} onRetry={profile.reload} /> : profile.loading ? <Loading />
            : <div className="small-multiples">{numeric.map((c) => (
              <figure key={c.name}><figcaption><code title={c.name}>{c.name}</code><span className="hint">median {short(c.numeric.median)}</span></figcaption><MiniHistogram bins={c.numeric.histogram} />
                <div className="row between hint"><span>{short(c.numeric.min)}</span><span>{short(c.numeric.max)}</span></div></figure>))}</div>}
        </Card>
      )}
      {!drift && !risk ? <div className="grid2">
        <Card><Empty slim icon={Shuffle} title="Has this data drifted?" action={<Link className="btn btn-secondary" to="/drift">Compare datasets</Link>}>Compare it with a reference to see which features moved.</Empty></Card>
        <Card><Empty slim icon={Workflow} title="Is this a pipeline's run history?" action={<Link className="btn btn-secondary" to="/pipeline?tab=model">Set up a model</Link>}>Estimate failure risk from runs with a known outcome.</Empty></Card>
      </div> : <div className="grid2">
        <ChartCard title="Data drift comparison" hint={drift && `Against ${drift.reference}. Population stability index: 0.10 is moderate, 0.25 is high.`} rows={moved}
          columns={[{ key: "column", label: "Feature" }, { key: "psi", label: "PSI", align: "right", render: (f) => f.psi.toFixed(3) }]}>
          {!drift ? <Empty title="No comparison yet" action={<Link className="btn btn-secondary" to="/drift">Compare datasets</Link>}>Compare this dataset with a reference to see which features moved.</Empty>
            : comparison.error ? <ErrorNotice error={comparison.error} onRetry={comparison.reload} /> : comparison.loading ? <Loading />
              : <RankedBars data={moved} name="column" value="psi" label="PSI" format={(v) => v.toFixed(3)} />}
        </ChartCard>
        <ChartCard title="Pipeline failure risk" rows={riskBars || []}
          hint={risk && `${risk.model}: ${risk.groups.length ? "runs at or above the threshold" : "runs by risk score"}${risk.is_synthetic ? " (synthetic data)" : ""}`}
          columns={[{ key: "name", label: risk?.groups.length ? "Pipeline" : "Risk score" }, { key: "runs", label: "Runs", align: "right" }]}>
          {risk ? <Columns data={riskBars} x="name" series={[{ key: "runs", label: "Runs" }]} />
            : <Empty title="No risk estimate" action={<Link className="btn btn-secondary" to="/pipeline?tab=model">Set up a model</Link>}>Estimates need past runs with a known outcome.</Empty>}
        </ChartCard>
      </div>}
    </>
  );
}

export default function Overview() {
  const { datasets, loading: listing, error: failure, reload: again } = useDatasets();
  const { selected, key } = useSelectedDataset();
  const stamp = datasets.map((d) => `${d.id}.${d.current_version_id}.${d.status}`).join();
  const { data, error, loading, reload } = useResource(`overview:${stamp}`, () => api.get("/dashboard"));
  const head = (
    <PageHead title="Overview" actions={<>{selected?.is_synthetic && <Tag>Synthetic data</Tag>}{selected && <Link className="btn btn-primary" to="/datasets"><Upload size={16} />Upload dataset</Link>}</>}>
      {selected ? "The health of the chosen dataset, and what has happened across all of them." : "Figures and charts are calculated from your own datasets."}
    </PageHead>
  );
  if (error || failure) return <>{head}<ErrorNotice error={error || failure} onRetry={error ? reload : again} /></>;
  if (loading || listing) return <>{head}<Loading /></>;
  if (!selected) {
    return (
      <>{head}<div className="card"><Empty icon={Gauge} title="Nothing has been analysed yet"
        shows={[[ChartNoAxesCombined, "Health at a glance", "Quality score, missing values and duplicates"], [Activity, "What stands out", "Unusual rows, drift and pipeline risk"], [Stethoscope, "What to fix first", "The most serious problems across your datasets"]]} action={<>
        <Link className="btn btn-primary" to="/datasets"><Upload size={16} />Upload a dataset</Link>
        <SampleButton /></>}>
        This page fills in as soon as the first dataset is in.
      </Empty></div></>
    );
  }
  const { totals } = data;
  const entry = data.datasets.find((d) => d.id === selected.id);
  const drift = data.drift.map((d) => ({ name: `${d.dataset} vs ${d.reference}`, high: d.high, moderate: d.moderate, low: d.low + d.none }));
  return (
    <>
      {head}
      {entry && key ? <Focus key={key} entry={entry} data={data} dataset={selected} dataKey={key} /> : selected.status === "processing" ? <Analysing name={selected.name} />
        : <Notice tone="warning">{selected.error || "This dataset has not been analysed."} <Link to={`/datasets/${selected.id}`}>Open the dataset</Link> to analyse it again.</Notice>}

      <h2 style={{ marginTop: 12 }}>Across all datasets</h2>
      <dl className="stats">
        {[["Datasets analysed", num(totals.datasets)], ["Average quality score", score(totals.average_score)], ["Missing values", short(totals.missing_cells)], ["Duplicate records", short(totals.duplicate_rows)],
          ["Potential anomalies", short(totals.anomalous_rows)], ["Pipeline runs at risk", totals.pipeline_risks === null ? "–" : short(totals.pipeline_risks)]].map(([label, value]) => <div key={label} className="stat"><dt>{label}</dt><dd>{value}</dd></div>)}
      </dl>
      <div className="grid2">
        <Card title="Detected issues" hint={data.issue_total > data.issues.length ? `${data.issues.length} most severe of ${data.issue_total}` : undefined}>
          {data.issues.length ? <ul className="list">{data.issues.map((i) => (
            <li key={`${i.dataset_id}.${i.id}`}><div><Link to={`/diagnostics?dataset=${i.dataset_id}`}>{i.title}</Link><p>{i.dataset}: {num(i.affected)} affected</p></div><Status value={i.severity} /></li>
          ))}</ul> : <p className="muted">No issues in the datasets analysed so far.</p>}
        </Card>
        <Card title="Recent datasets">
          <ul className="list">{data.recent_datasets.map((d) => (
            <li key={d.id}><div><Link to={`/datasets/${d.id}`}>{d.name}</Link><p>{num(d.rows)} rows, {num(d.columns)} columns, uploaded {ago(d.created_at)}</p></div>
              {d.status === "ready" ? <span className="right">{score(d.quality_score)}</span> : <Status value={d.status} />}</li>
          ))}</ul>
        </Card>
        {drift.length > 1 && <ChartCard title="Drift by comparison" hint="Features by severity, latest comparison of each dataset" rows={drift}
          columns={[{ key: "name", label: "Comparison" }, ...LEVELS.map((l) => ({ ...l, align: "right" }))]}><Columns data={drift} x="name" series={LEVELS} stacked /></ChartCard>}
        <Card title="Approved repairs">
          {data.approved_repairs.length ? <ul className="list">{data.approved_repairs.map((r) => (
            <li key={r.id}><div><Link to={`/repair/${r.id}?dataset=${r.dataset_id}`}>{r.title}</Link><p>{r.dataset}</p></div><time>{ago(r.decided_at)}</time></li>
          ))}</ul> : <p className="muted">Repairs appear here once you approve them.</p>}
        </Card>
        <Card title="Recent activity">
          <ul className="list">{data.activity.slice(0, 6).map((a) => (
            <li key={a.id}><div>{a.message}<p>{[eventName(a.action), a.dataset_name].filter(Boolean).join(", ")}</p></div><time>{ago(a.created_at)}</time></li>
          ))}</ul>
        </Card>
      </div>
    </>
  );
}
