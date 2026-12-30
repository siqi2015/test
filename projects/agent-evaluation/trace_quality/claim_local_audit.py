"""Offline T16 audit on the exact T15 packet. No inference, repair or selection."""
from collections import Counter
import json

import claim_review_v2 as v2
from evaluate import key, require, unique_fields

VERSION = "claim-local-audit-1"
RISK = {"unsupported", "strengthened", "conflict"}


def _parts(raw, size):
    """All field coverage and schema checks are global, even after a bad quote."""
    require(isinstance(raw, str) and len(raw) <= 65536, "bad_response")
    obj = json.loads(raw, object_pairs_hook=unique_fields)
    require(isinstance(obj, dict) and set(obj) == {"fields"} and isinstance(obj["fields"], list),
            "bad_schema")
    seen = set()
    for item in obj["fields"]:
        require(isinstance(item, dict) and set(item) == {"id", "state", "claims"}, "bad_item")
        i, state, parts = item["id"], item["state"], item["claims"]
        require(type(i) is int and 0 <= i < size and i not in seen, "coverage")
        seen.add(i)
        require(state in ("checked", "none", "unknown") and isinstance(parts, list)
                and bool(parts) == (state == "checked"), "bad_state")
        for j, part in enumerate(parts):
            require(isinstance(part, dict) and set(part) ==
                    {"quote", "focus", "facet", "label", "impact", "refs"}, "bad_claim")
            require(part["label"] in v2.LABELS and part["facet"] in v2.FACETS
                    and part["impact"] in ("wording", "requirement", "unknown"), "bad_label")
            require(isinstance(part["quote"], str) and isinstance(part["focus"], str)
                    and isinstance(part["refs"], list), "bad_claim")
            for ref in part["refs"]:
                require(isinstance(ref, dict) and set(ref) == {"id", "quote"}
                        and type(ref["id"]) is int and isinstance(ref["quote"], str), "bad_ref")
            yield i, j, part
    require(len(seen) == size, "coverage")


def _inspect(part, field, evidence):
    # Locate the target independently: even a broken reference can share another claim's focus.
    location = None
    reason = "quote"
    try:
        start, _ = v2._span(field["text"], part["quote"])
        reason = "focus"
        location = (field["id"], *v2._span(part["quote"], part["focus"], start))
        reason = "ref_quote"
        return location, v2._claim(part, field, evidence), None
    except ValueError as error:
        return location, None, reason if str(error) == "bad_quote" else str(error)


def audit(raw, fields, evidence):
    """Return a separate diagnostic. Input lists are from the original unmodified packet."""
    out = dict(version=VERSION, source_version=v2.VERSION, confirmed=False, calls=0,
               strict_valid=False, status="invalid_packet", retained=[], rejected=[])
    if not all(isinstance(items, list) and items and all(
            isinstance(x, dict) and type(x.get("id")) is int and x["id"] == i and key(x.get("text"))
            for i, x in enumerate(items)) for items in (fields, evidence)):
        return out
    try:
        parts = list(_parts(raw, len(fields)))
    except (ValueError, TypeError, RecursionError):
        return dict(out, status="invalid_response")
    try:
        results = [_inspect(part, fields[i], evidence) for i, _, part in parts]
    except (KeyError, TypeError, IndexError):
        return out
    locations = Counter(loc for loc, _, _ in results if loc is not None)
    for (i, j, _), (loc, claim, reason) in zip(parts, results):
        duplicate = loc is not None and locations[loc] > 1
        if duplicate or reason:
            out["rejected"].append(dict(field=i, index=j, reason=reason or "duplicate_claim",
                                        duplicate=duplicate))
        else:
            out["retained"].append(dict(index=j, **claim))
    try:
        v2.validate(raw, fields, evidence)
        out["strict_valid"] = True
    except (ValueError, TypeError, RecursionError):
        pass
    require(out["strict_valid"] == (not out["rejected"]), "validator_disagreement")
    status = "strict" if out["strict_valid"] else "partial" if out["retained"] else "all_rejected"
    return dict(out, status=status, risk_count=sum(x["label"] in RISK for x in out["retained"]),
                unknown_count=sum(x["label"] == "unknown" for x in out["retained"]),
                flags=dict(Counter(x["flag"] for x in out["retained"] if x["flag"])))
