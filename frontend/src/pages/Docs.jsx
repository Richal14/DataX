import { useEffect } from "react";
import { Link } from "react-router-dom";
import Backdrop from "../components/Backdrop.jsx";
import { useLimits } from "../components/DropZone.jsx";
import { num } from "../services/format.js";
import { SiteFooter, SiteNav } from "./landing/Site.jsx";

const TOPICS = [["start", "Getting started"], ["files", "Files and limits"], ["score", "Quality score"], ["anomalies", "Anomaly detection"], ["drift", "Data drift"],
  ["risk", "Pipeline risk"], ["repair", "Repairs and versions"], ["privacy", "Privacy"], ["own", "Run your own copy"]];

const Grid = ({ head, rows }) => (
  <div className="table-wrap"><table><thead><tr>{head.map((h) => <th key={h}>{h}</th>)}</tr></thead>
    <tbody>{rows.map((r) => <tr key={r[0]}>{r.map((c, i) => <td key={i}>{c}</td>)}</tr>)}</tbody></table></div>
);

export default function Docs() {
  const limits = useLimits();
  useEffect(() => { document.title = "Documentation | DataX"; window.scrollTo(0, 0); }, []);
  return (
    <div className="site">
      <Backdrop quiet />
      <SiteNav action={<Link className="btn btn-primary" to="/">Analyze your data</Link>} />
      <div className="docs">
        <nav aria-label="On this page">{TOPICS.map(([id, label]) => <a key={id} href={`#${id}`}>{label}</a>)}</nav>
        <main><article>
          <h1>Documentation</h1>
          <p>What DataX does with your data, how each figure is calculated, and what it cannot tell you.</p>

          <h2 id="start">Getting started</h2>
          <p>Upload a file on the start page, or explore the sample. DataX profiles it, scores it, screens it for anomalies and lists the problems it found. Open Diagnostics to see each problem with its reason, then preview a repair.</p>
          <p>There is no account. Your first upload opens a private session in this browser.</p>

          <h2 id="files">Files and limits</h2>
          <Grid head={["Format", "How it is read"]} rows={[
            ["CSV, TSV", "The encoding is recognised. A row that does not fit the header is reported with its line number instead of being guessed at."],
            ["Excel (.xlsx, .xls)", "One sheet per upload. If the workbook has several, DataX asks which one."],
            ["JSON", "Records, JSON Lines, or a table inside an object. Nested objects become columns such as address.city."],
            ["Parquet", "Read with its stored types."]]} />
          {limits && <p>Files can have up to {limits.max_upload_mb} MB, {num(limits.max_rows)} rows and {num(limits.max_columns)} columns.{limits.max_storage_mb > 0 && ` Each visitor can keep ${num(limits.max_storage_mb)} MB in total, including repaired versions and risk models.`}</p>}

          <h2 id="score">Quality score</h2>
          <p>The score is a weighted average of four dimensions, shown from 0 to 100.</p>
          <Grid head={["Dimension", "Measures", "Default weight"]} rows={[["Completeness", "Cells that have a value", "0.35"], ["Validity", "Values that fit their type and your rules", "0.25"],
            ["Uniqueness", "Rows that are not repeats", "0.20"], ["Consistency", "Text written in one notation", "0.20"]]} />
          <p>You can change the weights and add rules, such as a minimum or a list of allowed values. The score describes the data against those settings. It is not an industry standard, and a high score does not prove the values are true.</p>

          <h2 id="anomalies">Anomaly detection</h2>
          <p><strong>IQR</strong> looks at one numeric column at a time and flags values outside Q1 − k × IQR and Q3 + k × IQR, with k = 1.5 by default.</p>
          <p><strong>Isolation Forest</strong> looks at whole rows and flags those that random splits separate quickly. The share of rows it flags is your setting, 5% by default, not something it discovered.</p>
          <p>Flagged rows are candidates for review. An unusual value can be correct.</p>

          <h2 id="drift">Data drift</h2>
          <p>Compare two datasets, or two periods of one dataset. Each shared column gets a population stability index (PSI) and a significance test: Kolmogorov-Smirnov for numbers, chi-square for categories.</p>
          <Grid head={["Severity", "Rule"]} rows={[["High", "PSI of 0.25 or more"], ["Moderate", "PSI of 0.10 or more"], ["Low", "Only the test is significant"]]} />

          <h2 id="risk">Pipeline risk</h2>
          <p>If you have a table of past pipeline runs with a known outcome, DataX trains a Random Forest on it and tests the model on runs it has not seen. It shows precision, recall and ROC-AUC beside a simple baseline, so you can judge whether the model is worth using.</p>
          <p>The dependency graph is a map you draw. DataX does not run or schedule pipelines.</p>

          <h2 id="repair">Repairs and versions</h2>
          <p>A repair starts as a preview that lists the cells and rows it would change. Approving it creates a new version. The original file is never touched, the newest repair can be rolled back, and every decision is recorded in the audit log.</p>
          <p>You can download any version as CSV, JSON or Parquet.</p>

          <h2 id="privacy">Privacy</h2>
          <p>Files are stored on the server that runs DataX and can be opened only from the browser that uploaded them{limits && (limits.temporary_storage ? ". This is a free site: files are removed whenever it sleeps or restarts, so download what you want to keep" : `. They are removed after ${limits.guest_days} days`)}. To remove them sooner, use <strong>Delete my data</strong> in Settings. Clearing this site's browser data loses access to them.</p>

          <h2 id="own">Run your own copy</h2>
          <p>DataX is open source under the MIT licence. With Python and Node.js installed, start the API and the web app in two terminals:</p>
          <pre>{`cd backend
python -m venv .venv
.venv\\Scripts\\python -m pip install -r requirements-dev.txt
.venv\\Scripts\\python -m uvicorn app.main:app --port 8000`}</pre>
          <pre>{`cd frontend
npm ci
npm run dev`}</pre>
          <p>On macOS or Linux, use <code>.venv/bin/python</code>. The README has the full instructions.</p>
        </article></main>
      </div>
      <SiteFooter />
    </div>
  );
}
