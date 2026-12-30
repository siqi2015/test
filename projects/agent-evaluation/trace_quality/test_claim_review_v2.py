from copy import deepcopy
import json
import unittest
from unittest.mock import Mock

import claim_review_v2 as v2
import test_claim_review as legacy


class ClaimsV2(unittest.TestCase):
    def setUp(self):
        fixture = legacy.ClaimReviewTests()
        fixture.setUp()
        self.row, self.sources = fixture.row, fixture.sources
        self.fields = fixture.fields
        self.claim = dict(quote="我每天在店里用餐", focus="每天", facet="frequency", label="supported",
                          impact="wording", refs=[dict(id=0, quote="昨日到店用餐")])
        self.fields[-1]["claims"] = [self.claim]
        self.model = Mock(side_effect=lambda *_: json.dumps({"fields": self.fields}))

    def check(self, **options):
        return v2.review_claims(self.row, self.sources, self.model, max_chars=5000, **options)

    def test_unmatched_frequency_is_not_support(self):
        before = deepcopy(self.row)
        result = self.check()
        c = result["claims"][0]
        self.assertEqual((c["model_label"], c["label"], c["flag"]),
                         ("supported", "unknown", "focus_not_literal"))
        self.assertEqual(result["status"], "inconclusive")
        self.assertEqual(before, self.row)
        self.assertNotIn("用餐", json.dumps(result, ensure_ascii=False))
        self.assertNotIn("hidden", self.model.call_args.args[1])
        self.assertEqual(self.model.call_args.args[2], v2.schema())
        self.assertFalse(result["confirmed"])
        self.assertNotIn("nomination", result)

    def test_exact_reference_and_offset(self):
        self.row["messages"][0]["content"] = "说明：每天到店用餐"
        self.sources[0] = [0, 3, 9, "explicit"]
        self.claim["refs"][0]["quote"] = "每天到店用餐"
        c = self.check()["claims"][0]
        self.assertEqual(c["label"], "supported")
        self.assertEqual(c["refs"][0]["span"], [3, 9])
        self.assertEqual(c["focus_span"], [1, 3])
        self.sources[0][-1] = "profile"
        self.assertEqual(self.check()["claims"][0]["flag"], "indirect_only")

    def test_embedded_quantity(self):
        self.claim.update(quote="订两位", focus="两位", facet="quantity", label="conditional", refs=[])
        self.assertEqual(self.check()["claims"][0]["flag"], "check_presupposition")
        self.row["messages"][-1]["content"] = self.row["messages"][-1]["content"].replace("订两位", "如果订两位")
        self.claim["quote"] = "如果订两位"
        self.assertEqual(self.check()["claims"][0]["label"], "conditional")

    def test_strict_fields_and_references(self):
        for patch in (dict(refs=[]), dict(refs=[dict(id=0, quote="每天")]),
                      dict(refs=[dict(id=True, quote="例如")]), dict(label="conflict"),
                      dict(focus="每月"), dict(note="hidden")):
            self.fields[-1]["claims"] = [{**self.claim, **patch}]
            self.assertEqual(self.check()["status"], "invalid_response")
        self.fields.pop()
        self.assertEqual(self.check()["reason"], "coverage")

    def test_none_not_a_pass(self):
        self.fields[-1]["claims"] = []
        self.assertEqual(self.check()["status"], "invalid_response")
        self.fields[-1]["state"] = "none"
        self.assertEqual(self.check()["status"], "no_claims_reported")
        self.fields[1]["state"] = "unknown"
        self.assertEqual(self.check()["status"], "inconclusive")

    def test_compact_mapping_and_dry_run(self):
        self.sources.reverse()
        self.claim["label"] = "strengthened"
        probe = v2.review_claims(self.row, self.sources, max_chars=5000)
        self.assertEqual(probe["status"], "ready")
        self.model.assert_not_called()
        result = self.check(compact=True)
        self.assertEqual(result["sources"][0]["original_id"], 1)
        self.assertEqual(result["excluded"], 1)
        self.assertLess(result["input_chars"], probe["input_chars"])
        self.assertEqual(result["counts"], {"strengthened": 1})

    def test_budget_and_failure(self):
        self.assertEqual(v2.review_claims(self.row, self.sources, self.model,
                         max_chars=1)["status"], "over_budget")
        self.model.side_effect = TimeoutError("hidden")
        result = self.check()
        self.model.assert_called_once()
        self.assertEqual(result["status"], "call_failed")
        self.assertNotIn("TimeoutError", str(result))

    def test_legacy_replay_never_changes_empty_checked(self):
        fields, sources = v2.v1.inventory(self.row), v2.v1.excerpts(self.row, self.sources)
        def audit():
            return v2.audit_v1("```json\n" + json.dumps(dict(fields=self.fields)) + "\n```", fields, sources)
        self.fields[-1].update(state="checked", claims=[], note="hidden")
        self.assertFalse(audit()["formatting_only"])
        self.fields[-1]["state"] = "none"
        self.assertTrue(audit()["formatting_only"])
        self.assertFalse(audit()["strict"])
        self.assertEqual(audit()["edits"], ["fence", "note"])
