import { AnimatePresence } from "motion/react";
import * as m from "motion/react-m";
import { useEffect, useRef, useState } from "react";

/** A panel that opens under its button and closes on Escape, an outside click or `close()`. */
export default function Popover({ button, label, children, onOpen }) {
  const [open, setOpen] = useState(false);
  const box = useRef(null);
  useEffect(() => {
    if (!open) return undefined;
    const outside = (e) => !box.current.contains(e.target) && setOpen(false);
    const escape = (e) => { if (e.key === "Escape") { setOpen(false); box.current.querySelector("button").focus(); } };
    document.addEventListener("pointerdown", outside);
    document.addEventListener("keydown", escape);
    return () => { document.removeEventListener("pointerdown", outside); document.removeEventListener("keydown", escape); };
  }, [open]);
  return (
    <div className="pop-anchor" ref={box}>
      {button({ "aria-expanded": open, "aria-haspopup": "true", onClick: () => { if (!open) onOpen?.(); setOpen(!open); } })}
      <AnimatePresence>
        {open && (
          <m.div className="popover" role="group" aria-label={label} initial={{ opacity: 0, y: -6 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: -6 }} transition={{ duration: 0.16 }}>
            {typeof children === "function" ? children(() => setOpen(false)) : children}
          </m.div>
        )}
      </AnimatePresence>
    </div>
  );
}
