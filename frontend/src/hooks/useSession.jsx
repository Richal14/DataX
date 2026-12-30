import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";
import { api, SESSION_ENDED, token } from "../services/api.js";

const SessionContext = createContext(null);
export const useSession = () => useContext(SessionContext);

/** DataX has no accounts. The first upload opens a private session that lives in this browser. */
export function SessionProvider({ children }) {
  const [user, setUser] = useState(null);
  const [checking, setChecking] = useState(Boolean(token.get()));
  const [notice, setNotice] = useState("");
  const [failure, setFailure] = useState(null); // the stored session could not be checked
  const opened = useRef(null); // a new session whose first upload has not succeeded yet

  const check = useCallback(async () => {
    try {
      setUser(await api.get("/session"));
      setFailure(null);
    } catch (error) {
      setFailure(error.status === 401 ? null : error);
    }
    setChecking(false);
  }, []);

  useEffect(() => {
    const ended = () => {
      setUser(null);
      setNotice("Your earlier session has ended. Upload a dataset to start again.");
    };
    window.addEventListener(SESSION_ENDED, ended);
    if (token.get()) check();
    return () => window.removeEventListener(SESSION_ENDED, ended);
  }, [check]);

  const value = useMemo(() => ({
    user,
    checking,
    notice,
    failure,
    check,
    setUser,
    /** Runs a visitor's first action. The app opens only once it succeeds. */
    async start(action) {
      // A stored session that could not be checked earlier, such as while the server was down, is kept.
      const stored = !opened.current && token.get() ? await api.get("/session").catch((error) => {
        if (error.status !== 401) throw error;
        return null;
      }) : null;
      if (!stored) {
        opened.current ??= await api.post("/session");
        token.set(opened.current.token);
      }
      try {
        const result = await action();
        setNotice("");
        setUser(stored || opened.current.user);
        opened.current = null;
        return result;
      } catch (error) {
        if (!stored) token.clear();
        throw error;
      }
    },
    /** Deletes everything the visitor uploaded. */
    async end() {
      await api.delete("/session");
      token.clear();
      setNotice("Your files and results have been deleted.");
      setUser(null);
    },
  }), [user, checking, notice, failure, check]);
  return <SessionContext.Provider value={value}>{children}</SessionContext.Provider>;
}
