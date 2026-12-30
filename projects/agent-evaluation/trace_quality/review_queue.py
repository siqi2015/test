"""Join frozen shadow results to a pre-approval pool. No approvals or selection writes."""
from collections import Counter

import claim_review_v2
import decision_probe
from claim_replay import DECISIONS, FAILED, VALID
from evaluate import KEYS, identity, key, require
from replay import replay

VERSION = "review-queue-1"
RISK = {"unsupported", "strengthened", "conflict"}


def prepare(manifest, decisions, claims, *, decision_run, claim_run):
    """Each input result must carry the run_id assigned at capture, before this join."""
    require(key(decision_run) and key(claim_run), "missing_run")
    pool = list(manifest)
    # Reuse the existing split, eligibility, group and unique identity checks.
    require(all(isinstance(r, dict) and r.get("approval") is None for r in pool), "already_approved")
    baseline = replay(pool, [])["baseline"]
    indexed = {identity(row): {} for row in pool}
    for name, batch, run, version, states in (
        ("decision", decisions, decision_run, decision_probe.VERSION, DECISIONS),
        ("claim", claims, claim_run, claim_review_v2.VERSION, VALID | FAILED),
    ):
        for result in batch:
            ref = identity(result)
            require(ref in indexed and name not in indexed[ref], "unmatched_or_duplicate")
            require(result.get("run_id") == run and result.get("version") == version,
                    "mixed_run_or_version")
            require(result.get("confirmed") is False, "not_shadow")
            status = result.get("status")
            require(key(status) and (status in states or status == "skipped"), "invalid_status")
            indexed[ref][name] = result

    rows, counts = [], Counter()
    for ref, pair in indexed.items():
        decision = pair.get("decision", {}).get("status", "not_evaluated")
        check = pair.get("claim", {})
        claim = check.get("status", "not_evaluated")
        parts = check.get("claims", [])
        require(isinstance(parts, list) and all(isinstance(p, dict) and
                p.get("label") in claim_review_v2.LABELS for p in parts), "invalid_claims")
        require((not parts or claim in ("draft", "inconclusive")) and
                (claim != "draft" or parts), "inconsistent_claims")
        require(claim != "draft" or all(p["label"] != "unknown" for p in parts), "unknown_in_draft")
        risks = [i for i, p in enumerate(parts) if p["label"] in RISK]
        positive = decision == "draft"
        if risks:
            queue = "both" if positive else "risk"
        elif positive:
            queue = "decision"
        elif decision != "no_choice" or claim != "draft":
            queue = "gap"
        else:
            queue = "no_signal"
        counts[queue] += 1
        rows.append(dict(scope=dict(zip(KEYS, ref)), decision=decision, claim=claim,
                         queue=queue, risk_indices=risks))
    return dict(version=VERSION, decision_run=decision_run, claim_run=claim_run,
                baseline=baseline, counts=dict(counts), rows=rows)
