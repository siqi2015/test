import json
import unittest
from pathlib import Path

import delivery as d


class DeliveryTests(unittest.TestCase):
    def states(self, kind, **fields):
        row = d.check_task({"id": "t", "targets": [{"path":"p","kind":kind, **fields}]})
        return {x["check"]:x["state"] for x in row["checks"]}

    def test_sample(self):
        rows = d.run(json.loads(Path(__file__).with_name("examples.json").read_text(encoding="utf8")))
        self.assertEqual(rows["tasks"], 3)
        self.assertEqual(rows["summary"]["E3"]["pass"], 1)
        self.assertEqual(rows["summary"]["E2"]["fail"], 1)
        self.assertEqual(rows["summary"]["H1"]["applicability_unknown"], 1)
        self.assertEqual(rows["summary"]["H1"]["fail_rate"], 1)
        self.assertEqual(rows["summary"]["H1"]["coverage"], 1)
        self.assertEqual(rows["summary"]["H2"]["coverage"], .5)
        self.assertEqual(rows["summary"]["L2"]["not_evaluated"], 1)
        self.assertEqual(rows["rows"][1]["requests"][0]["check"], "L2")
        self.assertIsNone(rows["summary"]["W2"]["fail_rate"])

    def test_format(self):
        for s in ('text {}','{} tail','[]','{"x":1,"x":2}','{"x":NaN}','NO_REPLY','```{}\n```'):
            self.assertEqual(d.format_state(s), "fail")
        self.assertEqual(d.format_state(' {"cards":[]} '), "pass")
        self.assertEqual(d.format_state(None), "unknown")

    def test_page(self):
        for match in ["different", "absent", None]:
            self.assertEqual(self.states("html", ref="r", match=match, text_mode="complete",
                                         detail="其他页面")["H2"], "unknown")
        self.assertEqual(self.states("html", ref="r", match="same", text_mode="verified_empty")["H2"], "fail")
        self.assertEqual(self.states("html", ref="r", match="same", text_mode="partial")["H2"], "unknown")
        self.assertEqual(self.states("html", source_complete=True)["H0"], "fail")
        self.assertEqual(self.states("html")["H0"], "unknown")

    def test_static_source(self):
        def check(source, match="same"):
            return self.states("html", ref="page", match=match, html_source=source,
                               ban_network_src=True, html_complete=True)["H1"]
        self.assertEqual(check('<a href="https://example.org">来源</a>'), "pass")
        self.assertEqual(check('<img src="//example.org/i">'), "fail")
        self.assertEqual(check('<script src="https://example.org/s"></script>'), "fail")
        self.assertEqual(check('<img src="../i">'), "unknown")
        self.assertEqual(check('<img src="//example.org/i">', 'different'), "unknown")
        self.assertEqual(self.states("html", ban_network_src=False)["H1"], "not_applicable")

    def test_skill(self):
        self.assertEqual(self.states("handoff", skills=["X"], allowed=["Y"])["E3"], "fail")
        self.assertEqual(self.states("handoff", skills=["X"])["E3"], "unknown")
        self.assertEqual(self.states("handoff", source_complete=True)["E1"], "fail")
        self.assertEqual(self.states("handoff", require_skill=False)["E3"], "not_applicable")

    def test_delivery(self):
        self.assertEqual(self.states("app", receipt="success")["W2"], "unknown")
        self.assertEqual(self.states("app", receipt="failure")["W1"], "fail")
        self.assertEqual(self.states("app", receipt="unmatched")["W1"], "unknown")
        self.assertEqual(self.states("external", ref="r", match="different")["L1"], "fail")
        self.assertEqual(self.states("external", ref="r")["L1"], "unknown")

    def test_pairing(self):
        answer = dict(task="t", path="p", check="W2", reason="对应", state="pass")
        data = dict(receipt="success", evidence="行程表", promise="行程表", review=answer)
        self.assertEqual(self.states("app", **data)["W2"], "pass")
        answer["path"] = "other"
        with self.assertRaises(ValueError):
            self.states("app", **data)
        with self.assertRaises(ValueError):
            d.run([dict(id="a", targets=[])]*2)

    def test_no_obligation(self):
        self.assertEqual(set(d.run([dict(id="s", targets=[])])["summary"]), {"F1"})
        self.assertEqual(self.states("unresolved")["route"], "unknown")


if __name__ == "__main__":
    unittest.main()
