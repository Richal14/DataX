"""Report assembly and rendering to CSV and PDF."""
import csv
import io
from datetime import datetime, timezone
from xml.sax.saxutils import escape

import pandas as pd
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from sqlalchemy.orm import Session

from app.models.entities import Dataset, User
from app.services import analysis_service, dataset_service, repair_workflow

INK, MUTED, LINE, ACCENT = (colors.HexColor(c) for c in ("#14201d", "#5c6b67", "#d5ddda", "#0b6b5a"))
FORMULA_START = ("=", "+", "-", "@", "\t", "\r")


def _safe(value):
    """Keep spreadsheet programs from running text cells as formulas."""
    return f"'{value}" if isinstance(value, str) and value.startswith(FORMULA_START) else value


def spreadsheet_safe(frame: pd.DataFrame) -> pd.DataFrame:
    result = frame.copy()
    result.columns = [_safe(c) for c in frame.columns]
    for position in range(result.shape[1]):
        column = result.iloc[:, position]
        if not (pd.api.types.is_numeric_dtype(column) or pd.api.types.is_datetime64_any_dtype(column)):
            result.isetitem(position, column.map(_safe))
    return result


def build_report(db: Session, user: User, dataset: Dataset) -> dict:
    """Everything known about the current version, as a list of titled tables."""
    get = lambda kind: analysis_service.latest_or_run(db, user, dataset, kind)  # noqa: E731
    profile, quality = get("profile").result, get("quality").result
    anomaly, diagnostics = get("anomaly").result, get("diagnostics").result
    drift, risk = (analysis_service.latest(db, dataset, k) for k in ("drift", "risk"))
    version = dataset_service.get_version(db, dataset)
    iqr, forest = anomaly["iqr"], anomaly["isolation_forest"]
    columns = profile["column_profiles"]
    sections = []

    def add(title: str, header: list[str], rows: list[list], text: str = "", empty: str = "") -> None:
        sections.append({"title": title, "header": header, "rows": rows, "text": text if rows else (empty or text)})

    add("Dataset information", ["Property", "Value"], [
        ["Name", dataset.name], ["Original file", dataset.original_filename], ["Format", dataset.file_format.upper()],
        ["File size (bytes)", dataset.file_size], ["Uploaded (UTC)", f"{dataset.created_at:%Y-%m-%d %H:%M}"],
        ["Version analysed", f"{version.number} ({version.label})"],
        ["Rows", profile["rows"]], ["Columns", profile["columns"]],
        ["Data origin", "Synthetic (generated for testing)" if dataset.is_synthetic else "Uploaded by the user"],
        ["SHA-256 of the original", dataset.sha256],
        *[["Ingestion note", note] for note in dataset.ingestion_notes]])
    add("Profiling summary", ["Column", "Type", "Unique", "Min", "Max", "Mean", "Median", "Std dev"], [
        [c["name"], c["inferred_type"], c["unique"], c["min"], c["max"],
         *([c["numeric"][k] for k in ("mean", "median", "std")] if c["numeric"] else ["", "", ""])] for c in columns])
    add("Missing value analysis", ["Column", "Missing", "Missing %"],
        [[c["name"], c["missing"], c["missing_pct"]] for c in sorted(columns, key=lambda c: -c["missing"]) if c["missing"]],
        f"{profile['missing_cells']:,} of {profile['cells']:,} cells are missing.", "No values are missing.")
    add("Duplicate analysis", ["Measure", "Value"], [
        ["Rows repeating an earlier row", profile["duplicate_rows"]], ["Share of rows %", profile["duplicate_pct"]]])
    add("Data quality score", ["Dimension", "Weight", "Score (0-1)", "Points", "Explanation"],
        [[d["name"].capitalize(), d["weight"], d["score"], d["contribution"], d["explanation"]] for d in quality["dimensions"]]
        + [["Overall", 1, quality["score"] / 100, quality["score"], "Weighted sum, on a scale of 0 to 100"]],
        "Q = sum of weight × score over all dimensions. " + quality["disclaimer"])
    add("Outlier detection (IQR)", ["Column", "Q1", "Q3", "Lower bound", "Upper bound", "Flagged", "Flagged %"],
        [[s["column"], s["q1"], s["q3"], s["lower"], s["upper"], s["outliers"], s["outlier_pct"]] for s in iqr["columns"]],
        f"k = {iqr['k']:g}. {iqr['flagged_rows']:,} rows contain at least one flagged value. {iqr['note']}",
        "No numeric columns could be evaluated.")
    if forest["available"]:
        config = forest["config"]
        comparison = anomaly["comparison"]
        add("Anomaly detection (Isolation Forest)", ["Row", "Score", "Why it stands out"],
            [[r["_row"], r["_score"], "; ".join(x["reason"] for x in r["_reasons"])] for r in forest["records"][:25]],
            f"{forest['flagged_rows']:,} rows flagged; the {min(25, len(forest['records']))} highest scores are listed. "
            f"Contamination {config['contamination']}, {config['n_estimators']} trees, seed {config['random_state']}, "
            f"features: {', '.join(forest['features']['numeric'] + forest['features']['encoded'])}. "
            f"Flagged by both methods: {comparison['both']:,}; IQR only: {comparison['iqr_only']:,}; "
            f"Isolation Forest only: {comparison['forest_only']:,}. {forest['note']}")
    else:
        add("Anomaly detection (Isolation Forest)", [], [], empty=forest["message"])
    if drift:
        add("Distribution drift", ["Feature", "Severity", "PSI", "Test", "Adjusted p", "Finding"],
            [[f["column"], f["severity"], f["psi"], f["test"], f"{f['p_adjusted']:.3g}", f["explanation"]]
             for f in drift.result["features"]],
            f"Compared with {drift.params['reference_name']}. {drift.result['note']}")
    else:
        add("Distribution drift", [], [], empty="This version has not been compared with a reference.")
    if risk:
        r = risk.result
        add("Pipeline failure risk", ["Pipeline", "Runs", "Mean score", "Latest score", "Runs at or above threshold"],
            [[g["name"], g["runs"], g["mean_risk"], g["latest_risk"], g["elevated_runs"]] for g in r["groups"]]
            or [["All", r["runs"], r["mean_risk"], "", r["elevated"]]],
            f"Model '{risk.params['model_name']}', threshold {r['threshold']}. {r['note']}"
            + (" Based on synthetic data." if r["is_synthetic"] else "")
            + (" Includes runs the model was trained on." if r["includes_training_data"] else ""))
    else:
        add("Pipeline failure risk", [], [], empty="Not available: no model trained on labelled execution history has "
                                                    "scored this dataset.")
    add("Diagnostic recommendations", ["Severity", "Issue", "Affected", "Suggestion", "Reason", "Impact"],
        [[f["severity"], f["title"], f["affected"], f["suggestion"], f["reason"], f["impact"]]
         for f in diagnostics["findings"]], diagnostics["engine"], "No issues were found.")
    history = repair_workflow.history(db, user, dataset.id)
    add("Repair history", ["Repair", "Status", "Cells changed", "Rows removed", "Decided (UTC)"],
        [[r.title, r.status.replace("_", " "), r.preview["changed_cells"], r.preview["removed_rows"],
          f"{r.decided_at:%Y-%m-%d %H:%M}" if r.decided_at else ""] for r, _ in history],
        empty="No repairs have been proposed.")
    return {"dataset_id": dataset.id, "dataset": dataset.name, "version": version.number, "score": quality["score"],
            "is_synthetic": dataset.is_synthetic, "generated_at": datetime.now(timezone.utc), "sections": sections}


def to_csv(report: dict) -> bytes:
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["DataX report", _safe(report["dataset"]), f"version {report['version']}",
                     f"{report['generated_at']:%Y-%m-%d %H:%M} UTC"])
    for section in report["sections"]:
        writer.writerow([])
        writer.writerow([section["title"]])
        if section["text"]:
            writer.writerow([_safe(section["text"])])
        if section["rows"]:
            writer.writerow(section["header"])
            writer.writerows([_safe(v) for v in row] for row in section["rows"])
    return buffer.getvalue().encode("utf-8-sig")


def _pdf_text(value, limit: int = 400) -> str:
    """Escape markup and replace characters the built-in PDF fonts cannot draw."""
    if value is None:
        return ""
    if isinstance(value, float):
        size = abs(value)
        # Plain decimals throughout, except for values too small to show that way.
        text = (f"{value:.3g}" if 0 < size < 0.001 else f"{value:,.0f}" if size >= 10_000
                else f"{value:,.2f}".rstrip("0").rstrip(".") if size >= 10 else f"{value:.4f}".rstrip("0").rstrip("."))
    elif isinstance(value, int) and not isinstance(value, bool):
        text = f"{value:,}"
    else:
        text = str(value)
    if len(text) > limit:
        text = text[:limit - 3] + "..."
    text = text.replace("→", "->").replace("≥", ">=").replace("≤", "<=")
    return escape(text.encode("cp1252", errors="replace").decode("cp1252"))


def to_pdf(report: dict) -> bytes:
    body = ParagraphStyle("body", fontName="Helvetica", fontSize=9, leading=12.5, textColor=INK)
    muted = ParagraphStyle("muted", parent=body, textColor=MUTED, spaceAfter=5)
    small = ParagraphStyle("small", parent=body, fontSize=7.5, leading=9.5, wordWrap="CJK")
    head = ParagraphStyle("head", parent=small, fontName="Helvetica-Bold", textColor=MUTED)
    title = ParagraphStyle("title", parent=body, fontName="Helvetica-Bold", fontSize=20, leading=25)
    heading = ParagraphStyle("heading", parent=body, fontName="Helvetica-Bold", fontSize=12, leading=16,
                             spaceBefore=14, spaceAfter=4, keepWithNext=True)
    buffer = io.BytesIO()
    document = SimpleDocTemplate(buffer, pagesize=A4, leftMargin=16 * mm, rightMargin=16 * mm, topMargin=18 * mm,
                                 bottomMargin=18 * mm, title=f"DataX report: {report['dataset']}", author="DataX")
    story = [
        Paragraph(_pdf_text(report["dataset"]), title),
        Paragraph(f"Data quality report, version {report['version']}, generated "
                  f"{report['generated_at']:%d %B %Y, %H:%M} UTC", muted),
        Paragraph(f"<font size=26 color='#0b6b5a'><b>{report['score']:.1f}</b></font> "
                  "<font color='#5c6b67'>/ 100 quality score</font>",
                  ParagraphStyle("score", parent=body, leading=34, spaceBefore=6)),
    ]
    if report["is_synthetic"]:
        story.append(Paragraph("<b>Synthetic data.</b> These results describe generated test data.", body))
    # Wide text columns get the room; the rest share what is left.
    wide = {"Explanation", "Why it stands out", "Finding", "Suggestion", "Reason", "Impact", "Value", "Issue", "Repair"}
    for section in report["sections"]:
        story.append(Paragraph(_pdf_text(section["title"]), heading))
        if section["text"]:
            story.append(Paragraph(_pdf_text(section["text"], 1500), muted))
        if not section["rows"]:
            continue
        units = [3.2 if h in wide else 1.4 if i == 0 or h == "Test" or len(h) > 7 and len(section["header"]) < 7 else 1.0 for i, h in enumerate(section["header"])]
        widths = [document.width * u / sum(units) for u in units]
        rows = [[Paragraph(_pdf_text(h), head) for h in section["header"]]]
        rows += [[Paragraph(_pdf_text(v), small) for v in row] for row in section["rows"]]
        table = Table(rows, colWidths=widths, repeatRows=1)
        table.setStyle(TableStyle([
            ("VALIGN", (0, 0), (-1, -1), "TOP"), ("LINEBELOW", (0, 0), (-1, -1), 0.4, LINE),
            ("LINEBELOW", (0, 0), (-1, 0), 0.9, ACCENT), ("LEFTPADDING", (0, 0), (-1, -1), 3),
            ("RIGHTPADDING", (0, 0), (-1, -1), 3), ("TOPPADDING", (0, 0), (-1, -1), 3),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 3)]))
        story += [table, Spacer(1, 4)]

    def footer(canvas, doc) -> None:
        canvas.saveState()
        canvas.setFont("Helvetica", 7.5)
        canvas.setFillColor(MUTED)
        canvas.drawString(16 * mm, 10 * mm, "DataX. Your Data. Diagnosed. Understood. Trusted.")
        canvas.drawRightString(A4[0] - 16 * mm, 10 * mm, f"Page {doc.page}")
        canvas.restoreState()

    document.build(story, onFirstPage=footer, onLaterPages=footer)
    return buffer.getvalue()
