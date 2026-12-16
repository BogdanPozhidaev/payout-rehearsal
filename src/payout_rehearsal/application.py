"""Run orchestration, with explicit engine and persistence boundaries."""

from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import List, Optional, Protocol, TypedDict
from uuid import uuid4


MAX_INPUT = 16 << 20


class RunStatus(str, Enum):
    CLEAR = "RUN_STATUS_NO_FINDINGS"
    DISCREPANCY = "RUN_STATUS_DISCREPANCY_FOUND"
    INCOMPLETE = "RUN_STATUS_INSUFFICIENT_EVIDENCE"


@dataclass(frozen=True)
class Evidence:
    event_id: str
    source: str
    record: str
    kind: str
    occurred_at: str
    observed_at: str
    stream: str


class MoneyView(TypedDict):
    minorUnits: str
    currency: str


class IntentView(TypedDict):
    value: str


class FindingCore(TypedDict):
    code: str
    side: str
    ruleId: str


class FindingView(FindingCore, total=False):
    evidenceIds: List[str]
    payoutIntentId: IntentView
    merchantId: str
    sourceId: str
    amountDelta: MoneyView
    financialEffectId: str


class PostingView(TypedDict):
    postingId: str
    debitAccountId: str
    creditAccountId: str
    amount: MoneyView
    evidenceIds: List[str]


class DecisionView(TypedDict):
    ruleId: str
    code: str
    observedAt: str


class BalanceView(TypedDict):
    merchantId: str
    amount: MoneyView


class OutcomeView(TypedDict):
    payoutIntentId: IntentView
    state: str
    netPaid: MoneyView
    settledTransferCount: int


class SnapshotView(TypedDict, total=False):
    closingBalances: List[BalanceView]
    postings: List[PostingView]
    decisions: List[DecisionView]
    outcomes: List[OutcomeView]


class ResultCore(TypedDict):
    status: str
    baseline: SnapshotView
    candidate: SnapshotView


class ResultView(ResultCore, total=False):
    findings: List[FindingView]



@dataclass(frozen=True)
class Report:
    status: RunStatus
    dataset_id: str
    switch_at: str
    report_at: str
    engine_version: str
    fingerprint: str
    result: ResultView
    evidence: List[Evidence]


@dataclass(frozen=True)
class RunRecord:
    id: str
    created_at: str
    report: Report


@dataclass(frozen=True)
class RunSummary:
    id: str
    created_at: str
    dataset_id: str
    status: RunStatus


class Engine(Protocol):
    def run(self, payload: str, request_id: str) -> Report: ...


class RunStore(Protocol):
    def save(self, run: RunRecord) -> None: ...
    def get(self, run_id: str) -> Optional[RunRecord]: ...
    def recent(self) -> List[RunSummary]: ...


def read_input(path: Path) -> str:
    with path.open("rb") as stream:
        payload = stream.read(MAX_INPUT + 1)
    if len(payload) > MAX_INPUT:
        raise ValueError("input file exceeds 16 MiB")
    return payload.decode("utf-8-sig")


def run_dataset(engine: Engine, store: RunStore, payload: str) -> RunRecord:
    run_id = uuid4().hex
    report = engine.run(payload, request_id=run_id)
    record = RunRecord(run_id, datetime.now(timezone.utc).isoformat(timespec="seconds"), report)
    store.save(record)
    return record
