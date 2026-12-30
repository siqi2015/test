"""Read-only routing for the two shadow probes. Never changes a review or a manifest."""
import json

from claim_review import review_claims
from decision_probe import discover
from evaluate import require

VERSION = "staged-review-0.1"


def triggers(decision_status, *, risk=False, audit=False):
    """Also usable offline against frozen outputs, without a model call."""
    require(type(risk) is bool and type(audit) is bool, "invalid_trigger")
    return [name for name, active in (("decision", decision_status == "draft"),
                                      ("risk", risk), ("audit", audit)) if active]


def run_stages(row, sources, judge=None, *, tools, decision_budget, claim_budget,
               hard_status, risk=False, audit=False, policy="staged"):
    """One row, two independent prompts, at most one callback per stage.

    hard_status comes from a separate constraint check. risk is a predeclared
    reason to inspect personal claims even without a positive decision.
    """
    require(policy in ("staged", "independent"), "invalid_policy")
    require(hard_status in ("clear", "flagged", "unknown"), "invalid_hard_status")
    require(all(type(n) is int and n > 0 for n in (decision_budget, claim_budget)), "invalid_budget")
    triggers(None, risk=risk, audit=audit)
    require(isinstance(tools, (list, tuple, set)) and tools and all(isinstance(t, str) and t.strip() for t in tools), "invalid_tools")
    shared = {}
    repeated = 0

    def measured(system, packet):
        nonlocal repeated
        # Count only identical serialized payloads. Never include their contents in the report.
        data = json.loads(packet)
        for name in ("sources", "fields"):
            value = json.dumps(data[name], ensure_ascii=False, separators=(",", ":"))
            if shared.get(name) == value:
                repeated += len(value)
            shared[name] = value
        return judge(system, packet)

    callback = None if judge is None else measured
    decision = discover(row, sources, callback, tools=tools, max_chars=decision_budget)
    reasons = triggers(decision["status"], risk=risk, audit=audit)
    if policy == "independent":
        reasons.append("control")
    # Preview the second packet even on skipped rows to measure potential input cost.
    claims = review_claims(row, sources, callback if reasons else None, max_chars=claim_budget)
    if not reasons and claims["status"] == "ready":
        claims["status"] = "pending_decision" if decision["status"] == "ready" else "not_reviewed"
    runs = (decision, claims)
    calls = sum(stage["calls"] for stage in runs)
    return dict(version=VERSION, policy=policy, confirmed=False,
                hard_status=hard_status, hard_review_needed=hard_status != "clear",
                triggers=reasons, decision=decision, claims=claims,
                calls=calls, sent_chars=sum(s["input_chars"] * s["calls"] for s in runs),
                repeated_payload_chars=repeated,
                skipped_claim_chars=claims["input_chars"] if claims["status"] == "not_reviewed" else 0)
