import { Check, CloudUpload, LoaderCircle } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { useResource } from "../hooks/useResource.js";
import { api } from "../services/api.js";
import { bytes, num } from "../services/format.js";
import { Button, Notice } from "./ui.jsx";

// Shown until the server has answered with its own list.
const FORMATS = ["csv", "tsv", "xlsx", "xls", "json", "parquet"];

export const useLimits = () => useResource("limits", () => api.get("/datasets/limits")).data;

/** Drag-and-drop or browse. Calls onFile only with a file the server would accept by type and size. `openRef.current()` opens the file chooser. */
export default function DropZone({ onFile, title, text, button, busy, openRef, failed, children }) {
  const input = useRef(null);
  const limits = useLimits();
  const formats = limits?.formats || FORMATS;
  const [over, setOver] = useState(false);
  const [problem, setProblem] = useState("");
  useEffect(() => { if (openRef) openRef.current = () => input.current.click(); }, [openRef]);
  const choose = (file) => {
    if (!file || busy) return;
    const extension = file.name.split(".").pop().toLowerCase();
    let found = "";
    if (["xlsm", "xlsb"].includes(extension)) found = `${file.name} is a macro-enabled or binary Excel file. In Excel, save it as .xlsx and upload that.`;
    else if (!formats.includes(extension)) found = `${file.name} is not a supported file. Use ${formats.map((f) => `.${f}`).join(", ")}.`;
    else if (file.size === 0) found = `${file.name} is empty.`;
    else if (limits && file.size > limits.max_upload_mb * 1024 ** 2) found = `${file.name} is ${bytes(file.size)}. The limit is ${limits.max_upload_mb} MB.`;
    setProblem(found);
    if (!found) onFile(file);
  };
  return (
    <div className="stack">
      <div className={`drop ${over ? "over" : ""} ${problem || failed ? "failed" : ""}`} onDragOver={(e) => { e.preventDefault(); setOver(true); }}
        onDragLeave={(e) => !e.currentTarget.contains(e.relatedTarget) && setOver(false)}
        onDrop={(e) => { e.preventDefault(); setOver(false); choose(e.dataTransfer.files[0]); }}>
        <div className="drop-icon"><CloudUpload size={28} strokeWidth={1.7} className="arrow" /></div>
        <h2>{over ? "Drop it to begin" : title}</h2>
        {text && <p className="muted">{text}</p>}
        <Button variant="primary" busy={busy} onClick={() => input.current.click()}>{button}</Button>
        <input ref={input} type="file" accept={formats.map((f) => `.${f}`).join(",")} className="visually-hidden" tabIndex={-1} aria-label="Choose a dataset file"
          onChange={(e) => { choose(e.target.files[0]); e.target.value = ""; }} />
        <ul className="formats" aria-label="Supported file types">{formats.map((f) => <li key={f}>.{f}</li>)}</ul>
        {limits && <p className="hint">Up to {limits.max_upload_mb} MB and {num(limits.max_rows)} rows</p>}
        {children}
      </div>
      {problem && <Notice tone="error">{problem}</Notice>}
    </div>
  );
}

/** `value` is the uploaded share, or "sheets" while an Excel workbook is examined. `file` adds its name and size. */
export function UploadProgress({ value, file }) {
  const sheets = value === "sheets";
  const text = sheets ? "Looking for sheets in the workbook" : value < 1 ? `Uploading, ${Math.round(value * 100)}%` : "Upload complete. Reading and checking the file";
  return (
    <div role="status" className="upload-progress">
      {file && <p className="hint row center"><Check size={14} color="var(--good)" />{file.name}, {bytes(file.size)}: type and size accepted</p>}
      <progress aria-label="Upload" value={!sheets && value < 1 ? value : undefined} />
      <p className="hint row center">{(sheets || value >= 1) && <LoaderCircle size={14} className="spin" />}{text}</p>
    </div>
  );
}
