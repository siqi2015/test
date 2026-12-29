from itertools import product
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from evaluate import evaluate, run
from test_evaluate import sample


def case(**fields):
    row = sample()
    row["scene"] = "space"
    row["review"].update(confirmed=True)
    row["review"].update(fields)
    return row


def violation(**fields):
    row = case(choice_supported=False, explicit_violation=True,
               hard_constraint=True, delivered=False)
    row["review"].update(fields)
    return row


def action(row):
    return evaluate(row)["nomination"]["action"]


class TestRules(unittest.TestCase):
    def test_two_rules(self):
        self.assertEqual(action(case()), "prefer_candidate")
        self.assertEqual(action(violation()), "exclude_candidate")
        for split in ("test", "val", "reserve", "unknown"):
            for row in (case(), violation()):
                row["scope"]["split"] = split
                self.assertEqual(action(row), "keep")
        row = case()
        row["scope"]["split"] = "train_candidate"
        self.assertEqual(action(row), "prefer_candidate")
        row["scene"] = "home"
        self.assertEqual(action(row), "keep")

    def test_protection(self):
        for row in (case(), violation()):
            for name, value in (("confirmed", None), ("mixed", True), ("mixed", None),
                                ("condition_valid", None), ("opportunity", False),
                                ("output", None)):
                with self.subTest(name=name):
                    self.assertEqual(action({**row, "review": {**row["review"], name: value}}), "keep")
            for name, value in (("visible", False), ("target", None), ("label_count", 1)):
                self.assertEqual(action({**row, "ledger": {**row["ledger"], name: value}}), "keep")
            del row["messages"][3]["tool_call_id"]
            self.assertEqual(action(row), "keep")

    def test_missing_text(self):
        for row in (case(), violation()):
            for index in (0, 6):
                msg = row["messages"][index]
                text = msg.pop("content")
                self.assertEqual(action(row), "keep")
                msg["content"] = text

    def test_negative_requires_all_evidence(self):
        flags = (True, False, None)
        for hard, delivered, confirmed, mixed in product(flags, repeat=4):
            row = violation(hard_constraint=hard, delivered=delivered,
                            confirmed=confirmed, mixed=mixed)
            expected = (hard, delivered, confirmed, mixed) == (True, False, True, False)
            self.assertEqual(action(row), "exclude_candidate" if expected else "keep")
        self.assertEqual(action(case(delivered=False)), "keep")

    def test_output_alone_never_proves_process(self):
        row = violation()
        for key in ("review", "ledger"):
            row[key].update(action="/messages/6", output_span=[1, 5])
        result = evaluate(row)
        self.assertEqual(result["personalization"]["process"]["status"], "unknown")
        self.assertEqual(action(row), "exclude_candidate")
        del row["ledger"]["output_span"]
        self.assertEqual(action(row), "keep")
        row["review"]["output_span"] = [0, 77]
        with self.assertRaises(ValueError):
            evaluate(row)

    def test_batch(self):
        with TemporaryDirectory() as tmp:
            src, dst = Path(tmp)/"input", Path(tmp)/"report"
            rows = [case(), violation(), violation(delivered=True), case(confirmed=None)]
            for i, row in enumerate(rows):
                row["scope"]["sample_id"] = str(i)
            raw = "".join(json.dumps(row)+"\n" for row in rows)
            src.write_text(raw)
            stats = run(src, dst)
            self.assertEqual([stats["nomination."+v] for v in
                              ("prefer_candidate", "exclude_candidate", "keep")], [1, 1, 2])
            self.assertEqual(src.read_text(), raw)
            self.assertNotIn("SECRET", dst.read_text())
