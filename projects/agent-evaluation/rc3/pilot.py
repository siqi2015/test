"""Prepare one RC3 pilot case, offline. Never send a request or fabricate a reply."""
import argparse
from copy import deepcopy
from pathlib import Path

from adapter import prepare_candidate
from prepare import Gap, encode, index_assets, key, loads, obj, read_rows
from rules import check
from upgrade import private_directory


def review_details(audit, approvals):
    """Check offline review references against the actual extracted bytes."""
    details = [ev for ev in audit["feeds"] if ev["prepared"] == "detail"]
    check(len(details) == len(approvals), "need_one_review_per_detail")
    for ev in details:
        matches = [x for x in approvals if key(x) == key(audit)
                   and type(x["card_index"]) is int and x["card_index"] == ev["card_index"]]
        check(len(matches) == 1, "ambiguous_review")
        review = matches[0]
        for name in ("source_record", "structure_record"):
            check(isinstance(review.get(name), str) and review[name].strip(), "need_" + name)
        for field in ("ref_sha256", "detail_sha256"):
            check(review.get(field) == ev[field], "review_mismatch:" + field)
        check(review.get("sha256") == ev["asset_sha256"], "review_mismatch:sha256")


def prepare_case(kind, row, assets, root, policy, *, protocol, target=None,
                 approvals=(), assume=False, scope_evidence=None):
    check(kind in ("feed", "entry", "mixed"), "invalid_case")
    check(not (assume and scope_evidence), "conflicting_scope")
    source = obj(row.get("output", row.get("modeloutput")), "bad_output")
    check(not assume or not source.get("greetingScope"), "already_declared")
    options = dict(protocol_version=protocol, scope="per_card" if assume or scope_evidence else None,
                   scope_evidence=scope_evidence)
    full, audit = prepare_candidate(row, assets, root, policy, **options)
    output = full["output"]
    check(output["greetingScope"] == "per_card", "pilot_requires_card_scope")
    cards = output["cards"]
    pages = {c.get("pageType") for c in cards}
    if kind == "feed":
        check(type(target) is int and 0 <= target < len(cards), "invalid_target")
        check(pages == {"home"} and cards[target]["cardType"] == "FEED_CARD", "not_home_feed")
        check(any(ev["card_index"] == target and ev["prepared"] == "detail"
                  for ev in audit["feeds"]), "target_detail_unavailable")
        review_details(audit, approvals)
        # Exclude only the verified target in A. All other materials stay fixed.
        reduced = dict(assets)
        del reduced[(*key(row), target)]
        baseline, base_audit = prepare_candidate(row, reduced, root, policy, **options)
        check(any(ev["card_index"] == target and ev["prepared"] == "summary"
                  for ev in base_audit["feeds"]), "no_summary_control")
        restored = deepcopy(full)
        del restored["output"]["cards"][target]["feedInfo"]["detailContent"]
        check(restored == baseline and audit["mapping"] == base_audit["mapping"],
              "unexpected_pair_difference")
        audit["pilot"] = {"arm": "B", "target": target, "reviews": list(approvals)}
        base_audit["pilot"] = {"arm": "A", "target": target, "removed_for_control": True,
                               "reviews": [x for x in approvals if x["card_index"] != target]}
        return {"A": (baseline, base_audit), "B": (full, audit)}

    check(target is None and not approvals, "unexpected_target")
    check(bool(cards) and not audit["feeds"] and audit["c_items"] == 0, "not_entry_only")
    if kind == "entry":
        check(pages == {"home"}, "not_home_entry")
    else:
        check(pages == {"home", "detail"}, "not_mixed")
        # Link obligations to original cards. The same card type must have both
        # a shared home greeting and a detail-page exemption in this fixture.
        plan = output["applicability"]["items"]
        offset = 0
        shared, exempt = set(), set()
        for card in cards:
            size = len(card["chips"])
            states = {r["g"] for r in plan[offset:offset+size]}
            if card["pageType"] == "home" and size > 1 and states == {"required"}:
                shared.add(card["cardType"])
            if card["pageType"] == "detail" and states == {"exempt"}:
                exempt.add(card["cardType"])
            offset += size
        check(bool(shared & exempt), "need_cross_page_reuse")
    audit["pilot"] = {"arm": kind}
    return {kind: (full, audit)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kind", choices=("feed", "entry", "mixed"))
    for name in ("tasks", "policy", "out"):
        parser.add_argument("--" + name, type=Path, required=True)
    for name in ("run", "task", "protocol"):
        parser.add_argument("--" + name, required=True)
    parser.add_argument("--assets", type=Path)
    parser.add_argument("--root", type=Path)
    parser.add_argument("--reviews", type=Path)
    parser.add_argument("--target", type=int)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--assume-per-card", action="store_true")
    group.add_argument("--scope-evidence")
    args = parser.parse_args()
    try:
        rows = []
        for _, row in read_rows(args.tasks):
            check(row is not None, "invalid_task_row")
            if key(row) == (args.run, args.task):
                rows.append(row)
        check(len(rows) == 1, "need_one_run_task")
        if args.kind == "feed":
            check(args.assets and args.root and args.reviews, "need_assets_root_reviews")
        bundle = prepare_case(
            args.kind, rows[0], index_assets(args.assets),
            (args.root or args.tasks.parent).resolve(),
            loads(args.policy.read_text(encoding="utf-8-sig")), protocol=args.protocol,
            target=args.target, assume=args.assume_per_card, scope_evidence=args.scope_evidence,
            approvals=loads(args.reviews.read_text(encoding="utf-8-sig")) if args.reviews else [])
        private_directory(args.out)
        for label, (request, audit) in bundle.items():
            for what, data in [("request", request), ("audit", audit)]:
                (args.out / f"{label}.{what}.json").write_bytes(encode(data).encode("utf-8"))
            print(label, "diagnostic" if audit["diagnostic_only"] else "prepared",
                  "G", audit["g_items"], "C", audit["c_items"])
    except (ValueError, OSError, KeyError, TypeError, AttributeError) as exc:
        parser.error(str(exc) if type(exc) is ValueError or isinstance(exc, Gap)
                     else type(exc).__name__)


if __name__ == "__main__":
    main()
