import json
from pathlib import Path
import unittest

from google.protobuf.json_format import ParseDict
from rehearsal.v1 import rehearsal_pb2 as pb

from test_transport import BINARY
from payout_rehearsal.adapters.engine import LocalEngine


FIXTURE = Path(__file__).resolve().parents[1] / "examples" / "late_settlement.json"


class ReferenceTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = LocalEngine(BINARY)
        cls.engine.__enter__()
        cls.addClassCleanup(cls.engine.close)

    def setUp(self):
        self.data = json.loads(FIXTURE.read_text(encoding="utf-8"))

    def run_case(self):
        return self.engine.call(ParseDict(self.data, pb.RunRequest())).result

    def test_double_payment_and_independent_effect(self):
        result = self.run_case()
        self.assertEqual(result.status, pb.RUN_STATUS_DISCREPANCY_FOUND)
        self.assertEqual(result.baseline.outcomes[0].settled_transfer_count, 1)
        self.assertEqual(result.candidate.outcomes[0].settled_transfer_count, 2)
        self.assertEqual(len(result.baseline.postings), 1)
        self.assertEqual(len(result.candidate.postings), 2)
        self.assertEqual(result.baseline.closing_balances[0].amount.minor_units, 0)
        self.assertEqual(result.candidate.closing_balances[0].amount.minor_units, -120000)
        effects = [item for item in result.findings if item.financial_effect_id]
        self.assertEqual(len(effects), 1)
        self.assertEqual(effects[0].code, pb.FINDING_CODE_DUPLICATE_SETTLEMENT)
        self.assertEqual(effects[0].amount_delta.minor_units, 120000)
        self.assertIn("settle-b", effects[0].evidence_ids)
        self.assertEqual(result, self.run_case())

    def test_corrected_policy_and_duplicate_delivery(self):
        self.data["spec"]["simulation"]["candidatePolicyVersion"] = "preserve-attempt-v1"
        self.data["events"] = [item for item in self.data["events"] if not item.get("streamId")]
        result = self.run_case()
        self.assertEqual(result.status, pb.RUN_STATUS_NO_FINDINGS)
        self.assertEqual(result.baseline, result.candidate)
        self.assertEqual(len(result.candidate.postings), 1)
        codes = [item.code for item in result.candidate.decisions]
        self.assertIn(pb.DECISION_CODE_IGNORE_DUPLICATE_EVENT, codes)

    def test_missing_confirmation_does_not_confirm_a_loss(self):
        self.data["events"] = [item for item in self.data["events"] if item["eventId"] != "settle-b"]
        result = self.run_case()
        self.assertEqual(result.status, pb.RUN_STATUS_INSUFFICIENT_EVIDENCE)
        self.assertFalse(any(item.financial_effect_id for item in result.findings))

    def test_same_bug_on_both_sides_is_still_found(self):
        self.data["spec"]["simulation"]["baselinePolicyVersion"] = "retry-unknown-v1"
        result = self.run_case()
        self.assertEqual(result.status, pb.RUN_STATUS_DISCREPANCY_FOUND)
        self.assertEqual(result.baseline, result.candidate)
        self.assertEqual(len([item for item in result.findings if item.financial_effect_id]), 2)

    def test_return_is_a_separate_posting_and_net_excess_is_zero(self):
        settlement = next(item for item in self.data["events"] if item["eventId"] == "settle-b")
        item = settlement["settlementConfirmed"]
        self.data["events"].append({
            "eventId": "return-b", "streamId": settlement["streamId"],
            "source": {"sourceId": "bank", "recordId": "return-b"},
            "occurredAt": "2026-01-15T10:00:29Z", "observedAt": "2026-01-15T10:00:30Z",
            "returnConfirmed": {**item, "returnRef": "synthetic-return-b"},
        })
        result = self.run_case()
        self.assertEqual(len(result.candidate.postings), 3)
        latest = result.candidate.postings[-1]
        self.assertTrue(latest.debit_account_id.startswith("clearing-cash"))
        effect = next(item for item in result.findings if item.financial_effect_id)
        self.assertEqual(effect.code, pb.FINDING_CODE_DUPLICATE_SETTLEMENT)
        self.assertEqual(effect.amount_delta.minor_units, 0)

    def test_observed_mode_compares_independent_streams(self):
        del self.data["spec"]["simulation"]
        self.data["spec"]["observed"] = {"baselineStreamId": "old", "candidateStreamId": "new"}
        for item in self.data["events"]:
            if item.get("streamId"):
                item["streamId"] = "new"
            if "retryOpportunity" in item:
                item["attemptDispatched"] = item.pop("retryOpportunity")
                item["streamId"] = "new"
        result = self.run_case()
        self.assertEqual(result.status, pb.RUN_STATUS_DISCREPANCY_FOUND)
        self.assertEqual(result.baseline.outcomes[0].settled_transfer_count, 1)
        self.assertEqual(result.candidate.outcomes[0].settled_transfer_count, 2)
