import { Menu, Moon, Sun, X } from "lucide-react";
import { useEffect, useState } from "react";
import { Link, useLocation } from "react-router-dom";
import Logo from "../../components/Logo.jsx";
import { IconButton, MotionButton } from "../../components/ui.jsx";
import { useSession } from "../../hooks/useSession.jsx";
import { useTheme } from "../../hooks/useTheme.jsx";

const SECTIONS = [["product", "Product"], ["features", "Features"], ["how", "How it works"]];

/** Top navigation of the public pages. `action` is the page's own main button. */
export function SiteNav({ action }) {
  const { user } = useSession();
  const { theme, setTheme } = useTheme();
  const { pathname, hash } = useLocation();
  const [open, setOpen] = useState(false);
  const home = user ? "/home" : "/";
  const other = theme === "dark" ? "light" : "dark";
  // Arriving from the documentation: the section exists only after this page has rendered.
  useEffect(() => { if (hash && pathname !== "/docs") document.getElementById(hash.slice(1))?.scrollIntoView(); }, [hash, pathname]);
  return (
    <header className={`site-nav ${open ? "open" : ""}`}>
      <div>
        <Link to={home} aria-label="DataX home" className="site-logo" onClick={() => window.scrollTo(0, 0)}><Logo size={30} /></Link>
        <nav aria-label="Site" onClick={() => setOpen(false)}>
          {SECTIONS.map(([id, label]) => <Link key={id} to={`${home}#${id}`}>{label}</Link>)}
          <Link to="/docs" aria-current={pathname === "/docs" ? "page" : undefined}>Documentation</Link>
        </nav>
        <MotionButton />
        <IconButton icon={theme === "dark" ? Sun : Moon} label={`Use ${other} theme`} onClick={() => setTheme(other)} />
        {user ? <Link className="btn btn-primary" to="/">Open dashboard</Link> : action}
        <button type="button" className="icon-btn site-menu" aria-expanded={open} aria-label={open ? "Close menu" : "Open menu"} onClick={() => setOpen(!open)}>{open ? <X size={20} /> : <Menu size={20} />}</button>
      </div>
    </header>
  );
}

export const SiteFooter = () => (
  <footer className="site-foot"><div><Logo size={24} /><p>Free, open-source software under the MIT licence.</p><Link to="/docs">Documentation</Link></div></footer>
);
