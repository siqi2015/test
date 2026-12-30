"""Read-only, bounded pilot. Compare nominations and simulate confirmed swaps."""
import argparse
from collections import Counter, defaultdict, deque
import json
from pathlib import Path
import sys

from evaluate import VERSION, evaluate, identity, key, require, unique_fields

RECIPE = "same-group-1"
ACTIONS = ("keep", "prefer_candidate", "exclude_candidate")


def records(path):
    with path.open(encoding="utf8") as stream:
        for number, line in enumerate(stream, 1):
            try:
                yield json.loads(line, object_pairs_hook=unique_fields)
            except ValueError:
                raise ValueError(f"invalid_json_line_{number}") from None


def join_reviews(manifest, inputs, *, require_baseline):
    # The manifest is independent of coverage. Unreviewed rows retain their place.
    pool, ids, versions = {}, set(), {}
    for row in manifest:
        ref = identity(row)
        snapshot, view, split, sid = ref
        require(split in ("train", "train_candidate"), "outside_train")
        require(sid not in ids, "duplicate_sample")
        ids.add(sid)
        require(key(row.get("group")) and row.get("eligible") is True, "invalid_pool")
        require(row.get("previous", "keep") in ACTIONS, "invalid_previous")
        # Historical decisions are for comparison only. They never authorize a swap.
        require(row.get("withdraw_preference", False) is False or (
            row.get("withdraw_preference") is True and row.get("previous") == "prefer_candidate"
        ), "invalid_withdrawal")
        permit = row.get("approval")
        require(permit is None or permit == ("remove" if split == "train" else "add"),
                "invalid_approval")
        require(versions.setdefault("scope", ref[:2]) == ref[:2], "mixed_snapshot_or_view")
        pool[ref] = row
    baseline = [r for r in pool if r[2] == "train"]
    if require_baseline:
        require(baseline, "empty_baseline")
    results = {}
    for row in inputs:
        ref = identity(row)
        require(ref in pool and ref not in results, "unknown_or_duplicate_input")
        require(row.get("scene") == "space", "outside_pilot")
        for name in ("review", "ledger"):
            data = row.get(name)
            if data is not None:
                require(isinstance(data, dict) and key(data.get("version")), "invalid_version")
                version = (data["version"], data.get("basis") if name == "ledger" else None)
                require(versions.setdefault(name, version) == version, "mixed_version")
        evaluated = evaluate(row)
        results[ref] = {**evaluated["nomination"], "diagnostic": evaluated["diagnostic"]}

    return pool, baseline, results, versions


def replay(manifest, inputs, enabled=False):
    pool, baseline, results, versions = join_reviews(manifest, inputs, require_baseline=True)
    waiting = defaultdict(deque)
    detail, counts = [], Counter(dict.fromkeys((*ACTIONS, "recorded_withdrawals",
        "preference_conflicts", "prior_prefer_not_reproduced", "prior_prefer_unexplained"), 0))
    preview = Counter(dict.fromkeys((*ACTIONS, "not_evaluated", "prior_prefer_reproduced",
                                     "preference_conflicts"), 0))
    for ref, item in pool.items():
        result = results.get(ref, {"action": "keep", "reason": "not_evaluated"})
        action = result["action"]
        approved = item.get("approval")
        withdrawn = item.get("withdraw_preference", False)
        diagnostic = result.get("diagnostic")
        suggestion = diagnostic["action"] if diagnostic else "not_evaluated"
        preview[suggestion] += 1
        if suggestion == "prefer_candidate":
            preview["prior_prefer_reproduced"] += int(item.get("previous") == "prefer_candidate")
            preview["preference_conflicts"] += int(withdrawn)
        if withdrawn:
            counts["recorded_withdrawals"] += 1
            if action == "prefer_candidate":
                counts["preference_conflicts"] += 1
                require(not approved, "approval_with_preference_conflict")
        if approved:
            expected = "exclude_candidate" if approved == "remove" else "prefer_candidate"
            require(action == expected, "approval_without_matching_nomination")
            if approved == "add":
                waiting[item["group"]].append(ref)
        previous = item.get("previous")
        counts[action] += 1
        if previous == "prefer_candidate" and action != previous:
            counts["prior_prefer_not_reproduced"] += 1
            if not withdrawn:
                counts["prior_prefer_unexplained"] += 1
        detail.append({"sample_id": ref[3], "split": ref[2], "group": item["group"],
                       "previous": previous, "withdraw_preference": withdrawn,
                       "approval": approved, **result})

    selected, swaps, gaps = [], [], []
    for ref in baseline:
        target = ref
        group = pool[ref]["group"]
        if enabled and pool[ref].get("approval") == "remove":
            if waiting[group]:
                target = waiting[group].popleft()
                swaps.append({"out": ref[3], "in": target[3], "group": group})
            else:
                gaps.append(ref[3])
        selected.append(target[3])
    return {"recipe": RECIPE, "evaluator": VERSION, "enabled": enabled,
            "versions": versions, "baseline": [r[3] for r in baseline],
            "selected": selected, "swaps": swaps, "unfilled": gaps, "rows": detail,
            "diagnostic_stats": dict(preview),
            "stats": {**counts, "evaluated_rows": len(results), "pool": len(pool),
                      "replacements": len(swaps), "unfilled": len(gaps)}}


def run(manifest, inputs, output, enabled=False):
    report = replay(records(manifest), records(inputs), enabled)
    with output.open("x", encoding="utf8") as stream:
        json.dump(report, stream, indent=2)
    return report["stats"]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("manifest", "inputs", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--simulate", action="store_true")
    args = parser.parse_args()
    try:
        print(json.dumps(run(args.manifest, args.inputs, args.output, args.simulate)))
    except (ValueError, OSError, TypeError, RecursionError) as exc:
        sys.exit(str(exc) if type(exc) is ValueError else type(exc).__name__)
