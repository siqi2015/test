import unittest

from claim_replay import compare


class ReplayTests(unittest.TestCase):
    def setUp(self):
        scope = dict(snapshot="a", view="b", split="train", sample_id="x")
        self.row = dict(scope=scope, decision="no_choice", risk=False, audit=True,
                        claim="inconclusive", matches=dict(one="hit", two="miss"))
        self.frozen = {tuple(scope.values()): dict(one=True, two=True, structural=False)}

    def test_count_issues_not_rows(self):
        out = compare(self.frozen, [self.row])
        self.assertEqual(out["decision"]["skipped"], 2)
        for policy in ("risk_audit", "staged"):
            c = out[policy]
            self.assertEqual([c[k] for k in ("audit_only", "hit", "miss", "outside")], [1]*4)

    def test_failed_or_skipped_once(self):
        row = dict(self.row, claim="invalid_response", decision="draft", matches={}, audit=False)
        out = compare(self.frozen, [row])
        self.assertEqual(out["risk_audit"]["skipped"], 2)
        self.assertEqual(out["staged"]["failed"], 2)
        self.assertEqual(out["staged"]["hit"], 0)

    def test_fail_closed(self):
        for rows in ([], [self.row]*2, [dict(self.row, matches=dict(one="hit"))],
                     [dict(self.row, claim="no_claims_reported")], [dict(self.row, risk=None)],
                     [dict(self.row, claim="invalid_response")], [dict(self.row, decision="typo")]):
            with self.assertRaises(ValueError):
                compare(self.frozen, rows)
