from copy import deepcopy
import json
import unittest

import claim_review_v2 as v2
import decision_probe
import test_decision_probe
from replay import replay
from review_queue import prepare
from test_replay import fixture


class QueueTests(unittest.TestCase):
    def setUp(self):
        self.pool, self.reviewed = fixture()
        self.before = [dict(r, approval=None) for r in self.pool]
        self.d = dict(scope=self.pool[-1]["scope"], version=decision_probe.VERSION,
                      confirmed=False, status="draft", run_id="d1")
        self.c = dict(scope=self.d["scope"], version=v2.VERSION, confirmed=False,
                      status="inconclusive", run_id="c1",
                      claims=[{"label": "unknown"}, {"label": "strengthened"}])

    def queue(self):
        return prepare(self.before, [self.d], [self.c], decision_run="d1", claim_run="c1")

    def test_both_then_separate_review(self):
        original = deepcopy(self.before)
        q = self.queue()
        self.assertEqual(q["counts"], {"gap": 4, "both": 1})
        self.assertEqual(q["rows"][-1]["risk_indices"], [1])
        self.assertNotIn("approval", json.dumps(q))
        self.assertEqual(self.before, original)
        self.assertEqual(replay(self.before, [], True)["selected"], q["baseline"])
        # Separate constructed reviews and permissions, never inferred from q.
        trial = replay(self.pool, self.reviewed, True)
        self.assertEqual(trial["selected"], ["a", "e", "c"])
        self.assertEqual(trial["unfilled"], ["c"])
        self.assertEqual(replay(self.pool, self.reviewed)["selected"], q["baseline"])

    def test_one_sided(self):
        self.d.update(status="no_eligible_call")
        self.assertEqual(self.queue()["rows"][-1]["queue"], "risk")
        self.c.update(status="invalid_response", claims=[])
        self.assertEqual(self.queue()["rows"][-1]["queue"], "gap")
        self.d.update(status="draft")
        self.assertEqual(self.queue()["rows"][-1]["queue"], "decision")

    def test_missing_skipped_and_unflagged_are_distinct(self):
        self.d.update(status="no_choice")
        self.c.update(status="skipped", claims=[])
        rows = self.queue()["rows"]
        self.assertEqual(rows[0]["claim"], "not_evaluated")
        self.assertEqual(rows[-1]["claim"], "skipped")
        self.assertEqual(rows[-1]["queue"], "gap")
        self.c.update(status="draft", claims=[dict(label="supported")])
        self.assertEqual(self.queue()["rows"][-1]["queue"], "no_signal")

    def test_isolation(self):
        for change in (dict(run_id="old"), dict(version="old"), dict(confirmed=True),
                       dict(scope=dict(self.c["scope"], split="test"))):
            with self.assertRaises(ValueError):
                prepare(self.before, [], [dict(self.c, **change)], decision_run="d1", claim_run="c1")
        with self.assertRaises(ValueError):
            prepare(self.before, [self.d]*2, [], decision_run="d1", claim_run="c1")
        with self.assertRaises(ValueError):
            prepare(self.pool, [], [], decision_run="d1", claim_run="c1")

    def test_real_interfaces_with_mock_judges(self):
        f = test_decision_probe.DecisionTests()
        f.setUp()
        def judge(system, packet, schema):
            fields = json.loads(packet)["fields"]
            return json.dumps(dict(fields=[dict(id=x["id"], state="none", claims=[]) for x in fields]))
        claim = v2.review_claims(f.row, f.sources, judge, max_chars=5000)
        result = prepare([dict(scope=f.row["scope"], group="demo", eligible=True)],
                         [dict(f.probe(), run_id="d1")], [dict(claim, run_id="c1")],
                         decision_run="d1", claim_run="c1")
        self.assertEqual(result["rows"][0]["claim"], "no_claims_reported")
        self.assertEqual(result["counts"], {"decision": 1})
        self.assertNotIn("乙城", json.dumps(result, ensure_ascii=False))
