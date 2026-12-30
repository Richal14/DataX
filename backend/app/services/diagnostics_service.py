"""Rule-based diagnostics. Each finding explains itself and, where a repair is safe to offer, names it.

No generative model is involved: every sentence comes from the templates and thresholds below.
"""
import numpy as np
import pandas as pd

from app.services import repair_service
from app.services.iqr_service import detect_outliers
from app.services.quality_service import inconsistent_count, invalid_mask
from app.utils.column_types import category_variants, infer_type, is_text, numeric_columns, parse_date
from app.utils.values import as_float, counted, number, records, written

DROP_ROWS_MAX_SHARE = 0.05  # removing rows is only offered up to this share of missing values
DROP_COLUMN_MIN_SHARE = 0.6  # removing a column is only offered from this share upwards
SEVERITY_ORDER = {"high": 0, "medium": 1, "low": 2, "info": 3}
EXAMPLES = 8


def diagnose(frame: pd.DataFrame, rules: dict | None = None, k: float = 1.5) -> dict:
    rules = rules or {}
    findings: list[dict] = []
    findings += _duplicates(frame)
    for name in frame.columns:
        findings += _missing(frame, name)
        findings += _types(frame, name)
        findings += _notation(frame, name)
        findings += _rules(frame, name, rules.get(name))
    findings += _outliers(frame, k)
    findings.sort(key=lambda f: (SEVERITY_ORDER[f["severity"]], -f["affected"]))
    for i, finding in enumerate(findings, 1):
        finding["id"] = i
    return {
        "findings": findings,
        "counts": {level: sum(f["severity"] == level for f in findings) for level in SEVERITY_ORDER},
        "repairable": sum(bool(f["repairs"]) for f in findings),
        "engine": "Rule-based: fixed thresholds and templates, no generative model.",
    }


def _finding(kind: str, severity: str, column: str | None, affected: int, title: str, description: str,
             suggestion: str, reason: str, impact: str, repairs: list[dict] | None = None,
             examples: list | None = None) -> dict:
    for repair in repairs or []:
        repair["title"] = repair_service.describe(repair["action"], repair["params"])
    return {"kind": kind, "severity": severity, "column": column, "affected": affected, "title": title,
            "description": description, "suggestion": suggestion, "reason": reason, "impact": impact,
            "repairs": repairs or [], "examples": examples or []}


def _duplicates(frame: pd.DataFrame) -> list[dict]:
    repeated = frame.duplicated(keep="first")
    count = int(repeated.sum())
    if not count:
        return []
    share = count / len(frame)
    return [_finding(
        "duplicates", "high" if share > 0.05 else "medium", None, count, "Duplicate rows",
        f"{counted(count, 'row')} ({share:.1%}) {'repeats' if count == 1 else 'repeat'} an earlier row in every column.",
        "Review the repeated rows and remove those that are true duplicates. The first occurrence is kept.",
        "Exact repeats usually come from a repeated load or a join that fans out.",
        "Removing them lowers counts and totals. If identical events can legitimately occur twice, "
        "removal loses real data.",
        [{"action": "remove_duplicates", "params": {}}],
        records(frame[repeated].head(EXAMPLES)))]


def _missing(frame: pd.DataFrame, name: str) -> list[dict]:
    series = frame[name]
    count = int(series.isna().sum())
    if not count:
        return []
    share = count / len(frame)
    kind = infer_type(series)
    severity = "high" if share >= 0.3 else "medium" if share >= 0.05 else "low"
    description = f"{count:,} of {len(frame):,} values ({share:.1%}) are missing in '{name}'."
    repairs: list[dict] = []
    drop_rows = {"action": "drop_missing_rows", "params": {"column": name}}
    if share >= DROP_COLUMN_MIN_SHARE:
        suggestion = "Find out why the column is mostly empty. Remove it if it is not needed."
        reason = (f"At {share:.0%} missing, filled-in values would outnumber the observed ones, "
                  "so imputation is not suggested.")
        impact = "Removing the column discards the values that are present."
        if frame.shape[1] > 1:
            repairs = [{"action": "drop_column", "params": {"column": name}}]
    elif kind.semantic == "identifier":
        suggestion = "Recover the identifiers from the source system."
        reason = "An identifier cannot be estimated from other rows."
        impact = "Rows without an identifier cannot be joined or traced."
        repairs = [drop_rows] if share <= DROP_ROWS_MAX_SHARE else []
    elif name in numeric_columns(frame):
        values = pd.Series(as_float(series)).dropna()
        skew = values.skew() if len(values) > 2 else 0
        suggestion = f"Fill with the median ({written(values.median())})."
        reason = ("The median is not pulled by extreme values"
                  + (f", which matters here because the column is skewed ({skew:.1f})." if abs(skew) > 1 else "."))
        impact = f"{count:,} identical values are added, which reduces the column's variance and can weaken correlations."
        repairs = [{"action": "impute_median", "params": {"column": name}}]
        if share <= DROP_ROWS_MAX_SHARE:
            repairs.append(drop_rows)
    elif kind.semantic in ("categorical", "boolean"):
        mode = series.mode().iloc[0]
        frequency = float((series == mode).sum() / series.notna().sum())
        suggestion = f"Fill with the most frequent value, '{mode}', or with an explicit 'Unknown'."
        reason = f"'{mode}' makes up {frequency:.0%} of the known values."
        impact = f"'{mode}' becomes over-represented. 'Unknown' avoids that and keeps the gap visible."
        repairs = [{"action": "impute_mode", "params": {"column": name}}]
        if kind.semantic == "categorical":
            repairs.append({"action": "impute_constant", "params": {"column": name, "value": "Unknown"}})
        if share <= DROP_ROWS_MAX_SHARE:
            repairs.append(drop_rows)
    else:
        suggestion = "Check the source for the missing values."
        reason = "Free text, dates and mixed columns have no representative value to fill in."
        impact = "Analyses that use this column leave the affected rows out."
        repairs = [drop_rows] if share <= DROP_ROWS_MAX_SHARE else []
    return [_finding("missing_values", severity, name, count, f"Missing values in {name}", description,
                     suggestion, reason, impact, repairs)]


def _types(frame: pd.DataFrame, name: str) -> list[dict]:
    series = frame[name]
    if not is_text(series):
        return []
    kind = infer_type(series)
    if kind.expected is None or (kind.expected != "numeric" and not kind.invalid_values):
        return []
    if not kind.invalid_values:
        return [_finding(
            "type_mismatch", "low", name, int(series.notna().sum()), f"{name} stores numbers as text",
            f"Every value in '{name}' is numeric, but the column is stored as text.",
            "Convert the column to numeric.", "All values convert without loss.",
            "The column becomes available to statistics and anomaly detection.",
            [{"action": "convert_type", "params": {"column": name, "target": "numeric", "on_error": "keep"}}])]
    failing = {v: n for v, n in kind.invalid_values.items()
               if repair_service._convert(v, kind.expected) is None}
    failed, total = sum(failing.values()), kind.invalid_count
    share = total / int(series.notna().sum())
    listed = ", ".join(repr(v) for v in list(failing)[:5])
    params = {"column": name, "target": kind.expected}
    repairs = []
    if total > failed or not failing:
        repairs.append({"action": "convert_type", "params": {**params, "on_error": "keep"}})
    if failing:
        repairs.append({"action": "convert_type", "params": {**params, "on_error": "null"}})
    return [_finding(
        "type_mismatch", "high" if share >= 0.05 else "medium", name, total, f"Mixed types in {name}",
        f"'{name}' is mostly {kind.expected}, but {counted(total, 'value')} ({share:.1%}) {'is' if total == 1 else 'are'} not in that form.",
        f"Convert to {kind.expected}. {total - failed:,} of the affected values convert safely"
        + (f" and {failed:,} do not: {listed}." if failing else "."),
        "One stray value makes the whole column text, which hides it from numeric checks.",
        ("Values that cannot be converted are either kept (the column stays text) or set to missing. "
         "Setting them to missing discards what was written." if failing else "No information is lost."),
        repairs, [{"value": v, "count": n, "convertible": v not in failing}
                  for v, n in list(kind.invalid_values.items())[:EXAMPLES]])]


def _notation(frame: pd.DataFrame, name: str) -> list[dict]:
    series = frame[name]
    count, description = inconsistent_count(series)
    if not count:
        return []
    kind = infer_type(series)
    if kind.expected in ("datetime", "boolean"):
        failed = 0
        if kind.expected == "datetime":
            for value, n in series.dropna().value_counts().items():
                parsed = parse_date(value)
                failed += int(n) if parsed and parsed[1] is None else 0
        return [_finding(
            "inconsistent_format", "medium", name, count, f"Mixed notation in {name}",
            f"'{name}': {description}.",
            "Rewrite dates as YYYY-MM-DD." if kind.expected == "datetime" else "Convert to true/false.",
            "One notation makes values sortable and comparable.",
            (f"{counted(failed, 'date')} such as 03/04/2024 can be read two ways. Such dates are left unchanged for you to resolve."
             if failed else "The meaning of each value is unchanged."),
            [{"action": "convert_type", "params": {"column": name, "target": kind.expected, "on_error": "keep"}}])]
    mapping = category_variants(series)
    return [_finding(
        "inconsistent_categories", "medium" if kind.semantic == "categorical" else "low", name, count,
        f"Inconsistent spellings in {name}", f"'{name}': {description}, affecting {counted(count, 'row')}.",
        "Replace each variant with the most frequent spelling.",
        "Variants split one category into several, which distorts counts and group-by results.",
        "Categories merge. If letter case carries meaning here, for example in codes, do not apply this.",
        [{"action": "standardize_categories", "params": {"column": name}}],
        [{"from": a, "to": b, "count": int((series == a).sum())} for a, b in list(mapping.items())[:EXAMPLES]])]


def _rules(frame: pd.DataFrame, name: str, rule: dict | None) -> list[dict]:
    if not rule:
        return []
    _, reasons = invalid_mask(frame[name], rule)
    broken = {r: n for r, n in reasons.items() if not r.startswith("not a plain")}
    findings = []
    if broken:
        findings.append(_finding(
            "rule_violation", "high", name, sum(broken.values()), f"Rule violations in {name}",
            f"'{name}': " + "; ".join(f"{counted(n, 'value')} {r}" for r, n in broken.items()) + ".",
            "Check the affected records against the source.", "You defined this rule for the column.",
            "No automatic repair is offered: the correct value cannot be derived from the rule."))
    if rule.get("unique"):
        repeated = int(frame[name].dropna().duplicated().sum())
        if repeated:
            findings.append(_finding(
                "rule_violation", "high", name, repeated, f"Repeated keys in {name}",
                f"'{name}' should be unique, but {counted(repeated, 'value')} {'repeats' if repeated == 1 else 'repeat'} an earlier one.",
                "Decide which record is correct for each repeated key.", "You marked this column as unique.",
                "Repeated keys multiply rows when tables are joined."))
    return findings


def _outliers(frame: pd.DataFrame, k: float) -> list[dict]:
    result, _ = detect_outliers(frame, k)
    return [_finding(
        "outliers", "info", s["column"], s["outliers"], f"Unusual values in {s['column']}",
        f"{counted(s['outliers'], 'value')} ({s['outlier_pct']:.1f}%) {'lies' if s['outliers'] == 1 else 'lie'} outside "
        f"{written(s['lower'])} to {written(s['upper'])} (IQR rule, k = {k:g}).",
        "Review the observations on the Anomaly Detection page.",
        "Extreme values can be entry errors or legitimate rare events. The rule cannot tell them apart.",
        "They pull means and widen variance. Removing legitimate extremes would bias results, so no removal is offered.",
        examples=[{"value": v} for v in _extremes(s["outlier_values"])])
        for s in result["columns"] if s["outliers"]]


def _extremes(values: list[float]) -> list[float]:
    if len(values) <= EXAMPLES:
        return values
    return [number(v) for v in np.concatenate([values[:EXAMPLES // 2], values[-EXAMPLES // 2:]])]
