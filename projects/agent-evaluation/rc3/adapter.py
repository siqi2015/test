"""One-task RC3 adapter. Uses the RC2 extractor, not the RC2 judge/scorer."""
import re
from pathlib import Path

from prepare import digest, encode, key, obj, prepare
from reconcile import score_reply
from rules import check, compare_counts, make_plan

PROMPT_SHA = "3600b2d4354e5e70bea650cb9c60e50601e5dae19d1ca350916c0c4a1e4ce4b4"
SCORE_SHA = "506b8d823fbf85332de578274c2320fa1d82715203b6cb4a690691594b2e63cd"


def load_scorer(path):
    # Execute only the exact reviewed reference block, never other supplied code.
    text = Path(path).read_text(encoding="utf-8-sig")
    for block in [text] + re.findall(r"^```python\n(.*?)^```$", text, re.M | re.S):
        code = block.strip() + "\n"
        if digest(code) == SCORE_SHA:
            namespace = {}
            exec(compile(code, "<verified RC3 score.py>", "exec"), namespace)
            return namespace["score_recommendation"]
    raise ValueError("rc3_score_version_mismatch")


def prepare_candidate(row, assets, root, policy, *, protocol_version,
                      scope=None, scope_evidence=None, confirmed_missing=(), max_chars=None):
    """Build a separate copy. Call only with evaluator-owned policy and evidence."""
    check(policy["protocol"] == protocol_version and bool(protocol_version), "protocol_mismatch")
    source = obj(row.get("output", row.get("modeloutput")), "bad_output")
    if source.get("greetingScope"):
        origin = "output"
    elif scope_evidence and scope:
        origin = "verified_protocol"
    else:
        origin = "assumption"
    check(not scope_evidence or (isinstance(scope_evidence, str) and scope_evidence.strip()),
          "invalid_scope_evidence")
    request, audit = prepare(row, assets, root, scope, max_chars)
    output = request["output"]
    # Only whitelisted output fields from prepare() survive. Never trust an
    # applicability declaration copied from the model or an HTML document.
    plan = make_plan(output, policy, confirmed_missing)
    output["applicability"] = plan
    payload = encode(request)
    check(max_chars is None or len(payload) <= max_chars, "rc3_over_budget")
    comparison = compare_counts(output)
    counts = comparison["item_counts"]["rc3"]
    audit.update(run_id=key(row)[0], task_id=key(row)[1], protocol=protocol_version,
                 policy_sha256=digest(encode(policy)), greeting_source=origin,
                 scope_evidence=scope_evidence, diagnostic_only=origin == "assumption",
                 request_sha256=digest(payload), prompt_sha256=PROMPT_SHA,
                 comparison=comparison, g_items=counts["g"], c_items=counts["c"])
    return request, audit


def check_reply(request, audit, reply, spec, *, diagnostic=False):
    """Validate one attempt against a trusted ledger. Caller retains attempts."""
    check(key(reply) == key(audit), "run_task_mismatch")
    check(digest(encode(request)) == audit["request_sha256"] == reply.get("sent_sha256"),
          "request_changed")
    check(audit["prompt_sha256"] == reply.get("prompt_sha256") == PROMPT_SHA, "wrong_prompt")
    check(diagnostic or not audit["diagnostic_only"], "unconfirmed_display_scope")
    result = score_reply(load_scorer(spec), request, reply, audit["mapping"])
    check(result["greeting_applicable_items"] == audit["g_items"] and
          result["content_counts"]["scored"] + result["content_counts"]["missing"]
          == audit["c_items"], "count_mismatch")
    return {"diagnostic_only": diagnostic or audit["diagnostic_only"],
            "scores": result, "feeds": audit["feeds"]}
