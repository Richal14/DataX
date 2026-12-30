import { useEffect, useRef, useState } from "react";
import { Button, Modal } from "../components/ui.jsx";
import { api } from "../services/api.js";

/** Thrown when the person closes the sheet picker. useAction treats it as "nothing happened". */
class Cancelled extends Error {
  cancelled = true;
}

function SheetPicker({ sheets, onChoose, onCancel }) {
  const [name, setName] = useState((sheets.find((s) => s.default) || sheets[0]).name);
  const submit = (e) => { e.preventDefault(); onChoose(name); };
  return (
    <Modal title="Which sheet should DataX check?" onClose={onCancel} footer={<>
      <Button onClick={onCancel}>Cancel</Button><Button type="submit" form="sheet-picker" variant="primary">Use this sheet</Button></>}>
      <form id="sheet-picker" className="stack" onSubmit={submit}>
        <p>This workbook has more than one sheet. Each upload checks one of them.</p>
        <div className="choices" role="radiogroup" aria-label="Sheet">{sheets.map((s) => (
          <label key={s.name} className="check"><input type="radio" name="sheet" checked={s.name === name} disabled={!s.has_table} onChange={() => setName(s.name)} />
            <span>{s.name}{(s.hidden || !s.has_table) && <span className="muted"> ({[s.hidden && "hidden", !s.has_table && "no table"].filter(Boolean).join(", ")})</span>}</span></label>
        ))}</div>
      </form>
    </Modal>
  );
}

/** Uploads a file, asking first which sheet to use when an Excel workbook has several. Render `picker` somewhere. */
export function useUpload() {
  const [question, setQuestion] = useState(null);
  const pending = useRef(null);
  pending.current = question;
  useEffect(() => () => pending.current?.reject(new Cancelled()), []);

  const chooseSheet = async (file) => {
    if (!/\.xlsx?$/i.test(file.name)) return undefined;
    const sheets = await api.sheets(file);
    const usable = sheets.filter((s) => s.has_table);
    if (!usable.length || (usable.length === 1 && usable[0].default)) return undefined; // the server reads it, or explains why not
    try {
      return await new Promise((resolve, reject) => { setQuestion({ sheets, resolve, reject }); });
    } finally {
      setQuestion(null);
    }
  };
  return {
    /** `fields` may be a function of the chosen sheet, if any. Progress is "sheets" while the workbook is examined. */
    async upload(file, fields, onProgress) {
      onProgress(/\.xlsx?$/i.test(file.name) ? "sheets" : 0);
      const sheet = await chooseSheet(file);
      onProgress(0);
      const values = typeof fields === "function" ? fields(sheet) : fields;
      return api.upload(file, sheet === undefined ? values : { ...values, sheet }, onProgress);
    },
    picker: question && <SheetPicker sheets={question.sheets} onChoose={question.resolve} onCancel={() => question.reject(new Cancelled())} />,
  };
}
