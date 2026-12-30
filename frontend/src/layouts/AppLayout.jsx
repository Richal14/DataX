import {
  Activity, ChartNoAxesCombined, Database, FileText, Gauge, LayoutDashboard, Settings, Shuffle, Stethoscope, Workflow, Wrench,
} from "lucide-react";
import { AnimatePresence } from "motion/react";
import * as m from "motion/react-m";
import { useEffect, useId, useState } from "react";
import { Link, NavLink, useLocation } from "react-router-dom";
import Backdrop from "../components/Backdrop.jsx";
import { TitleSlot } from "../components/data.jsx";
import Logo from "../components/Logo.jsx";
import AppHeader from "./AppHeader.jsx";

const GROUPS = [
  ["Monitor", [["/", "Overview", LayoutDashboard], ["/datasets", "Datasets", Database]]],
  ["Investigate", [["/profiling", "Data Profiling", ChartNoAxesCombined], ["/quality", "Quality Assessment", Gauge],
    ["/anomalies", "Anomaly Detection", Activity], ["/drift", "Data Drift", Shuffle], ["/pipeline", "Pipeline Monitoring", Workflow]]],
  ["Resolve", [["/diagnostics", "Diagnostics", Stethoscope], ["/repair", "Data Repair", Wrench], ["/reports", "Reports", FileText]]],
];
const SETTINGS = ["/settings", "Settings", Settings];
const LINKS = [...GROUPS.flatMap(([, links]) => links), SETTINGS];
const COLLAPSED = "datax.sidebar";

function Navigation({ collapsed, onNavigate }) {
  const marker = useId();
  const [tip, setTip] = useState(null);
  const item = ([to, label, Icon]) => {
    const show = (e) => { const box = e.currentTarget.getBoundingClientRect(); setTip({ label, y: box.top + box.height / 2 }); };
    return (
      <NavLink key={to} to={to} end={to === "/"} onClick={() => { setTip(null); onNavigate?.(); }} aria-label={label}
        {...(collapsed && { onMouseEnter: show, onFocus: show, onMouseLeave: () => setTip(null), onBlur: () => setTip(null) })}>
        {({ isActive }) => <>{isActive && <m.span layoutId={marker} className="nav-active" transition={{ duration: 0.3, ease: [0.22, 1, 0.36, 1] }} />}
          <Icon size={18} /><span className="label">{label}</span></>}
      </NavLink>
    );
  };
  return (
    <>
      <div className="side-brand"><Link to="/" aria-label="DataX overview" onClick={onNavigate}><Logo size={30} mark={collapsed} /></Link></div>
      <nav aria-label="Main">{GROUPS.map(([name, links]) => [<div key={name} className="group">{name}</div>, ...links.map(item)])}</nav>
      <nav className="side-foot" aria-label="Preferences">{item(SETTINGS)}</nav>
      {collapsed && tip && <div className="nav-tip" style={{ top: tip.y }} aria-hidden="true">{tip.label}</div>}
    </>
  );
}

export default function AppLayout({ children }) {
  const { pathname } = useLocation();
  const [drawer, setDrawer] = useState(false);
  const [collapsed, setCollapsed] = useState(() => localStorage.getItem(COLLAPSED) === "collapsed");
  const [slot, setSlot] = useState(null);
  const section = pathname.split("/")[1];
  const here = LINKS.find(([to]) => (to === "/" ? pathname === "/" : pathname.startsWith(to)))?.[1];
  useEffect(() => {
    window.scrollTo({ top: 0, behavior: "instant" });
    document.title = here ? `${here} | DataX` : "Page not found | DataX";
  }, [pathname, here]);
  useEffect(() => {
    if (!drawer) return undefined;
    const escape = (e) => e.key === "Escape" && setDrawer(false);
    const wide = window.matchMedia("(min-width: 901px)"); // the fixed sidebar is back, as after turning a tablet
    const close = () => wide.matches && setDrawer(false);
    document.addEventListener("keydown", escape);
    wide.addEventListener("change", close);
    return () => { document.removeEventListener("keydown", escape); wide.removeEventListener("change", close); };
  }, [drawer]);
  const collapse = () => { localStorage.setItem(COLLAPSED, collapsed ? "open" : "collapsed"); setCollapsed(!collapsed); };

  return (
    <TitleSlot.Provider value={slot}>
      <Backdrop quiet />
      <a className="skip" href="#content">Skip to content</a>
      <div className={`shell ${collapsed ? "collapsed" : ""}`}>
        <aside className="sidebar"><Navigation collapsed={collapsed} /></aside>
        <div inert={drawer} style={{ minWidth: 0 }}>
          <AppHeader title={here} titleRef={setSlot} onMenu={() => setDrawer(true)} onCollapse={collapse} collapsed={collapsed} />
          <main className="main" id="content" tabIndex={-1} style={{ outline: "none" }}><div className="page" key={section}>{children}</div></main>
        </div>
      </div>
      <AnimatePresence>
        {drawer && <m.button key="scrim" type="button" className="scrim" aria-label="Close menu" onClick={() => setDrawer(false)} initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} />}
        {drawer && <m.aside key="drawer" className="sidebar drawer" initial={{ x: -280 }} animate={{ x: 0 }} exit={{ x: -280 }} transition={{ duration: 0.28, ease: [0.22, 1, 0.36, 1] }}
          onAnimationStart={() => document.querySelector(".drawer a")?.focus()}><Navigation onNavigate={() => setDrawer(false)} /></m.aside>}
      </AnimatePresence>
    </TitleSlot.Provider>
  );
}
