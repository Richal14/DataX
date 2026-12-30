import { FlaskConical, Trash2 } from "lucide-react";
import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { DataTable, PageHead, StorageUse } from "../components/data.jsx";
import DropZone, { UploadProgress } from "../components/DropZone.jsx";
import { Button, Card, Empty, ErrorNotice, Field, IconButton, Loading, Modal, Status, Tag } from "../components/ui.jsx";
import { useDatasets } from "../hooks/useDatasets.jsx";
import { useToast } from "../hooks/useToast.jsx";
import { useAction, useResource } from "../hooks/useResource.js";
import { useUpload } from "../hooks/useUpload.jsx";
import { api } from "../services/api.js";
import { bytes, dateTime, num, score } from "../services/format.js";

function UploadPanel({ onStored }) {
  const [file, setFile] = useState(null);
  const [form, setForm] = useState({ name: "", description: "", is_synthetic: false });
  const [progress, setProgress] = useState(0);
  const { busy, error, run, clear } = useAction();
  const { upload, picker } = useUpload();
  const choose = (next) => {
    clear();
    setFile(next);
    setForm({ name: next.name.replace(/\.[^.]+$/, ""), description: "", is_synthetic: false });
  };
  const submit = async (event) => {
    event.preventDefault();
    const stored = await run(() => upload(file, form, setProgress));
    if (stored) { setFile(null); onStored(stored); }
  };

  if (file) {
    return (
      <Card title={file.name} hint={`${file.name.split(".").pop().toUpperCase()}, ${bytes(file.size)}`}>
        <form className="form" onSubmit={submit}>
          <div className="form-row">
            <Field label="Dataset name"><input value={form.name} maxLength={200} required onChange={(e) => setForm({ ...form, name: e.target.value })} /></Field>
            <Field label="Description (optional)"><input value={form.description} maxLength={2000} onChange={(e) => setForm({ ...form, description: e.target.value })} /></Field>
          </div>
          <label className="check"><input type="checkbox" checked={form.is_synthetic} onChange={(e) => setForm({ ...form, is_synthetic: e.target.checked })} />
            <span>This is synthetic data. Results and reports will be labelled accordingly.</span></label>
          {busy && <UploadProgress value={progress} file={file} />}
          <ErrorNotice error={error} />
          <div className="row"><Button type="submit" variant="primary" busy={busy}>Upload and analyse</Button>
            <Button disabled={busy} onClick={() => { setFile(null); clear(); }}>Cancel</Button></div>
        </form>
        {picker}
      </Card>
    );
  }
  return <DropZone title="Drop a file here" text="Upload your data. Let DataX investigate." button="Browse files" onFile={choose} />;
}

function Samples({ onStored }) {
  const { data } = useResource("samples", () => api.get("/datasets/samples"));
  const { busy, error, run } = useAction();
  const [loading, setLoading] = useState("");
  if (!data?.length) return null;
  const load = async (name) => {
    setLoading(name);
    const stored = await run(() => api.post(`/datasets/samples/${name}`));
    if (stored) onStored(stored);
  };
  return (
    <Card className="samples" title="Synthetic samples" hint="Generated data with known defects, for trying DataX out. Not real records.">
      <ErrorNotice error={error} />
      <ul className="list" id="samples">{data.map((s) => (
        <li key={s.name}><div><code>{s.name}</code><p>{s.description}</p></div>
          <Button icon={FlaskConical} busy={busy && loading === s.name} disabled={busy} onClick={() => load(s.name)}>Load</Button></li>
      ))}</ul>
    </Card>
  );
}

export default function Datasets() {
  const { datasets, loading, error, reload } = useDatasets();
  const navigate = useNavigate();
  const [removing, setRemoving] = useState(null);
  const removal = useAction();
  const toast = useToast();
  const stored = async (dataset) => { await reload(); toast(`${dataset.name} is uploaded and being analysed.`); navigate(`/datasets/${dataset.id}`); };
  const remove = async () => {
    const done = await removal.run(async () => { await api.delete(`/datasets/${removing.id}`); return true; });
    if (done) { toast(`${removing.name} was deleted.`); setRemoving(null); reload(); }
  };
  return (
    <>
      <PageHead title="Datasets">Uploaded files are kept exactly as received. Repairs create new versions beside them.</PageHead>
      <UploadPanel onStored={stored} />
      <StorageUse />
      <Card title="Upload history" flush>
        {loading ? <Loading /> : error ? <div className="card-body"><ErrorNotice error={error} onRetry={reload} /></div>
          : !datasets.length ? <Empty title="No uploads yet">Your datasets will be listed here with their size, status and quality score.</Empty>
            : <DataTable label="datasets" rows={datasets} search={(d) => `${d.name} ${d.original_filename}`} filter={{ label: "Format", all: "All formats", of: (d) => d.file_format.toUpperCase() }} columns={[
              { key: "name", label: "Dataset", locked: true, sort: (d) => d.name, render: (d) => <><Link to={`/datasets/${d.id}`}>{d.name}</Link> {d.is_synthetic && <Tag>Synthetic</Tag>}<div className="hint">{d.original_filename}</div></> },
              { key: "file_format", label: "Format", render: (d) => d.file_format.toUpperCase() },
              { key: "status", label: "Status", render: (d) => <Status value={d.status} /> },
              { key: "rows", label: "Rows", align: "right", sort: (d) => d.rows, render: (d) => num(d.rows) },
              { key: "columns", label: "Columns", align: "right", sort: (d) => d.columns },
              { key: "file_size", label: "File size", align: "right", sort: (d) => d.file_size, render: (d) => bytes(d.file_size) },
              { key: "score", label: "Quality", align: "right", sort: (d) => d.quality_score, render: (d) => score(d.quality_score) },
              { key: "created_at", label: "Uploaded", sort: (d) => d.created_at, render: (d) => dateTime(d.created_at) },
              { key: "x", label: <span className="visually-hidden">Delete</span>, locked: true, align: "right", render: (d) => <IconButton icon={Trash2} label={`Delete ${d.name}`} disabled={d.status === "processing"} onClick={() => { removal.clear(); setRemoving(d); }} /> },
            ]} />}
      </Card>
      <Samples onStored={stored} />
      {removing && (
        <Modal title={`Delete ${removing.name}?`} onClose={() => setRemoving(null)} footer={<>
          <Button onClick={() => setRemoving(null)}>Keep dataset</Button>
          <Button variant="danger" busy={removal.busy} onClick={remove}>Delete dataset</Button></>}>
          <p>This permanently removes the original file, all {removing.version > 1 ? "versions" : "stored data"}, analyses and repair history. Audit log entries are kept.</p>
          <ErrorNotice error={removal.error} />
        </Modal>
      )}
    </>
  );
}
