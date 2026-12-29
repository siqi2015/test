import json
import unittest

from backtrace import locate
from test_evaluate import sample


class TestBacktrace(unittest.TestCase):
    def test_channels(self):
        row = sample()
        row["messages"][0]["content"] = "经常比价"
        row["messages"][6].update(reasoning_content="预算只有300", content=json.dumps({
            "cards": [{"chips": [{"displayText": "看看低价款",
                                  "clawAgentPrompt": "我预算只有300，只看300以内"}]}]}))
        report = locate(row, ["300", "比价"])
        self.assertEqual([h["channel"] for h in report["hits"]],
                         ["user", "model", "internal", "internal"])
        self.assertNotIn("预算", json.dumps(report, ensure_ascii=False))
        self.assertEqual(report["hits"][-1]["at"], "/cards/0/chips/0/clawAgentPrompt")
        self.assertEqual(report["hits"][-1]["span"], [11, 14])

    def test_card_scope_and_absence(self):
        row = sample()
        row["messages"][6]["content"] = json.dumps({"cards": [
            {"greeting": "如果预算有限"}, {"chips": [{"content": "预算由你确定"}]}]})
        result = locate(row, ["预算"])
        self.assertEqual([h["channel"] for h in result["hits"]], ["display", "detail"])
        self.assertEqual(locate(row, ["开支"])["hits"], [])
        with self.assertRaises(ValueError):
            locate(row, [""])

    def test_missing_terminal(self):
        row = sample()
        del row["final_msg_index"]
        with self.assertRaisesRegex(ValueError, "missing_final"):
            locate(row, ["预算"])
