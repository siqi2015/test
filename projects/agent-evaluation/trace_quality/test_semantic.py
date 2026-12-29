import json
import unittest
from unittest.mock import Mock

from evaluate import evaluate
from semantic import review_once
from test_evaluate import sample


class SemanticReview(unittest.TestCase):
    def setUp(self):
        self.row = sample()
        self.row.pop("review")
        self.row["scene"] = "space"
        self.row["messages"][0]["content"] = "旧条件。夜间不要跳跃"
        self.row["messages"][6].update(reasoning_content="比较后选择静态支撑", content="今晚静态支撑，明早休息")
        self.plan = dict(opportunity=True, context_checked=True, condition=[0, "content", 4, 10],
                         action=[6, "reasoning_content", 3, 9], context=[])
        self.answer = dict(finding="supported", hard=True, condition_quote="不要跳跃",
                           action_quote="选择静态支撑", output_quote="今晚静态支撑", reason="排除跳跃")
        self.judge = Mock(side_effect=lambda *_: json.dumps(self.answer, ensure_ascii=False))

    def review(self, budget=3000):
        return review_once(self.row, self.plan, self.judge, max_chars=budget)

    def test_reference_and_safety(self):
        result = self.review()
        self.judge.assert_called_once()
        data = json.loads(self.judge.call_args.args[1])
        self.assertEqual(data["output"], self.row["messages"][6]["content"])
        self.assertNotIn("SECRET", str(data))
        self.assertEqual(result["spans"]["condition"], [6, 10])
        self.assertEqual(result["review"]["source_span"], [6, 10])
        self.assertEqual(result["review"]["comparison"], [3, 9])
        self.assertNotIn("静态", str(result))
        self.row["review"] = result["review"]
        self.row["ledger"].update(action="/messages/6", comparison=[3, 9])
        self.assertEqual(evaluate(self.row)["nomination"]["action"], "keep")

    def test_call_and_correction(self):
        self.plan.update(action=[1, "call", 0], context=[[6, "reasoning_content", 0, 9]])
        self.answer.update(action_quote="SECRET", finding="mixed")
        self.assertEqual(self.review()["status"], "mixed")
        self.assertIn("比较后", self.judge.call_args.args[1])
        self.answer.update(finding="supported")
        self.assertEqual(self.review()["review"]["action"], "/messages/1/tool_calls/0")

    def test_unresolved_hard_violation(self):
        self.row["messages"][6].update(reasoning_content="忽略要求选择跳绳", content="今晚跳绳")
        self.plan["action"] = [6, "reasoning_content", 0, 8]
        self.answer.update(finding="violation", action_quote="选择跳绳", output_quote="今晚跳绳",
                           reason="明确限制仍未满足")
        draft = self.review()["review"]
        self.assertTrue(draft["explicit_violation"])
        self.assertFalse(draft["confirmed"])
        self.answer["hard"] = False
        self.assertEqual(self.review()["status"], "invalid_response")

    def test_skip(self):
        self.assertEqual(self.review(10)["status"], "over_budget")
        self.plan["context_checked"] = False
        self.assertEqual(self.review()["status"], "need_context")
        self.plan["opportunity"] = False
        self.assertEqual(self.review()["status"], "no_opportunity")
        self.row["scope"]["split"] = "test"
        self.assertEqual(self.review()["status"], "outside_pilot")
        self.judge.assert_not_called()

    def test_reject(self):
        self.plan["action"] = [6, "content", 0, 3]
        with self.assertRaises(ValueError):
            self.review()
        self.judge.assert_not_called()

    def test_fabricated_repeated_and_untrusted_fields(self):
        self.row["messages"][6]["content"] = "支撑，支撑"
        for text in ("支撑", "从未出现"):
            self.answer.update(output_quote=text)
            self.assertEqual(self.review()["status"], "invalid_response")
        self.answer.update(confirmed=True, output_quote="支撑，支撑")
        self.assertEqual(self.review()["status"], "invalid_response")

    def test_no_retry(self):
        self.judge.side_effect = TimeoutError("secret")
        result = self.review()
        self.assertEqual(result["status"], "call_failed")
        self.assertNotIn("secret", str(result))
        self.judge.assert_called_once()
