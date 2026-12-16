"""Render stored results without recalculating financial decisions."""

from dataclasses import asdict
from datetime import datetime
import csv
import io
import json
from typing import Dict, Iterable, List, TypedDict

from ..application import DecisionView, MoneyView, RunRecord


STATUS_LABELS = {
    "RUN_STATUS_NO_FINDINGS": "No findings",
    "RUN_STATUS_DISCREPANCY_FOUND": "Confirmed discrepancy",
    "RUN_STATUS_INSUFFICIENT_EVIDENCE": "Insufficient evidence",
}


def label(value: str) -> str:
    for prefix in ("FINDING_CODE_", "FINDING_SIDE_", "DECISION_CODE_", "PAYOUT_STATE_"):
        if value.startswith(prefix):
            return value[len(prefix):].replace("_", " ").capitalize()
    return STATUS_LABELS.get(value, value)


def money(amount: MoneyView) -> str:
    value = int(amount["minorUnits"])
    sign = "−" if value < 0 else ""
    whole, fractions = divmod(abs(value), 100)
    return f"{sign}{whole:,}.{fractions:02d} {amount['currency']}"


def as_json(run: RunRecord) -> str:
    return json.dumps(asdict(run), ensure_ascii=False, indent=2, allow_nan=False)


def as_csv(run: RunRecord) -> str:
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer)
    writer.writerow(("code", "side", "rule_id", "intent", "merchant", "source", "delta_minor",
                     "currency", "financial_effect_id", "evidence_ids"))
    for item in run.report.result.get("findings", []):
        amount = item.get("amountDelta")
        intent = item.get("payoutIntentId")
        text_cells = (
            item["code"], item["side"], item["ruleId"], intent["value"] if intent is not None else "",
            item.get("merchantId", ""), item.get("sourceId", ""),
        )
        writer.writerow((*map(csv_text, text_cells), amount["minorUnits"] if amount is not None else "", amount["currency"] if amount is not None else "",
                         csv_text(item.get("financialEffectId", "")), csv_text(" ".join(item.get("evidenceIds", [])))))
    return buffer.getvalue()


def csv_text(value: str) -> str:
    """Escape spreadsheet formulas in text. Money columns come from typed integers."""
    if value.startswith(("\t", "\r", "\n")) or value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


class TimelineRow(TypedDict):
    at: str
    baseline: List[DecisionView]
    candidate: List[DecisionView]


def timeline(run: RunRecord) -> List[TimelineRow]:
    def group_times(decisions: Iterable[DecisionView]) -> Dict[str, List[DecisionView]]:
        grouped: Dict[str, List[DecisionView]] = {}
        for decision in decisions:
            grouped.setdefault(decision["observedAt"], []).append(decision)
        return grouped

    result = run.report.result
    baseline = group_times(result["baseline"].get("decisions", []))
    candidate = group_times(result["candidate"].get("decisions", []))
    cutover = run.report.switch_at
    times = sorted({*baseline, *candidate, cutover}, key=lambda value: datetime.fromisoformat(value.replace("Z", "+00:00")))
    return [{"at": at, "baseline": baseline.get(at, []), "candidate": candidate.get(at, [])}
            for at in times]
