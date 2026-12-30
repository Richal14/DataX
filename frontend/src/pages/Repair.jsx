import { ArrowLeft, ArrowRight, Check, Download, Eye, Undo2, Wrench, X } from "lucide-react";
import { useEffect, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { DatasetPage, RecordTable, Value } from "../components/data.jsx";
import { Button, Card, Empty, ErrorNotice, Field, Loading, Notice, Select, Status, Table, Tabs } from "../components/ui.jsx";
import { useDatasets } from "../hooks/useDatasets.jsx";
import { Ring } from "../components/visual.jsx";
import { useToast } from "../hooks/useToast.jsx";
import { useAction, useResource } from "../hooks/useResource.js";
import { api } from "../services/api.js";
import { dateTime, eventName, num, plural, score } from "../services/format.js";
import { Finding } from "./Diagnostics.jsx";

const ACTIONS = [
  { value: "impute_median", label: "Fill missing with the median" }, { value: "impute_mode", label: "Fill missing with the most frequent value" },
  { value: "impute_constant", label: "Fill missing with a value" }, { value: "drop_missing_rows", label: "Remove rows where it is missing" },
  { value: "convert_type", label: "Convert the type" }, { value: "standardize_categories", label: "Standardise spellings" }, { value: "drop_column", label: "Remove the column" },
];

function CustomRepair({ columns, busy, error, onPropose }) {
  const [form, setForm] = useState({ action: "impute_constant", column: columns[0], value: "", target: "numeric", on_error: "keep" });
  const bind = (name) => ({ value: form[name], onChange: (e) => setForm({ ...form, [name]: e.target.value }) });
  const submit = (e) => {
    e.preventDefault();
    onPropose(form.action, { column: form.column, ...(form.action === "impute_constant" && { value: form.value }), ...(form.action === "convert_type" && { target: form.target, on_error: form.on_error }) });
  };
  return (
    <Card title="Choose a repair yourself">
      <form className="form" onSubmit={submit}>
        <Field label="Column"><Select {...bind("column")} options={columns} /></Field>
        <Field label="Repair"><Select {...bind("action")} options={ACTIONS} /></Field>
        {form.action === "impute_constant" && <Field label="Value"><input required {...bind("value")} /></Field>}
        {form.action === "convert_type" && <><Field label="Target type"><Select {...bind("target")} options={["numeric", "datetime", "boolean"]} /></Field>
          <Field label="Values that cannot be converted"><Select {...bind("on_error")} options={[{ value: "keep", label: "Keep as they are" }, { value: "null", label: "Set to missing" }]} /></Field></>}
        <ErrorNotice error={error} />
        <Button type="submit" icon={Eye} busy={busy}>Preview</Button>
      </form>
    </Card>
  );
}

function DuplicateReview({ dataset, dataKey, busy, error, onPropose, onClose }) {
  const { data, error: failure, loading } = useResource(`duplicates:${dataKey}`, () => api.get(`/datasets/${dataset.id}/duplicates`));
  const [kept, setKept] = useState(() => new Set());
  if (failure) return <ErrorNotice error={failure} />;
  if (loading) return <Loading />;
  const complete = data.total === data.rows.length;
  const chosen = data.rows.filter((r) => !kept.has(r._row)).map((r) => r._row);
  const toggle = (row) => setKept((old) => { const next = new Set(old); if (!next.delete(row)) next.add(row); return next; });
  return (
    <Card title="Review duplicate rows" flush hint={`${plural(data.total, "row")} repeat an earlier row. Clear the box of any row you want to keep.${complete ? "" : ` The first ${data.rows.length} are listed; removing selected rows covers only these.`}`}
      actions={<Button icon={ArrowLeft} variant="ghost" onClick={onClose}>Back</Button>}>
      <RecordTable columns={data.columns} rows={data.rows} empty="This version has no duplicate rows." lead={[
        { label: "Remove", render: (r) => <input type="checkbox" aria-label={`Remove row ${r._row}`} checked={!kept.has(r._row)} onChange={() => toggle(r._row)} /> },
        { label: "Repeats", render: (r) => `row ${num(r._first)}` }]} />
      <div className="card-body stack"><ErrorNotice error={error} />
        <div className="row"><Button variant="primary" icon={Eye} busy={busy} disabled={!chosen.length} onClick={() => onPropose("remove_duplicates", { rows: chosen })}>Preview removing {plural(chosen.length, "row")}</Button>
          {!complete && <Button disabled={busy} onClick={() => onPropose("remove_duplicates", {})}>Preview removing all {num(data.total)}</Button>}</div></div>
    </Card>
  );
}

function Proposal({ id, onChanged }) {
  const { data: repair, error, loading, reload, setData } = useResource(`repair:${id}`, () => api.get(`/repairs/${id}`));
  const [note, setNote] = useState("");
  const action = useAction();
  const toast = useToast();
  if (error) return <ErrorNotice error={error} onRetry={reload} />;
  if (loading) return <Loading />;
  const p = repair.preview;
  const decide = (verb, body) => action.run(async () => {
    setData(await api.post(`/repairs/${id}/${verb}`, body));
    toast({ approve: "Repair approved. A new version was created.", reject: "Repair rejected. Nothing was changed.", rollback: "Repair rolled back." }[verb]);
    await onChanged();
  });
  const side = (name, at, quality, rows, missing) => (
    <div className={`compare-side ${at}`}><span className="hint">{name}</span>
      <div className="score-panel" style={{ gap: 18 }}><Ring value={quality} size={84} width={8} label={`Quality score ${name.toLowerCase()}`} />
        <dl style={{ flex: "1 1 150px" }}><dt>Rows</dt><dd>{num(rows)}</dd>{missing !== null && <><dt>Missing in changed columns</dt><dd>{num(missing)}</dd></>}</dl></div></div>
  );
  const sum = (key) => (p.columns.length ? p.columns.reduce((total, c) => total + c[key], 0) : null);
  return (
    <div className="stack">
      <Card title={repair.title} hint={`Proposed ${dateTime(repair.created_at)}`} actions={<Status value={repair.is_stale ? "warning" : repair.status === "pending" ? "pending" : repair.status} label={repair.is_stale ? "Out of date" : repair.status === "pending" ? "Waiting for your decision" : undefined} />}>
        <div className="stack">
          <div className="compare">{side("Before", "", p.quality_before, p.rows_before, sum("missing_before"))}<ArrowRight size={22} />{side("After", "now", p.quality_after, p.rows_after, sum("missing_after"))}</div>
          <div className="finding-meta"><span>Cells changed <b>{num(p.changed_cells)}</b></span><span>Rows removed <b>{num(p.removed_rows)}</b></span>
            <span>Quality score <b>{score(p.quality_before)} to {score(p.quality_after)}</b></span></div>
          <p className="hint">A higher score is not proof of a better dataset. Filled-in values count as complete even though they are estimates.</p>
          {p.removed_columns.length > 0 && <Notice tone="warning">Removes the column {p.removed_columns.join(", ")}.</Notice>}
          {repair.status === "pending" && (repair.is_stale
            ? <Notice tone="warning">The dataset has changed since this preview, so it can no longer be approved. Create a new preview, and reject this one to clear it.</Notice>
            : <Field label="Note for the audit log (optional)"><input value={note} maxLength={1000} onChange={(e) => setNote(e.target.value)} /></Field>)}
          <ErrorNotice error={action.error} />
          {repair.status === "pending" && <div className="row">
            <Button variant="primary" icon={Check} busy={action.busy} disabled={repair.is_stale} onClick={() => decide("approve", { note })}>Approve and apply</Button>
            <Button icon={X} disabled={action.busy} onClick={() => decide("reject", { note })}>Reject</Button></div>}
          {repair.status !== "pending" && <div className="row between">
            <p className="muted">{repair.status === "rejected" ? "Rejected" : "Approved"} {dateTime(repair.decided_at)}{repair.rolled_back_at && `, rolled back ${dateTime(repair.rolled_back_at)}`}.{repair.note && ` Note: ${repair.note}`}</p>
            {repair.can_roll_back && <Button icon={Undo2} busy={action.busy} onClick={() => decide("rollback")}>Roll back</Button>}</div>}
        </div>
      </Card>
      {p.changes.length > 0 && <Card title="Before and after" hint={p.changed_cells > p.changes.length ? `First ${p.changes.length} of ${num(p.changed_cells)} changed cells` : undefined} flush>
        <Table rows={p.changes} rowKey={(c) => `${c.row}.${c.column}`} columns={[
          { key: "row", label: "Row", align: "right", render: (c) => num(c.row) }, { key: "column", label: "Column", render: (c) => <code>{c.column}</code> },
          { key: "before", label: "Before", render: (c) => <code className="before"><Value value={c.before} /></code> }, { key: "after", label: "After", render: (c) => <code className="after"><Value value={c.after} /></code> }]} /></Card>}
      {p.columns.length > 0 && <Card title="Effect on columns" flush><Table rows={p.columns} rowKey={(c) => c.column} columns={[
        { key: "column", label: "Column", render: (c) => <code>{c.column}</code> }, { key: "type", label: "Stored type", render: (c) => (c.type_before === c.type_after ? c.type_after : `${c.type_before} to ${c.type_after}`) },
        { key: "changed", label: "Changed", align: "right", render: (c) => num(c.changed) }, { key: "missing", label: "Missing", align: "right", render: (c) => `${num(c.missing_before)} to ${num(c.missing_after)}` },
        { key: "mean", label: "Mean", align: "right", render: (c) => (c.mean_after === null ? "–" : `${num(c.mean_before)} to ${num(c.mean_after)}`) }]} /></Card>}
      {p.removed_rows > 0 && <Card title="Removed rows" hint={p.removed_rows > p.removed_row_sample.length ? `First ${p.removed_row_sample.length} of ${num(p.removed_rows)}` : undefined} flush>
        <RecordTable columns={Object.keys(p.removed_row_sample[0]).filter((k) => k !== "_row")} rows={p.removed_row_sample} /></Card>}
    </div>
  );
}

function Suggestions({ dataset, dataKey }) {
  const { data, error, loading, reload } = useResource(dataKey && `diagnostics:${dataKey}`, () => api.get(`/diagnostics/${dataset.id}`));
  if (error) return <ErrorNotice error={error} onRetry={reload} />;
  if (loading) return <Loading />;
  const findings = data.result.findings.filter((f) => f.repairs.length);
  return <Card title="Suggested repairs" hint="Each opens a preview. Nothing changes until you approve it." flush>
    <div style={{ marginTop: 12 }}>{findings.length ? findings.map((f) => <Finding key={f.id} finding={f} dataset={dataset} />)
      : <Empty icon={Check} title="No repairs to suggest">The current version has no issue with a safe automatic repair.</Empty>}</div></Card>;
}

function Workbench({ dataset, dataKey }) {
  const { repairId } = useParams();
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const { reload: reloadDatasets } = useDatasets();
  const repairs = useResource(`repairs:${dataset.id}`, () => api.get(`/repairs?dataset_id=${dataset.id}`));
  const audit = useResource(`audit:${dataset.id}`, () => api.get(`/audit?dataset_id=${dataset.id}`));
  const profile = useResource(`profile:${dataKey}`, () => api.get(`/profiling/${dataset.id}`));
  const [tab, setTab] = useState("suggested");
  const proposal = useAction();
  const { reload: reloadRepairs } = repairs;
  const { reload: reloadAudit } = audit;
  useEffect(() => { reloadRepairs(); reloadAudit(); }, [repairId, dataKey, reloadRepairs, reloadAudit]);

  const home = `/repair?dataset=${dataset.id}`;
  const propose = async (action, body) => {
    const created = await proposal.run(() => api.post(`/datasets/${dataset.id}/repairs`, { action, params: body }));
    if (created) navigate(`/repair/${created.id}?dataset=${dataset.id}`);
  };
  if (repairId) {
    return <><div><Link className="btn btn-ghost" to={home}><ArrowLeft size={16} />All repairs</Link></div>
      <Proposal key={repairId} id={repairId} onChanged={async () => { await reloadDatasets(); }} /></>;
  }
  if (params.get("review") === "duplicates") {
    return <DuplicateReview key={dataKey} dataset={dataset} dataKey={dataKey} busy={proposal.busy} error={proposal.error} onPropose={propose} onClose={() => navigate(home)} />;
  }
  const list = repairs.data || [];
  const columns = profile.data?.result.column_profiles.map((c) => c.name);
  return (
    <>
      <ErrorNotice error={repairs.error || audit.error} />
      <Tabs label="Repair views" value={tab} onChange={setTab} tabs={[{ value: "suggested", label: "Suggested" }, { value: "history", label: "Repair history", count: list.length }, { value: "audit", label: "Audit log", count: audit.data?.length }]} />
      {tab === "suggested" && <div className="split">
        {columns ? <CustomRepair key={dataKey} columns={columns} busy={proposal.busy} error={proposal.error} onPropose={propose} /> : <Loading />}
        <Suggestions dataset={dataset} dataKey={dataKey} /></div>}
      {tab === "history" && <Card flush>{list.length ? <Table rows={list} onRow={(r) => navigate(`/repair/${r.id}?dataset=${dataset.id}`)} columns={[
        { key: "title", label: "Repair", render: (r) => <Link to={`/repair/${r.id}?dataset=${dataset.id}`}>{r.title}</Link> },
        { key: "status", label: "Status", render: (r) => <Status value={r.is_stale ? "warning" : r.status} label={r.is_stale ? "Out of date" : undefined} /> },
        { key: "cells", label: "Cells changed", align: "right", render: (r) => num(r.summary.changed_cells) }, { key: "rows", label: "Rows removed", align: "right", render: (r) => num(r.summary.removed_rows) },
        { key: "proposed", label: "Proposed", render: (r) => dateTime(r.created_at) }, { key: "decided", label: "Decided", render: (r) => dateTime(r.decided_at) }]} />
        : <Empty icon={Wrench} title="No repairs yet">Preview a suggestion to create the first one.</Empty>}</Card>}
      {tab === "audit" && <Card hint="Entries are added by the server and cannot be edited here." title="Audit log" flush><Table rows={audit.data || []} columns={[
        { key: "created_at", label: "Time", render: (a) => dateTime(a.created_at) }, { key: "action", label: "Event", render: (a) => eventName(a.action) },
        { key: "message", label: "Detail", render: (a) => <>{a.message}{a.detail.note && <div className="hint">Note: {a.detail.note}</div>}</> }]} /></Card>}
    </>
  );
}

export default function Repair() {
  const { busy, error, run } = useAction();
  return <DatasetPage title="Data Repair" intro="Preview a repair, then approve or reject it. The original upload is never changed."
    shows={[[Eye, "Preview", "Every cell a repair would change, before and after"], [Check, "Decide", "Approve or reject it, with a note"], [Undo2, "Roll back", "Return to any earlier version"]]}
    actions={(d) => <Button icon={Download} busy={busy} disabled={d.status === "processing"} onClick={() => run(() => api.download(`/datasets/${d.id}/download?format=csv`))}>Download version {d.version}</Button>}>
    {(dataset, key) => <><ErrorNotice error={error} /><Workbench key={dataset.id} dataset={dataset} dataKey={key} /></>}</DatasetPage>;
}
