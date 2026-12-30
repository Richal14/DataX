import { AlertTriangle, CircleAlert, CircleHelp, Info, ListChecks, Search, Wrench } from "lucide-react";
import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { DatasetPage, Value } from "../components/data.jsx";
import { Button, Card, Empty, ErrorNotice, Loading, Stat, Stats, Status, Tabs } from "../components/ui.jsx";
import { useAction, useResource } from "../hooks/useResource.js";
import { api } from "../services/api.js";
import { num } from "../services/format.js";

function Examples({ finding }) {
  if (!finding.examples.length) return null;
  const text = {
    type_mismatch: (e) => <><Value value={e.value} /> × {num(e.count)}{e.convertible ? "" : " (cannot be converted)"}</>,
    inconsistent_categories: (e) => <><code>"{e.from}"</code> to <code>"{e.to}"</code> × {num(e.count)}</>,
    duplicates: (e) => <>row {num(e._row)}</>, outliers: (e) => num(e.value),
  }[finding.kind];
  return text ? <><dt>Examples</dt><dd>{finding.examples.map((e, i) => <span key={i}>{i > 0 && ", "}{text(e)}</span>)}</dd></> : null;
}

const LOOK = { high: ["critical", AlertTriangle], medium: ["serious", CircleAlert], low: ["warning", CircleAlert], info: ["neutral", Info] };

export function Finding({ finding: f, dataset }) {
  const [tone, Icon] = LOOK[f.severity];
  const navigate = useNavigate();
  const { busy, error, run } = useAction();
  const preview = async (repair) => {
    if (repair.action === "remove_duplicates") return navigate(`/repair?dataset=${dataset.id}&review=duplicates`);
    const proposal = await run(() => api.post(`/datasets/${dataset.id}/repairs`, { action: repair.action, params: repair.params }));
    if (proposal) navigate(`/repair/${proposal.id}?dataset=${dataset.id}`);
  };
  return (
    <article className="finding">
      <div className={`finding-icon status-${tone}`} aria-hidden="true"><Icon size={19} /></div>
      <div className="finding-body">
      <div className="row between"><h3>{f.title}</h3><Status value={f.severity} /></div>
      <div className="finding-meta">{f.column && <span>Column <b><code>{f.column}</code></b></span>}<span>Affected <b>{num(f.affected)}</b></span></div>
      <p>{f.description}</p>
      <dl><dt>Suggested correction</dt><dd>{f.suggestion}</dd><dt>Why it matters</dt><dd>{f.reason}</dd><dt>Effect of the fix</dt><dd>{f.impact}</dd><Examples finding={f} /></dl>
      <ErrorNotice error={error} />
      {f.repairs.length > 0 && <div className="row">{f.repairs.map((r, i) => (
        <Button key={i} icon={Wrench} disabled={busy} onClick={() => preview(r)}>
          {r.title}{r.params.on_error === "null" && ", others become missing"}{r.params.on_error === "keep" && f.repairs.length > 1 && ", keep the rest"}</Button>))}</div>}
      </div>
    </article>
  );
}

function Findings({ dataset, dataKey }) {
  const { data, error, loading, reload } = useResource(`diagnostics:${dataKey}`, () => api.get(`/diagnostics/${dataset.id}`));
  const [filter, setFilter] = useState("all");
  const [text, setText] = useState("");
  if (error) return <ErrorNotice error={error} onRetry={reload} />;
  if (loading) return <Loading />;
  const { findings, counts, repairable, engine } = data.result;
  const wanted = text.trim().toLowerCase();
  const shown = findings.filter((f) => (filter === "all" || f.severity === filter) && `${f.title} ${f.column || ""} ${f.description}`.toLowerCase().includes(wanted));
  return (
    <>
      <Stats>
        <Stat label="High" value={counts.high} /><Stat label="Medium" value={counts.medium} /><Stat label="Low" value={counts.low} />
        <Stat label="For information" value={counts.info} /><Stat label="With a suggested repair" value={repairable} />
      </Stats>
      {findings.length ? (
        <>
          <Tabs label="Severity" value={filter} onChange={setFilter} tabs={[{ value: "all", label: "All", count: findings.length }, ...["high", "medium", "low", "info"].filter((s) => counts[s]).map((s) => ({ value: s, label: s[0].toUpperCase() + s.slice(1), count: counts[s] }))]} />
          <Card flush>
            <div className="toolbar"><div className="search"><Search size={16} /><input type="search" aria-label="Search issues" placeholder="Search issues or columns" value={text} onChange={(e) => setText(e.target.value)} /></div></div>
            {shown.length ? shown.map((f) => <Finding key={f.id} finding={f} dataset={dataset} />) : <p className="table-empty">No issues match.</p>}</Card>
        </>
      ) : <Card><Empty title="No issues found">None of the checks for missing values, duplicates, types, notation, rules or outliers raised a finding.</Empty></Card>}
      <p className="hint">{engine} Choosing a repair opens a preview. Nothing changes until you approve it.</p>
    </>
  );
}

export default function Diagnostics() {
  return <DatasetPage title="Diagnostics" intro="What is wrong, why it matters, and what you could do about it."
    shows={[[ListChecks, "Every problem", "Ordered by how serious it is"], [CircleHelp, "Why it matters", "The reason, the affected rows and examples"], [Wrench, "A suggested fix", "And what applying it would change"]]}>
    {(dataset, key) => <Findings key={dataset.id} dataset={dataset} dataKey={key} />}</DatasetPage>;
}
