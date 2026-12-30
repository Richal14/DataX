import { ArrowRight, FileText, GitCompareArrows, Gauge, ScanSearch, Workflow, Wrench } from "lucide-react";
import { Ring } from "../../components/visual.jsx";
import sample from "./preview.json";

// Spellings found in the built-in sample, and what DataX proposed.
const SPELLINGS = [["\" India\"", 15], ["\"india\"", 14], ["\"INDIA\"", 10]];
const DOTS = Array.from({ length: 64 }, (_, i) => {
  const a = i * 2.39996, r = 3.6 * Math.sqrt(i);
  return [92 + r * Math.cos(a) * 1.55, 62 + r * Math.sin(a) * 1.15];
});

const Cell = ({ icon: Icon, title, text, children, className = "" }) => (
  <article className={`feature ${className}`}><div><h3><Icon size={19} />{title}</h3><p>{text}</p></div>{children}</article>
);

export default function Features() {
  return (
    <>
      <div className="bento">
        <Cell className="wide" icon={Gauge} title="A quality score you can question" text="Four dimensions, weights you set, and the evidence behind every point lost.">
          <div className="score-row"><div className="rings">{Object.entries(sample.dimensions).map(([name, value]) => (
            <div key={name}><Ring value={100 * value} size={84} label={name} /><span>{name[0].toUpperCase() + name.slice(1)}</span></div>))}</div>
            <Ring value={sample.score} size={148} width={11} label="Overall quality" caption="overall" /></div>
        </Cell>
        <Cell icon={ScanSearch} title="Anomalies, with reasons" text="Statistical bounds and a machine-learning model, each explaining what stands out.">
          <svg viewBox="0 0 240 124" className="art" aria-hidden="true">
            <ellipse cx="92" cy="62" rx="58" ry="43" className="art-ring" />
            {DOTS.map(([x, y], i) => <circle key={i} cx={x} cy={y} r="2" className="art-dot" />)}
            {[[196, 26], [214, 92], [176, 108]].map(([x, y]) => <g key={x} className="art-odd"><circle cx={x} cy={y} r="8" /><circle cx={x} cy={y} r="3" /></g>)}
          </svg>
        </Cell>
        <Cell icon={Wrench} title="Repairs you approve" text="See exactly which cells would change. Approve, reject, or undo it later.">
          <div className="spellings"><div>{SPELLINGS.map(([from, n]) => <code key={from} className="before">{from} <small>×{n}</small></code>)}</div><ArrowRight size={18} /><code className="after">"India"</code></div>
        </Cell>
        <Cell icon={GitCompareArrows} title="Drift between two samples" text="Find out which columns have shifted since last month, and by how much.">
          <svg viewBox="0 0 240 100" className="art" aria-hidden="true">
            <path d="M0 96C50 96 58 22 88 22s40 74 92 74h60" className="art-ref" /><path d="M0 96h52c48 0 58-66 92-66s46 66 96 66" className="art-now" /><path d="M0 96.5h240" className="art-base" />
          </svg>
        </Cell>
        <Cell icon={Workflow} title="Pipeline risk" text="Learn from past runs which ones are likely to fail, and map what depends on them.">
          <svg viewBox="0 0 240 100" className="art" aria-hidden="true">
            <path d="M44 50h44M116 50c22 0 14-28 38-28M116 50c22 0 14 28 38 28M182 22h34M182 78h34" className="art-edge" />
            {[[16, 36], [88, 36], [154, 8], [154, 64]].map(([x, y], i) => <rect key={i} x={x} y={y} width="28" height="28" rx="7" className={i === 3 ? "art-node risk" : "art-node"} />)}
          </svg>
        </Cell>
      </div>
      <p className="feature-foot"><FileText size={18} />Everything DataX finds can be downloaded as a PDF or CSV report. The rings and spellings above come from the built-in sample dataset.</p>
    </>
  );
}
