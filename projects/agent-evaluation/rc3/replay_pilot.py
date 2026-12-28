"""Read-only integration check for saved RC3 pilot requests. No real responses."""
import argparse
from copy import deepcopy
from pathlib import Path

from adapter import PROMPT_SHA, check_reply
from pilot import review_details
from prepare import digest, key, loads
from rules import check, compare_counts
from test_candidate import group, reply as synthetic_reply


def read_case(root, arm):
    folder = root / ("feed-pair" if arm in ("A", "B") else arm)
    request, audit = (loads((folder / f"{arm}.{kind}.json").read_text(encoding="utf-8-sig"))
                      for kind in ("request", "audit"))
    check(audit["pilot"]["arm"] == arm, "arm_mismatch")
    check(audit["comparison"] == compare_counts(request["output"]), "comparison_mismatch")
    if audit["greeting_source"] == "assumption":
        check(audit["diagnostic_only"] is True, "unmarked_assumption")
    return request, audit


def check_pair(a, b):
    baseline, left = a
    full, right = b
    target = right["pilot"]["target"]
    check(key(left) == key(right) and left["policy_sha256"] == right["policy_sha256"]
          and left["mapping"] == right["mapping"]
          and left["pilot"]["target"] == target and left["pilot"]["removed_for_control"],
          "pair_identity")
    copy = deepcopy(full)
    cards = copy["output"]["cards"]
    check(type(target) is int and 0 <= target < len(cards), "target_index")
    detail = cards[target]["feedInfo"].pop("detailContent")
    check(copy == baseline and detail.strip(), "pair_difference")
    for audit, mode in ((left, "summary"), (right, "detail")):
        review_details(audit, audit["pilot"]["reviews"])
        entries = [ev for ev in audit["feeds"] if ev["card_index"] == target]
        check(len(entries) == 1 and entries[0]["prepared"] == mode, "target_coverage")
        if mode == "detail":
            check(digest(detail) == entries[0]["detail_sha256"], "target_text_changed")


def simulate(runtime, root):
    # This tests contract handling only. No files or delivery receipts are created.
    check(digest((runtime / "main-prompt.md").read_bytes()) == PROMPT_SHA, "wrong_prompt")
    cases = {arm: read_case(root, arm) for arm in ("A", "B", "entry", "mixed")}
    check_pair(cases["A"], cases["B"])
    for arm, (request, audit) in cases.items():
        fake = synthetic_reply(request)
        fake.update(run_id=audit["run_id"], task_id=audit["task_id"])
        if "extraInfo" in request["input"]:
            fake["judge"]["context_quality"] = group("X")
        result = check_reply(request, audit, fake, runtime / "score.py", diagnostic=True)
        check(result["diagnostic_only"], "simulation_only")
        if arm in ("entry", "mixed"):
            check(audit["c_items"] == 0 and result["scores"]["content_score"] is None,
                  "unexpected_content")
    return "SIMULATION ONLY: A, B, entry, mixed passed. No model calls or real scores."


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runtime", type=Path)
    parser.add_argument("root", type=Path)
    args = parser.parse_args()
    try:
        print(simulate(args.runtime, args.root))
    except (OSError, ValueError, KeyError, TypeError, IndexError, AttributeError) as exc:
        parser.error(str(exc) if type(exc) is ValueError else type(exc).__name__)
