# Payout Rehearsal

![An original Japanese macaque beside two ledgers](assets/cover.jpg)

**A test bench for switching payout providers.** Replay a cutover, reconcile the monetary effects, and trace every discrepancy to the evidence behind it.

[![Contract](https://github.com/BogdanPozhidaev/payout-rehearsal/actions/workflows/contract.yml/badge.svg)](https://github.com/BogdanPozhidaev/payout-rehearsal/actions/workflows/contract.yml)

## First case

A provider accepts a seller payout just before the cutover. The response is lost, and confirmation arrives late. The replacement path sends another payout. The demo reproduces the duplicate settlement and shows why the corrected path keeps the original attempt open until sufficient evidence arrives. [Read the reference case](docs/REFERENCE_SCENARIO.md).

## Architecture

Python prepares typed inputs and owns the CLI, browser reports and run history. The Go engine owns payout state, replay, ledger postings and reconciliation. The local process uses a generated gRPC client and server from a shared Protobuf contract.

| Artifact | Contents |
| --- | --- |
| [Architecture](ARCHITECTURE.md) | Scope, modules, money invariants, uncertainty and UI design |
| [Go–Python protocol](PROTOCOL.md) | Package boundaries, gRPC lifecycle, types, status codes and failure handling |
| [Protobuf schema](contracts/rehearsal/v1/rehearsal.proto) | Versioned machine-readable messages and service |
| [Roadmap](docs/ROADMAP.md) | Acceptance gates from contract to reproducible demo and pilot |
| [Pilot brief](docs/PILOT.md) | Customer offer, input boundaries and acceptance criteria |

## Quick start

Create an isolated Python environment with Python 3.12 and Go 1.25 available on PATH. Windows paths with Cyrillic and spaces are supported by the build and tested local transport.

```sh
python -m pip install -r requirements-test.txt
python tools/build.py
python tools/run.py demo
python tools/run.py serve --open
```

Open [the workbench on loopback](http://127.0.0.1:8765) to compare the two paths, inspect linked postings and export JSON or CSV. The demo reports RUB 1,200.00 of excess payout and exits with status 2. CLI exit codes are 0 for no findings, 2 for a confirmed discrepancy, 3 for insufficient evidence and 1 for a technical failure. Reports are persisted in local SQLite under `.local/`.

To run another normalized Protobuf JSON request, use `python tools/run.py run path/to/request.json --json`. The [reference request](examples/late_settlement.json) shows the required structure. The application currently accepts normalized JSON and a synthetic scenario. Provider-specific formats, production data access, ML matching and release approval are later work.

## Verification

```sh
python tools/check_contract.py
python tools/test.py
```

The suites check the generated contract, a real Python–Go gRPC round trip, financial arithmetic, reference scenarios, SQLite history and browser routes. Strict mypy checks the Python application, persistence and report types.

is repository contains the design, reference case and contract. The replay engine and browser app are planned. The verification command generates both bindings, checks a Python Protobuf round trip and compiles the Go bindings. The live gRPC round trip is part of the next milestone.

With Python 3.12 and Go 1.25 available on PATH, run the commands below from an isolated Python environment.

```sh
python -m pip install -r requirements-contract.txt
python tools/check_contract.py
```

[Contributing](CONTRIBUTING.md) · [Data handling and private reports](SECURITY.md) · [MIT license](LICENSE)

The original macaque illustration is a quiet tribute to [Punch of Ichikawa Zoo](https://www.city.ichikawa.lg.jp/uploaded/attachment/63035.pdf).

## Offline data analysis

[Explore timeout risk with pandas and SciPy](docs/RESEARCH.md). Generate a seeded cohort, validate four tabular formats, inspect provider-level rates and export separate features and labels. The optional PostgreSQL snapshot store is independent of the replay service.
