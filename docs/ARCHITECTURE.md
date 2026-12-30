# Architecture and methods

## Overview

```
Browser (React)  →  FastAPI  →  analysis services (pandas, SciPy, scikit-learn)
                       ├── SQLite database: users, datasets, versions, results, audit log
                       └── storage folder: original files, Parquet versions, trained models
```

An upload is validated and parsed during the request. Analysis then runs in the background while the page polls for its status. Results are stored per dataset version, so pages load without recalculating. On the hosted site the API also serves the built interface (`app/web.py`), so only one program runs. An analysis interrupted by a restart is recovered at startup.

## Methods

### Reading files

DataX refuses input it cannot read faithfully, such as CSV rows longer than the header. Whatever it normalises, such as empty cells or renamed headers, is listed as an ingestion note on the dataset.

### Quality score

`Q = 100 × Σ(wᵢ × sᵢ)`, with weights that sum to 1 and each `sᵢ` between 0 and 1.

| Dimension | Default weight | Score |
|---|---|---|
| Completeness | 0.35 | 1 − missing cells ÷ all cells |
| Uniqueness | 0.20 | 1 − repeated rows ÷ rows, averaged with the distinct share of columns you mark as unique |
| Validity | 0.25 | 1 − cells breaking their column's type or your rules ÷ cells present |
| Consistency | 0.20 | 1 − cells in a minority notation ÷ text cells present |

The default weights are a judgement, not a standard. A score is only comparable with others that use the same weights and rules.

### Outliers and anomalies

- **IQR** flags values outside `Q1 − k×IQR` and `Q3 + k×IQR`, with `k = 1.5` by default. Columns with an IQR of 0 are skipped, because the rule would flag everything else in them.
- **Isolation Forest** looks at whole rows. Defaults: contamination 0.05, 200 trees, seed 42. Missing numbers are replaced by the median, then values are standardised. Contamination decides how many rows are flagged, so clean data also yields flags.

Both produce candidates for review. DataX never offers to delete outliers automatically.

### Drift

- **PSI** uses 10 quantile bins from the reference for numbers, and category shares for text.
- **Tests:** two-sample Kolmogorov-Smirnov for numbers, chi-square for categories. P-values are adjusted for multiple comparisons with Benjamini-Hochberg.
- **Severity:** high at PSI ≥ 0.25, moderate at PSI ≥ 0.10, low when only the test is significant (adjusted p < 0.05). The PSI limits are common rules of thumb.

### Pipeline failure risk

Available only when you supply past runs with a known outcome; otherwise the app says so. A Random Forest (300 trees, minimum leaf size 2, balanced classes) trains on the earlier 75% of runs and is tested on the latest 25%. Without a time column the split is random, and the app labels it as such.

The risk score is the share of trees that vote for failure. It ranks runs; it is **not** a calibrated probability. Features that look like they reveal the outcome trigger a warning.

### Diagnostics and repair

Findings come from fixed rules and text templates. No generative model is involved.

A repair moves through *proposed*, then *approved* or *rejected*, and possibly *rolled back*. The preview shows the exact cells and rows that would change and the effect on the score. Approval writes a new Parquet version; rollback points the dataset back to the previous one. Repairs are undone newest first. Dates that could be read two ways, such as 03/04/2024, are left as they are.

## Reading files

Every format becomes the same internal table, stored as Parquet, so all later steps work the same way. The original file is kept unchanged. Anything skipped or altered is noted on the dataset page.

| Format | How it is read |
|---|---|
| `.csv`, `.tsv` | Strict row widths. UTF-8, UTF-16, UTF-32 and Windows-1252 are recognised. A row with too many fields or a quote that is never closed is refused with its line number |
| `.xlsx`, `.xls` | openpyxl and xlrd, chosen by the file's content instead of its name. One sheet per upload: the person chooses when there are several, and without a choice the first visible sheet with a table is used. Titles above the table are skipped |
| `.json` | Records, JSON Lines, columns, or a table inside an object. Nested objects become dotted columns such as `address.city`, up to 5 levels. Arrays stay in one cell as JSON text, because spreading them would repeat or multiply rows |
| `.parquet` | pyarrow, with the decompressed size checked first |

Password-protected workbooks, `.xlsm` and `.xlsb` are refused with advice on what to do.

## Interface

- `frontend/src/styles/tokens.css` holds every colour for the dark (default) and light themes. Chart colours were checked for colour-blind separation on both surfaces, and status is always an icon with words.
- `/` is the start page until a session exists, then the Overview. `/home` and `/docs` are always reachable. If the server cannot be reached, a visitor with a session stays on their address and can retry, instead of seeing the start page.
- The start page's example is recorded DataX output for the synthetic customers sample (`src/pages/landing/preview.json`) and is labelled as sample data. If the analysis changes, record it again.
- The small trends on the Overview come from stored results of earlier versions. With fewer than two results, none is drawn.
- Motion follows the device's reduced-motion setting until the visitor chooses with the play and pause button or in Settings. `data-motion` on the page root holds the result, and both the styles and the background (`src/components/Backdrop.jsx`) obey it.

## Security

- There are no accounts, so DataX holds no names, email addresses or passwords. A visitor's first upload opens a private session, held by a signed JWT in their browser.
- Every query is limited to the current session, and other visitors' records return 404.
- Tokens carry a random key instead of a row id, because a database may give a deleted row's id to the next visitor.
- Uploads are limited in size, shape and decompressed size, and stored under generated names.
- Your own validation patterns run on RE2, which cannot be slowed down by a malicious expression.
- Exported CSV cells that a spreadsheet would run as a formula are escaped.
- New sessions are limited per address.
- Visitors can delete everything they uploaded. Expired sessions and their files are deleted at startup and whenever a new session starts, so on a server without visitors the files can remain longer, though nobody can open them through the app.

## Design decisions

| Decision | Reason |
|---|---|
| Every repair creates a full new version | Rollback is simple and reliable. The cost is disk space |
| Background tasks inside the API process | No queue or broker to operate. The API must therefore run as a single worker |
| Chronological split for the risk model | A random split lets the model learn from the future |
| Baselines shown next to every risk metric | Precision or recall means little without them |
| No accounts | Anyone can use DataX at once. The cost is that files cannot move between browsers and are lost with the browser's site data |
| Rule-based diagnostics | Each recommendation can be traced to a threshold and tested |

## Known limitations

- Tables are created at startup and there are no database migrations. Changing a table definition means adding a migration tool such as Alembic.
- The limit on new sessions is held in memory and resets on restart.
- The session token is kept in the browser's local storage, so a script injection flaw would expose it. Deleting the data in Settings makes it useless.
- Whole datasets are loaded into memory.
- PDF reports support Western European characters; others print as `?`. The CSV report keeps them.
- DataX does not run, schedule or connect to pipelines. The graph is a map you draw, and status comes from the run history you upload.
- On a host with a temporary disk, such as Render's free plan, every restart erases uploads, results and sessions. `DATAX_TEMPORARY_STORAGE` makes the interface say so.
- Behind a proxy, the limit on new sessions relies on the address the proxy reports, which a determined visitor can fake.
- Storage per visitor is unlimited by default. `DATAX_MAX_STORAGE_MB` sets a limit on originals, versions and models, measured on disk. There are no accounts, so clearing the browser starts a new visitor with new space, and the server as a whole has no limit. Results in the database do not count. Watch the disk of a public server.
