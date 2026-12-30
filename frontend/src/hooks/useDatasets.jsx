import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { api } from "../services/api.js";
import { useResource } from "./useResource.js";

const DatasetsContext = createContext(null);
export const useDatasets = () => useContext(DatasetsContext);

export function DatasetsProvider({ children }) {
  const { data, error, loading, reload } = useResource("datasets", () => api.get("/datasets"));
  const [lastId, setLastId] = useState(null);
  const processing = data?.some((d) => d.status === "processing");

  useEffect(() => {
    if (!processing) return undefined;
    const timer = setInterval(reload, 1200);
    return () => clearInterval(timer);
  }, [processing, reload]);

  const value = useMemo(() => ({ datasets: data || [], error, loading, reload, lastId, setLastId }),
    [data, error, loading, reload, lastId]);
  return <DatasetsContext.Provider value={value}>{children}</DatasetsContext.Provider>;
}

/** The dataset a page works on: from the URL, else the last one used, else the newest. */
export function useSelectedDataset() {
  const { datasets, lastId, setLastId } = useDatasets();
  const [params, setParams] = useSearchParams();
  const wanted = Number(params.get("dataset")) || lastId;
  const selected = datasets.find((d) => d.id === wanted) || datasets[0] || null;
  const id = selected?.id ?? null;
  useEffect(() => { if (id !== null) setLastId(id); }, [id, setLastId]);
  const select = useCallback((next) => setParams({ dataset: String(next) }, { replace: true }), [setParams]);
  // Changes whenever the data changes, so results of an older version are never shown.
  const key = selected && selected.status !== "processing" ? `${selected.id}:${selected.current_version_id}` : null;
  return { selected, select, key };
}
