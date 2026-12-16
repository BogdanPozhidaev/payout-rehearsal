"""Atomic publication of verified run results in SQLite."""

from contextlib import closing
from dataclasses import asdict
import json
from pathlib import Path
import sqlite3
from typing import List, Optional, Tuple

from ..application import Evidence, Report, RunRecord, RunStatus, RunSummary


class SQLiteRuns:
    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self.connect()) as db, db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS runs (
                    id TEXT PRIMARY KEY,
                    created_at TEXT NOT NULL,
                    dataset_id TEXT NOT NULL,
                    status TEXT NOT NULL,
                    report TEXT NOT NULL
                )
            """)

    def connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.path, timeout=5)

    def save(self, run: RunRecord) -> None:
        payload = json.dumps(asdict(run.report), ensure_ascii=False, allow_nan=False)
        with closing(self.connect()) as db, db:
            db.execute("INSERT INTO runs (id, created_at, dataset_id, status, report) VALUES (?, ?, ?, ?, ?)",
                       (run.id, run.created_at, run.report.dataset_id, run.report.status.value, payload))

    def get(self, run_id: str) -> Optional[RunRecord]:
        with closing(self.connect()) as db:
            row = db.execute("SELECT id, created_at, report FROM runs WHERE id = ?", (run_id,)).fetchone()
        return self.decode(row) if row else None

    def recent(self) -> List[RunSummary]:
        with closing(self.connect()) as db:
            rows = db.execute(
                "SELECT id, created_at, dataset_id, status FROM runs ORDER BY created_at DESC, rowid DESC LIMIT 20"
            ).fetchall()
        return [RunSummary(run_id, created, dataset, RunStatus(status))
                for run_id, created, dataset, status in rows]

    @staticmethod
    def decode(row: Tuple[str, str, str]) -> RunRecord:
        run_id, created, payload = row
        report = json.loads(payload)
        report["status"] = RunStatus(report["status"])
        report["evidence"] = [Evidence(**entry) for entry in report["evidence"]]
        return RunRecord(run_id, created, Report(**report))
