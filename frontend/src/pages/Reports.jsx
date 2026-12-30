import { FileSpreadsheet, FileText, History } from "lucide-react";
import { DatasetPage, Value } from "../components/data.jsx";
import { Button, Card, ErrorNotice, Loading, Table } from "../components/ui.jsx";
import { useAction, useResource } from "../hooks/useResource.js";
import { api } from "../services/api.js";
import { num } from "../services/format.js";

const PREVIEW_ROWS = 10;

function Report({ dataset, dataKey }) {
  const { data, error, loading, reload } = useResource(`report:${dataKey}`, () => api.get(`/reports/${dataset.id}`));
  if (error) return <ErrorNotice error={error} onRetry={reload} />;
  if (loading) return <Loading label="Assembling the report" />;
  return data.sections.map((s) => (
    <Card key={s.title} title={s.title} hint={s.text} flush={s.rows.length > 0}>
      {s.rows.length > 0 && <><Table rows={s.rows.slice(0, PREVIEW_ROWS)} rowKey={(_, i) => i}
        columns={s.header.map((label, i) => ({ key: i, label, render: (row) => (typeof row[i] === "number" ? num(row[i], 3) : row[i] === "" ? "" : <Value value={row[i]} />) }))} />
        {s.rows.length > PREVIEW_ROWS && <p className="table-empty">{num(s.rows.length - PREVIEW_ROWS)} more rows are in the download.</p>}</>}
    </Card>
  ));
}

export default function Reports() {
  const { busy, error, run } = useAction();
  const get = (d, format) => run(() => api.download(`/reports/${d.id}/download?format=${format}`));
  return <DatasetPage title="Reports" intro="Everything DataX knows about the current version, ready to share."
    shows={[[FileText, "PDF report", "Profile, score, anomalies and problems in one file"], [FileSpreadsheet, "CSV data", "The same figures for a spreadsheet"], [History, "Repairs", "What was changed, and when"]]}
    actions={(d) => <><Button variant="primary" icon={FileText} busy={busy} disabled={d.status === "processing"} onClick={() => get(d, "pdf")}>Download PDF</Button>
      <Button icon={FileSpreadsheet} disabled={busy || d.status === "processing"} onClick={() => get(d, "csv")}>Download CSV</Button></>}>
    {(dataset, key) => <><ErrorNotice error={error} /><Report dataset={dataset} dataKey={key} /></>}</DatasetPage>;
}
