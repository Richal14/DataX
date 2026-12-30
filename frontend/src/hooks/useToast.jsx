import { CheckCircle2, X } from "lucide-react";
import { AnimatePresence } from "motion/react";
import * as m from "motion/react-m";
import { createContext, useCallback, useContext, useRef, useState } from "react";
import { IconButton } from "../components/ui.jsx";

const ToastContext = createContext(() => {});
/** Returns `toast(message)`, a short confirmation that something the person did has worked. Errors stay in the page. */
export const useToast = () => useContext(ToastContext);

export function ToastProvider({ children }) {
  const [items, setItems] = useState([]);
  const next = useRef(0);
  const close = useCallback((id) => setItems((old) => old.filter((t) => t.id !== id)), []);
  const toast = useCallback((message) => {
    const id = ++next.current;
    setItems((old) => [...old.slice(-2), { id, message }]);
    setTimeout(() => close(id), 5000);
  }, [close]);
  return (
    <ToastContext.Provider value={toast}>
      {children}
      <div className="toasts" role="status" aria-live="polite">
        <AnimatePresence>
          {items.map((t) => (
            <m.div key={t.id} layout className="toast" initial={{ opacity: 0, x: 40 }} animate={{ opacity: 1, x: 0 }} exit={{ opacity: 0, x: 40 }}
              transition={{ duration: 0.25, ease: [0.22, 1, 0.36, 1] }}>
              <CheckCircle2 size={17} /><div>{t.message}</div><IconButton icon={X} label="Dismiss" onClick={() => close(t.id)} />
            </m.div>
          ))}
        </AnimatePresence>
      </div>
    </ToastContext.Provider>
  );
}
