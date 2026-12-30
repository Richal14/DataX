import { lazy, Suspense } from "react";
import { Link, Navigate, Route, Routes, useLocation } from "react-router-dom";
import { Compass, ServerOff } from "lucide-react";
import { PageHead } from "./components/data.jsx";
import Logo from "./components/Logo.jsx";
import { Button, Card, Empty, Loading } from "./components/ui.jsx";
import { DatasetsProvider } from "./hooks/useDatasets.jsx";
import { useSession } from "./hooks/useSession.jsx";
import { useAction } from "./hooks/useResource.js";
import AppLayout from "./layouts/AppLayout.jsx";
import Landing from "./pages/landing/Landing.jsx";

const Overview = lazy(() => import("./pages/Overview.jsx"));
const Datasets = lazy(() => import("./pages/Datasets.jsx"));
const DatasetDetail = lazy(() => import("./pages/DatasetDetail.jsx"));
const Profiling = lazy(() => import("./pages/Profiling.jsx"));
const Quality = lazy(() => import("./pages/Quality.jsx"));
const Anomalies = lazy(() => import("./pages/Anomalies.jsx"));
const Drift = lazy(() => import("./pages/Drift.jsx"));
const Pipeline = lazy(() => import("./pages/Pipeline.jsx"));
const Diagnostics = lazy(() => import("./pages/Diagnostics.jsx"));
const Repair = lazy(() => import("./pages/Repair.jsx"));
const Reports = lazy(() => import("./pages/Reports.jsx"));
const Docs = lazy(() => import("./pages/Docs.jsx"));
const Settings = lazy(() => import("./pages/Settings.jsx"));

const NotFound = () => (
  <><PageHead title="Page not found" /><Card><Empty icon={Compass} title="There is no page at this address" action={<Link className="btn btn-primary" to="/">Go to the overview</Link>}>
    The link may be old or mistyped. Your datasets are not affected.</Empty></Card></>
);

/** Shown in place of the start page, so that a visitor with data never thinks it is gone. */
function Unreachable() {
  const { failure, check } = useSession();
  const { busy, run } = useAction();
  return (
    <main className="unreachable"><Logo /><Card><Empty icon={ServerOff} title="The server is not answering"
      action={<Button variant="primary" busy={busy} onClick={() => run(check)}>Try again</Button>}>{failure.message} You will continue on this page once it responds.</Empty></Card></main>
  );
}

export default function App() {
  const { user, checking, failure } = useSession();
  const { pathname } = useLocation();
  if (pathname === "/docs") return <Suspense fallback={<Loading label="Opening the documentation" full />}><Docs /></Suspense>;
  if (checking) return <Loading label="Opening DataX" full />;
  if (user && pathname === "/home") return <Landing />;
  if (!user && failure) return <Unreachable />;
  if (!user) {
    return (
      <Routes>
        <Route path="/" element={<Landing />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    );
  }
  return (
    <DatasetsProvider>
      <AppLayout>
        <Suspense fallback={<Loading />}>
          <Routes>
            <Route path="/" element={<Overview />} />
            <Route path="/datasets" element={<Datasets />} />
            <Route path="/datasets/:id" element={<DatasetDetail />} />
            <Route path="/profiling" element={<Profiling />} />
            <Route path="/quality" element={<Quality />} />
            <Route path="/anomalies" element={<Anomalies />} />
            <Route path="/drift" element={<Drift />} />
            <Route path="/pipeline" element={<Pipeline />} />
            <Route path="/diagnostics" element={<Diagnostics />} />
            <Route path="/repair" element={<Repair />} />
            <Route path="/repair/:repairId" element={<Repair />} />
            <Route path="/reports" element={<Reports />} />
            <Route path="/settings" element={<Settings />} />
            <Route path="*" element={<NotFound />} />
          </Routes>
        </Suspense>
      </AppLayout>
    </DatasetsProvider>
  );
}
