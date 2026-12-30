import json
import unittest
from copy import deepcopy

from staged_review import run_stages, triggers
import test_decision_probe


class RoutingTests(unittest.TestCase):
    def setUp(self):
        fixture = test_decision_probe.DecisionTests()
        fixture.setUp()
        self.row, self.sources = fixture.row, fixture.sources
        self.first = fixture.answer
        self.packets = []

    def judge(self, system, packet):
        data = json.loads(packet)
        self.packets.append(data)
        if "calls" in data:
            return json.dumps(self.first)
        return json.dumps({"fields": [dict(id=f["id"], state="none", claims=[])
                                      for f in data["fields"]]})

    def probe(self, **kwargs):
        args = dict(tools=["find"], decision_budget=5000, claim_budget=5000,
                    hard_status="clear", judge=self.judge)
        args.update(kwargs)
        return run_stages(self.row, self.sources, **args)

    def test_positive_triggers_claims_without_label_leak(self):
        before = deepcopy(self.row)
        result = self.probe()
        self.assertEqual(self.row, before)
        self.assertEqual(result["calls"], 2)
        self.assertEqual(result["triggers"], ["decision"])
        self.assertEqual(result["claims"]["status"], "inconclusive")
        self.assertEqual(set(self.packets[1]), {"fields", "sources"})
        self.assertGreater(result["repeated_payload_chars"], 0)
        self.assertNotIn("乙城", json.dumps(result, ensure_ascii=False))
        self.assertNotIn("nomination", result)
        self.assertFalse(result["confirmed"])

    def test_skip_is_not_a_pass(self):
        self.first = {"status": "no_choice"}
        result = self.probe(hard_status="flagged")
        self.assertEqual(result["calls"], 1)
        self.assertTrue(result["hard_review_needed"])
        self.assertEqual(result["claims"]["status"], "not_reviewed")
        self.assertGreater(result["skipped_claim_chars"], 0)
        self.assertEqual(result["repeated_payload_chars"], 0)

    def test_audit_risk_and_control(self):
        self.first = {"status": "unknown"}
        for kwargs in (dict(audit=True), dict(risk=True), dict(policy="independent")):
            result = self.probe(**kwargs)
            self.assertEqual(result["calls"], 2)
            self.assertEqual(result["claims"]["status"], "inconclusive")

    def test_zero_or_claim_only(self):
        self.assertEqual(self.probe(tools=["other"])["calls"], 0)
        result = self.probe(tools=["other"], risk=True, hard_status="unknown")
        self.assertTrue(result["hard_review_needed"])
        self.assertEqual(result["calls"], 1)
        self.assertEqual(result["claims"]["calls"], 1)

    def test_dry_run_and_budget(self):
        r = self.probe(judge=None)
        self.assertEqual(r["calls"], 0)
        self.assertEqual(r["sent_chars"], 0)
        self.assertEqual(r["claims"]["status"], "pending_decision")
        r = self.probe(claim_budget=1, audit=True, risk=True)
        self.assertEqual(r["calls"], 1)
        self.assertEqual(r["claims"]["status"], "over_budget")
        self.assertEqual(r["skipped_claim_chars"], 0)

    def test_failure_retains_audit(self):
        self.first = {"status": "invalid"}
        r = self.probe(audit=True)
        self.assertEqual(r["decision"]["status"], "invalid_response")
        self.assertEqual(r["claims"]["calls"], 1)
        self.assertEqual(r["calls"], 2)

    def test_outside_scope_and_invalid_inputs(self):
        self.row["scope"]["split"] = "test"
        self.assertEqual(self.probe(policy="independent", risk=True)["calls"], 0)
        for bad in (dict(policy="merged"), dict(audit=1), dict(hard_status=None),
                    dict(risk="yes"), dict(claim_budget=0)):
            with self.assertRaises(ValueError):
                self.probe(**bad)
        self.assertEqual(self.packets, [])

    def test_offline(self):
        self.assertEqual(triggers("draft", risk=True, audit=True), ["decision", "risk", "audit"])
        self.assertEqual(triggers("no_choice"), [])
