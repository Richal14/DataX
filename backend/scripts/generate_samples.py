"""Generate the SYNTHETIC sample datasets in sample_data/. Deterministic: same seed, same data.

Every defect is injected on purpose, and its ground truth is written to sample_data/ground_truth.json,
so detections can be checked against known answers. None of this describes real people or systems.
"""
import json
from pathlib import Path

import numpy as np
import pandas as pd

OUT = Path(__file__).resolve().parents[1] / "sample_data"


def customers(seed: int = 7) -> tuple[pd.DataFrame, dict]:
    rng = np.random.default_rng(seed)
    n = 600
    first = ["Asha", "Liam", "Mei", "Omar", "Sofia", "Noah", "Ines", "Kofi", "Yuki", "Elena"]
    last = ["Rao", "Smith", "Chen", "Haddad", "Rossi", "Berg", "Costa", "Mensah", "Sato", "Novak"]
    countries = ["India", "Germany", "Brazil", "Japan"]
    frame = pd.DataFrame({
        "customer_id": [f"C{i:05d}" for i in range(1, n + 1)],
        "full_name": [f"{rng.choice(first)} {rng.choice(last)}" for _ in range(n)],
        "age": rng.normal(41, 11, n).clip(18, 80).round().astype(int).astype(str),
        "country": rng.choice(countries, n, p=[0.4, 0.25, 0.2, 0.15]),
        "signup_date": (pd.Timestamp("2023-01-01") + pd.to_timedelta(rng.integers(0, 700, n), unit="D")).strftime("%Y-%m-%d"),
        "annual_income": rng.lognormal(10.8, 0.35, n).round(0).astype(int),
        "monthly_spend": rng.gamma(4, 60, n).round(2),
        "is_subscribed": rng.choice(["true", "false"], n, p=[0.6, 0.4]),
    }).astype({"annual_income": object, "monthly_spend": object, "is_subscribed": object})
    truth: dict = {"rows_before_duplicates": n}

    rows = rng.permutation(n)
    take = lambda count: [rows[i] for i in range(count)]  # noqa: E731
    bad_age = rng.choice(n, 12, replace=False)
    frame.loc[bad_age, "age"] = ["unknown"] * 7 + ["forty"] * 5
    truth["non_numeric_ages"] = 12
    variants = {"India": ["india", " India", "INDIA"], "Germany": ["germany", "Germany "]}
    changed = 0
    for i in rng.choice(n, 90, replace=False):
        options = variants.get(frame.at[i, "country"])
        if options:
            frame.at[i, "country"] = rng.choice(options)
            changed += 1
    truth["country_variants"] = changed
    dated = rng.choice(n, 30, replace=False)
    frame.loc[dated, "signup_date"] = pd.to_datetime(frame.loc[dated, "signup_date"]).dt.strftime("%d %b %Y")
    truth["alternative_date_format"] = 30
    extreme = rng.choice(n, 6, replace=False)
    frame.loc[extreme, "annual_income"] = [950000, 1200000, 875000, 1500000, 990000, 1100000]
    truth["extreme_incomes"] = 6
    income_gaps = [i for i in take(200) if i not in set(extreme)][:48]
    frame.loc[income_gaps, "annual_income"] = None
    frame.loc[rng.choice(n, 25, replace=False), "monthly_spend"] = None
    frame.loc[rng.choice(n, 20, replace=False), "is_subscribed"] = None
    truth["missing"] = {"annual_income": 48, "monthly_spend": 25, "is_subscribed": 20}
    copies = rng.choice(n, 18, replace=False)
    # The copies are appended, so missing counts in the final file include those of copied rows.
    result = pd.concat([frame, frame.iloc[copies]], ignore_index=True)
    truth["duplicate_rows"] = 18
    truth["rows"] = len(result)
    truth["missing_total"] = int(result.isna().sum().sum())
    return result, truth


def orders(period: str, seed: int) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    current = period == "current"
    n = 900
    start = pd.Timestamp("2024-07-01" if current else "2024-01-01")
    return pd.DataFrame({
        "order_id": [f"{'B' if current else 'A'}{i:06d}" for i in range(n)],
        "ordered_at": (start + pd.to_timedelta(np.sort(rng.integers(0, 180 * 24, n)), unit="h")).strftime("%Y-%m-%dT%H:%M:%S"),
        "amount": rng.lognormal(4.0 + (0.45 if current else 0), 0.5, n).round(2),  # shifted
        "items": rng.poisson(3, n) + 1,  # stable
        "delivery_days": rng.normal(4, 1, n).clip(1).round(1),  # stable
        "channel": rng.choice(["web", "store", "app"], n, p=[0.35, 0.2, 0.45] if current else [0.55, 0.3, 0.15]),
        "region": rng.choice(["north", "south", "east", "west"], n),  # stable
    })


def sensors(seed: int = 11) -> tuple[pd.DataFrame, dict]:
    """Correlated readings. Injected anomalies break the correlation or leave the normal range."""
    rng = np.random.default_rng(seed)
    n, bad = 1500, 60
    load = rng.normal(50, 10, n)
    frame = pd.DataFrame({
        "sensor_id": rng.choice(["S1", "S2", "S3", "S4"], n),
        "load_pct": load,
        "temperature_c": 20 + 0.6 * load + rng.normal(0, 2, n),
        "vibration_mm_s": 1 + 0.04 * load + rng.normal(0, 0.25, n),
        "current_a": 5 + 0.3 * load + rng.normal(0, 1, n),
    })
    index = np.sort(rng.choice(n, bad, replace=False))
    broken, extreme = index[::2], index[1::2]
    frame.loc[broken, "temperature_c"] = 20 + 0.6 * (100 - frame.loc[broken, "load_pct"]) + rng.choice([-9, 9], len(broken))
    frame.loc[broken, "vibration_mm_s"] += rng.choice([-1.3, 1.3], len(broken))
    frame.loc[extreme, "temperature_c"] += rng.uniform(25, 45, len(extreme))
    frame.loc[extreme, "current_a"] += rng.uniform(12, 22, len(extreme))
    return frame.round(3), {"anomalous_rows": [int(i) + 1 for i in index], "count": bad}


def pipeline_runs(seed: int = 21) -> tuple[pd.DataFrame, dict]:
    """The label is drawn from a known logistic rule, so failure is only partly predictable."""
    rng = np.random.default_rng(seed)
    n = 2000
    pipelines = ["orders_ingest", "customer_sync", "feature_build", "daily_report"]
    pipeline = rng.choice(pipelines, n)
    volume = rng.lognormal(11, 0.6, n)
    delay = rng.exponential(12, n)
    retries = rng.poisson(0.4, n)
    memory = rng.normal(62, 13, n).clip(15, 99)
    schema_changed = rng.random(n) < 0.05
    logit = (-3.6 + 0.045 * delay + 0.9 * retries + 0.045 * (memory - 60) + 2.2 * schema_changed
             + 0.9 * (np.log(volume) - 11) + 0.8 * (pipeline == "feature_build"))
    failed = rng.random(n) < 1 / (1 + np.exp(-logit))
    frame = pd.DataFrame({
        "run_id": [f"R{i:06d}" for i in range(1, n + 1)],
        "started_at": (pd.Timestamp("2024-01-01") + pd.to_timedelta(np.arange(n) * 3, unit="h")).strftime("%Y-%m-%dT%H:%M:%S"),
        "pipeline_name": pipeline,
        "input_rows": volume.round().astype(int),
        "upstream_delay_min": delay.round(1),
        "retry_count": retries,
        "memory_pct": memory.round(1),
        "schema_changed": schema_changed,
        "status": np.where(failed, "failed", "success"),
    })
    return frame, {"rows": n, "failed": int(failed.sum())}


def main() -> None:
    OUT.mkdir(exist_ok=True)
    truth: dict = {"note": "All files in this folder are synthetic."}
    frame, truth["customers"] = customers()
    frame.to_csv(OUT / "synthetic_customers.csv", index=False)
    for period, seed in (("reference", 1), ("current", 2)):
        orders(period, seed).to_json(OUT / f"synthetic_orders_{period}.json", orient="records", indent=1)
    truth["orders"] = {"shifted": ["amount", "channel"], "stable": ["items", "delivery_days", "region"]}
    frame, truth["sensors"] = sensors()
    frame.to_parquet(OUT / "synthetic_sensors.parquet", index=False)
    frame, truth["pipeline_runs"] = pipeline_runs()
    frame.to_csv(OUT / "synthetic_pipeline_runs.csv", index=False)
    (OUT / "ground_truth.json").write_text(json.dumps(truth, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
