import json
from pathlib import Path
import tempfile
import unittest

from evaluate import evaluate, run


def call(i):
    return {"id": i, "function": {"name": "search", "arguments": '{"q":"SECRET"}'}}


def sample():
    return {
        "scope": {"snapshot": "demo", "view": "raw", "split": "train", "sample_id": "x"},
        "messages": [{"role": "user", "content": "SECRET"},
                     {"role": "assistant", "tool_calls": [call("x"), call("y")]},
                     {"role": "tool", "tool_call_id": "y", "content": "SECRET"},
                     {"role": "tool", "tool_call_id": "x", "content": "SECRET"},
                     {"role": "assistant", "tool_calls": [call("z")]},
                     {"role": "tool", "tool_call_id": "z"},
                     {"role": "assistant", "reasoning_content": "SECRET", "content": "answer"}],
        "final_msg_index": 6,
        "review": {"version": "fixture", "opportunity": True, "condition_valid": True,
                   "choice_supported": True, "delivered": True, "mixed": False,
                   "source": "/messages/0", "action": "/messages/1/tool_calls/0",
                   "output": "/messages/6"},
        "ledger": {"version": "fixture", "basis": "replay", "source": "/messages/0",
                   "action": "/messages/1/tool_calls/0", "visible": True,
                   "target": [12, 15], "label_count": 3}}


class TestTrace(unittest.TestCase):
    def test_parallel(self):
        r = evaluate(sample())
        self.assertEqual(r["events"]["/messages/2"]["reply_to"], "/messages/1/tool_calls/1")
        self.assertEqual([i["relation"] for i in r["repeated_calls"]], ["same_batch", "after_reply"])
        self.assertNotIn("SECRET", json.dumps(r))
        self.assertTrue(r["personalization"]["local_candidate"])

    def test_ambiguity(self):
        row = sample()
        row["messages"][1]["tool_calls"][0]["id"] = "y"
        r = evaluate(row)
        self.assertNotIn("reply_to", r["events"]["/messages/2"])
        self.assertFalse(r["personalization"]["local_candidate"])
        self.assertEqual(r["repeated_calls"][-1]["relation"], "no_prior_reply_link")

    def test_unknowns(self):
        for patch in ({"choice_supported": False}, {"mixed": True}, {"mixed": None},
                      {"opportunity": False}, {"delivered": False}, {"source": "/messages/5"}):
            row = sample()
            row["review"].update(patch)
            self.assertFalse(evaluate(row)["personalization"]["local_candidate"])
        row = sample()
        del row["review"]
        self.assertEqual(evaluate(row)["personalization"]["process"]["status"], "not_evaluated")

    def test_terminal_choice(self):
        row = sample()
        for field in ("review", "ledger"):
            row[field]["action"] = "/messages/6"
        r = evaluate(row)["personalization"]
        self.assertEqual(r["process"]["status"], "unknown")
        self.assertEqual(r["delivery"]["status"], "pass")
        row["review"]["comparison"] = [1, 3]
        self.assertFalse(evaluate(row)["personalization"]["local_candidate"])
        row["ledger"]["comparison"] = [1, 3]
        self.assertTrue(evaluate(row)["personalization"]["local_candidate"])

    def test_historical_choice_without_search(self):
        row = sample()
        row["messages"] = [row["messages"][0], {"role": "assistant", "reasoning_content": "compare"},
                           row["messages"][-1]]
        row["final_msg_index"] = 2
        row["review"]["output"] = "/messages/2"
        for key in ("review", "ledger"):
            row[key]["action"] = "/messages/1"
        self.assertEqual(evaluate(row)["personalization"]["process"]["status"], "unknown")
        row["review"]["comparison"] = [0, 4]
        row["ledger"]["comparison"] = [1, 5]
        self.assertFalse(evaluate(row)["personalization"]["local_candidate"])
        row["ledger"]["comparison"] = [0, 4]
        self.assertTrue(evaluate(row)["personalization"]["local_candidate"])
        row["review"]["comparison"] = [0, 8]
        with self.assertRaisesRegex(ValueError, "invalid_comparison"):
            evaluate(row)

    def test_choice_and_delivery_can_disagree(self):
        row = sample()
        row["review"].update(delivered=False, mixed=True)
        result = evaluate(row)["personalization"]
        self.assertEqual(result["process"]["status"], "pass")
        self.assertEqual(result["delivery"]["status"], "fail")
        self.assertFalse(result["local_candidate"])
        row["review"]["comparison"] = [0, 1]
        with self.assertRaisesRegex(ValueError, "comparison_requires_decision"):
            evaluate(row)

    def test_supervision(self):
        for patch, expected in [({"visible": False}, "fail"), ({"label_count": 0}, "fail"),
                                ({"label_count": 1}, "unknown"), ({"action": "other"}, "unknown")]:
            row = sample()
            row["ledger"].update(patch)
            r = evaluate(row)["personalization"]
            self.assertEqual(r["process"]["status"], "pass")
            self.assertEqual(r["supervision"]["status"], expected)
            self.assertFalse(r["local_candidate"])

    def test_invalid(self):
        for field, patch in [("review", {"source": "/messages/10"}), ("ledger", {"label_count": 4}),
                             ("review", {"mixed": 0}), ("review", {"explicit_violation": True})]:
            row = sample()
            row[field].update(patch)
            with self.assertRaises(ValueError):
                evaluate(row)

    def test_file_contract(self):
        with tempfile.TemporaryDirectory() as tmp:
            src, dst = Path(tmp)/"in", Path(tmp)/"out"
            data = json.dumps(sample()) + "\n"
            src.write_text(data * 2)
            with self.assertRaisesRegex(ValueError, "duplicate_scope"):
                run(src, dst)
            self.assertFalse(dst.exists())
            src.write_text(data)
            self.assertEqual(run(src, dst)["local_candidates"], 1)
            with self.assertRaises(FileExistsError):
                run(src, src)
            self.assertEqual(src.read_text(), data)
            self.assertNotIn("SECRET", dst.read_text())


if __name__ == "__main__":
    unittest.main()
