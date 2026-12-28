import os
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

import pilot
import upgrade
from adapter import PROMPT_SHA, SCORE_SHA, check_reply, prepare_candidate
from prepare import digest, encode, index_assets, loads, read_rows
from test_candidate import EX, POLICY, card, reply

RC2_SPEC = os.getenv("RC2_SPEC")


def task(cards):
    return dict(run_id="r", task_id="t", input={"timestamp":"2026-01-01T08:00:00+08:00"},
                output={"cards":cards})


class Upgrade(unittest.TestCase):
    def test_wrong_or_modified_source(self):
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            src = root / "source"
            src.mkdir()
            for item in ["main-prompt.md", "score.py"]:
                (src/item).write_text("raise SystemExit(1)")
            with self.assertRaisesRegex(ValueError, "source mismatch"):
                upgrade.build(src, root/"kit")
            self.assertFalse((root/"kit").exists())
            with self.assertRaisesRegex(ValueError, "section missing"):
                upgrade.build(src/"main-prompt.md", root/"kit")

    def test_output_location(self):
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            with self.assertRaises(FileExistsError):
                upgrade.private_directory(root)
            (root/".git").mkdir()
            with self.assertRaisesRegex(ValueError, "version control"):
                upgrade.private_directory(root/"generated")

    @unittest.skipUnless(RC2_SPEC, "need RC2_SPEC")
    def test_runtime_rebuild(self):
        source = Path(RC2_SPEC)
        if source.suffix.lower() == ".py":
            if not (source.parent/"main-prompt.md").is_file():
                self.skipTest("need matching RC2 main-prompt.md")
            source = source.parent
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            dst = root/"kit"
            upgrade.build(source, dst)
            for filename, expected in [("main-prompt.md", PROMPT_SHA), ("score.py", SCORE_SHA)]:
                self.assertEqual(digest((dst/filename).read_bytes()), expected)
            with self.assertRaises(FileExistsError):
                upgrade.build(source, dst)


class Pilot(unittest.TestCase):
    def setUp(self):
        self.row = next(read_rows(EX/"tasks.jsonl"))[1]
        self.row["output"].pop("greetingScope")
        for item in self.row["output"]["cards"]:
            item["pageType"] = "home"
        self.assets = index_assets(EX/"assets.jsonl")
        self.policy = deepcopy(POLICY)
        self.policy["rules"].append(["home", "DEMO", "required", "action"])
        _, audit = prepare_candidate(self.row, self.assets, EX, self.policy,
                                     scope="per_card", protocol_version="demo")
        detail = audit["feeds"][0]
        self.review = dict(run_id=self.row["run_id"], task_id=self.row["task_id"],
                           card_index=1, sha256=detail["asset_sha256"],
                           ref_sha256=detail["ref_sha256"], detail_sha256=detail["detail_sha256"],
                           source_record="synthetic-source", structure_record="synthetic-table")

    def pair(self, reviews):
        return pilot.prepare_case("feed", self.row, self.assets, EX, self.policy,
                                  protocol="demo", target=1, assume=True, approvals=reviews)

    def test_pair(self):
        before = deepcopy(self.assets)
        pair = self.pair([self.review])
        self.assertEqual(before, self.assets)
        a,b = pair["A"][1],pair["B"][1]
        self.assertTrue(a["diagnostic_only"] and b["diagnostic_only"])
        self.assertEqual(a["comparison"], b["comparison"])
        self.assertEqual(a["feeds"][0]["prepared"], "summary")
        self.assertTrue(a["pilot"]["removed_for_control"])
        self.assertEqual(b["feeds"][0]["prepared"], "detail")
        self.assertEqual(b["feeds"][0]["rank"], 3)

    def test_no_self_attestation(self):
        for field in self.review:
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.pair([dict(self.review, **{field:""})])
        for invalid in [[], [self.review]*2]:
            with self.assertRaises(ValueError):
                self.pair(invalid)
        self.row["output"]["cards"][1]["feedInfo"]["summary"] = ""
        with self.assertRaises(ValueError):
            self.pair([self.review])

    def test_selection(self):
        for kind, cards in [("entry",[card()]), ("mixed",[card(n=2), card("detail")])]:
            row = task(cards)
            with self.assertRaisesRegex(ValueError, "unknown_greeting_scope"):
                pilot.prepare_case(kind, row, {}, EX, POLICY, protocol="demo")
            only = pilot.prepare_case(kind, row, {}, EX, POLICY, protocol="demo", assume=True)
            self.assertEqual(only[kind][1]["c_items"], 0)
        with self.assertRaisesRegex(ValueError,"cross_page"):
            pilot.prepare_case("mixed", task([card(),card("detail")]), {}, EX, POLICY,
                               protocol="demo", assume=True)

    def test_cli(self):
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            for path, data in [("row",self.row), ("policy",self.policy), ("reviews",[self.review])]:
                (root/path).write_text(encode(data), encoding="utf8")
            argv = ["pilot.py", "feed", "--run", self.row["run_id"], "--task", self.row["task_id"],
                    "--tasks",root/"row","--root",EX,"--assets",EX/"assets.jsonl","--target","1",
                    "--policy",root/"policy","--protocol","demo","--assume-per-card",
                    "--reviews",root/"reviews","--out",root/"out"]
            with patch("sys.argv",list(map(str,argv))), patch("builtins.print"):
                pilot.main()
            self.assertEqual(len(list((root/"out").iterdir())),4)
            for label in ["A","B"]:
                audit=loads((root/"out"/(label+".audit.json")).read_text(encoding="utf8"))
                self.assertEqual(audit["request_sha256"],
                                 digest((root/"out"/(label+".request.json")).read_bytes()))

    @unittest.skipUnless(os.getenv("RC3_SPEC"), "need RC3 scorer")
    def test_all_arms_with_simulated_replies(self):
        bundle = self.pair([self.review])
        for kind, cards in [("entry",[card()]), ("mixed",[card(n=2),card("detail")])]:
            bundle.update(pilot.prepare_case(kind, task(cards), {}, EX, POLICY,
                                             protocol="demo", assume=True))
        for name, (request, audit) in bundle.items():
            simulated = reply(request)
            simulated.update(run_id=audit["run_id"], task_id=audit["task_id"])
            result = check_reply(request, audit, simulated, os.environ["RC3_SPEC"], diagnostic=True)
            self.assertTrue(result["diagnostic_only"])
            self.assertEqual(result["scores"]["content_score"] is None, name in ("entry","mixed"))
        with self.assertRaisesRegex(ValueError, "request_changed"):
            swapped = reply(bundle["A"][0])
            swapped.update(run_id=self.row["run_id"], task_id=self.row["task_id"])
            check_reply(*bundle["B"], swapped, os.environ["RC3_SPEC"], diagnostic=True)
