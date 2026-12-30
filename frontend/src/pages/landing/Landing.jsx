import { ArrowRight, FlaskConical } from "lucide-react";
import * as m from "motion/react-m";
import { lazy, Suspense, useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import DropZone, { UploadProgress, useLimits } from "../../components/DropZone.jsx";
import { Button, ErrorNotice, Loading, Notice } from "../../components/ui.jsx";
import { useAction } from "../../hooks/useResource.js";
import { useSession } from "../../hooks/useSession.jsx";
import { useToast } from "../../hooks/useToast.jsx";
import { useUpload } from "../../hooks/useUpload.jsx";
import { api } from "../../services/api.js";
import Features from "./Features.jsx";
import HeroField from "./HeroField.jsx";
import { SiteFooter, SiteNav } from "./Site.jsx";

const Preview = lazy(() => import("./Preview.jsx"));

const STEPS = [
  ["Upload", "Drop in a spreadsheet, CSV, JSON or Parquet file. The original is kept exactly as it arrived."],
  ["Diagnose", "DataX profiles every column, scores quality, and lists each problem with a reason."],
  ["Repair", "Preview a fix cell by cell. Nothing changes until you approve it, and you can roll it back."],
  ["Trust", "Download the cleaned data and a report that shows what was wrong and what was done."],
];
const reveal = { initial: { opacity: 0, y: 22 }, whileInView: { opacity: 1, y: 0 }, viewport: { once: true, margin: "-60px" }, transition: { duration: 0.55, ease: [0.22, 1, 0.36, 1] } };

export default function Landing() {
  const { notice, start: open } = useSession();
  const navigate = useNavigate();
  const toast = useToast();
  const limits = useLimits();
  const { busy, error, run } = useAction();
  const { upload: send, picker } = useUpload();
  const [progress, setProgress] = useState(null);
  const [file, setFile] = useState(null);
  const chooser = useRef(null);
  useEffect(() => { document.title = "DataX: intelligent data quality platform"; }, []);
  const start = async (action) => {
    const dataset = await run(() => open(action));
    setProgress(null);
    if (dataset) { toast(`${dataset.name} is uploaded and being analysed.`); navigate(`/datasets/${dataset.id}`); }
  };
  const upload = (next) => {
    const name = next.name.replace(/\.[^.]+$/, "");
    setFile(next);
    start(() => send(next, (sheet) => ({ name: (sheet ? `${name} - ${sheet}` : name).slice(0, 200) }), setProgress));
  };
  const sample = () => start(() => api.post("/datasets/samples/synthetic_customers.csv"));
  const analyse = () => {
    document.getElementById("start").scrollIntoView({ block: "center" });
    chooser.current?.();
  };
  return (
    <div className="site">
      <SiteNav action={<Button variant="primary" onClick={analyse}>Analyze your data</Button>} />
      <main>
        <section className="hero">
          <div className="hero-back" aria-hidden="true"><HeroField /></div>
          <div className="hero-inner">
            <div className="hero-copy">
              <p className="eyebrow">Intelligent data quality platform</p>
              <h1>Make Your Data Impossible to Distrust.</h1>
              <p className="lead">Discover hidden data issues, detect unusual patterns, monitor data health, and turn unreliable datasets into trusted intelligence.</p>
              <div className="row"><Button variant="primary" className="btn-lg" disabled={busy} onClick={analyse}>Analyze Your Data<ArrowRight size={18} /></Button>
                <a className="btn btn-secondary btn-lg" href="#product">Explore Platform</a></div>
            </div>
            <div className="stack" id="start">
              {notice && <Notice>{notice}</Notice>}
              <DropZone title="Start with your dataset" text="Upload your data. Let DataX investigate." button="Browse files" busy={busy} onFile={upload} openRef={chooser} failed={Boolean(error)}>
                {progress !== null ? <UploadProgress value={progress} file={file} />
                  : <p className="drop-alt">Don't have a dataset? <button type="button" className="link" disabled={busy} onClick={sample}>Explore a sample</button></p>}
              </DropZone>
              {picker}
              <ErrorNotice error={error} />
              <p className="hint center">Free, with no sign-up. Your files are visible only in this browser{limits && (limits.temporary_storage ? " and are removed when the site sleeps or restarts" : ` and are removed after ${limits.guest_days} days`)}.</p>
            </div>
          </div>
        </section>

        <section className="band" id="product">
          <m.div {...reveal} className="band-head"><h2>See what your data has been hiding</h2>
            <p>This is a real analysis of a sample dataset with planted defects. Your own file gets the same treatment.</p></m.div>
          <m.div {...reveal}><Suspense fallback={<div className="preview"><Loading /></div>}><Preview /></Suspense></m.div>
        </section>

        <section className="band" id="features">
          <m.div {...reveal} className="band-head"><h2>From first look to a clean, documented dataset</h2></m.div>
          <m.div {...reveal}><Features /></m.div>
        </section>

        <section className="band" id="how">
          <m.div {...reveal} className="band-head"><h2>How it works</h2></m.div>
          <ol className="steps">{STEPS.map(([title, text], i) => <m.li key={title} {...reveal} transition={{ ...reveal.transition, delay: i * 0.08 }}><h3>{title}</h3><p>{text}</p></m.li>)}</ol>
        </section>

        <section className="closing">
          <h2>Your Data. Diagnosed. Understood. Trusted.</h2>
          <p>Free and open source, for students, professionals and anyone with data to check.</p>
          <div className="row center"><Button variant="primary" className="btn-lg" disabled={busy} onClick={analyse}>Analyze Your Data</Button>
            <Button className="btn-lg" icon={FlaskConical} disabled={busy} onClick={sample}>Explore a sample</Button></div>
        </section>
      </main>
      <SiteFooter />
    </div>
  );
}
