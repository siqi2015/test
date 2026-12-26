"""Deterministic scoring must match the design doc, and never crash on odd input.

Regressions pinned here (both hit for real on 2026-12-15/16):
  * Fraction(float) TypeError when averaging per-card greeting scores
  * auto_analysis crashing on greeting=None (v11 per_card leaves the outer block null)
  * report generation assuming v7 fields that v11 does not emit
"""
import importlib.util
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

from score_v11_title import score_title, D_WEIGHTS, A_WEIGHTS, S_WEIGHTS, G_WEIGHTS  # noqa: E402


def dims(keys, value):
    return {k: {"score": value, "reason": "test"} for k in keys}


def item(d=4, a=4, rank=1, greeting=None, content_status="not_applicable"):
    it = {"rank": rank,
          "scores": dims(list(D_WEIGHTS), d),
          "advanced": dims(list(A_WEIGHTS), a),
          "content_quality": {"status": content_status}}
    if greeting is not None:
        it["greeting"] = dims(list(G_WEIGHTS), greeting)
    return it


def judge(items, s=4, g=None, x=4):
    j = {"items": items, "decision": dims(list(S_WEIGHTS), s)}
    if g is not None:
        j["greeting"] = dims(list(G_WEIGHTS), g)
    if x is not None:
        j["context_quality"] = dims(["X1", "X2", "X3"], x)
    return j


class TestFormula(unittest.TestCase):

    def test_all_fours_gives_full_marks(self):
        r = score_title(judge([item()], g=4))
        self.assertEqual(r["total_score"], 100)
        self.assertEqual(r["basic_score"], 60)
        self.assertEqual(r["advanced_score"], 40)
        self.assertEqual(r["decision_score"], 1.0)
        self.assertEqual(r["greeting_score"], 1.0)
        self.assertEqual(r["context_score"], 1.0)

    def test_gate_zeroes_item_but_keeps_group_score(self):
        it = item()
        it["scores"]["D2"]["score"] = 0
        r = score_title(judge([it], g=4))
        self.assertTrue(r["veto_triggered"])
        self.assertEqual(r["advanced_score"], 0)
        self.assertEqual(r["total_score"], 24)      # only 24*S survives

    def test_d1_zero_does_not_gate(self):
        """Design §2.3: D1 is a fixed placeholder, never gates."""
        it = item()
        it["scores"]["D1"]["score"] = 0
        r = score_title(judge([it], g=4))
        self.assertFalse(r["veto_triggered"])
        self.assertEqual(r["total_score"], 100)

    def test_correct_silence_scores_twelve(self):
        """Design §7.3: with n=0, S2=S3=0 and only S1 survives.
        Correct silence (S1=4) -> S=200/400=0.5 -> 24*0.5 = 12."""
        j = judge([], g=4)
        j["decision"] = {"S1": {"score": 4}, "S2": {"score": 0}, "S3": {"score": 0}}
        r = score_title(j)
        self.assertEqual(r["decision_score"], 0.5)
        self.assertEqual(r["total_score"], 12)

    def test_silence_missing_must_scores_zero(self):
        """Same section: missing any must (S1=0) -> 0."""
        j = judge([], g=4)
        j["decision"] = {"S1": {"score": 0}, "S2": {"score": 0}, "S3": {"score": 0}}
        self.assertEqual(score_title(j)["total_score"], 0)

    def test_advanced_zero_leaves_basic(self):
        r = score_title(judge([item(a=0)], g=4))
        self.assertEqual(r["advanced_score"], 0)
        self.assertEqual(r["total_score"], 60)

    def test_item_score_uses_weighted_d(self):
        it = item()
        it["scores"]["D5"]["score"] = 3          # weight 15 of 400
        r = score_title(judge([it], g=4))
        # _disp rounds for display; 385/400 = 0.9625 -> 0.96
        self.assertAlmostEqual(r["item_details"][0]["item_score"], 385 / 400, places=2)

    def test_content_never_scored(self):
        r = score_title(judge([item(content_status="scored")], g=4))
        self.assertIsNone(r["content_score"])
        self.assertIn("content_not_scored_reason", r)


class TestRobustness(unittest.TestCase):

    def test_per_card_greeting_does_not_raise(self):
        """Was Fraction(float) TypeError."""
        r = score_title(judge([item(greeting=4), item(greeting=2, rank=2)]))
        self.assertEqual(r["greeting_scope_detected"], "per_card")
        self.assertIsNotNone(r["greeting_score"])
        self.assertAlmostEqual(r["greeting_score"], (40 * 3 + 30 * 3 + 30 * 3) / 400, places=4)

    def test_missing_greeting_is_absent_not_crash(self):
        r = score_title(judge([item()]))
        self.assertEqual(r["greeting_scope_detected"], "absent")
        self.assertIsNone(r["greeting_score"])

    def test_missing_dimensions_recorded_as_gaps(self):
        it = item()
        del it["advanced"]["A2"]
        r = score_title(judge([it], g=4))
        self.assertTrue(any("A" in g or "维度缺失" in g for g in r["scoring_gaps"]))

    def test_empty_judge_does_not_crash(self):
        r = score_title({})
        self.assertEqual(r["n_items"], 0)
        self.assertIsNotNone(r["total_score"])


class TestReportHelpers(unittest.TestCase):
    """auto_analysis / rendering must survive both v7 and v11 shapes."""

    @classmethod
    def setUpClass(cls):
        spec = importlib.util.spec_from_file_location("es", os.path.join(ROOT, "eval_server.py"))
        cls.es = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.es)

    def test_auto_analysis_v11_per_card_null_greeting(self):
        p = score_title(judge([item(greeting=4)]))
        p["greeting"] = None                      # v11 leaves outer block null
        self.es.auto_analysis(p)                  # must not raise

    def test_auto_analysis_v7_shape(self):
        p = {"total_score": 56.6, "basic_score": 44.8, "advanced_score": 11.9,
             "veto_triggered": False, "confidence": "high",
             "greeting": {"G1": {"score": 3}, "G2": {"score": 3}, "G3": {"score": 4}},
             "decision": {"S1": {"score": 4}, "S2": {"score": 3}, "S3": {"score": 3}},
             "items": [{"scores": dims(list(D_WEIGHTS), 4),
                        "advanced": dims(["A1", "A2", "A3", "A4", "A5"], 2)}]}
        self.es.auto_analysis(p)

    def test_auto_analysis_minimal_dict(self):
        self.es.auto_analysis({})


if __name__ == "__main__":
    unittest.main(verbosity=2)
