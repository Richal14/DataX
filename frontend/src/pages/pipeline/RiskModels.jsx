import { BrainCircuit, Trash2 } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { ChartCard, Columns, RankedBars, RocCurve } from "../../charts/index.jsx";
import { RecordTable, SampleButton } from "../../components/data.jsx";
import { Button, Card, CheckList, ConfirmButton, Empty, ErrorNotice, Field, Loading, Notice, Select, Stat, Stats, Status, Table, Tag } from "../../components/ui.jsx";
import { useDatasets } from "../../hooks/useDatasets.jsx";
import { useToast } from "../../hooks/useToast.jsx";
import { useAction, useResource } from "../../hooks/useResource.js";
import { api } from "../../services/api.js";
import { dateTime, num, share } from "../../services/format.js";

const RUNS = "synthetic_pipeline_runs.csv";
const metric = (v) => (v === null ? "–" : v.toFixed(3));

function TrainForm({ dataset, setup, onTrained }) {
  const s = setup.suggested;
  const [form, setForm] = useState({ name: `${dataset.name} risk`, target: s.target || "", failure_value: s.failure_value || "", time_column: s.time_column || "",
    features: s.features, test_fraction: 0.25, n_estimators: 300, max_depth: "", min_samples_leaf: 2, balance_classes: true, threshold: 0.5, random_state: 42 });
  const { busy, error, run } = useAction();
  const set = (change) => setForm({ ...form, ...change });
  const number = (key, props) => <input type="number" required value={form[key]} onChange={(e) => set({ [key]: e.target.value })} {...props} />;
  const targets = setup.columns.filter((c) => c.can_be_target);
  const target = targets.find((c) => c.name === form.target);
  const features = setup.columns.filter((c) => c.can_be_feature && c.name !== form.target && c.name !== form.time_column);
  const chosen = form.features.filter((f) => features.some((c) => c.name === f));
  const submit = async (e) => {
    e.preventDefault();
    const numbers = Object.fromEntries(["test_fraction", "n_estimators", "min_samples_leaf", "threshold", "random_state"].map((k) => [k, Number(form[k])]));
    const model = await run(() => api.post("/pipeline/models", { ...form, ...numbers, dataset_id: dataset.id, features: chosen, time_column: form.time_column || null, max_depth: form.max_depth ? Number(form.max_depth) : null }));
    if (model) onTrained(model);
  };
  if (!targets.length) return <Notice tone="warning">No column of this dataset can be an outcome label. {setup.message}</Notice>;
  return (
    <form className="form" onSubmit={submit}>
      {setup.message && <Notice>{setup.message}</Notice>}
      <Field label="Model name"><input required maxLength={200} value={form.name} onChange={(e) => set({ name: e.target.value })} /></Field>
      <Field label="Outcome column" help="States whether the run failed"><Select required placeholder="Choose a column" value={form.target} onChange={(e) => set({ target: e.target.value, failure_value: "" })} options={targets.map((c) => c.name)} /></Field>
      {target && <Field label="Value that means failure"><Select required placeholder="Choose a value" value={form.failure_value} onChange={(e) => set({ failure_value: e.target.value })} options={target.values} /></Field>}
      <Field label="Time column" help="Trains on earlier runs and tests on later ones"><Select placeholder="None (random split)" value={form.time_column} onChange={(e) => set({ time_column: e.target.value })} options={setup.columns.filter((c) => c.can_be_time).map((c) => c.name)} /></Field>
      <CheckList legend="Input features" options={features.map((c) => ({ value: c.name, note: c.type }))} selected={chosen} onChange={(f) => set({ features: f })} />
      <p className="hint">Leave out anything only known after a run ends, such as an exit code or error count.</p>
      <div className="form-row"><Field label="Test share">{number("test_fraction", { min: 0.1, max: 0.5, step: 0.05 })}</Field><Field label="Threshold">{number("threshold", { min: 0.01, max: 0.99, step: 0.01 })}</Field></div>
      <div className="form-row"><Field label="Trees">{number("n_estimators", { min: 10, max: 1000 })}</Field><Field label="Max depth">{number("max_depth", { min: 1, max: 100, required: false, placeholder: "No limit" })}</Field></div>
      <div className="form-row"><Field label="Min leaf size">{number("min_samples_leaf", { min: 1, max: 100 })}</Field><Field label="Random seed">{number("random_state", { min: 0 })}</Field></div>
      <label className="check"><input type="checkbox" checked={form.balance_classes} onChange={(e) => set({ balance_classes: e.target.checked })} />Give rare failures more weight in training</label>
      <ErrorNotice error={error} />
      <Button type="submit" variant="primary" icon={BrainCircuit} busy={busy} disabled={!chosen.length}>{busy ? "Training" : "Train and evaluate"}</Button>
    </form>
  );
}

function Evaluation({ model }) {
  const e = model.evaluation, c = e.confusion, b = e.baseline;
  const rows = [["Precision", "Of the runs flagged, how many failed", e.precision, b.precision], ["Recall", "Of the failed runs, how many were flagged", e.recall, b.recall], ["F1-score", "Harmonic mean of the two", e.f1, b.f1],
    ["ROC-AUC", "Ranking quality at any threshold", e.roc_auc, b.roc_auc], ["PR-AUC", "Precision across recall levels, for rare failures", e.pr_auc, b.pr_auc]];
  return (
    <>
      {e.warnings.map((w) => <Notice key={w} tone="warning">{w}</Notice>)}
      <Card title="Evaluation on held-out runs" hint={`${e.split.description} Metrics at threshold ${e.threshold}.`} flush>
        <Table rows={rows.map(([name, help, value, base]) => ({ id: name, name, help, value, base }))} columns={[
          { key: "name", label: "Metric", render: (r) => <><strong>{r.name}</strong><div className="hint">{r.help}</div></> }, { key: "value", label: "Model", align: "right", render: (r) => metric(r.value) }, { key: "base", label: "Baseline", align: "right", render: (r) => metric(r.base) }]} />
        <p className="table-empty hint">Baseline: {b.description}</p>
      </Card>
      <div className="grid2">
        <Card title="Confusion matrix" hint={`${num(e.test_runs)} test runs`}>
          <div className="confusion"><span /><strong>Flagged</strong><strong>Not flagged</strong>
            <strong>Failed</strong><div className="cell hit"><b>{num(c.tp)}</b>caught</div><div className="cell"><b>{num(c.fn)}</b>missed</div>
            <strong>Succeeded</strong><div className="cell"><b>{num(c.fp)}</b>false alarms</div><div className="cell hit"><b>{num(c.tn)}</b>correctly passed</div></div>
        </Card>
        {e.roc_curve.length > 0 && <ChartCard title="ROC curve" rows={e.roc_curve} columns={[{ key: "fpr", label: "False positive rate", align: "right" }, { key: "tpr", label: "True positive rate", align: "right" }]}><RocCurve points={e.roc_curve} /></ChartCard>}
      </div>
      <ChartCard title="Most influential features" hint="Share of the trees' impurity reduction. It shows what the model uses, not what causes failures." rows={e.importance}
        columns={[{ key: "feature", label: "Feature" }, { key: "importance", label: "Importance", align: "right", render: (r) => share(r.importance) }, { key: "auc_drop", label: "ROC-AUC lost when shuffled", align: "right", render: (r) => metric(r.auc_drop) }]}>
        <RankedBars data={e.importance} name="feature" value="importance" label="Importance" format={share} /></ChartCard>
    </>
  );
}

function SingleRun({ model }) {
  const { config } = model;
  const [values, setValues] = useState(() => ({ ...config.typical, ...Object.fromEntries(config.encoded_features.map((f) => [f, config.levels[f][0]])) }));
  const [result, setResult] = useState(null);
  const { busy, error, run } = useAction();
  const set = (f, v) => { setValues({ ...values, [f]: v }); setResult(null); };
  return (
    <Card title="Estimate one run" hint="Starts from typical training values">
      <form className="form" onSubmit={async (e) => { e.preventDefault(); const r = await run(() => api.post(`/pipeline/models/${model.id}/score-one`, { values })); if (r) setResult(r); }}>
        <div className="form-row">{config.features.map((f) => <Field key={f} label={<code>{f}</code>}>{config.levels[f] ? <Select value={values[f]} onChange={(e) => set(f, e.target.value)} options={config.levels[f]} />
          : <input type="number" step="any" value={values[f] ?? ""} onChange={(e) => set(f, e.target.value)} />}</Field>)}</div>
        <ErrorNotice error={error} />
        <div className="row"><Button type="submit" busy={busy}>Estimate risk</Button>{result && <><strong>{share(result.risk, 0)} of trees vote for failure</strong><Status value={result.elevated ? "high" : "good"} label={result.elevated ? "At or above threshold" : "Below threshold"} /></>}</div>
      </form>
    </Card>
  );
}

function Scoring({ model, datasets }) {
  const scores = useResource(`scores:${model.id}`, () => api.get("/pipeline/scores"));
  const [datasetId, setDatasetId] = useState(String(datasets.find((d) => d.id === model.dataset_id)?.id ?? datasets[0]?.id ?? ""));
  const [group, setGroup] = useState(null);
  const setup = useResource(datasetId ? `setup:${datasetId}` : null, () => api.get(`/pipeline/setup/${datasetId}`));
  const [fresh, setFresh] = useState(null);
  const { busy, error, run } = useAction();
  const groups = setup.data?.columns.filter((c) => c.type === "categorical").map((c) => c.name) || [];
  const groupColumn = group ?? groups.find((g) => /pipeline|job|dag/i.test(g)) ?? "";
  const entry = fresh || scores.data?.find((s) => s.params.model_id === model.id);
  const r = entry?.result;
  const score = async (e) => {
    e.preventDefault();
    const next = await run(() => api.post(`/pipeline/models/${model.id}/score`, { dataset_id: Number(datasetId), group_column: groupColumn || null }));
    if (next) setFresh(next);
  };
  return (
    <>
      <Card title="Estimate risk for a dataset of runs"><form className="form" onSubmit={score}>
        <div className="form-row"><Field label="Runs"><Select value={datasetId} onChange={(e) => { setDatasetId(e.target.value); setGroup(null); }} options={datasets.map((d) => ({ value: d.id, label: d.name }))} /></Field>
          <Field label="Group by pipeline"><Select placeholder="No grouping" value={groupColumn} onChange={(e) => setGroup(e.target.value)} options={groups} /></Field>
          <Button type="submit" busy={busy} disabled={!datasetId}>Estimate risk</Button></div>
        <ErrorNotice error={error || scores.error} /></form></Card>
      {r && <>
        <Notice>{r.note}{r.includes_training_data && " This dataset includes the runs the model learned from, so their scores look more certain than scores of new runs will."}</Notice>
        <Stats><Stat label="Runs at or above threshold" value={num(r.elevated)} note={`of ${num(r.runs)}, threshold ${r.threshold}`} /><Stat label="Mean risk score" value={share(r.mean_risk)} note="share of trees voting for failure" /></Stats>
        <ChartCard title="Risk scores" hint="Runs by share of trees voting for failure" rows={r.distribution} columns={[{ key: "from", label: "From", align: "right" }, { key: "to", label: "To", align: "right" }, { key: "count", label: "Runs", align: "right" }]}>
          <Columns data={r.distribution.map((d) => ({ ...d, label: `${d.from.toFixed(1)}–${d.to.toFixed(1)}` }))} x="label" series={[{ key: "count", label: "Runs" }]} /></ChartCard>
        {r.groups.length > 0 && <Card title="By pipeline" flush><Table rows={r.groups} rowKey={(g) => g.name} columns={[{ key: "name", label: r.group_column, render: (g) => <code>{g.name}</code> },
          { key: "latest", label: "Latest run", render: (g) => <><span className="figure">{share(g.latest_risk, 0)}</span><Status value={g.elevated ? "high" : "good"} label={g.elevated ? "Elevated" : "Below threshold"} /></> },
          { key: "mean", label: "Mean score", align: "right", render: (g) => share(g.mean_risk) }, { key: "elevated_runs", label: "Elevated runs", align: "right", render: (g) => num(g.elevated_runs) }, { key: "runs", label: "Runs", align: "right", render: (g) => num(g.runs) }]} /></Card>}
        <Card title="Highest-risk runs" hint={r.runs > r.records.length ? `Top ${r.records.length} of ${num(r.runs)}` : undefined} flush><RecordTable rows={r.records} page={12} columns={Object.keys(r.records[0]).filter((k) => !k.startsWith("_"))}
          lead={[{ label: "Risk score", render: (x) => share(x._risk, 0) }]} /></Card></>}
    </>
  );
}

export default function RiskModels() {
  const { datasets, loading } = useDatasets();
  const usable = datasets.filter((d) => d.status !== "processing");
  const models = useResource("models", () => api.get("/pipeline/models"));
  const [datasetId, setDatasetId] = useState("");
  const [modelId, setModelId] = useState(null);
  const removal = useAction();
  const toast = useToast();
  const training = usable.find((d) => String(d.id) === datasetId);
  const setup = useResource(training ? `setup:${datasetId}` : null, () => api.get(`/pipeline/setup/${datasetId}`));
  if (models.error) return <ErrorNotice error={models.error} onRetry={models.reload} />;
  if (models.loading || loading) return <Loading />;
  const model = models.data.models.find((m) => m.id === modelId) || models.data.models[0];
  const remove = async () => {
    const done = await removal.run(async () => { await api.delete(`/pipeline/models/${model.id}`); return true; });
    if (!done) return false;
    toast(`${model.name} was deleted.`); setModelId(null); await models.reload();
    return true;
  };
  return (
    <div className="split-wide">
      <div className="stack">
        <Card title="Train a model" hint="Random Forest on past runs with a known outcome">
          <div className="form">
            {usable.length ? <Field label="Execution history"><Select placeholder="Choose a dataset" value={datasetId} onChange={(e) => setDatasetId(e.target.value)} options={usable.map((d) => ({ value: d.id, label: `${d.name}${d.is_synthetic ? " (synthetic)" : ""}` }))} /></Field>
              : !datasetId && <Link className="btn btn-primary" to="/datasets">Upload an execution history</Link>}
            <ErrorNotice error={setup.error} onRetry={setup.reload} />
            {(setup.loading || (datasetId && !training)) && <Loading label={training ? "Reading columns" : "Analysing the runs"} />}
            {training && setup.data && <TrainForm key={datasetId} dataset={training} setup={setup.data} onTrained={async (m) => { await models.reload(); setModelId(m.id); toast("Model trained and tested on held-out runs."); }} />}
          </div>
        </Card>
        {models.data.models.length > 0 && <Card title="Models"><ul className="list">{models.data.models.map((m) => (
          <li key={m.id}><div><button type="button" className="text-btn" aria-pressed={m === model} onClick={() => setModelId(m.id)}>{m.name}</button><p>{m.dataset_name}, {dateTime(m.created_at)}</p></div><span className="muted" title="ROC-AUC">{metric(m.evaluation.roc_auc)}</span></li>))}</ul></Card>}
      </div>
      <div className="stack">
        {!model ? <Card><Empty icon={BrainCircuit} title="No risk estimate available" action={!datasetId && !usable.some((d) => d.original_filename === RUNS) && <SampleButton files={[RUNS]} onLoaded={(d) => setDatasetId(String(d.id))}>Load a synthetic run history</SampleButton>}>{models.data.message}</Empty></Card> : <>
          <div className="row between"><div className="row"><h2>{model.name}</h2>{model.is_synthetic && <Tag>Trained on synthetic data</Tag>}</div><ConfirmButton key={model.id} icon={Trash2} busy={removal.busy} error={removal.error} onConfirm={remove} title={`Delete ${model.name}?`} text="This permanently removes the model and its risk estimates. The dataset is kept." confirm="Delete model">Delete model</ConfirmButton></div>
          {model.is_synthetic && <Notice tone="warning">This model learned from generated runs. Its metrics say nothing about how it would perform on real pipelines.</Notice>}
          <Evaluation model={model} />
          <SingleRun key={`one${model.id}`} model={model} />
          <Scoring key={`all${model.id}`} model={model} datasets={usable} />
        </>}
      </div>
    </div>
  );
}
