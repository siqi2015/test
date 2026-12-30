import json
import unittest
from copy import deepcopy
from unittest.mock import Mock

from claim_review import review_claims


class ClaimReviewTests(unittest.TestCase):
    def setUp(self):
        final = {"cards": [{"greeting": "早餐推荐", "chips": [
            {"displayText": "回城后吃早餐", "content": "查看菜单", "clawAgentPrompt": "我每天在店里用餐，订两位"}]}]}
        self.row = dict(scene="space", scope=dict(snapshot="demo", view="raw", sample_id="hidden",
                        split="train_candidate"), review={"old": "HIDDEN_VERDICT"}, final_msg_index=3,
                        messages=[dict(role="user", content="昨日到店用餐"),
                                  dict(role="assistant", tool_calls=[dict(id="a", function=dict(
                                      name="lookup", arguments="{}"))]),
                                  dict(role="tool", tool_call_id="a", content="例如订两位"),
                                  dict(role="assistant", content=json.dumps(final, ensure_ascii=False))])
        self.sources = [[0, 0, 6, "behavior"], [2, 0, 5, "example"]]
        self.fields = [dict(id=i, state="none", claims=[]) for i in range(4)]
        self.fields[-1].update(state="checked", claims=[
            dict(quote="每天", label="strengthened", impact="wording", sources=[0]),
            dict(quote="两位", label="unsupported", impact="requirement", sources=[])])
        self.model = Mock(side_effect=lambda *_: json.dumps({"fields": self.fields}))

    def check(self):
        return review_claims(self.row, self.sources, self.model, max_chars=5000)

    def test_channels_offsets_and_redaction(self):
        before = deepcopy(self.row)
        r = self.check()
        self.assertEqual(self.row, before)
        self.assertEqual(r["status"], "draft")
        self.assertEqual(r["claims"][0]["span"], [1, 3])
        self.assertEqual(r["fields"][-1]["channel"], "internal")
        self.assertEqual(r["counts"], {"strengthened": 1, "unsupported": 1})
        self.assertFalse(r["confirmed"])
        self.assertNotIn("nomination", r)
        self.assertNotIn("用餐", json.dumps(r, ensure_ascii=False))
        packet = self.model.call_args.args[1]
        self.assertNotIn("HIDDEN_VERDICT", packet)
        self.assertNotIn("hidden", packet)
        self.assertEqual(len(json.loads(packet)["fields"]), 4)
        self.model.assert_called_once()

    def test_budget_and_dry_run(self):
        r = review_claims(self.row, self.sources, max_chars=5000)
        self.assertEqual(r["status"], "ready")
        self.assertEqual(review_claims(self.row, self.sources, self.model,
                         max_chars=r["input_chars"] - 1)["status"], "over_budget")
        self.model.assert_not_called()

    def test_missing_and_duplicate_fields(self):
        last = self.fields.pop()
        self.assertEqual(self.check()["status"], "invalid_response")
        self.fields.append(self.fields[0])
        self.assertEqual(self.check()["status"], "invalid_response")
        last["claims"] = []
        self.fields[-1] = last
        self.assertEqual(self.check()["status"], "invalid_response")

    def test_no_claims_or_unknown_not_a_pass(self):
        self.fields[0]["state"] = "unknown"
        self.assertEqual(self.check()["status"], "inconclusive")
        for f in self.fields:
            f.update(state="none", claims=[])
        self.assertEqual(self.check()["status"], "inconclusive")

    def test_example_alone_is_not_user_evidence(self):
        self.fields[-1]["claims"][1].update(label="supported", sources=[1])
        r = self.check()
        self.assertEqual(r["status"], "inconclusive")
        self.assertEqual(r["claims"][1]["label"], "unknown")

    def test_invalid_citations(self):
        part = self.fields[-1]["claims"][0]
        for change in (dict(sources=[]), dict(sources=[8]), dict(sources=[True]),
                       dict(sources=[0], label="conflict"), dict(quote="从未出现")):
            part.update(label="strengthened", sources=[0])
            part.update(change)
            self.assertEqual(self.check()["status"], "invalid_response")

    def test_missing_sources_and_wrong_roles(self):
        for spec in ([1, 0, 1, "explicit"], [2, 0, 1, "memory"], [3, 0, 1, "other"],
                     [0, 0, 100, "explicit"]):
            self.sources = [spec]
            self.assertEqual(self.check()["status"], "invalid_input")
        self.sources = []
        self.assertEqual(self.check()["status"], "need_context")
        self.model.assert_not_called()

    def test_failure_no_retry(self):
        self.model.side_effect = TimeoutError("secret")
        result = self.check()
        self.assertNotIn("secret", str(result))
        self.assertEqual(result["status"], "call_failed")
        self.model.assert_called_once()

    def test_split_isolation(self):
        self.row["scope"]["split"] = "test"
        self.assertEqual(self.check()["status"], "outside_pilot")
        self.model.assert_not_called()

    def test_zero_opportunity_still_checked(self):
        self.row["review"]["opportunity"] = False
        self.assertEqual(self.check()["calls"], 1)

    def test_multiple_sources_and_explicit_conflict(self):
        self.fields[-1]["claims"][0].update(label="conflict", sources=[0, 1])
        self.assertEqual(self.check()["claims"][0]["sources"], [0, 1])

    def test_tool_link_gap_does_not_call_model(self):
        del self.row["messages"][2]["tool_call_id"]
        self.assertEqual(self.check()["status"], "need_context")
        self.model.assert_not_called()

    def test_no_ambiguous_offsets(self):
        self.fields[-1]["claims"][0].update(quote="我")
        self.row["messages"][-1]["content"] = json.dumps(
            {"cards": [{"greeting":"a", "chips":[{"displayText":"b", "content":"c",
                        "clawAgentPrompt":"我先问我自己，订两位"}]}]})
        self.assertEqual(self.check()["status"], "invalid_response")
