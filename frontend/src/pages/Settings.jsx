import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { PageHead, StorageUse } from "../components/data.jsx";
import { Button, Card, ErrorNotice, Field, Modal, Select } from "../components/ui.jsx";
import { useToast } from "../hooks/useToast.jsx";
import { useAction } from "../hooks/useResource.js";
import { useSession } from "../hooks/useSession.jsx";
import { useTheme } from "../hooks/useTheme.jsx";
import { api } from "../services/api.js";
import { date } from "../services/format.js";
import { isBalanced, WeightEditor } from "./Quality.jsx";

function Form({ title, hint, submit, label, disabled, children }) {
  const { busy, error, run } = useAction();
  const toast = useToast();
  const send = async (e) => {
    e.preventDefault();
    if (await run(async () => { await submit(); return true; })) toast("Settings saved.");
  };
  return <Card title={title} hint={hint}><form className="form" onSubmit={send}>{children}<ErrorNotice error={error} />
    <div><Button type="submit" variant="primary" busy={busy} disabled={disabled}>{label}</Button></div></form></Card>;
}

export default function Settings() {
  const { user, setUser, end } = useSession();
  const navigate = useNavigate();
  const { theme, setTheme, motion, setMotion } = useTheme();
  const [prefs, setPrefs] = useState(user.preferences);
  const [confirming, setConfirming] = useState(false);
  const removal = useAction();
  const save = async (body) => setUser(await api.patch("/session", body));
  const number = (key, props) => <input type="number" required value={prefs[key]} onChange={(e) => setPrefs({ ...prefs, [key]: e.target.value })} {...props} />;
  const auto = prefs.contamination === "auto";
  return (
    <>
      <PageHead title="Settings">Defaults apply to new analyses. Existing results keep the settings they were made with.</PageHead>
      <div className="grid2">
        <Form title="Quality weights" hint="Default importance of each dimension" label="Save weights" disabled={!isBalanced(prefs.weights)}
          submit={() => save({ preferences: { ...user.preferences, weights: prefs.weights } })}>
          <WeightEditor weights={prefs.weights} onChange={(weights) => setPrefs({ ...prefs, weights })} />
        </Form>
        <Form title="Anomaly detection" hint="Default settings of both methods" label="Save detection settings" submit={() => save({ preferences: {
          weights: user.preferences.weights, iqr_k: Number(prefs.iqr_k), contamination: auto ? "auto" : Number(prefs.contamination), n_estimators: Number(prefs.n_estimators), random_state: Number(prefs.random_state) } })}>
          <div className="form-row"><Field label="IQR multiplier k">{number("iqr_k", { min: 0.1, max: 10, step: 0.1 })}</Field>
            <Field label="Contamination">{auto ? <input disabled value="Algorithm default" /> : number("contamination", { min: 0.001, max: 0.5, step: 0.001 })}</Field></div>
          <label className="check"><input type="checkbox" checked={auto} onChange={(e) => setPrefs({ ...prefs, contamination: e.target.checked ? "auto" : 0.05 })} />Use the algorithm's default cutoff</label>
          <div className="form-row"><Field label="Trees">{number("n_estimators", { min: 10, max: 1000 })}</Field><Field label="Random seed">{number("random_state", { min: 0 })}</Field></div>
        </Form>
        <Card title="Your data" hint={user.temporary_storage ? "Removed when this free site sleeps or restarts, often within the hour" : `Kept until ${date(user.expires_at)}`}>
          <StorageUse />
          <p>Only this browser can open your files. Clearing its site data loses them, so download anything you want to keep. On a shared computer, delete your data when you finish.</p>
          <div className="row" style={{ marginTop: 14 }}><Button variant="danger" onClick={() => setConfirming(true)}>Delete my data</Button></div>
        </Card>
        <Card title="Appearance"><Field label="Theme"><Select value={theme} onChange={(e) => setTheme(e.target.value)} options={[{ value: "dark", label: "Dark" }, { value: "light", label: "Light" }]} /></Field>
          <label className="check" style={{ marginTop: 14 }}><input type="checkbox" checked={motion} onChange={(e) => setMotion(e.target.checked)} />Moving background and animations</label></Card>
      </div>
      {confirming && (
        <Modal title="Delete all your data?" onClose={() => setConfirming(false)} footer={<>
          <Button onClick={() => setConfirming(false)}>Keep my data</Button>
          <Button variant="danger" busy={removal.busy} onClick={() => removal.run(async () => { await end(); navigate("/"); })}>Delete everything</Button></>}>
          <p>This permanently removes every dataset, result, report and repair in this browser session. It cannot be undone.</p>
          <ErrorNotice error={removal.error} />
        </Modal>
      )}
    </>
  );
}
