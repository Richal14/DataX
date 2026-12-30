# Evaluation

All results here were measured on **synthetic data** with planted defects. They show that the methods work as intended and where they struggle. They do not predict accuracy on real data.

Reproduce them from `backend/` with `python -m scripts.evaluate`, which takes about a minute and writes [`evaluation-results.json`](evaluation-results.json). Everything except the timings is seeded.

**Environment:** Windows 11, 4 logical CPUs, Python 3.14.3, pandas 3.1.2, NumPy 2.6.0, SciPy 1.18.1, scikit-learn 1.10.0.

## Datasets

| File | Size | Planted content |
|---|---|---|
| `synthetic_customers.csv` | 618 rows, 8 columns | Missing values, duplicates, mixed types, spelling variants |
| `synthetic_orders_reference.json`, `synthetic_orders_current.json` | 900 rows each | Shift in 2 of 5 features |
| `synthetic_sensors.parquet` | 1,500 rows | 60 anomalous rows (4%) |
| `synthetic_pipeline_runs.csv` | 2,000 runs | 277 failures (13.9%), drawn at random from a known rule |

## Profiling

| Defect | Planted | Found |
|---|---|---|
| Missing cells | 97 | 97 |
| Duplicate rows | 18 | 18 |
| Non-numeric ages | 12 | 12 |
| Country spelling variants | 57 | 57 |

The last two are counted after removing duplicate rows, as they were planted.

## Anomaly detection

Half of the 60 anomalies are extreme values. The other half mostly look normal one column at a time but break the relationship between columns. Labels were used only for scoring.

| Method | Flagged | Precision | Recall | F1 |
|---|---|---|---|---|
| IQR, k = 1.5 | 68 | 0.647 | 0.733 | 0.688 |
| Isolation Forest, contamination 0.05 | 75 | 0.560 | 0.700 | 0.622 |
| Flagged by both | 62 | 0.645 | 0.667 | 0.656 |
| Flagged by either | 81 | 0.568 | 0.767 | 0.652 |

- The simple IQR rule does better than the Isolation Forest on this data at the default settings.
- The Isolation Forest ranks rows well (ROC-AUC 0.980, PR-AUC 0.613), so its weak point is the cutoff. Its F1 is 0.467 at contamination 0.02, 0.583 at 0.04 and 0.543 at 0.10.
- With five other random seeds, its F1 ranged from 0.607 to 0.637.

## Drift detection

| Feature | Shift planted | PSI | Adjusted p | Reported |
|---|---|---|---|---|
| amount | Yes | 0.691 | < 0.001 | High |
| channel | Yes | 0.353 | < 0.001 | High |
| delivery_days | No | 0.014 | 0.286 | Stable |
| items | No | 0.008 | 0.906 | Stable |
| region | No | 0.002 | 0.906 | Stable |

**False alarms:** the reference file was split into random halves 40 times, where no drift exists. Of 200 feature comparisons, 3 were reported, 1 of them as moderate or high.

## Pipeline failure risk

- **Features:** pipeline name, input rows, upstream delay, retry count, memory use, schema change
- **Preprocessing:** median imputation and standardisation for numbers, one-hot encoding for categories, fitted on the training part only
- **Model:** Random Forest, 300 trees, minimum leaf size 2, balanced classes, threshold 0.5, seed 42
- **Split:** earliest 1,500 runs for training (204 failed), latest 500 for testing (73 failed)

| Metric | Model | Always predict failure |
|---|---|---|
| Precision | 0.382 | 0.146 |
| Recall | 0.534 | 1.000 |
| F1 | 0.446 | 0.255 |
| ROC-AUC | 0.777 | 0.500 |
| PR-AUC | 0.376 | 0.146 |

Confusion matrix: 39 failures caught, 34 missed, 63 false alarms, 364 correctly passed.

- The model beats the baseline, but about 6 in 10 of its alerts are false and it misses almost half of the failures. It is useful for ranking runs, not for blocking them.
- Accuracy is 0.806, *lower* than the 0.854 from always predicting success. That is why the app does not headline accuracy.
- The failures contain deliberate randomness. The rule that generated them reaches a ROC-AUC of 0.796 on the same test runs, so 0.777 is close to the best possible here.
- Three other seeds gave ROC-AUC between 0.774 and 0.778.

## Repair validation

The first suggested repair for each finding was applied in turn to `synthetic_customers.csv`.

| Step | Cells changed | Rows removed | Score after |
|---|---|---|---|
| Start | | | 98.09 |
| Unify `country` spellings | 59 | 0 | 98.47 |
| Fill `annual_income` with the median | 50 | 0 | 98.82 |
| Unify `signup_date` format | 31 | 0 | 99.02 |
| Remove duplicate rows | 0 | 18 | 99.61 |
| Convert `age` to numbers | 600 | 0 | 99.58 |
| Fill `monthly_spend` with the median | 25 | 0 | 99.77 |
| Fill `is_subscribed` with the most frequent value | 20 | 0 | 99.91 |
| Fill `age` with the median | 12 | 0 | 100.00 |

- No step changed a cell outside its own column, and the original data was unchanged at the end.
- Converting `age` changes how all 600 values are stored. The 12 that are not numbers become missing, which lowers the score slightly until they are filled.
- **A score of 100 does not mean the data is now correct.** Filled values are guesses. When known `monthly_spend` values were hidden and filled with the median, they were off by 89.71 on average, in a column with a standard deviation of 117.55. Filling with the mean was no better (89.97).

## Processing time

Seconds for a generated table with 10 columns, one run each. Expect some variation.

| Rows | File | Read | Profile | Quality | IQR | Isolation Forest | Diagnostics | Drift |
|---|---|---|---|---|---|---|---|---|
| 1,000 | 0.06 MB | 0.09 | 0.19 | 0.36 | 0.16 | 0.78 | 0.63 | 0.23 |
| 10,000 | 0.62 MB | 0.52 | 0.23 | 0.39 | 0.19 | 1.45 | 0.56 | 0.40 |
| 100,000 | 6.29 MB | 3.96 | 0.47 | 0.58 | 0.32 | 6.79 | 0.92 | 0.61 |

Training the risk model on 2,000 runs took 5.76 s, and scoring them took 0.25 s.

## Limitations

- The defects were planted by the same project that detects them, which favours the detectors. Real data is messier.
- Each task was tested on one small dataset, so the differences between methods may not carry over.
- The timings cover the analysis only, on one machine, without network or database work or concurrent users.
- Files near the 1,000,000-row limit were not measured.
