"""Local handoff checks. Use only synthetic inputs or an explicitly supplied source."""
import os
from pathlib import Path
import tempfile
import unittest

import from_v11
import pilot
import replay_pilot
import test_pilot
from adapter import PROMPT_SHA, SCORE_SHA
from prepare import digest, encode
from test_candidate import EX, POLICY, card

BASE = os.getenv("V11_SPEC")


class Handoff(unittest.TestCase):
    def test_reject_wrong_reference(self):
        with self.assertRaises(ValueError):
            from_v11.rc2_files("not a V11 document")
        with self.assertRaisesRegex(ValueError, "V11 scorer"):
            from_v11.rc2_files("# 第一部分 ·\n# example\n---\n# 第二部分 ·\n"
                               "```python\nraise SystemExit(1)\n```\n")

    @unittest.skipUnless(BASE, "need V11_SPEC")
    def test_upgrade_and_saved_replay(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            source = Path(BASE)
            previous = source.read_bytes()
            from_v11.build(source, root/"runtime")
            self.assertEqual(source.read_bytes(), previous)
            rc3 = root/"runtime"/"rc3"
            self.assertEqual(digest((rc3/"main-prompt.md").read_bytes()), PROMPT_SHA)
            self.assertEqual(digest((rc3/"score.py").read_bytes()), SCORE_SHA)
            with self.assertRaises(FileExistsError):
                from_v11.build(source, root/"runtime")
            # Create four local request copies including the optional X block.
            feed = test_pilot.Pilot()
            feed.setUp()
            feed.row["input"]["extraInfo"] = "synthetic"
            cases = feed.pair([feed.review])
            for kind, cards in [("entry", [card()]), ("mixed", [card(n=2), card("detail")])]:
                cases.update(pilot.prepare_case(kind, test_pilot.task(cards), {}, EX, POLICY,
                                                protocol="demo", assume=True))
            for arm, pair in cases.items():
                folder = root / ("feed-pair" if arm in ("A", "B") else arm)
                folder.mkdir(exist_ok=True)
                for name, value in zip(("request", "audit"), pair):
                    (folder/f"{arm}.{name}.json").write_bytes(encode(value).encode())
            self.assertIn("SIMULATION ONLY", replay_pilot.simulate(rc3, root))
            cases["B"][0]["input"]["extraInfo"] = "changed"
            with self.assertRaisesRegex(ValueError, "pair_difference"):
                replay_pilot.check_pair(cases["A"], cases["B"])
            cases["B"][0]["input"]["extraInfo"] = "synthetic"
            cases["B"][1]["pilot"]["reviews"][0]["detail_sha256"] = "wrong"
            with self.assertRaisesRegex(ValueError, "review_mismatch"):
                replay_pilot.check_pair(cases["A"], cases["B"])
            # A change in the source prompt must not produce partial runtime files.
            import re
            text=source.read_text(encoding="utf-8-sig")
            altered=re.sub(r"(# 第一部分 ·[^\n]*\n\s*# [^\n]*)",r"\1 changed",text,count=1)
            (root/"edited.md").write_text(altered, encoding="utf-8")
            with self.assertRaises(ValueError):
                from_v11.build(root/"edited.md", root/"wrong")
            self.assertFalse((root/"wrong").exists())
