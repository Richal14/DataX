import { AlertTriangle, ArrowDown, ArrowUp, CheckCircle2, ChevronsUpDown, CircleAlert, Info, LoaderCircle, Pause, Play, X } from "lucide-react";
import * as m from "motion/react-m";
import { useEffect, useId, useRef, useState } from "react";
import { useTheme } from "../hooks/useTheme.jsx";

export function Button({ variant = "secondary", busy, icon: Icon, children, disabled, className = "", ...props }) {
  return (
    <button type="button" className={`btn btn-${variant} ${className}`} disabled={disabled || busy} {...props}>
      {busy ? <LoaderCircle size={16} className="spin" /> : Icon && <Icon size={16} />}
      {children}
    </button>
  );
}

export function IconButton({ icon: Icon, label, ...props }) {
  return <button type="button" className="icon-btn" aria-label={label} title={label} {...props}><Icon size={17} /></button>;
}

export function Card({ title, hint, actions, children, className = "", flush }) {
  return (
    <section className={`card ${className}`}>
      {(title || actions) && (
        <header className="card-head">
          <div><h2>{title}</h2>{hint && <p className="hint">{hint}</p>}</div>
          {actions && <div className="row">{actions}</div>}
        </header>
      )}
      <div className={flush ? "" : "card-body"}>{children}</div>
    </section>
  );
}

const TONES = {
  good: ["good", CheckCircle2], ready: ["good", CheckCircle2], approved: ["good", CheckCircle2],
  high: ["critical", AlertTriangle], failed: ["critical", AlertTriangle], critical: ["critical", AlertTriangle],
  medium: ["serious", CircleAlert], moderate: ["serious", CircleAlert], warning: ["warning", CircleAlert],
  low: ["warning", CircleAlert], pending: ["warning", CircleAlert], processing: ["neutral", LoaderCircle],
};
/** Status is always icon + words; colour only supports it. */
export function Status({ value, label }) {
  const text = label || value.replaceAll("_", " ");
  const [tone, Icon] = TONES[value] || ["neutral", Info];
  return (
    <span className={`status status-${tone}`}>
      <Icon size={13} className={value === "processing" ? "spin" : ""} />{text[0].toUpperCase() + text.slice(1)}
    </span>
  );
}
export const Tag = ({ children }) => <span className="tag">{children}</span>;

export function Notice({ tone = "info", children, action }) {
  const Icon = tone === "error" || tone === "warning" ? AlertTriangle : tone === "good" ? CheckCircle2 : Info;
  return (
    <div className={`notice notice-${tone}`} role={tone === "error" ? "alert" : undefined}>
      <Icon size={17} /><div>{children}</div>{action}
    </div>
  );
}
export const ErrorNotice = ({ error, onRetry }) => error && (
  <Notice tone="error" action={onRetry && <Button variant="ghost" onClick={onRetry}>Try again</Button>}>{error.message}</Notice>
);

/** Placeholder shapes for a short wait. Pass a label when there is something worth saying about it. */
export function Loading({ label, full }) {
  if (!label) return <div className="skeleton" role="status"><span className="visually-hidden">Loading</span><i /><i /><i /></div>;
  return <div className={`loading ${full ? "loading-full" : ""}`} role="status"><LoaderCircle size={20} className="spin" />{label}</div>;
}

/** `shows` lists what will appear here; `slim` is one line for use beside other cards. */
export function Empty({ icon: Icon, title, children, action, shows, slim }) {
  return (
    <div className={`empty ${slim ? "slim" : ""}`}>
      {Icon && <span className="empty-icon"><Icon size={slim ? 19 : 26} strokeWidth={1.7} /></span>}
      <div className="empty-text"><h3>{title}</h3>{children && <p>{children}</p>}</div>
      {action && <div className="row center">{action}</div>}
      {shows && <ul className="empty-shows">{shows.map(([Mark, name, text]) => <li key={name}><Mark size={18} /><strong>{name}</strong><span>{text}</span></li>)}</ul>}
    </div>
  );
}

/** A button for something that cannot be undone: it asks first. `onConfirm` returns false to keep the question open. */
/** Starts or stops all movement on the site. While it is off, wide screens spell out what the button does. */
export function MotionButton() {
  const { motion, setMotion } = useTheme();
  const label = motion ? "Pause motion" : "Play motion";
  const Icon = motion ? Pause : Play;
  return <button type="button" className={motion ? "icon-btn" : "btn btn-secondary motion-btn"} aria-label={label} title={label} onClick={() => setMotion(!motion)}><Icon size={17} />{!motion && <span>{label}</span>}</button>;
}

export function ConfirmButton({ title, text, confirm, busy, error, onConfirm, children, ...props }) {
  const [asking, setAsking] = useState(false);
  return (
    <>
      <Button variant="danger" busy={busy} onClick={() => setAsking(true)} {...props}>{children}</Button>
      {asking && (
        <Modal title={title} onClose={() => setAsking(false)} footer={<><Button onClick={() => setAsking(false)}>Cancel</Button>
          <Button variant="danger" busy={busy} onClick={async () => { if (await onConfirm() !== false) setAsking(false); }}>{confirm}</Button></>}>
          <p>{text}</p><ErrorNotice error={error} />
        </Modal>
      )}
    </>
  );
}

export function Field({ label, help, children }) {
  return <label className="field"><span>{label}</span>{children}{help && <small>{help}</small>}</label>;
}

export function Select({ options, placeholder, ...props }) {
  return (
    <select {...props}>
      {placeholder !== undefined && <option value="">{placeholder}</option>}
      {options.map((o) => (typeof o === "object" ? <option key={o.value} value={o.value}>{o.label}</option>
        : <option key={o} value={o}>{o}</option>))}
    </select>
  );
}

export function CheckList({ options, selected, onChange, legend }) {
  const toggle = (name) => onChange(selected.includes(name) ? selected.filter((s) => s !== name) : [...selected, name]);
  return (
    <fieldset className="checklist">
      <legend>{legend}</legend>
      <div>
        {options.map((o) => (
          <label key={o.value ?? o}>
            <input type="checkbox" checked={selected.includes(o.value ?? o)} onChange={() => toggle(o.value ?? o)} />
            <code>{o.value ?? o}</code>{o.note && <small>{o.note}</small>}
          </label>
        ))}
      </div>
    </fieldset>
  );
}

export function Tabs({ tabs, value, onChange, label }) {
  const line = useId();
  const move = (event) => {
    const step = { ArrowRight: 1, ArrowLeft: -1 }[event.key];
    if (!step) return;
    const next = (tabs.findIndex((t) => t.value === value) + step + tabs.length) % tabs.length;
    onChange(tabs[next].value);
    event.currentTarget.children[next].focus();
  };
  return (
    <div className="tabs" role="tablist" aria-label={label} onKeyDown={move}>
      {tabs.map((t) => (
        <button key={t.value} type="button" role="tab" aria-selected={t.value === value} tabIndex={t.value === value ? 0 : -1}
          onClick={() => onChange(t.value)}>{t.label}{t.count !== undefined && <span className="count">{t.count}</span>}
          {t.value === value && <m.span layoutId={line} className="tab-line" transition={{ duration: 0.25, ease: [0.22, 1, 0.36, 1] }} />}</button>
      ))}
    </div>
  );
}

export function Stat({ label, value, note }) {
  return <div className="stat"><dt>{label}</dt><dd>{value}</dd>{note && <p>{note}</p>}</div>;
}
export const Stats = ({ children }) => <dl className="stats">{children}</dl>;

export function Modal({ title, onClose, children, footer }) {
  const ref = useRef(null);
  const id = useId();
  useEffect(() => {
    const dialog = ref.current;
    dialog.showModal();
    return () => dialog.close();
  }, []);
  return (
    <dialog ref={ref} aria-labelledby={id} onCancel={(e) => { e.preventDefault(); onClose(); }}
      onMouseDown={(e) => e.target === ref.current && onClose()}>
      <div className="modal">
        <header><h2 id={id}>{title}</h2><IconButton icon={X} label="Close" onClick={onClose} /></header>
        <div className="modal-body">{children}</div>
        {footer && <footer className="row">{footer}</footer>}
      </div>
    </dialog>
  );
}

const compare = (a, b) => (typeof a === "number" && typeof b === "number" ? a - b : String(a).localeCompare(String(b), "en", { numeric: true }));

/** columns: [{ key, label, align, render(row), sort(row) }]. A column with `sort` can be ordered; missing values stay last. */
export function Table({ columns, rows: given, rowKey = (row, i) => row.id ?? i, onRow, selected, empty = "Nothing to show." }) {
  const [order, setOrder] = useState(null);
  const by = order && columns.find((c) => c.key === order.key)?.sort;
  const blank = (v) => v === null || v === undefined;
  const rows = by ? [...given].sort((a, b) => {
    const x = by(a), y = by(b);
    return blank(x) || blank(y) ? blank(x) - blank(y) : order.step * compare(x, y);
  }) : given;
  const turn = (key) => setOrder(order?.key !== key ? { key, step: 1 } : order.step === 1 ? { key, step: -1 } : null);
  if (!rows.length) return <p className="table-empty">{empty}</p>;
  return (
    <div className="table-wrap">
      <table>
        <thead><tr>{columns.map((c) => {
          const step = order?.key === c.key ? order.step : 0;
          const Arrow = step === 1 ? ArrowUp : step === -1 ? ArrowDown : ChevronsUpDown;
          return (
            <th key={c.key} className={c.align === "right" ? "right" : ""} aria-sort={c.sort && (step === 1 ? "ascending" : step === -1 ? "descending" : "none")}>
              {c.sort ? <button type="button" className="sorter" onClick={() => turn(c.key)}>{c.label}<Arrow size={13} /></button> : c.label}</th>
          );
        })}</tr></thead>
        <tbody>
          {rows.map((row, i) => {
            const key = rowKey(row, i);
            return (
              <tr key={key} className={`${onRow ? "clickable" : ""} ${selected !== undefined && selected === key ? "selected" : ""}`}
                onClick={onRow && (() => onRow(row))}>
                {columns.map((c) => (
                  <td key={c.key} className={c.align === "right" ? "right" : ""}>{c.render ? c.render(row) : row[c.key]}</td>
                ))}
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
