from copy import deepcopy
import json
import unittest

import claim_review as old
import claim_review_v2 as strict
from claim_local_audit import audit
import test_claim_review_v2 as fixtures


class LocalAuditTests(unittest.TestCase):
    def setUp(self):
        f = fixtures.ClaimsV2()
        f.setUp()
        self.fields = old.inventory(f.row)
        self.sources = old.excerpts(f.row, f.sources)
        self.data = f.fields
        self.parts = self.data[-1]["claims"]
        self.parts.append(dict(quote="订两位", focus="两位", facet="quantity",
                               label="unsupported", impact="requirement", refs=[]))

    def run_audit(self):
        raw = json.dumps({"fields": self.data})
        return audit(raw, self.fields, self.sources)

    def test_strict_parity_and_unknown(self):
        result = self.run_audit()
        _, claims = strict.validate(json.dumps({"fields": self.data}), self.fields, self.sources)
        self.assertEqual(result["retained"], [dict(c, index=i) for i, c in enumerate(claims)])
        self.assertTrue(result["strict_valid"])
        self.assertEqual(result["flags"], {"focus_not_literal": 1})
        self.assertEqual(result["unknown_count"], 1)
        self.assertFalse(result["confirmed"])

    def test_isolates_each_location(self):
        for change, reason in ((dict(quote="我…用餐"), "quote"), (dict(focus="每...天"), "focus"),
                               (dict(refs=[dict(id=0, quote="昨日…用餐")]), "ref_quote"),
                               (dict(refs=[]), "missing_reference")):
            original = self.parts[0]
            self.parts[0] = dict(original, **change)
            before = deepcopy(self.data)
            r = self.run_audit()
            self.assertEqual(r["status"], "partial")
            self.assertFalse(r["strict_valid"])
            self.assertEqual(r["risk_count"], 1)
            self.assertEqual(r["retained"][0]["index"], 1)
            self.assertEqual(r["rejected"][0]["reason"], reason)
            self.assertNotIn("用餐", json.dumps(r, ensure_ascii=False))
            self.assertEqual(before, self.data)
            self.parts[0] = original

    def test_duplicate_focus_excludes_both_even_if_one_reference_invalid(self):
        self.parts.append(dict(self.parts[0], refs=[dict(id=88, quote="错误")]))
        for order in (self.parts, list(reversed(self.parts))):
            self.data[-1]["claims"] = order
            r = self.run_audit()
            self.assertEqual(len(r["rejected"]), 2)
            self.assertTrue(all(x["duplicate"] for x in r["rejected"]))
            self.assertEqual([x["facet"] for x in r["retained"]], ["quantity"])

    def test_all_bad(self):
        self.parts[0]["refs"] = []
        self.parts.pop()
        self.assertEqual(self.run_audit()["status"], "all_rejected")

    def test_global_errors_never_return_partial(self):
        self.parts[0]["focus"] = "..."
        for data in (self.data[1:], self.data + self.data[:1],
                     [*self.data[:-1], dict(self.data[-1], state="none")],
                     [*self.data[:-1], dict(self.data[-1], claims=[])],
                     [*self.data[:-1], dict(self.data[-1], claims=self.parts+[{}])]):
            r = audit(json.dumps(dict(fields=data)), self.fields, self.sources)
            self.assertEqual((r["status"], r["retained"]), ("invalid_response", []))
        self.assertEqual(audit('{"fields":[],"fields":[]}', self.fields, self.sources)["status"],
                         "invalid_response")
        self.assertEqual(audit("{}", self.fields[::-1], self.sources)["status"], "invalid_packet")

    def test_empty_is_not_approval(self):
        self.data[-1].update(state="none", claims=[])
        result = self.run_audit()
        self.assertEqual(result["retained"], [])
        self.assertFalse(result["confirmed"])
        self.assertNotIn("nomination", result)
