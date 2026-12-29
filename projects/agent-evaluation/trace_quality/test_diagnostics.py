import json
from copy import deepcopy
import unittest

from evaluate import evaluate
from replay import replay
from test_rules import case, violation
from test_replay import fixture


class Diagnostics(unittest.TestCase):
    def test_preview_never_confirms(self):
        for make, expected in ((case, "prefer_candidate"), (violation, "exclude_candidate")):
            row = make()
            del row["review"]["confirmed"]
            before = deepcopy(row)
            out = evaluate(row)
            self.assertEqual(row, before)
            self.assertEqual(out["diagnostic"]["action"], expected)
            self.assertFalse(out["diagnostic"]["confirmed"])
            self.assertEqual(out["nomination"], {"action": "keep", "reason": "unconfirmed"})

    def test_applicability_independent_of_alignment(self):
        for condition in (None, False):
            row = case(condition_valid=condition)
            out = evaluate(row)
            self.assertEqual(out["personalization"]["supervision"]["status"], "pass")
            self.assertEqual(out["nomination"]["reason"], "condition_unresolved")
            row["ledger"]["action"] = "/messages/5"
            out = evaluate(row)
            self.assertEqual(out["personalization"]["supervision"]["reason"], "unmatched_ledger")
            self.assertIn("unverified_supervision", out["diagnostic"]["flags"])

    def test_conflict_blocks_both_actions(self):
        for make in (case, violation):
            out = evaluate(make(input_conflict=True))
            self.assertEqual(out["nomination"], {"action": "keep", "reason": "input_conflict"})
            self.assertFalse(out["personalization"]["local_candidate"])

    def test_flags_survive_early_guards(self):
        row = violation(confirmed=False, mixed=True, condition_valid=None, input_conflict=True,
                        hard_constraint=None, problem_refs=[0, 3])
        out = evaluate(row)
        diag = out["diagnostic"]
        self.assertEqual(diag["problem_refs"], [0, 3])
        self.assertTrue({"unconfirmed", "mixed", "violation_reported", "hardness_unconfirmed",
                         "input_conflict", "condition_unresolved"}.issubset(diag["flags"]))
        self.assertEqual(out["nomination"]["action"], "keep")
        self.assertEqual(out["issues"], [])

    def test_distinct_keep_reasons(self):
        for fields, reason in (({"opportunity": False}, "no_opportunity"),
                               ({"mixed": True}, "mixed"), ({"mixed": None}, "mixed_unchecked")):
            self.assertEqual(evaluate(case(**fields))["diagnostic"]["reason"], reason)
        out = evaluate(violation(opportunity=False))
        self.assertIn("violation_reported", out["diagnostic"]["flags"])
        self.assertEqual(out["nomination"]["action"], "keep")

    def test_source_offsets_and_privacy(self):
        row = case(source_span=[1, 3], condition_quote="乙城")
        row["messages"][0]["content"] = "去乙城吃饭"
        out = evaluate(row)
        self.assertEqual(out["personalization"]["evidence"]["source_span"], [1, 3])
        self.assertNotIn("乙城", json.dumps(out, ensure_ascii=False))
        self.assertNotIn("source_span_missing", out["diagnostic"]["flags"])
        self.assertIn("source_span_missing", evaluate(case())["diagnostic"]["flags"])
        for span in ([0, 2], [1, 9], [True, 3], None):
            row["review"]["source_span"] = span
            with self.assertRaises(ValueError):
                evaluate(row)

    def test_reject_bad_metadata(self):
        for refs in ([0, 0], ["secret"], [-1], [True], {}):
            with self.assertRaisesRegex(ValueError, "invalid_problem_refs"):
                evaluate(case(problem_refs=refs))
        with self.assertRaises(ValueError):
            evaluate(case(input_conflict="yes"))

    def test_replay_preview_cannot_use_approval(self):
        pool, rows = fixture()
        for row in rows:
            row["review"]["confirmed"] = False
        with self.assertRaisesRegex(ValueError, "approval_without"):
            replay(pool, rows, True)
        for item in pool:
            item.pop("approval")
        pool[3]["previous"] = "prefer_candidate"
        out = replay(pool, rows, True)
        self.assertEqual(out["selected"], out["baseline"])
        self.assertEqual(out["stats"]["keep"], 5)
        self.assertEqual(out["stats"]["preference_conflicts"], 0)
        self.assertEqual(out["diagnostic_stats"]["prefer_candidate"], 2)
        self.assertEqual(out["diagnostic_stats"]["exclude_candidate"], 2)
        self.assertEqual(out["diagnostic_stats"]["prior_prefer_reproduced"], 1)
        self.assertEqual(replay(pool, [])["diagnostic_stats"]["not_evaluated"], 5)
