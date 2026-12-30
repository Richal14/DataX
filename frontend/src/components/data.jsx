import { ChevronLeft, ChevronRight, Columns3, Database, FlaskConical, Search, Upload } from "lucide-react";
import { createContext, useContext, useState } from "react";
import { createPortal } from "react-dom";
import { Link } from "react-router-dom";
import { useDatasets, useSelectedDataset } from "../hooks/useDatasets.jsx";
import { useAction, useResource } from "../hooks/useResource.js";
import { useToast } from "../hooks/useToast.jsx";
import { api } from "../services/api.js";
import { bytes, cell, num, plural, score } from "../services/format.js";
import { Button, Empty, ErrorNotice, Loading, Notice, Table, Tag } from "./ui.jsx";
import Popover from "./Popover.jsx";

/** The place in the app header where the current page puts its title. */
export const TitleSlot = createContext(null);

export const Value = ({ value }) => (value === null || value === undefined ? <span className="missing">missing</span>
  : <span className="value" title={String(value).length > 60 ? String(value) : undefined}>{cell(value)}</span>);

/** Raw dataset rows. `flags` maps a row number to the columns to highlight. `page` shows that many at a time. */
export function RecordTable({ columns, rows: all, lead = [], flags = {}, empty, page }) {
  const [offset, setOffset] = useState(0);
  const paged = page && all.length > page;
  const from = offset < all.length ? offset : 0;
  const rows = paged ? all.slice(from, from + page) : all;
  if (!rows.length) return <p className="table-empty">{empty || "No rows."}</p>;
  return (
    <>
    <div className="table-wrap records">
      <table>
        <thead><tr><th className="right">Row</th>{lead.map((l) => <th key={l.label}>{l.label}</th>)}
          {columns.map((c) => <th key={c}><code>{c}</code></th>)}</tr></thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row._row}>
              <td className="right muted">{num(row._row)}</td>
              {lead.map((l) => <td key={l.label} className={l.className}>{l.render(row)}</td>)}
              {columns.map((c) => <td key={c} className={flags[row._row]?.includes(c) ? "flagged" : ""}><Value value={row[c]} /></td>)}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
    {paged && <Pager offset={from} limit={page} total={all.length} onChange={setOffset} />}
    </>
  );
}

export function Pager({ offset, limit, total, onChange }) {
  return (
    <nav className="pager" aria-label="Rows">
      <span>{total ? `${num(offset + 1)}–${num(Math.min(offset + limit, total))} of ${num(total)}` : "0 rows"}</span>
      <button type="button" className="icon-btn" aria-label="Previous rows" disabled={offset === 0}
        onClick={() => onChange(Math.max(0, offset - limit))}><ChevronLeft size={17} /></button>
      <button type="button" className="icon-btn" aria-label="Next rows" disabled={offset + limit >= total}
        onClick={() => onChange(offset + limit)}><ChevronRight size={17} /></button>
    </nav>
  );
}

/** 0-100 score as a number with a bar. Deliberately without good/bad colours: no threshold is claimed. */
export function ScoreBar({ value, label }) {
  return (
    <div className="scorebar" role="img" aria-label={`${label || "Score"} ${score(value)} of 100`}>
      <div><i style={{ width: `${value}%` }} /></div><span>{score(value)}</span>
    </div>
  );
}

export function PageHead({ title, children, actions }) {
  const slot = useContext(TitleSlot);
  return (
    <>
      {slot && createPortal(<h1 title={title}>{title}</h1>, slot)}
      {(children || actions) && <header className="page-head"><p>{children}</p>{actions && <div className="row">{actions}</div>}</header>}
    </>
  );
}

/** A Table with search, an optional filter and a choice of columns. `locked` columns cannot be hidden. */
export function DataTable({ columns, rows, search, filter, label, ...table }) {
  const [text, setText] = useState("");
  const [kind, setKind] = useState("");
  const [hidden, setHidden] = useState(() => new Set(columns.filter((c) => c.hidden).map((c) => c.key)));
  const wanted = text.trim().toLowerCase();
  const shown = rows.filter((r) => (!wanted || search(r).toLowerCase().includes(wanted)) && (!kind || filter.of(r) === kind));
  const toggle = (key) => setHidden((old) => { const next = new Set(old); if (!next.delete(key)) next.add(key); return next; });
  return (
    <>
      <div className="toolbar">
        <div className="search"><Search size={16} /><input type="search" aria-label={`Search ${label}`} placeholder={`Search ${label}`} value={text} onChange={(e) => setText(e.target.value)} /></div>
        {filter && <select aria-label={filter.label} value={kind} onChange={(e) => setKind(e.target.value)}>
          <option value="">{filter.all}</option>{[...new Set(rows.map(filter.of))].sort().map((k) => <option key={k}>{k}</option>)}</select>}
        <Popover button={(props) => <Button icon={Columns3} {...props}>Columns</Button>} label="Columns shown">
          {columns.filter((c) => !c.locked).map((c) => <label key={c.key}><input type="checkbox" checked={!hidden.has(c.key)} onChange={() => toggle(c.key)} />{c.label}</label>)}
        </Popover>
        <span className="hint" role="status">{shown.length === rows.length ? plural(rows.length, label.slice(0, -1)) : `${num(shown.length)} of ${num(rows.length)} ${label}`}</span>
      </div>
      <Table columns={columns.filter((c) => !hidden.has(c.key))} rows={shown} empty={`No ${label} match.`} {...table} />
    </>
  );
}

export const Analysing = ({ name }) => (
  <div className="card scanning" role="status"><div className="scanner" aria-hidden="true">{Array.from({ length: 24 }, (_, i) => <i key={i} />)}</div>
    <h2>Analysing {name}</h2><p className="muted">Profiling columns, scoring quality and screening for anomalies.</p></div>
);

/** Loads built-in synthetic samples and opens the last one, or calls `onLoaded` with it. */
export function SampleButton({ files = ["synthetic_customers.csv"], children = "Try a synthetic sample", onLoaded }) {
  const { reload } = useDatasets();
  const { select } = useSelectedDataset();
  const { busy, error, run } = useAction();
  const toast = useToast();
  const load = async () => {
    const last = await run(async () => { let made; for (const f of files) made = await api.post(`/datasets/samples/${f}`); await reload(); return made; });
    if (last) { toast(files.length > 1 ? "The samples are loaded and being analysed." : `${last.name} is loaded and being analysed.`); (onLoaded || ((d) => select(d.id)))(last); }
  };
  return <><Button icon={FlaskConical} busy={busy} onClick={load}>{children}</Button><ErrorNotice error={error} /></>;
}

/** Space used by this visitor. Measured again whenever a dataset or version is added or removed. */
export function StorageUse() {
  const { datasets } = useDatasets();
  const { data } = useResource(`storage:${datasets.map((d) => `${d.id}.${d.current_version_id}`)}`, () => api.get("/session/storage"));
  if (!data) return <div className="storage" />;
  if (!data.limit) return <div className="storage"><p className="hint">{bytes(data.used)} stored</p></div>;
  const share = data.used / data.limit;
  return (
    <div className="storage">
      <progress aria-label="Storage used" className={share >= 0.8 ? "low" : ""} max="1" value={Math.min(1, share)} />
      <p className="hint">{bytes(data.used)} of {num(data.limit / 1024 ** 2)} MB used</p>
      {share >= 0.8 && <Notice tone="warning">Your space is almost full. Delete a dataset or risk model you no longer need.</Notice>}
    </div>
  );
}

/** Heading and every not-ready state for pages that examine one dataset. */
export function DatasetPage({ title, intro, actions, shows, children }) {
  const { loading, error, reload } = useDatasets();
  const { selected, key } = useSelectedDataset();
  let content;
  if (loading) content = <Loading />;
  else if (error) content = <ErrorNotice error={error} onRetry={reload} />;
  else if (!selected) {
    content = (
      <div className="card"><Empty icon={Database} title="No datasets yet" shows={shows}
        action={<><Link className="btn btn-primary" to="/datasets"><Upload size={16} />Upload a dataset</Link><SampleButton /></>}>
        Upload a CSV, TSV, Excel, JSON or Parquet file, or try a synthetic sample. Results appear here once it has been analysed.
      </Empty></div>
    );
  } else if (key === null) content = <Analysing name={selected.name} />;
  else content = children(selected, key);
  return (
    <>
      <PageHead title={title} actions={selected && (
        <>
          {selected.is_synthetic && <Tag>Synthetic data</Tag>}
          {actions?.(selected)}
        </>
      )}>{intro}</PageHead>
      {selected?.status === "failed" && <Notice tone="warning">{selected.error} <Link to={`/datasets/${selected.id}`}>Open the dataset</Link> to analyse it again.</Notice>}
      {content}
    </>
  );
}
