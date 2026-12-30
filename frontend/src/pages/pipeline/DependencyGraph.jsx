import "@xyflow/react/dist/style.css";
import { addEdge, Background, Controls, Handle, Position, ReactFlow, useEdgesState, useNodesState } from "@xyflow/react";
import { Boxes, BrainCircuit, Database, Download, Filter, Plus, Save, Send, ShieldCheck, Shuffle, Trash2, Workflow } from "lucide-react";
import { useCallback, useMemo, useState } from "react";
import { Button, Card, ConfirmButton, Empty, ErrorNotice, Field, Loading, Notice, Select, Status } from "../../components/ui.jsx";
import { useDatasets } from "../../hooks/useDatasets.jsx";
import { useToast } from "../../hooks/useToast.jsx";
import { useAction, useResource } from "../../hooks/useResource.js";
import { api } from "../../services/api.js";
import { num, score, share } from "../../services/format.js";

const KINDS = {
  source: ["Data source", Database], ingestion: ["Ingestion", Download], preprocessing: ["Preprocessing", Filter], validation: ["Validation", ShieldCheck],
  transformation: ["Transformation", Shuffle], training: ["Model training", BrainCircuit], output: ["Output", Send],
};

function StageNode({ data, selected }) {
  const [label, Icon] = KINDS[data.kind];
  const { runs, dataset } = data.status || {};
  return (
    <div className={`flow-node ${selected ? "selected" : ""} ${runs?.last_failed ? "failed" : runs?.risk_elevated ? "elevated" : ""}`}>
      <Handle type="target" position={Position.Left} />
      <header><Icon size={14} />{label}</header>
      <strong>{data.label}</strong>
      {dataset && <span className="muted">{dataset.name}: quality {score(dataset.score)}</span>}
      {runs && <><Status value={runs.last_failed ? "failed" : "good"} label={runs.last_failed ? "Last run failed" : "Last run succeeded"} />
        <span className="muted">{num(runs.failures)} of {num(runs.total)} runs failed</span>
        {runs.latest_risk !== null && <span>Risk score {share(runs.latest_risk, 0)}{runs.risk_elevated && ", elevated"}</span>}</>}
      {data.pipeline && !runs && <span className="muted">{data.status ? "No execution records" : data.loading ? "Loading its runs" : "Save to see its runs"}</span>}
      <Handle type="source" position={Position.Right} />
    </div>
  );
}
const nodeTypes = { stage: StageNode };

const toFlow = (node) => ({ id: node.id, type: "stage", initialWidth: 190, initialHeight: 64, position: { x: node.x, y: node.y }, data: { kind: node.kind, label: node.label, dataset_id: node.dataset_id, pipeline: node.pipeline } });
const edgeOf = ({ source, target }) => ({ id: `${source}-${target}`, source, target });
const template = () => {
  const spots = { source: [0, 80], ingestion: [240, 80], preprocessing: [480, 80], validation: [480, 250], transformation: [720, 80], training: [960, 80], output: [1200, 80] };
  const nodes = Object.entries(spots).map(([kind, [x, y]]) => ({ id: kind, kind, label: KINDS[kind][0], x, y, dataset_id: null, pipeline: null }));
  const links = [["source", "ingestion"], ["ingestion", "preprocessing"], ["ingestion", "validation"], ["preprocessing", "transformation"], ["validation", "transformation"], ["transformation", "training"], ["training", "output"]];
  return { nodes, edges: links.map(([source, target]) => ({ source, target })) };
};

function HistoryPanel({ history, setHistory, datasets, models }) {
  const setup = useResource(history ? `setup:${history.dataset_id}` : null, () => api.get(`/pipeline/setup/${history.dataset_id}`));
  const columns = setup.data?.columns || [];
  const status = columns.find((c) => c.name === history?.status_column);
  const choose = async (id) => {
    if (!id) return setHistory(null);
    setHistory({ dataset_id: Number(id), pipeline_column: "", status_column: "", failure_value: "", time_column: null, model_id: null });
  };
  const set = (change) => setHistory({ ...history, ...change });
  return (
    <Card title="Execution records" hint="Optional. Links stages to rows of an execution history, so that real status can be shown.">
      <div className="form">
        <Field label="Execution history"><Select placeholder="None" value={history?.dataset_id ?? ""} onChange={(e) => choose(e.target.value)} options={datasets.map((d) => ({ value: d.id, label: d.name }))} /></Field>
        <ErrorNotice error={setup.error} />
        {history && columns.length > 0 && <>
          <Field label="Pipeline name column"><Select placeholder="Choose a column" value={history.pipeline_column} onChange={(e) => set({ pipeline_column: e.target.value })} options={columns.map((c) => c.name)} /></Field>
          <Field label="Outcome column"><Select placeholder="Choose a column" value={history.status_column} onChange={(e) => set({ status_column: e.target.value, failure_value: "" })} options={columns.filter((c) => c.can_be_target).map((c) => c.name)} /></Field>
          {status && <Field label="Value that means failure"><Select placeholder="Choose a value" value={history.failure_value} onChange={(e) => set({ failure_value: e.target.value })} options={status.values} /></Field>}
          <Field label="Time column" help="Decides which run is the latest. Without one, file order is used."><Select placeholder="None" value={history.time_column ?? ""} onChange={(e) => set({ time_column: e.target.value || null })} options={columns.filter((c) => c.can_be_time).map((c) => c.name)} /></Field>
          <Field label="Risk model"><Select placeholder="None" value={history.model_id ?? ""} onChange={(e) => set({ model_id: Number(e.target.value) || null })} options={models.map((m) => ({ value: m.id, label: m.name }))} /></Field>
        </>}
      </div>
    </Card>
  );
}

function Editor({ graph, datasets, models, onSaved, onDeleted }) {
  const [nodes, setNodes, onNodesChange] = useNodesState(useMemo(() => graph.nodes.map(toFlow), [graph]));
  const [edges, setEdges, onEdgesChange] = useEdgesState(useMemo(() => graph.edges.map(edgeOf), [graph]));
  const [name, setName] = useState(graph.name);
  const [history, setHistory] = useState(graph.history || null);
  const [kind, setKind] = useState("transformation");
  const [dirty, setDirty] = useState(!graph.id);
  const status = useResource(graph.id ? `status:${graph.id}:${graph.updated_at}` : null, () => api.get(`/pipeline/graphs/${graph.id}/status`));
  const action = useAction();
  const toast = useToast();
  const selected = nodes.find((n) => n.selected);
  const shown = useMemo(() => nodes.map((n) => ({ ...n, data: { ...n.data, status: status.data?.nodes[n.id], loading: status.loading } })), [nodes, status.data, status.loading]);
  const touch = () => setDirty(true);
  const connect = useCallback((link) => { setEdges((old) => addEdge({ ...link, id: `${link.source}-${link.target}` }, old)); setDirty(true); }, [setEdges]);
  const add = () => {
    const right = nodes.reduce((max, n) => Math.max(max, n.position.x), -240);
    setNodes([...nodes.map((n) => ({ ...n, selected: false })), { ...toFlow({ id: crypto.randomUUID(), kind, label: KINDS[kind][0], x: right + 240, y: 80, dataset_id: null, pipeline: null }), selected: true }]);
    touch();
  };
  const edit = (change) => { setNodes(nodes.map((n) => (n.id === selected.id ? { ...n, data: { ...n.data, ...change } } : n))); touch(); };
  const remove = () => { setNodes(nodes.filter((n) => n.id !== selected.id)); setEdges(edges.filter((e) => e.source !== selected.id && e.target !== selected.id)); touch(); };
  const ready = !history || (history.pipeline_column && history.status_column && history.failure_value);
  const save = () => action.run(async () => {
    const body = { name, history, edges: edges.map(({ source, target }) => ({ source, target })),
      nodes: nodes.map((n) => ({ id: n.id, kind: n.data.kind, label: n.data.label || KINDS[n.data.kind][0], x: n.position.x, y: n.position.y, dataset_id: n.data.dataset_id ?? null, pipeline: n.data.pipeline || null })) };
    onSaved(graph.id ? await api.put(`/pipeline/graphs/${graph.id}`, body) : await api.post("/pipeline/graphs", body));
    toast("Pipeline graph saved.");
  });
  const names = status.data?.pipelines || [];
  return (
    <div className="stack">
      <ErrorNotice error={action.error || status.error} />
      {status.data?.warnings.map((w) => <Notice key={w} tone="warning">{w}</Notice>)}
      <Card flush title={<input aria-label="Graph name" value={name} maxLength={200} onChange={(e) => { setName(e.target.value); touch(); }} />}
        actions={<><Select aria-label="Stage type" value={kind} onChange={(e) => setKind(e.target.value)} options={Object.entries(KINDS).map(([value, [label]]) => ({ value, label }))} />
          <Button icon={Plus} onClick={add}>Add stage</Button>
          <Button variant="primary" icon={Save} busy={action.busy} disabled={!dirty || !ready || !name.trim()} onClick={save}>{dirty ? "Save" : "Saved"}</Button></>}>
        <div className="flow" style={{ marginTop: 14 }}>
          <ReactFlow nodes={shown} edges={edges} nodeTypes={nodeTypes} fitView minZoom={0.25} fitViewOptions={{ maxZoom: 1, padding: "8%" }} deleteKeyCode={["Delete", "Backspace"]}
            onNodesChange={(changes) => { onNodesChange(changes); if (changes.toArray().some((c) => c.type === "remove" || (c.type === "position" && c.dragging))) touch(); }}
            onEdgesChange={(changes) => { onEdgesChange(changes); if (changes.toArray().some((c) => c.type === "remove")) touch(); }} onConnect={connect}>
            <Background gap={20} size={1.4} /><Controls showInteractive={false} />
          </ReactFlow>
        </div>
      </Card>
      <p className="hint">Drag from the right edge of one stage to the left edge of another to connect them. Select a stage or connection and press Delete to remove it. DataX draws these dependencies; it does not run or schedule pipelines.</p>
      <div className="grid2 loose">
        <Card title={selected ? "Selected stage" : "Stage details"} actions={selected && <Button variant="danger" icon={Trash2} onClick={remove}>Remove stage</Button>}>
          {selected ? <div className="form">
            <Field label="Name"><input value={selected.data.label} maxLength={120} onChange={(e) => edit({ label: e.target.value })} /></Field>
            <Field label="Type"><Select value={selected.data.kind} onChange={(e) => edit({ kind: e.target.value })} options={Object.entries(KINDS).map(([value, [label]]) => ({ value, label }))} /></Field>
            <Field label="Dataset" help="Shows its current quality score on the stage"><Select placeholder="None" value={selected.data.dataset_id ?? ""} onChange={(e) => edit({ dataset_id: Number(e.target.value) || null })} options={datasets.map((d) => ({ value: d.id, label: d.name }))} /></Field>
            <Field label="Pipeline in the execution history" help={names.length ? "Shows the outcome of its runs" : "Link and save execution records first to choose from their pipelines"}>
              <Select placeholder="None" disabled={!names.length && !selected.data.pipeline} value={selected.data.pipeline ?? ""} onChange={(e) => edit({ pipeline: e.target.value || null })}
                options={[...new Set([...names, ...(selected.data.pipeline ? [selected.data.pipeline] : [])])]} /></Field>
          </div> : <p className="muted">Select a stage in the graph to rename it or link it to a dataset or pipeline.</p>}
        </Card>
        <HistoryPanel history={history} datasets={datasets} models={models} setHistory={(h) => { setHistory(h); touch(); }} />
      </div>
      {graph.id && <div><ConfirmButton icon={Trash2} busy={action.busy} error={action.error} title={`Delete ${graph.name}?`} text="This permanently removes the graph. Its datasets and models are kept." confirm="Delete graph"
        onConfirm={async () => { const done = await action.run(async () => { await api.delete(`/pipeline/graphs/${graph.id}`); return true; }); if (done) { toast(`${graph.name} was deleted.`); onDeleted(); } return Boolean(done); }}>Delete this graph</ConfirmButton></div>}
    </div>
  );
}

export default function DependencyGraph() {
  const { datasets } = useDatasets();
  const graphs = useResource("graphs", () => api.get("/pipeline/graphs"));
  const models = useResource("models", () => api.get("/pipeline/models"));
  const [id, setId] = useState(null);
  const [draft, setDraft] = useState(null);
  if (graphs.error || models.error) return <ErrorNotice error={graphs.error || models.error} onRetry={() => { graphs.reload(); models.reload(); }} />;
  if (graphs.loading || models.loading) return <Loading />;
  const graph = draft || graphs.data.find((g) => g.id === id) || graphs.data[0];
  const start = (content) => setDraft({ name: "New pipeline", history: null, ...content });
  const buttons = <><Button variant={graph ? "secondary" : "primary"} icon={Workflow} onClick={() => start(template())}>{graph ? "New from template" : "Start from a standard pipeline"}</Button>
    <Button icon={Boxes} onClick={() => start({ nodes: [], edges: [] })}>{graph ? "New empty graph" : "Start empty"}</Button></>;
  if (!graph) return <Card><Empty icon={Workflow} title="No pipeline graph yet" action={buttons}>Draw how data moves from its sources to its outputs. Status and risk appear on a stage only when execution records support them.</Empty></Card>;
  return (
    <>
      <div className="row between">
        {!draft && graphs.data.length > 1 ? <Select aria-label="Pipeline graph" className="dataset-select" value={graph.id} onChange={(e) => setId(Number(e.target.value))} options={graphs.data.map((g) => ({ value: g.id, label: g.name }))} /> : <span />}
        <div className="row">{draft ? graphs.data.length > 0 && <Button onClick={() => setDraft(null)}>Discard draft</Button> : buttons}</div>
      </div>
      <Editor key={draft ? "draft" : `${graph.id}:${graph.updated_at}`} graph={graph} datasets={datasets.filter((d) => d.status !== "processing")} models={models.data.models}
        onSaved={async (saved) => { await graphs.reload(); setId(saved.id); setDraft(null); }} onDeleted={() => { setId(null); graphs.reload(); }} />
    </>
  );
}
