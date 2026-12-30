import { useSearchParams } from "react-router-dom";
import { PageHead } from "../components/data.jsx";
import { Tabs } from "../components/ui.jsx";
import DependencyGraph from "./pipeline/DependencyGraph.jsx";
import RiskModels from "./pipeline/RiskModels.jsx";

export default function Pipeline() {
  const [params, setParams] = useSearchParams();
  const tab = params.get("tab") === "model" ? "model" : "graph";
  return (
    <>
      <PageHead title="Pipeline Monitoring">Map how your pipelines depend on each other, and estimate failure risk from past runs.</PageHead>
      <Tabs label="Pipeline views" value={tab} onChange={(value) => setParams({ tab: value }, { replace: true })} tabs={[{ value: "graph", label: "Dependency graph" }, { value: "model", label: "Failure-risk model" }]} />
      {tab === "graph" ? <DependencyGraph /> : <RiskModels />}
    </>
  );
}
