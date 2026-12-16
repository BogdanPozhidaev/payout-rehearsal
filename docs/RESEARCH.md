# Timeout research

Run from the repository root with Python 3.12 in a virtual environment. The data stack is optional. It can run independently of Go, the web server and the SQLite run history.

```sh
python -m pip install -r requirements-data.txt
python tools/research.py --rows 50000 --seed 42 --out .local/demo
python tools/check_notebook.py
```

Open `.build/timeout_analysis.ipynb` in VS Code with the Jupyter extension to view computed tables and charts. Edit [the source notebook](../notebooks/01_timeout_analysis.ipynb) using the same interpreter. It always regenerates synthetic data. Never commit customer inputs, outputs or notebook results.

## Input v1

```sh
python tools/research.py --input .local/demo/synthetic.parquet --out .local/reimport
```

Supply one trusted, de-identified export per run. Formats are UTF-8 CSV with a header, XLSX first sheet, JSON array of records or Parquet. Use the same ten column names in every format. For XLSX use text cells for IDs, timestamps and monetary values to avoid spreadsheet rounding. For Parquet use strings for timestamps and nullable signed integers for money. The CLI loads the export in memory.

| Field | Semantics |
| --- | --- |
| intent_id | Unique payout intent at its first ambiguous timeout |
| merchant_id, provider | Pseudonymous IDs known at that moment |
| currency | Three uppercase letters, format checked only |
| amount_minor | Positive requested amount in minor units |
| decision_at | UTC time of the timeout, e.g. 2026-01-17T10:00:00Z |
| attempts, latency_ms | Positive cumulative attempts and current latency at that moment |
| resolved_at | UTC time the final outcome became available, same format |
| net_paid_minor | Nonnegative final net amount in the original currency |

Provide both outcome fields or leave both empty (JSON null). Zero paid is an observed outcome. All counts and amounts must fit signed 64-bit integers. Repeated identical rows are counted once. Conflicting rows, missing decision fields and impossible time ordering fail the batch. Supply a single snapshot, without incremental updates. Aggregate settlements and returns upstream. Raw callbacks and the engine's replay JSON require a separate conversion.

## What to inspect

- `manifest.json` records the input SHA-256, seed when generated, unique intents, repeats and pending outcomes.
- `summary.csv` shows provider and currency separately. Excess is the sum of positive differences among resolved rows. Underpayments never offset excess. An empty rate means no resolved rows. No loss or causal attribution is implied.
- `features.parquet` includes the UTC hour and earlier timeout count for each merchant and currency within this export. Events in the same second cannot see each other. History starts cold at the beginning of each file.
- `labels.parquet` records whether final net payment exceeded the requested amount. Join on intent_id and enforce a label availability cutoff during training. Never use resolved_at as a predictor.

The synthetic generator samples skewed amounts and merchant frequencies, delayed outcomes and two currencies. A one-day incident increases latency, retries and overpayment probability together. Rates are invented. The notebook checks whether these effects surface and illustrates censoring. It provides no production accuracy estimate.

## Optional database and tests

Set RESEARCH_DSN through your environment and add `--postgres` to the CLI. Use a dedicated research database with permission to create tables. The writer copies validated rows to research_timeouts_v1 in one transaction per file hash. Repeating an intact snapshot is idempotent. Local artifacts are published after commit. If the filesystem fails after commit, repeat with the same input and a fresh output directory.

```sh
python -m pytest -o pythonpath=src tests_data -q
```

Set RESEARCH_TEST_DSN to a disposable PostgreSQL database to include the integration test. The test creates a table and removes its own rows. CI supplies PostgreSQL 18.
