import { useCallback, useEffect, useRef, useState } from "react";

/**
 * Load data for a key and reload when the key changes. A null key loads nothing.
 * Replies that arrive after the key has changed are dropped.
 */
export function useResource(key, load) {
  const [state, setState] = useState({ key: null, data: null, error: null });
  const latest = useRef(0);
  const loader = useRef(load);
  useEffect(() => { loader.current = load; });

  const reload = useCallback(async () => {
    const ticket = ++latest.current;
    if (key === null) return;
    try {
      const data = await loader.current();
      if (ticket === latest.current) setState({ key, data, error: null });
    } catch (error) {
      if (ticket === latest.current) setState({ key, data: null, error });
    }
  }, [key]);

  useEffect(() => {
    reload();
    return () => { latest.current += 1; };
  }, [reload]);

  const current = state.key === key;
  return {
    data: current ? state.data : null,
    error: current ? state.error : null,
    loading: key !== null && !current,
    reload,
    setData: (data) => { latest.current += 1; setState({ key, data, error: null }); },
  };
}

/** Run a user action once at a time, exposing whether it is running and why it failed. */
export function useAction() {
  const [state, setState] = useState({ busy: false, error: null });
  const running = useRef(false);
  const run = useCallback(async (action) => {
    if (running.current) return undefined;
    running.current = true;
    setState({ busy: true, error: null });
    try {
      const result = await action();
      setState({ busy: false, error: null });
      return result;
    } catch (error) {
      setState({ busy: false, error: error.cancelled ? null : error });
      return undefined;
    } finally {
      running.current = false;
    }
  }, []);
  return { ...state, run, clear: () => setState({ busy: false, error: null }) };
}
