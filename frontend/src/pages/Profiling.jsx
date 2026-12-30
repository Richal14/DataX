import { ChartColumn, CircleDashed, TableProperties } from "lucide-react";
import { useState } from "react";
import { ChartCard, Histogram, RankedBars } from "../charts/index.jsx";
import { DatasetPage, DataTable } from "../components/data.jsx";
import { Card, ErrorNotice, Loading, Notice, Stat, Stats, Tag } from "../components/ui.jsx";
import { useResource } from "../hooks/useResource.js";
import { api } from "../services/api.js";
import { cell, num, pct } from "../services/format.js";

function ColumnDetail({ column }) {
  const n = column.numeric;
  const kinds = Object.entries(column.value_kinds);
  const top = column.top_values.map((t) => ({ ...t, value: String(cell(t.value)) }));
  return (
    <div className="stack" id="column">
      <Card title={<code>{column.name}</code>} actions={<Tag>{column.inferred_type}</Tag>}
        hint={`Stored as ${column.stored_type}${column.expected_type && column.inferred_type === "mixed" ? `, mostly ${column.expected_type}` : ""}`}>
        <div className="stack">
          {column.type_mismatches > 0 && <Notice tone="warning">{num(column.type_mismatches)} values are not plain {column.expected_type} values
            ({kinds.map(([k, c]) => `${k.replace("_", " ")}: ${num(c)}`).join(", ")}). See Diagnostics for a conversion.</Notice>}
          <Stats>
            <Stat label="Values" value={num(column.count)} /><Stat label="Missing" value={num(column.missing)} note={pct(column.missing_pct)} />
            <Stat label="Unique" value={num(column.unique)} note={column.unique_pct !== null ? `${pct(column.unique_pct)} of values` : undefined} />
            {!n && column.min !== null && <><Stat label="Minimum" value={<small className="value">{cell(column.min)}</small>} /><Stat label="Maximum" value={<small className="value">{cell(column.max)}</small>} /></>}
            {column.text && <Stat label="Text length" value={`${num(column.text.min_length)}–${num(column.text.max_length)}`} note={`${num(column.text.mean_length, 1)} on average`} />}
          </Stats>
          {n && <Stats>
            <Stat label="Minimum" value={num(n.min)} /><Stat label="First quartile" value={num(n.q1)} /><Stat label="Median" value={num(n.median)} />
            <Stat label="Mean" value={num(n.mean)} /><Stat label="Third quartile" value={num(n.q3)} /><Stat label="Maximum" value={num(n.max)} />
            <Stat label="Std deviation" value={num(n.std)} /><Stat label="Skewness" value={num(n.skewness)} />
          </Stats>}
        </div>
      </Card>
      {n && n.histogram.length > 1 && (
        <ChartCard title="Distribution" rows={n.histogram}
          hint={n.q3 - n.q1 < 0.05 * (n.max - n.min) ? `Rows per value range. Extreme values stretch this axis: the middle half lies between ${num(n.q1)} and ${num(n.q3)}.` : "Rows per value range"}
          columns={[{ key: "from", label: "From", align: "right", render: (r) => num(r.from) }, { key: "to", label: "To", align: "right", render: (r) => num(r.to) }, { key: "count", label: "Rows", align: "right" }]}>
          <Histogram bins={n.histogram} />
        </ChartCard>
      )}
      {top.length > 0 && !(n && column.unique > 20) && (
        <ChartCard title="Most frequent values" hint={column.unique > top.length ? `Top ${top.length} of ${num(column.unique)}` : undefined} rows={top}
          columns={[{ key: "value", label: "Value" }, { key: "count", label: "Rows", align: "right" }, { key: "pct", label: "Share", align: "right", render: (r) => pct(r.pct) }]}>
          <RankedBars data={top} name="value" value="count" label="Rows" />
        </ChartCard>
      )}
    </div>
  );
}

const SHOWS = [[TableProperties, "Schema", "The type, unique values and range of every column"], [CircleDashed, "Missing values", "Where they are and how much they matter"],
  [ChartColumn, "Distributions", "The shape of each column, and its most frequent values"]];
const SCHEMA = [
  { key: "name", label: "Column", locked: true, sort: (c) => c.name, render: (c) => <button type="button" className="text-btn"><code>{c.name}</code></button> },
  { key: "type", label: "Type", sort: (c) => c.inferred_type, render: (c) => <Tag>{c.inferred_type}</Tag> },
  { key: "stored", label: "Stored as", hidden: true, sort: (c) => c.stored_type, render: (c) => <code>{c.stored_type}</code> },
  { key: "missing", label: "Missing", align: "right", sort: (c) => c.missing, render: (c) => (c.missing ? `${num(c.missing)} (${pct(c.missing_pct)})` : "0") },
  { key: "unique", label: "Unique", align: "right", sort: (c) => c.unique, render: (c) => num(c.unique) },
  { key: "min", label: "Minimum", align: "right", sort: (c) => c.numeric?.min, render: (c) => num(c.numeric?.min) },
  { key: "median", label: "Median", align: "right", sort: (c) => c.numeric?.median, render: (c) => num(c.numeric?.median) },
  { key: "mean", label: "Mean", align: "right", sort: (c) => c.numeric?.mean, render: (c) => num(c.numeric?.mean) },
  { key: "max", label: "Maximum", align: "right", sort: (c) => c.numeric?.max, render: (c) => num(c.numeric?.max) },
  { key: "std", label: "Std deviation", align: "right", sort: (c) => c.numeric?.std, render: (c) => num(c.numeric?.std) },
];

function Profile({ dataset, dataKey }) {
  const { data, error, loading, reload } = useResource(`profile:${dataKey}`, () => api.get(`/profiling/${dataset.id}`));
  const [name, setName] = useState(null);
  if (error) return <ErrorNotice error={error} onRetry={reload} />;
  if (loading) return <Loading />;
  const p = data.result;
  const column = p.column_profiles.find((c) => c.name === name) || p.column_profiles[0];
  return (
    <>
      <Stats>
        <Stat label="Rows" value={num(p.rows)} /><Stat label="Columns" value={num(p.columns)} />
        <Stat label="Missing cells" value={num(p.missing_cells)} note={pct(p.missing_pct)} />
        <Stat label="Duplicate rows" value={num(p.duplicate_rows)} note={pct(p.duplicate_pct)} />
        <Stat label="Mixed-type columns" value={p.column_profiles.filter((c) => c.inferred_type === "mixed").length} />
      </Stats>
      <Card title="Schema" hint="Choose a column to see its details below. Statistics apply to numeric columns." flush>
        <DataTable label="columns" columns={SCHEMA} rows={p.column_profiles} rowKey={(c) => c.name} selected={column.name}
          search={(c) => c.name} filter={{ label: "Column type", all: "All types", of: (c) => c.inferred_type }}
          onRow={(c) => { setName(c.name); requestAnimationFrame(() => document.getElementById("column").scrollIntoView({ block: "start" })); }} />
      </Card>
      <ColumnDetail key={column.name} column={column} />
    </>
  );
}

export default function Profiling() {
  return <DatasetPage title="Data Profiling" intro="Structure and descriptive statistics. Choose a column to inspect it."
    shows={SHOWS}>
    {(dataset, key) => <Profile dataset={dataset} dataKey={key} />}</DatasetPage>;
}
