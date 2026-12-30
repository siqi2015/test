from copy import deepcopy
import json
import unittest
from unittest.mock import Mock

import claim_reference_probe as probe
import claim_review as base
import test_claim_review_v2 as fixtures


class ReferenceTests(unittest.TestCase):
    def setUp(self):
        fixture = fixtures.ClaimsV2()
        fixture.setUp()
        self.row, self.sources, self.fields = fixture.row, fixture.sources, fixture.fields
        self.claim = fixture.claim
        self.claim.update(refs=[0])
        self.judge = Mock(side_effect=lambda *_: json.dumps(dict(fields=self.fields)))

    def run_probe(self, budget=5000):
        return probe.probe(self.row, self.sources, self.judge, max_chars=budget)

    def set_source(self, text):
        self.row["messages"][0]["content"] = "段首" + text
        self.sources[0][1:3] = [2, len(text)+2]

    def test_coordinates_and_prompt(self):
        self.set_source("早餐。昨日到店用餐！")
        self.claim["refs"] = [1]
        before = deepcopy(self.row)
        result = self.run_probe()
        self.assertEqual(result["status"], "strict")
        self.assertEqual(result["flags"], {"focus_not_literal": 1})
        self.assertEqual(result["retained"][0]["refs"], [dict(id=1, parent=0, span=[5,12])])
        self.assertFalse(result["confirmed"])
        self.assertNotIn("到店", json.dumps(result, ensure_ascii=False))
        self.assertEqual(before, self.row)
        prompt, packet, schema = self.judge.call_args.args
        self.assertIn('"refs":[0]', prompt)
        self.assertNotIn('短引文 quote', prompt)
        self.assertEqual(len(json.loads(packet)["sources"]), 3)
        self.assertEqual(schema, probe.schema(3))

    def test_bad_id_cannot_borrow_last_source(self):
        self.claim["refs"] = [-1]
        self.fields[-1]["claims"].append(dict(quote="订两位", focus="两位", refs=[],
            facet="quantity", label="unsupported", impact="requirement"))
        result = self.run_probe()
        self.assertEqual((result["status"], result["risk_count"]), ("partial", 1))
        self.assertEqual(result["rejected"][0]["reason"], "bad_ref")

    def test_no_silent_fallback(self):
        for refs in ([False], [dict(id=0, quote="昨日到店用餐")], ["0"]):
            self.claim.update(refs=refs)
            self.assertEqual(self.run_probe()["status"], "invalid_response")
        self.judge.side_effect = RuntimeError("sensitive")
        self.assertEqual(self.run_probe()["status"], "call_failed")

    def test_two_output_budgets(self):
        self.claim["refs"] = [0]*3000
        self.assertEqual(self.run_probe()["status"], "expanded_over_budget")
        self.judge.side_effect = lambda *_: " " * 65537
        self.assertEqual(self.run_probe()["status"], "response_over_budget")

    def test_preflight(self):
        self.assertEqual(probe.probe(self.row, self.sources, max_chars=5000)["status"], "ready")
        self.assertEqual(self.run_probe(100)["status"], "over_budget")
        self.row["scope"]["split"] = "test"
        self.assertEqual(self.run_probe()["status"], "outside_pilot")
        self.judge.assert_not_called()

    def test_same_source_cannot_prove_conflict(self):
        self.set_source("昨日到店。今日到店。")
        self.claim.update(label="conflict", refs=[0, 1])
        result = self.run_probe()
        self.assertEqual(result["flags"], {"same_parent": 1})
        self.assertEqual(result["risk_count"], 0)

    def test_split_and_coverage(self):
        self.set_source("短句。"+"甲"*165+"。")
        self.claim.update(label="strengthened", refs=[1])
        result = self.run_probe()
        self.assertEqual(result["flags"], {"split_context": 1})
        src = base.excerpts(self.row, self.sources)
        old = [dict(refs=[dict(id=0, span=x) for x in ([2,4],[3,7],[9,16])]), dict(refs=[])]
        self.assertEqual(probe.coverage(src, old), dict(within=1, crosses=1, cut=1, no_ref_claims=1))
        with self.assertRaises(ValueError):
            probe.coverage(src, [dict(refs=[dict(id=0, span=[0,1])])])

    def test_unknown_field_preserved(self):
        self.fields[0]["state"] = "unknown"
        self.assertEqual(self.run_probe()["states"][0], "unknown")
        self.fields.pop(0)
        self.assertEqual(self.run_probe()["status"], "invalid_response")
