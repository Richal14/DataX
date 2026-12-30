import { Bell, BookOpen, House, Menu, Moon, PanelLeft, Settings, ShieldCheck, Sun } from "lucide-react";
import { useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import Popover from "../components/Popover.jsx";
import { IconButton, Select } from "../components/ui.jsx";
import { useDatasets, useSelectedDataset } from "../hooks/useDatasets.jsx";
import { useResource } from "../hooks/useResource.js";
import { useSession } from "../hooks/useSession.jsx";
import { useTheme } from "../hooks/useTheme.jsx";
import { api } from "../services/api.js";
import { ago, date, dateTime, eventName } from "../services/format.js";

// Pages that examine one dataset at a time.
const PER_DATASET = /^\/(profiling|quality|anomalies|diagnostics|repair|reports)?(\/|$)/;
const SEEN = "datax.seen";

function DatasetSwitch() {
  const { datasets } = useDatasets();
  const { selected, select } = useSelectedDataset();
  const { pathname } = useLocation();
  const navigate = useNavigate();
  if (!selected || !PER_DATASET.test(pathname)) return null;
  // One repair belongs to one dataset, so switching there goes back to the list of repairs.
  const change = (id) => (/^\/repair\/./.test(pathname) ? navigate(`/repair?dataset=${id}`) : select(id));
  return (
    <div className="head-dataset">
      <time dateTime={selected.analysed_at || undefined} title={dateTime(selected.analysed_at)}>
        {selected.status === "processing" ? "Analysing" : selected.analysed_at ? `Analysed ${ago(selected.analysed_at)}` : "Not analysed"}</time>
      <Select aria-label="Dataset" className="dataset-select" value={selected.id} onChange={(e) => change(Number(e.target.value))}
        options={datasets.map((d) => ({ value: d.id, label: `${d.name} (v${d.version})` }))} />
    </div>
  );
}

/** What has happened to the person's data, from the audit log. */
function Activity() {
  const { datasets } = useDatasets();
  const { pathname } = useLocation();
  const stamp = datasets.map((d) => `${d.id}.${d.current_version_id}.${d.status}`).join();
  const { data, error } = useResource(`activity:${stamp}:${pathname}`, () => api.get("/audit"));
  const [seen, setSeen] = useState(() => Number(localStorage.getItem(SEEN)) || 0);
  const [before, setBefore] = useState(seen);
  const [kept, setKept] = useState([]);
  if (data && data !== kept) setKept(data);
  const entries = kept.slice(0, 12);
  const newest = entries[0]?.id || 0;
  // Ids restart when the server's data is replaced, so a stored id above the newest one means nothing.
  const fresh = entries.filter((e) => e.id > (seen > newest ? 0 : seen)).length;
  const open = () => { setBefore(seen > newest ? 0 : seen); setSeen(newest); localStorage.setItem(SEEN, newest); };
  return (
    <Popover label="Notifications" onOpen={open} button={(props) => (
      <button type="button" className="icon-btn" aria-label={fresh ? `Notifications, ${fresh} new` : "Notifications"} title="Notifications" {...props}><Bell size={18} />{fresh > 0 && <span className="dot" />}</button>)}>
      <header><strong>Notifications</strong><span className="hint">What has happened to your data</span></header>
      {entries.length ? <ul>{entries.map((e) => <li key={e.id} className={e.id > before ? "fresh" : ""}>{e.message}<p>{[eventName(e.action), e.dataset_name, ago(e.created_at)].filter(Boolean).join(", ")}</p></li>)}</ul>
        : <ul><li className="muted">{error ? error.message : "Nothing yet."}</li></ul>}
    </Popover>
  );
}

export default function AppHeader({ title, titleRef, onMenu, onCollapse, collapsed }) {
  const { user } = useSession();
  const { theme, setTheme } = useTheme();
  const other = theme === "dark" ? "light" : "dark";
  return (
    <header className="app-head">
      <button type="button" className="icon-btn menu-btn" aria-label="Open menu" onClick={onMenu}><Menu size={19} /></button>
      <button type="button" className="icon-btn collapse-btn" aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"} title={collapsed ? "Expand sidebar" : "Collapse sidebar"} aria-expanded={!collapsed} onClick={onCollapse}><PanelLeft size={18} /></button>
      <div className="head-title" data-title={title} ref={titleRef} />
      <DatasetSwitch />
      <IconButton icon={theme === "dark" ? Sun : Moon} label={`Use ${other} theme`} onClick={() => setTheme(other)} />
      <Activity />
      <Popover label="Your session" button={(props) => <button type="button" className="avatar" aria-label="Your session" title="Your session" {...props}><ShieldCheck size={18} /></button>}>
        {(close) => <>
          <header><strong>Private to this browser</strong><span className="hint">No account needed. {user.temporary_storage ? "Your files are removed when this free site sleeps or restarts." : `Your files are kept until ${date(user.expires_at)}.`}</span></header>
          <div className="menu" onClick={close}>
            <Link to="/settings"><Settings size={17} />Settings and your data</Link>
            <Link to="/docs"><BookOpen size={17} />Documentation</Link>
            <Link to="/home"><House size={17} />About DataX</Link>
          </div></>}
      </Popover>
    </header>
  );
}
