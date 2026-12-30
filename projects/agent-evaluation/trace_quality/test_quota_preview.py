from copy import deepcopy
import json
import unittest

from quota_preview import compare, freeze
from test_rules import case, violation


def fixture():
    pool, rows = [], []
    for name, group, row in [
        ("a", "short", case(choice_supported=False)),
        ("b", "long", case(choice_supported=False)),
        ("c", "short", case(choice_supported=False)),
        ("d", "short", case()),
        ("e", "short", case()),
    ]:
        row["scope"].update(sample_id=name, split="train_candidate")
        pool.append(dict(scope=row["scope"].copy(), eligible=True, comparable=True,
                         group=group, supervised_tokens=10+len(rows)))
        rows.append(row)
    return pool, rows


class QuotaTests(unittest.TestCase):
    def setUp(self):
        self.pool, self.rows = fixture()

    def plan(self):
        return freeze(self.pool, reversed(self.rows), pool_version="fixture")

    def test_order_and_counters(self):
        before = deepcopy((self.pool, self.rows))
        plan = self.plan()
        self.assertNotIn("SECRET", json.dumps(plan))
        self.assertEqual(before, (self.pool, self.rows))
        x = compare(plan, dict(short=2, long=1))
        self.assertEqual(x["baseline"], ["a", "b", "c"])
        self.assertEqual(x["selected"], ["b", "d", "e"])
        self.assertEqual(x["added"], ["d", "e"])
        self.assertEqual(x["displaced"], ["a", "c"])
        self.assertEqual((x["baseline_tokens"], x["selected_tokens"]), (33, 38))
        self.assertEqual(compare(plan, dict(short=4, long=1))["added"], [])

    def test_fixed_and_stable_ties(self):
        self.rows[0]["review"]["confirmed"] = False
        x = compare(self.plan(), dict(short=2, long=1))
        self.assertEqual(x["selected"], ["a", "b", "d"])
        self.assertEqual(x["groups"]["short"]["waiting_preferred"], 1)
        self.rows[-1]["review"]["mixed"] = True
        self.rows[0]["review"]["confirmed"] = True
        self.assertEqual(compare(self.plan(), dict(short=2, long=1))["displaced"], ["c"])

    def test_no_cross_group_or_fabricated_tokens(self):
        self.pool[1].pop("supervised_tokens")
        x = compare(self.plan(), dict(short=0, long=2, empty=1))
        self.assertEqual(x["selected"], ["b"])
        self.assertEqual(x["groups"]["long"]["shortfall"], 1)
        self.assertEqual(x["groups"]["empty"]["shortfall"], 1)
        self.assertIsNone(x["selected_tokens"])

    def test_review_boundaries(self):
        for row in (case(mixed=True), case(confirmed=False), case(choice_supported=None),
                    case(input_conflict=True), violation()):
            row["scope"] = self.pool[0]["scope"]
            self.rows[0] = row
            self.assertEqual(self.plan()["rows"][0]["role"], "fixed")
        self.rows.pop(0)
        self.pool[3].pop("comparable")
        self.pool[4].update(previous="prefer_candidate", withdraw_preference=True)
        self.assertEqual(compare(self.plan(), dict(short=2, long=1))["added"], [])

    def test_invalid_inputs(self):
        for q in (dict(short=1), dict(short=True, long=1), dict(short=-1, long=0)):
            with self.assertRaises(ValueError):
                compare(self.plan(), q)
        for change in (dict(eligible=False), dict(approval="add"), dict(supervised_tokens=-1),
                       dict(scope=dict(self.pool[0]["scope"], split="test"))):
            with self.assertRaises(ValueError):
                freeze([dict(self.pool[0], **change)], [], pool_version="fixture")

    def test_one_group_all_role_orders_and_quotas(self):
        from itertools import product
        for roles in product(("preferred", "ordinary", "fixed"), repeat=5):
            frozen = dict(rows=[dict(sample_id=str(i), group="g", role=r, supervised_tokens=None)
                                for i, r in enumerate(roles)],
                          pool_version="demo", versions={}, evaluator="demo")
            previous = set()
            for size in range(7):
                x = compare(frozen, {"g": size})
                self.assertEqual(len(x["selected"]), min(size, 5))
                self.assertTrue(previous <= set(x["selected"]))
                self.assertTrue(all(roles[int(i)] == "preferred" for i in x["added"]))
                self.assertTrue(all(roles[int(i)] == "ordinary" for i in x["displaced"]))
                self.assertEqual(len(x["added"]), min(roles[:size].count("ordinary"),
                                                      roles[size:].count("preferred")))
                previous = set(x["selected"])
