import csv
import os
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path

from page_text import Gap, extract
from prepare import batch, digest, encode, index_assets, loads, prepare, read_rows
from reconcile import PROMPT_SHA, frozen_scorer, reconcile

HERE = Path(__file__).resolve().parent
EX = HERE / "examples"


class InputTests(unittest.TestCase):
    def setUp(self):
        self.row = next(read_rows(EX/"tasks.jsonl"))[1]
        self.feed = self.row["output"]["cards"][1]["feedInfo"]
        self.assets = index_assets(EX/"assets.jsonl")
        self.record = next(iter(self.assets.values()))

    def run_case(self, **kw):
        q, audit = prepare(self.row, self.assets, EX, **kw)
        return q, audit, next(iter(audit["feeds"]), None)

    def test_static_mixed(self):
        self.row["output"]["cards"][0]["chips"][0]["clawAgentPrompt"] = "private"
        self.feed["iconUrl"] = "https://example.invalid/private?token=private"
        raw = deepcopy(self.row)
        q, audit, ev = self.run_case()
        self.assertEqual(raw, self.row)
        self.assertNotIn("private", encode(q))
        self.assertEqual(set(q), {"input", "output"})
        self.assertEqual([i["rank"] for i in audit["mapping"]], [1,2,3,4])
        self.assertEqual(ev["rank"], 3)
        self.assertEqual(audit["mapping"][-1]["path"], "cards[2].chips[0]")
        self.assertEqual(ev["prepared"], "detail")
        self.assertEqual(audit["delivery"], "unknown")
        body = q["output"]["cards"][1]["feedInfo"]["detailContent"]
        self.assertIn("款式：乙 | 价格（元）：180", body)
        self.assertIn("推荐理由", body)
        self.assertIn("示例商店价目表", body)
        self.assertNotIn("href", body)

    def test_no_guess(self):
        self.feed["detailContent"] = "unverified!"
        for field, replacement, reason in [
                ("binding","different","binding_unverified"),
                ("ref_sha256","bad","reference_mismatch"),
                ("sha256","bad","version_mismatch"),
                ("text_status","partial","unverified_completeness"),
                ("file","missing.html","missing_file"),
                ("file","../prepare.py","outside_assets")]:
            old = self.record[field]
            self.record[field] = replacement
            q, _, ev = self.run_case()
            self.assertEqual(ev["reason"],reason)
            self.assertEqual(ev["prepared"],"summary")
            self.assertNotIn("unverified!", encode(q))
            self.record[field] = old
        self.row["run_id"] = "another"
        self.assertEqual(self.run_case()[2]["reason"], "unverified_inline")
        self.feed["summary"] = ""
        self.assertEqual(self.run_case()[2]["prepared"], "empty")

    def test_inline_and_budget(self):
        self.feed["detailContent"] = "verified body " * 80
        self.record.update(source="inline", sha256=digest(self.feed["detailContent"]))
        _, audit, ev = self.run_case()
        self.assertEqual(ev["prepared"], "detail")
        q, _, ev = self.run_case(max_chars=audit["chars"]-1)
        self.assertEqual(ev["reason"], "budget_fallback")
        self.assertNotIn("detailContent", encode(q))
        with self.assertRaisesRegex(Gap, "base_over_budget"):
            self.run_case(max_chars=1)

    def test_scope_and_structure(self):
        self.row["output"].pop("greetingScope")
        with self.assertRaisesRegex(Gap, "unknown_greeting_scope"):
            self.run_case()
        self.assertEqual(self.run_case(scope="per_card")[1]["greeting_source"], "protocol")
        self.row["output"]["cards"].append({"cardType":"NEW"})
        with self.assertRaisesRegex(Gap, "unmapped_card"):
            self.run_case(scope="per_card")
        self.row["output"]["cards"] = []
        self.assertFalse(self.run_case(scope="global")[1]["mapping"])

    def test_manifest_and_batch(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            manifest = root/"assets.jsonl"
            manifest.write_text(encode(self.record)+"\n"+encode(self.record))
            self.assets = index_assets(manifest)
            self.assertEqual(self.run_case()[2]["reason"], "ambiguous_asset")
            rows = root/"tasks.jsonl"
            rows.write_text((EX/"tasks.jsonl").read_text()+encode(self.row)+'\n{\n{"a":1,"a":2}')
            result = batch(rows,manifest,root/"run")
            self.assertEqual((result["tasks"],result["ready"],result["blocked"]),(5,1,4))
            self.assertEqual(result["blocked_reasons"]["duplicate_task"],2)
            with self.assertRaises(FileExistsError):
                batch(rows,manifest,root/"run")

    def test_csv(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            p = root/"x.csv"
            with p.open("w",newline="") as f:
                w = csv.writer(f)
                w.writerow(["run_id","task_id","modelinput","modeloutput"])
                w.writerow(["run-a","mixed",encode({"content":encode(self.row["input"])}),
                            encode(self.row["output"])])
                w.writerow(["run-a","raw","unstructured",encode(self.row["output"])])
            result = batch(p,EX/"assets.jsonl",root/"out")
            self.assertEqual(result["detail"],1)
            self.assertEqual(result["blocked_reasons"],{"need_structured_input":1})

    def test_visual_and_scripts(self):
        html = '<body><div hidden>hide</div><p>show</p><figure><script>r.attachShadow();r.innerHTML="<div><div>price</div><div><div>A</div><div></div><div>20</div></div><div>end</div></div>";</script></figure>'
        with self.assertRaisesRegex(Gap,"visual_unverified"):
            extract(html)
        self.assertEqual(extract(html,"redundant"), "show")
        self.assertIn("A　20",extract(html,"verified_widget"))
        with self.assertRaisesRegex(Gap,"unverified_script"):
            extract('<script src="https://example.invalid/x"></script><p>Hi</p>')
        with self.assertRaisesRegex(Gap,"visual_unverified"):
            extract('<p>hello</p><canvas></canvas>')

    def test_reading_order(self):
        self.assertEqual(extract('<h2>List</h2><ol><li>a</li><li>b</li></ol>'
                                 '<a class="source-item">one</a><a class="source-item">two</a>'),
                         '## List\n1. a\n2. b\none\ntwo')
        with self.assertRaisesRegex(Gap,"missing_headers"):
            extract("<table><tr><td>no</td></tr></table>")

    def test_multiple_pages_and_retries(self):
        second = deepcopy(self.row["output"]["cards"][1])
        self.row["output"]["cards"].append(second)
        second["feedInfo"]["downLoadUrl"] = "https://example.invalid/other?signature=SECRET"
        second["feedInfo"]["detailContent"] = "other text"
        # Same index file, reversed entries. Card order and flattened rank differ.
        record = {**self.record, "source":"inline", "card_index":3,
                  "sha256":digest("other text"), "ref_sha256":digest(second["feedInfo"]["downLoadUrl"])}
        self.assets = {("run-a","mixed",3):record,**self.assets}
        q, audit, _ = self.run_case()
        self.assertNotIn("SECRET", encode(q))
        self.assertEqual([e["rank"] for e in audit["feeds"]],[3,5])
        self.assertEqual(q["output"]["cards"][3]["feedInfo"]["detailContent"],"other text")
        self.assertNotIn("other text",q["output"]["cards"][1]["feedInfo"]["detailContent"])
        second["feedInfo"]["downLoadUrl"] += "x"
        q, audit, _ = self.run_case()
        self.assertEqual([e["prepared"] for e in audit["feeds"]],["detail","summary"])

    def test_text_and_unsafe_input(self):
        with tempfile.TemporaryDirectory() as folder:
            page = Path(folder)/"article.txt"
            page.write_text("only text", encoding="utf8")
            self.record.update(source="text",file=page.name,sha256=digest(page.read_bytes()))
            q, _ = prepare(self.row, self.assets, page.parent)
            self.assertEqual(q["output"]["cards"][1]["feedInfo"]["detailContent"], "only text")
        self.row["input"]["memory"] = "https://example.invalid/a?access_token=PRIVATE"
        with self.assertRaisesRegex(Gap,"sensitive_request"):
            self.run_case()

    def test_refuse_other_code(self):
        with self.assertRaisesRegex(Gap,"score_version_mismatch"):
            frozen_scorer(HERE/"prepare.py")


def artificial_judge():
    def group(prefix, keys):
        return {prefix+str(i): {"reason":"synthetic","score":None if prefix=="X" else 4}
                for i in keys}
    items = []
    for rank in (1,2,3,4):
        cq = group("C",[1,2,3])
        if rank != 3:
            for c in cq.values():
                c["score"] = None
        cq.update(status="scored" if rank==3 else "not_applicable", status_reason="synthetic")
        items.append(dict(rank=rank,scores=group("D",range(1,7)),advanced=group("A",[1,2,3,5]),
                          greeting=group("G",[1,2,3]),content_quality=cq))
    return dict(items=items,decision=group("S",[1,2,3]),context_quality=group("X",[1,2,3]),
                context_analysis={},confidence="low",summary="synthetic",greeting=None)


@unittest.skipUnless(os.environ.get("RC2_SPEC"),"RC2_SPEC not supplied")
class OfflineScoring(unittest.TestCase):
    def test_replies(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            spec = Path(os.environ["RC2_SPEC"])
            batch(EX/"tasks.jsonl",EX/"assets.jsonl",root/"prepared")
            row = next(read_rows(root/"prepared"/"ledger.jsonl"))[1]
            fixture = dict(task_id="mixed",run_id="run-a",sent_sha256=row["request_sha256"],
                           prompt_sha256=PROMPT_SHA,judge=artificial_judge(),attempt=2)
            first = deepcopy(fixture)
            first["attempt"] = 1
            first["judge"]["items"][2]["rank"] = 4
            replies = root/"replies.jsonl"
            replies.write_text(encode(fixture)+"\n"+encode(first))
            result = reconcile(root/"prepared",replies,spec,root/"scored")
            self.assertEqual(result["scored"],1)
            self.assertEqual(result["unscored"],1)
            self.assertEqual(result["delivery_ready_feeds"],{"detail":1,"unknown":1})
            record = next(read_rows(root/"scored"/"results.jsonl"))[1]
            self.assertEqual(record["scores"]["content_score"],100)
            self.assertEqual(record["attempts"][1],{"attempt":2,"selected":True})
            self.assertIn("error",record["attempts"][0])
            fixture["sent_sha256"] = "different"
            replies.write_text(encode(fixture))
            bad = reconcile(root/"prepared",replies,spec,root/"bad")
            self.assertEqual(bad["scored"],0)
            self.assertEqual(bad["errors"]["delivery_unconfirmed"],1)


if __name__ == "__main__":
    unittest.main()
