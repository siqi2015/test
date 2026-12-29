import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from replay import replay, run
from test_rules import case, violation


def fixture():
    pool, inputs = [], []
    for sid, split, record, group, approval in [
        ("a", "train", case(mixed=True), "short", None),
        ("b", "train", violation(), "short", "remove"),
        ("c", "train", violation(), "short", "remove"),
        ("d", "train_candidate", case(), "long", "add"),
        ("e", "train_candidate", case(), "short", "add"),
    ]:
        record["scope"].update(sample_id=sid, split=split)
        inputs.append(record)
        pool.append(dict(scope=record["scope"].copy(), eligible=True, group=group,
                         approval=approval, previous="prefer_candidate" if sid == "a" else "keep"))
    return pool, inputs


class ReplayTests(unittest.TestCase):
    def test_order_group_and_rollback(self):
        pool, rows = fixture()
        trial = replay(pool, reversed(rows), True)
        self.assertEqual(trial["selected"], ["a", "e", "c"])
        self.assertEqual(trial["unfilled"], ["c"])
        self.assertEqual(trial["stats"]["prior_prefer_not_reproduced"], 1)
        self.assertEqual(replay(pool, rows)["selected"], ["a", "b", "c"])
        self.assertNotIn("SECRET", json.dumps(trial))

    def test_unconfirmed_no_swap(self):
        pool, rows = fixture()
        for item in pool:
            item.pop("approval")
        self.assertEqual(replay(pool, rows, True)["swaps"], [])
        self.assertEqual(replay(pool, [], True)["selected"], ["a", "b", "c"])
        rows[0].pop("ledger")
        self.assertEqual(replay(pool, rows)["rows"][0]["action"], "keep")

    def test_withdrawal_is_independent_of_coverage(self):
        pool, rows = fixture()
        pool[0]["withdraw_preference"] = True
        pool[1]["previous"] = "prefer_candidate"
        for item in pool:
            item.pop("approval")
        result = replay(pool, [], True)
        self.assertEqual(result["stats"]["recorded_withdrawals"], 1)
        self.assertEqual(result["stats"]["prior_prefer_unexplained"], 1)
        self.assertEqual(result["swaps"], [])

    def test_no_swap_when_prior_review_disagrees(self):
        pool, rows = fixture()
        pool[-1].update(previous="prefer_candidate", withdraw_preference=True)
        with self.assertRaisesRegex(ValueError, "preference_conflict"):
            replay(pool, rows, True)

    def test_unverified_approval(self):
        for field in ("ledger", "review"):
            pool, rows = fixture()
            rows[1].pop(field)
            with self.assertRaisesRegex(ValueError, "approval_without"):
                replay(pool, rows, True)

    def test_isolation(self):
        for changes in ({"split": "test"}, {"sample_id": "a"}, {"view": "other"},
                        {"snapshot": "other"}):
            pool, rows = fixture()
            pool[-1]["scope"].update(changes)
            with self.assertRaises(ValueError):
                replay(pool, [], True)
        pool, rows = fixture()
        with self.assertRaises(ValueError):
            replay(pool, rows + rows[:1])
        rows[0]["ledger"]["version"] = "another"
        with self.assertRaisesRegex(ValueError, "mixed_version"):
            replay(pool, rows)

    def test_file_interface(self):
        pool, rows = fixture()
        with TemporaryDirectory() as folder:
            m, i, o = [Path(folder) / name for name in ("manifest", "input", "report")]
            for path, data in ((m, pool), (i, rows)):
                path.write_text("".join(json.dumps(row) + "\n" for row in data))
            self.assertEqual(run(m, i, o, True)["replacements"], 1)
            with self.assertRaises(FileExistsError):
                run(m, i, o)
            self.assertEqual(json.loads(o.read_text())["selected"], ["a", "e", "c"])
