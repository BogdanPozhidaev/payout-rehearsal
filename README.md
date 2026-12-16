# Payout Rehearsal

**What happens if you retry a payout while the first provider is still processing it?** Replay the switch, trace a duplicate payment to its source events, then explore how often overpayments appear in a batch of timeout records.

[![CI](https://github.com/BogdanPozhidaev/payout-rehearsal/actions/workflows/contract.yml/badge.svg?branch=main)](https://github.com/BogdanPozhidaev/payout-rehearsal/actions/workflows/contract.yml) ? [Run the demo](#replay-a-provider-switch) ? [Explore the data](#analyze-timeouts) ? [Architecture](ARCHITECTURE.md) ? [MIT](LICENSE)

![An original Japanese macaque beside two ledgers](assets/cover.jpg)

Both examples run locally on synthetic data. They make no calls to payment providers. The workbench accepts normalized event streams. The research pipeline takes a separate tabular export with one row per payout intent.

## Replay a provider switch

A seller is owed **RUB 1,200.00**. The first provider accepts the payout, but its confirmation arrives after the switch. The two policies see the same initial events and make different decisions.

| Policy | Confirmed transfers | Total paid | Excess |
| --- | ---: | ---: | ---: |
| Keep the first attempt open | 1 | RUB 1,200.00 | RUB 0.00 |
| Retry with the replacement provider | 2 | RUB 2,400.00 | RUB 1,200.00 |

The [reference case](docs/REFERENCE_SCENARIO.md) also includes a repeated settlement notification. Open **Duplicate settlement** in the report to see which evidence establishes two independent transfers. The balance mismatch reflects the same excess payment.

![Workbench comparing the two paths with links to settlement evidence](assets/workbench.png)

### Run locally

From the repository root, use an activated Python 3.12 virtual environment with Go 1.25 on PATH.

```sh
python -m pip install -r requirements-test.txt
python tools/build.py
python tools/run.py serve --open
```

Select **Run synthetic scenario** at [127.0.0.1:8765](http://127.0.0.1:8765). Inspect the timeline, export JSON or CSV, or revisit a run from local SQLite history in `.local/runs.sqlite3`.

For the CLI, run `python tools/run.py demo`. **Exit code 2 is expected** for this example. To get the full report for a [normalized request](examples/late_settlement.json), run the following command.

```sh
python tools/run.py run examples/late_settlement.json --json
```

| Exit code | Meaning |
| --- | --- |
| 0 | No findings |
| 1 | Technical failure |
| 2 | Confirmed discrepancy |
| 3 | Insufficient evidence |

## Analyze timeouts

The [research notebook](notebooks/01_timeout_analysis.ipynb) examines 50,000 synthetic decisions. On January 17, the generator injects an incident at provider `south`. **40 of 490 resolved payouts (8.16%)** for that provider show excess payment that day. At the end of the observation window, 862 outcomes across both providers remain unknown. The rate excludes them.

![Daily overpayment rate peaks at south on day 17, while unresolved cases rise on day 30](assets/timeout-analysis.png)

This Python workflow runs independently of the Go engine. Use a fresh output directory for each run.

```sh
python -m pip install -r requirements-data.txt
python tools/research.py --rows 50000 --seed 42 --out .local/demo
python tools/check_notebook.py
```

Open `.build/timeout_analysis.ipynb` for the executed charts and tables. In `.local/demo/`, inspect `summary.csv` for rates by provider and currency, `manifest.json` for provenance, and separate Parquet files for decision-time features and outcome labels.

The [data guide](docs/RESEARCH.md) covers CSV, XLSX, JSON and Parquet imports, validation rules and optional PostgreSQL snapshots. The example demonstrates data preparation and exploratory analysis. No trained model or production loss estimate is included.

## Engineering and verification

| Component | Responsibility |
| --- | --- |
| [Go engine](engine/internal) | Replay, payout state, ledger entries and reconciliation |
| [Protobuf contract](contracts/rehearsal/v1/rehearsal.proto) | Typed local gRPC requests and responses across [Go and Python](PROTOCOL.md) |
| [Python application](src/payout_rehearsal) | Engine lifecycle, CLI, FastAPI reports and SQLite history |
| [Research pipeline](src/payout_rehearsal/data) | pandas and NumPy transformations, SciPy intervals and PostgreSQL snapshots |

With both dependency sets installed, run the checks from the repository root.

```sh
python tools/check_contract.py
python tools/test.py
python -m pytest -o pythonpath=src tests_data -q
```

CI runs replay checks on Windows and Linux and exercises the research workflow in a separate Linux job with PostgreSQL 18. Locally, the database test runs when `RESEARCH_TEST_DSN` points to a disposable database.

[Roadmap](docs/ROADMAP.md) ? [Pilot brief](docs/PILOT.md) ? [Contributing](CONTRIBUTING.md) ? [Data handling and private reports](SECURITY.md)

The original macaque illustration is a quiet tribute to [Punch of Ichikawa Zoo](https://www.city.ichikawa.lg.jp/uploaded/attachment/63035.pdf).
