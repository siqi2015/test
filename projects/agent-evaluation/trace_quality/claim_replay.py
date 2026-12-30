"""Offline, issue-level comparison on frozen full-batch reviews. No model or file I/O."""
from collections import Counter

from evaluate import identity, key, require
from staged_review import triggers

VALID = {"draft", "inconclusive", "no_claims_reported"}
FAILED = {"invalid_response", "call_failed", "invalid_input", "outside_pilot",
          "need_context", "over_budget"}
DECISIONS = FAILED | {"draft", "unknown", "no_choice", "no_eligible_call",
                      "deferred_generic_executor", "event_gaps"}
POLICIES = ("all", "decision", "risk_audit", "staged")


def compare(frozen, results):
    """Keys are scoped identities. Each issue is credited only by an explicit matched verdict."""
    require(isinstance(frozen, dict) and bool(frozen), "empty_batch")
    tables = {p: Counter(dict.fromkeys(
        ("rows", "selected", "audit_only", "valid_rows", "issues", "outside",
         "skipped", "failed", "hit", "miss", "unresolved"), 0)) for p in POLICIES}
    seen = set()
    for row in results:
        k = identity(row)
        require(k in frozen and k not in seen, "unexpected_row")
        seen.add(k)
        expected = frozen[k]
        require(isinstance(expected, dict) and all(key(i) and type(v) is bool
                for i, v in expected.items()), "bad_issue_inventory")
        decision, status = row.get("decision"), row.get("claim")
        require(isinstance(decision, str) and decision in DECISIONS and
                isinstance(status, str) and status in VALID | FAILED, "bad_status")
        why = triggers(decision, risk=row.get("risk"), audit=row.get("audit"))
        matches = row.get("matches")
        applicable = {i for i in expected if expected[i]}
        require(isinstance(matches, dict) and set(matches) == (applicable if status in VALID else set())
                and all(v in ("hit", "miss", "unresolved") for v in matches.values()), "bad_matches")
        require(status != "no_claims_reported" or "hit" not in matches.values(), "empty_hit")
        routes = dict(all=True, decision="decision" in why,
                      risk_audit=bool({"risk", "audit"}.intersection(why)), staged=bool(why))
        for policy, selected in routes.items():
            c = tables[policy]
            c["rows"] += 1
            c["outside"] += len(expected) - len(applicable)
            c["issues"] += len(applicable)
            if not selected:
                c["skipped"] += len(applicable)
                continue
            c["selected"] += 1
            c["audit_only"] += policy in ("risk_audit", "staged") and "audit" in why and (
                "risk" not in why and (policy == "risk_audit" or "decision" not in why))
            if status in VALID:
                c["valid_rows"] += 1
                c.update(matches.values())
            else:
                c["failed"] += len(applicable)
    require(seen == set(frozen), "incomplete_batch")
    return {p: dict(c) for p, c in tables.items()}
