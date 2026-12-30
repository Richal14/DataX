import { Activity, ArrowLeft, ChartNoAxesCombined, Database, Download, FileText, Gauge, RefreshCw, Stethoscope, Wrench } from "lucide-react";
import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { PageHead, Pager, RecordTable } from "../components/data.jsx";
import { Button, Card, Empty, ErrorNotice, Loading, Notice, Select, Stat, Stats, Status, Table, Tag } from "../components/ui.jsx";
import { useDatasets } from "../hooks/useDatasets.jsx";
import { useAction, useResource } from "../hooks/useResource.js";
import { api } from "../services/api.js";
import { bytes, dateTime, num, score } from "../services/format.js";

const LIMIT = 25;
const NEXT = [["/profiling", "Profile", ChartNoAxesCombined], ["/quality", "Quality", Gauge], ["/anomalies", "Anomalies", Activity],
  ["/diagnostics", "Diagnostics", Stethoscope], ["/repair", "Repair", Wrench], ["/reports", "Report", FileText]];

function Preview({ dataset }) {
  const [view, setView] = useState({ only: "all", offset: 0 });
  const key = `rows:${dataset.id}:${dataset.current_version_id}:${view.only}:${view.offset}`;
  const { data, error, loading, reload } = useResource(key, () => api.get(`/datasets/${dataset.id}/rows?limit=${LIMIT}&offset=${view.offset}&only=${view.only}`));
  return (
    <Card title="Data preview" flush actions={
      <Select aria-label="Rows to show" value={view.only} onChange={(e) => setView({ only: e.target.value, offset: 0 })}
        options={[{ value: "all", label: "All rows" }, { value: "missing", label: "Rows with missing values" }, { value: "duplicates", label: "Duplicate groups" }]} />}>
      {error ? <div className="card-body"><ErrorNotice error={error} onRetry={reload} /></div> : loading ? <Loading /> : (
        <><RecordTable columns={data.columns} rows={data.rows} empty="No rows match this view." />
          <Pager offset={view.offset} limit={LIMIT} total={data.total} onChange={(offset) => setView({ ...view, offset })} /></>
      )}
    </Card>
  );
}

/** The answer most people upload a file for: what is wrong with it. */
function Found({ dataset }) {
  const { data, error, loading, reload } = useResource(`diagnostics:${dataset.id}:${dataset.current_version_id}`, () => api.get(`/diagnostics/${dataset.id}`));
  const findings = data?.result.findings || [];
  const link = `/diagnostics?dataset=${dataset.id}`;
  return (
    <Card title="What DataX found" actions={findings.length > 0 && <Link className="btn btn-primary" to={link}>Review and fix</Link>}>
      {error ? <ErrorNotice error={error} onRetry={reload} /> : loading ? <Loading /> : !findings.length ? <p>No issues found in this dataset.</p> : (
        <ul className="list">{findings.slice(0, 5).map((f) => (
          <li key={f.id}><div>{f.title}<p className="hint">{num(f.affected)} affected</p></div><Status value={f.severity} /></li>))}
          {findings.length > 5 && <li><Link to={link}>{findings.length - 5} more</Link></li>}</ul>
      )}
    </Card>
  );
}

export default function DatasetDetail() {
  const id = Number(useParams().id);
  const { datasets, loading, error, reload } = useDatasets();
  const dataset = datasets.find((d) => d.id === id);
  const versions = useResource(dataset ? `versions:${id}:${dataset.current_version_id}` : null, () => api.get(`/datasets/${id}/versions`));
  const { busy, error: failure, run } = useAction();
  const download = (path) => run(() => api.download(path));
  if (loading) return <Loading />;
  if (error) return <ErrorNotice error={error} onRetry={reload} />;
  if (!dataset) return <><PageHead title="Dataset not found" /><Card><Empty icon={Database} title="This dataset does not exist"
    action={<Link className="btn btn-primary" to="/datasets">See all datasets</Link>}>It may have been deleted, or it belongs to another browser.</Empty></Card></>;
  return (
    <>
      <div><Link className="btn btn-ghost back" to="/datasets"><ArrowLeft size={16} />All datasets</Link></div>
      <PageHead title={dataset.name} actions={<>
        {dataset.is_synthetic && <Tag>Synthetic data</Tag>}<Status value={dataset.status} />
        <Button icon={RefreshCw} disabled={dataset.status === "processing"} busy={busy} onClick={() => run(async () => { await api.post(`/datasets/${id}/analyse`); await reload(); })}>Analyse again</Button>
      </>}>{dataset.description || dataset.original_filename}</PageHead>
      {dataset.status === "failed" && <Notice tone="warning">{dataset.error} Choose "Analyse again" to repeat it.</Notice>}
      <ErrorNotice error={failure} />
      <Stats>
        <Stat label="Rows" value={num(dataset.rows)} /><Stat label="Columns" value={num(dataset.columns)} />
        <Stat label="Original file" value={bytes(dataset.file_size)} note={dataset.file_format.toUpperCase()} />
        <Stat label="Quality score" value={score(dataset.quality_score)} note={dataset.quality_score !== null ? "of 100" : "Not scored yet"} />
        <Stat label="Current version" value={dataset.version} note={`Uploaded ${dateTime(dataset.created_at)}`} />
      </Stats>
      <nav className="tiles" aria-label="Examine this dataset">{NEXT.map(([to, label, Icon]) => <Link key={to} to={`${to}?dataset=${id}`}><Icon size={18} />{label}</Link>)}</nav>
      {dataset.status === "ready" && <Found dataset={dataset} />}
      {dataset.ingestion_notes.length > 0 && (
        <Notice><strong>What changed while reading the file</strong><ul>{dataset.ingestion_notes.map((n) => <li key={n}>{n}</li>)}</ul></Notice>
      )}
      <Preview dataset={dataset} />
      <Card title="Versions" hint="Every approved repair adds a version. The original file is never changed." flush
        actions={<Button icon={Download} disabled={busy} onClick={() => download(`/datasets/${id}/original`)}>Original file</Button>}>
        {versions.error ? <div className="card-body"><ErrorNotice error={versions.error} onRetry={versions.reload} /></div> : versions.loading ? <Loading /> : (
          <Table rows={versions.data} columns={[
            { key: "number", label: "Version", render: (v) => <>{v.number} {v.is_current && <Status value="good" label="Current" />}</> },
            { key: "label", label: "Created by" },
            { key: "rows", label: "Rows", align: "right", render: (v) => num(v.rows) }, { key: "columns", label: "Columns", align: "right" },
            { key: "created_at", label: "Created", render: (v) => dateTime(v.created_at) },
            { key: "download", label: "Download", render: (v) => <div className="row">{["csv", "json", "parquet"].map((f) => (
              <Button key={f} variant="ghost" disabled={busy} aria-label={`Download version ${v.number} as ${f}`} onClick={() => download(`/datasets/${id}/download?format=${f}&version_id=${v.id}`)}>{f}</Button>))}</div> },
          ]} />
        )}
      </Card>
    </>
  );
}
