"""Read-only quota comparison on one upstream-ordered, eligible, deduplicated pool."""
from collections import defaultdict

from evaluate import VERSION, identity, key, require
from replay import join_reviews

RECIPE = "within-quota-1"


def freeze(manifest, inputs, *, pool_version):
    """Resolve nomination once. No shadow results, raw evidence or approvals in the output."""
    require(key(pool_version), "missing_pool_version")
    inputs = list(inputs)
    pool, _, results, versions = join_reviews(manifest, inputs, require_baseline=False)
    require(pool, "empty_pool")
    # An explicit ordinary control must have a resolved choice, not a missing judgement.
    ordinary = {identity(r) for r in inputs if (r.get("review") or {}).get("choice_supported") is False
                and (r.get("review") or {}).get("delivered") is True}
    rows = []
    for ref, item in pool.items():
        require(item.get("approval") is None, "swap_approval_not_applicable")
        comparable = item.get("comparable", False)
        require(type(comparable) is bool, "invalid_comparability")
        tokens = item.get("supervised_tokens")
        require(tokens is None or type(tokens) is int and tokens > 0, "invalid_tokens")
        result = results.get(ref, {})
        role = "fixed"
        if comparable and not item.get("withdraw_preference"):
            if result.get("action") == "prefer_candidate":
                role = "preferred"
            elif result.get("reason") == "insufficient_evidence" and ref in ordinary:
                role = "ordinary"
        rows.append(dict(sample_id=ref[3], split=ref[2], group=item["group"], role=role,
                         reason=result.get("reason", "not_evaluated"), supervised_tokens=tokens))
    return dict(pool_version=pool_version, evaluator=VERSION, versions=versions, rows=rows)


def compare(frozen, quotas):
    """Reuse the same frozen table for different independent row quotas. Never export data."""
    require(isinstance(quotas, dict) and all(key(g) and type(q) is int and q >= 0
            for g, q in quotas.items()), "invalid_quota")
    rows = frozen["rows"]
    groups = defaultdict(list)
    seen = set()
    for i, r in enumerate(rows):
        require(key(r["sample_id"]) and r["sample_id"] not in seen, "duplicate_or_missing_id")
        seen.add(r["sample_id"])
        require(r["group"] in quotas and r["role"] in ("preferred", "ordinary", "fixed"),
                "invalid_group_or_role")
        groups[r["group"]].append(i)
    base, trial, summary = set(), set(), {}
    for group, n in quotas.items():
        indices = groups[group]
        slots = indices[:n]
        # Leave all unresolved positions alone. Choose membership only, retain export order.
        outgoing = [i for i in slots if rows[i]["role"] == "ordinary"]
        incoming = [i for i in indices[n:] if rows[i]["role"] == "preferred"]
        count = min(len(outgoing), len(incoming))
        base.update(slots)
        trial.update(slots)
        trial.difference_update(outgoing[len(outgoing)-count:])
        trial.update(incoming[:count])
        summary[group] = dict(quota=n, filled=len(slots), shortfall=n-len(slots),
                              added_preferred=count, waiting_preferred=len(incoming)-count,
                              fixed_in_baseline=sum(rows[i]["role"] == "fixed" for i in slots))

    def ids(indices):
        return [rows[i]["sample_id"] for i in sorted(indices)]

    def total(indices):
        values = [rows[i]["supervised_tokens"] for i in indices]
        return None if None in values else sum(values)

    return dict(recipe=RECIPE, pool_version=frozen["pool_version"], versions=frozen["versions"],
                evaluator=frozen["evaluator"], groups=summary, baseline=ids(base), selected=ids(trial),
                added=ids(trial-base), displaced=ids(base-trial),
                baseline_tokens=total(base), selected_tokens=total(trial))
