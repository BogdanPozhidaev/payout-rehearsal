"""Run a dataset from the command line or open the local report workbench."""

import argparse
import os
from pathlib import Path
import sys
import webbrowser

from ..adapters.engine import EngineError, LocalEngine
from ..adapters.storage import SQLiteRuns
from ..application import RunStatus, read_input, run_dataset
from .report import as_json, label


ROOT = Path(__file__).resolve().parents[3]
DEMO = ROOT / "examples" / "late_settlement.json"
DEFAULT_ENGINE = ROOT / ".build" / "bin" / ("rehearsal-engine.exe" if os.name == "nt" else "rehearsal-engine")
STATUS_EXIT = {RunStatus.CLEAR: 0, RunStatus.DISCREPANCY: 2, RunStatus.INCOMPLETE: 3}


def main() -> int:
    parser = argparse.ArgumentParser(prog="payout-rehearsal")
    parser.add_argument("--engine", type=Path, default=DEFAULT_ENGINE)
    parser.add_argument("--db", type=Path, default=ROOT / ".local" / "runs.sqlite3")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("demo", help="run the synthetic late-settlement case")
    run = commands.add_parser("run", help="run a normalized JSON request")
    run.add_argument("input", type=Path)
    for command in (commands.choices["demo"], run):
        command.add_argument("--json", action="store_true", help="print the complete verified report")
    serve = commands.add_parser("serve", help="open the local browser workbench")
    serve.add_argument("--port", type=int, default=8765)
    serve.add_argument("--open", action="store_true", help="open the workbench in your browser")
    args = parser.parse_args()

    try:
        if args.command == "serve":
            import uvicorn
            from .web import create_app

            if not 1 <= args.port <= 65535:
                parser.error("--port must be between 1 and 65535")
            with LocalEngine(args.engine) as engine:
                app = create_app(engine, SQLiteRuns(args.db), DEMO)
                if args.open:
                    app.state.browser_url = f"http://127.0.0.1:{args.port}"
                    # Lifespan starts the browser on a background thread while Uvicorn binds.
                    app.state.open_browser = webbrowser.open
                uvicorn.run(app, host="127.0.0.1", port=args.port)
            return 0
        data = read_input(DEMO if args.command == "demo" else args.input)
        with LocalEngine(args.engine) as engine:
            record = run_dataset(engine, SQLiteRuns(args.db), data)
        if args.json:
            print(as_json(record))
        else:
            print(f"{record.id}  {label(record.report.status.value)}")
            for finding in record.report.result.get("findings", []):
                if finding.get("financialEffectId"):
                    amount = finding["amountDelta"]
                    print(f"{finding['side']}: {finding['ruleId']} ({amount['minorUnits']} minor {amount['currency']})")
        return STATUS_EXIT[record.report.status]
    except (OSError, ValueError, EngineError) as error:
        print(f"payout-rehearsal: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
