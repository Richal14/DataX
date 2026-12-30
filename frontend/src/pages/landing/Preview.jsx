import { Activity, CircleDashed, CopyMinus, Gauge } from "lucide-react";
import { ChartCard, Columns, ScoreTrend } from "../../charts/index.jsx";
import { LogoMark } from "../../components/Logo.jsx";
import { Card, Tag } from "../../components/ui.jsx";
import { Heatmap, Metric } from "../../components/visual.jsx";
import { num, score } from "../../services/format.js";
import sample from "./preview.json";

/** Real DataX output for the built-in synthetic customers sample, recorded once. Not a visitor's data. */
export default function Preview() {
  const bins = sample.distribution;
  return (
    <div className="preview" role="group" aria-label="Example analysis of a sample dataset">
      <header><LogoMark size={24} /><strong>{sample.name}.csv</strong><span className="hint">{num(sample.rows)} rows, {sample.columns} columns</span><Tag>Sample data</Tag></header>
      <div className="preview-body">
        <div className="metrics">
          <Metric icon={Gauge} label="Data quality score" value={sample.score} format={score} unit="/ 100" />
          <Metric icon={CircleDashed} label="Missing values" value={sample.missing} note={`${sample.missing_pct.toFixed(1)}% of cells`} />
          <Metric icon={CopyMinus} label="Duplicate records" value={sample.duplicates} />
          <Metric icon={Activity} label="Anomalies detected" value={sample.anomalies} note="rows to review" />
        </div>
        <div className="grid-lead">
          <ChartCard title="Data health trend" hint="Quality score after each approved repair" rows={sample.trend}
            columns={[{ key: "label", label: "Step" }, { key: "score", label: "Score", align: "right", render: (r) => score(r.score) }]}>
            <ScoreTrend data={sample.trend.map((t, i) => ({ when: "", label: i ? `Repair ${i}` : "Original", score: t.score }))} height={286} />
          </ChartCard>
          <Card title="Column quality overview" hint="Share of values that pass, in percent"><Heatmap columns={sample.column_scores} limit={6} /></Card>
        </div>
        <ChartCard title="Anomaly distribution" hint="Rows by Isolation Forest score. Higher scores are easier to isolate." rows={bins}
          columns={[{ key: "from", label: "Score from", align: "right" }, { key: "normal", label: "Normal", align: "right" }, { key: "anomaly", label: "Potential anomaly", align: "right" }]}>
          <Columns data={bins} x="from" stacked height={190} series={[{ key: "normal", label: "Normal", color: "var(--series-2)" }, { key: "anomaly", label: "Potential anomaly", color: "var(--series-3)" }]} title={(b) => `Score ${b.from} to ${b.to}`} />
        </ChartCard>
      </div>
    </div>
  );
}
