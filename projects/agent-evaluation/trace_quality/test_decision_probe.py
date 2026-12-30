import json
import unittest
from copy import deepcopy
from unittest.mock import Mock

from decision_probe import discover


class DecisionTests(unittest.TestCase):
    def setUp(self):
        output = {"cards": [{"chips": [{"displayText": "回乙城后去吃早餐",
                                         "clawAgentPrompt": "代我问一下营业时间"}]}]}
        self.row = dict(scene="space", scope=dict(snapshot="demo", view="raw", split="train",
                        sample_id="hidden"), review={"note": "hidden"}, ledger={"note": "hidden"},
                        messages=[dict(role="system", content="明早展示"),
                                  dict(role="user", content="行程：今晚返回乙城"),
                                  dict(role="assistant", reasoning_content="hidden", tool_calls=[
                                      dict(id="a", function=dict(name="find", arguments='{"q":"乙城早餐"}')),
                                      dict(id="b", function=dict(name="find", arguments={"q": "乙城公交"}))]),
                                  dict(role="tool", tool_call_id="b", content="公交"),
                                  dict(role="tool", tool_call_id="a", content="早餐"),
                                  dict(role="assistant", content=json.dumps(output))], final_msg_index=5)
        self.sources = [[0, 0, 4, "rule"], [1, 3, 9, "memory"], [4, 0, 2, "external"]]
        self.answer = dict(status="candidate", kind="location", call=0, argument="乙城早餐",
                           basis=[dict(id=1, quote="返回乙城"), dict(id=0, quote="明早展示")],
                           field=0, delivery="回乙城后")
        self.model = Mock(side_effect=lambda *_: json.dumps(self.answer))

    def probe(self, budget=5000):
        return discover(self.row, self.sources, self.model, tools=["find"], max_chars=budget)

    def test_discovery_with_parallel_returns(self):
        before = deepcopy(self.row)
        out = self.probe()
        self.assertEqual(out["status"], "draft")
        self.assertFalse(out["timed_switch_candidate"])
        self.assertEqual(out["action"], "/messages/2/tool_calls/0")
        self.assertEqual(out["reply"], "/messages/4")
        self.assertEqual(out["basis"][0]["span"], [5, 9])
        self.assertEqual(out["delivery_span"], [0, 4])
        self.assertEqual(out["argument_span"], [6, 10])
        self.assertFalse(out["confirmed"])
        self.assertNotIn("nomination", out)
        self.assertNotIn("乙城", json.dumps(out, ensure_ascii=False))
        self.assertNotIn("hidden", self.model.call_args.args[1])
        self.assertEqual(before, self.row)
        self.model.assert_called_once()

    def test_object_parameters_and_internal_channel(self):
        self.answer.update(call=1, argument="乙城公交", field=1, delivery="营业时间")
        out = self.probe()
        self.assertEqual(out["reply"], "/messages/3")
        self.assertEqual(out["channel"], "internal")

    def test_feedback_cannot_be_prior_evidence(self):
        self.answer["basis"].append(dict(id=2, quote="早餐"))
        self.assertEqual(self.probe()["status"], "invalid_response")

    def test_no_personal_or_example_only(self):
        self.answer["basis"].pop(0)
        self.assertEqual(self.probe()["status"], "invalid_response")
        self.sources[1][-1] = "example"
        self.assertEqual(self.probe()["status"], "need_context")
        self.model.assert_called_once()

    def test_wrong_refs(self):
        for k, v in [("call", True), ("field", -1), ("argument", "乙城公交"),
                     ("delivery", "别的内容"), ("kind", "secret"), ("confirmed", True)]:
            previous = self.answer
            self.answer = {**previous, k: v}
            self.assertEqual(self.probe()["status"], "invalid_response")
            self.answer = previous

    def test_missing_calls_are_not_quality_labels(self):
        self.row["messages"][2:5] = []
        self.row["final_msg_index"] = 2
        self.assertEqual(self.probe()["status"], "no_eligible_call")
        self.model.assert_not_called()

    def test_allowlist_and_budget(self):
        self.assertEqual(discover(self.row, self.sources, self.model, tools=["other"],
                                  max_chars=5000)["status"], "no_eligible_call")
        plan = discover(self.row, self.sources, tools=["find"], max_chars=5000)
        self.assertEqual(plan["status"], "ready")
        self.assertEqual(self.probe(plan["input_chars"] - 1)["status"], "over_budget")
        self.model.assert_not_called()

    def test_gaps_and_isolation(self):
        self.row["messages"][3]["tool_call_id"] = "a"
        self.assertEqual(self.probe()["status"], "event_gaps")
        self.row["scope"]["split"] = "test"
        self.assertEqual(self.probe()["status"], "outside_pilot")
        self.model.assert_not_called()

    def test_no_choice_and_abstention(self):
        for state in ("unknown", "no_choice"):
            self.answer = dict(status=state)
            out = self.probe()
            self.assertEqual(out["status"], state)
            self.assertNotIn("action", out)

    def test_failure_no_retry(self):
        self.model.side_effect = TimeoutError("secret")
        out = self.probe()
        self.assertEqual(out["status"], "call_failed")
        self.assertNotIn("secret", str(out))
        self.model.assert_called_once()

    def test_timed_switch_needs_two_places_and_rule(self):
        self.answer["switch"] = {"from": "甲城", "to": "乙城"}
        self.assertEqual(self.probe()["status"], "invalid_response")
        self.row["messages"][1]["content"] = "从甲城返回乙城"
        self.sources[1] = [1, 0, 7, "memory"]
        self.answer["basis"][0]["quote"] = "从甲城返回乙城"
        self.assertTrue(self.probe()["timed_switch_candidate"])
        self.answer["basis"].pop()
        self.assertEqual(self.probe()["status"], "invalid_response")
