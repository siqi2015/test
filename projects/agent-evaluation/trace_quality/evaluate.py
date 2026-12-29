"""Read-only trace evaluation for one frozen window per JSONL record (Python 3.10+)."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import sys
import tempfile

VERSION = "trace-0.3"
KEYS = ("snapshot", "view", "split", "sample_id")
KINDS = {"system": "context", "user": "context", "assistant": "decision", "tool": "observation"}


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def key(value):
    return isinstance(value, str) and bool(value.strip())


def unique_fields(pairs):
    obj = dict(pairs)
    require(len(obj) == len(pairs), "duplicate_field")
    return obj


def identity(row):
    require(isinstance(row, dict) and isinstance(row.get("scope"), dict), "missing_scope")
    fields = tuple(row["scope"].get(k) for k in KEYS)
    require(all(map(key, fields)), "invalid_scope")
    return fields


def index(row):
    messages = row.get("messages")
    require(isinstance(messages, list) and messages, "missing_messages")
    final = row.get("final_msg_index")
    if final is not None:
        require(type(final) is int and final == len(messages) - 1, "invalid_final")
    events, issues, signatures = {}, [], defaultdict(list)
    calls, replies = defaultdict(list), defaultdict(list)
    for i, msg in enumerate(messages):
        require(isinstance(msg, dict) and msg.get("role") in KINDS, "invalid_message")
        role = msg["role"]
        loc = f"/messages/{i}"
        ev = events[loc] = {"kind": KINDS[role]}
        batch = msg.get("tool_calls")
        if batch is None:
            batch = []
        require(isinstance(batch, list) and (not batch or role == "assistant"), "invalid_batch")
        if i == final:
            require(role == "assistant" and not batch, "invalid_final")
            ev["final"] = True
        if role == "tool":
            ref = msg.get("tool_call_id")
            if key(ref):
                replies[ref].append(loc)
            else:
                issues.append(["missing_reply_id", loc])
        for j, call in enumerate(batch):
            at = f"{loc}/tool_calls/{j}"
            require(isinstance(call, dict), "invalid_call")
            events[at] = {"kind": "call"}
            if key(call.get("id")):
                calls[call["id"]].append(at)
            else:
                issues.append(["missing_call_id", at])
            fn = call.get("function")
            if not isinstance(fn, dict) or not key(fn.get("name")):
                issues.append(["invalid_function", at])
                continue
            args = fn.get("arguments")
            try:
                if isinstance(args, str):
                    args = json.loads(args, object_pairs_hook=unique_fields)
                require(isinstance(args, dict), "arguments")
                canonical = json.dumps(args, sort_keys=True, allow_nan=False)
            except ValueError:
                issues.append(["unparsed_arguments", at])
                continue
            signatures[(fn["name"], canonical)].append(at)

    order = {at: i for i, at in enumerate(events)}
    linked = {}
    for ref in sorted(calls.keys() | replies.keys()):
        cs, rs = calls[ref], replies[ref]
        if len(cs) > 1 or len(rs) > 1:
            issues.extend(["ambiguous_id", at] for at in cs + rs)
        elif not cs:
            issues.append(["orphan_reply", rs[0]])
        elif not rs:
            issues.append(["missing_reply", cs[0]])
        elif order[cs[0]] >= order[rs[0]]:
            issues.append(["reply_out_of_order", rs[0]])
        else:
            events[rs[0]]["reply_to"] = cs[0]
            linked[cs[0]] = rs[0]

    repeats = []
    for group in signatures.values():
        for prev, cur in zip(group, group[1:]):
            reply = linked.get(prev)
            if prev.split("/tool_calls")[0] == cur.split("/tool_calls")[0]:
                state = "same_batch"
            elif reply and order[reply] < order[cur]:
                state = "after_reply"
            else:
                state = "no_prior_reply_link"
            repeats.append({"previous": prev, "target": cur, "relation": state,
                            "prior_reply": reply if state == "after_reply" else None})
    return events, issues, repeats


def check(status, reason):
    return {"status": status, "reason": reason}


def verdict(obj, field):
    value = obj.get(field)
    require(value is None or type(value) is bool, "invalid_review_flag")
    return value


def source_location(row, review, events):
    """Validate optional offsets against the original message, never echo its text."""
    span = review.get("source_span")
    quote = review.get("condition_quote")
    if span is None and quote is None:
        return None
    ref = review.get("source")
    require(key(ref) and ref in events and events[ref]["kind"] in ("context", "observation"),
            "bad_source_ref")
    text = row["messages"][int(ref.split("/")[-1])].get("content")
    require(isinstance(text, str) and isinstance(span, list) and len(span) == 2
            and all(type(i) is int for i in span) and 0 <= span[0] < span[1] <= len(text)
            and key(text[span[0]:span[1]]), "invalid_source_span")
    require(quote is None or quote == text[span[0]:span[1]], "source_quote_mismatch")
    return span


def personal(row, events):
    """Combine externally reviewed facts. Never infer semantic intent from lexical overlap."""
    review = row.get("review")
    pending = check("not_evaluated", "no_review")
    result = {"process": pending, "delivery": pending, "supervision": pending,
              "local_candidate": False, "evidence": {}}
    if review is None:
        return result
    require(isinstance(review, dict) and key(review.get("version")), "invalid_review")
    result["review_version"] = review["version"]
    span = source_location(row, review, events)
    if span is not None:
        result["evidence"].update(source=review["source"], source_span=span)
    opportunity = verdict(review, "opportunity")
    if opportunity is not True:
        status = "unknown" if opportunity is None else "not_applicable"
        for name in ("process", "delivery", "supervision"):
            result[name] = check(status, "opportunity_unclear" if opportunity is None else "fixed_task")
        return result

    source, action, output = (review.get(k) for k in ("source", "action", "output"))
    for name, ref, kinds in (("source", source, ("context", "observation")),
                             ("action", action, ("decision", "call")),
                             ("output", output, ("decision",))):
        if ref is not None:
            require(key(ref) and ref in events and events[ref]["kind"] in kinds, "bad_evidence_ref")
            result["evidence"][name] = ref
    if output:
        require(events[output].get("final"), "output_not_final")
    applicable = verdict(review, "condition_valid") is True and not review.get("input_conflict")
    used = verdict(review, "choice_supported")
    conflict = verdict(review, "explicit_violation")
    delivered = verdict(review, "delivered")
    mixed = verdict(review, "mixed")
    require(not (used and conflict), "contradictory_review")
    result["mixed"] = mixed
    order = list(events)
    aligned = bool(source and action and order.index(source) < order.index(action)
                   and (not output or order.index(action) <= order.index(output)))
    # A reviewed violation may be localized directly in the delivered content.
    # This establishes no independent process evidence.
    output_only = review.get("output_span") is not None
    if output_only:
        require(output and action == output and review.get("comparison") is None
                and not used, "invalid_output_target")
    # Whole assistant turns can include unrelated reasoning and multiple proposals.
    if action and events[action]["kind"] == "decision":
        field = "output_span" if output_only else "comparison"
        text = row["messages"][int(action.split("/")[-1])].get(
            "content" if output_only else "reasoning_content")
        offsets = review.get(field)
        if offsets is not None:
            require(isinstance(offsets, list) and len(offsets) == 2
                    and all(type(i) is int for i in offsets)
                    and isinstance(text, str) and 0 <= offsets[0] < offsets[1] <= len(text)
                    and text[offsets[0]:offsets[1]].strip(), "invalid_comparison")
            result["evidence"][field] = offsets
        else:
            aligned = False
    elif review.get("comparison") is not None:
        raise ValueError("comparison_requires_decision")
    if not aligned or not applicable:
        result["process"] = check("unknown", "missing_or_inapplicable_evidence")
    elif output_only:
        result["process"] = check("unknown", "output_only")
    elif conflict:
        result["process"] = check("fail", "reviewed_violation")
    elif used:
        result["process"] = check("pass", "reviewed_choice")
    else:
        result["process"] = check("unknown", "choice_unproven")

    if not source or not applicable or not output or delivered is None:
        result["delivery"] = check("unknown", "unverified_delivery")
    else:
        result["delivery"] = check("pass", "consistent") if delivered else check("fail", "conflict")

    ledger = row.get("ledger")
    if ledger is not None:
        require(isinstance(ledger, dict) and key(ledger.get("version"))
                and ledger.get("basis") in ("replay", "job"), "invalid_ledger")
        result["ledger_version"] = ledger["version"]
        result["basis"] = ledger["basis"]
        visible = verdict(ledger, "visible")
        span = ledger.get("target")
        count = ledger.get("label_count")
        if span is not None:
            require(isinstance(span, list) and len(span) == 2
                    and all(type(i) is int for i in span) and 0 <= span[0] < span[1]
                    and type(count) is int and 0 <= count <= span[1] - span[0], "invalid_span")
        if not aligned or ledger.get("source") != source or ledger.get("action") != action or (
                any(ledger.get(k) != result["evidence"].get(k) for k in ("comparison", "output_span"))):
            result["supervision"] = check("unknown", "unmatched_ledger")
        elif visible is False or (span and not count):
            result["supervision"] = check("fail", "condition_lost_or_target_masked")
        elif visible and span and count == span[1] - span[0]:
            result["supervision"] = check("pass", "visible_and_labeled")
        else:
            result["supervision"] = check("unknown", "partial_or_missing_alignment")
        if result["supervision"]["reason"] != "unmatched_ledger":
            result["target"] = span
            result["label_count"] = count
    result["local_candidate"] = mixed is False and all(
        result[k]["status"] == "pass" for k in ("process", "delivery", "supervision"))
    return result


def suggest(row, review, issues):
    """Dry run only. Caller supplies a frozen, eligibility-checked training view."""
    def keep(reason):
        return {"action": "keep", "reason": reason}

    if row.get("scene") != "space" or row["scope"]["split"] not in ("train", "train_candidate"):
        return keep("outside_pilot")
    if issues:
        return keep("event_gaps")
    facts = row.get("review") or {}
    if not facts:
        return keep("no_review")
    if facts.get("opportunity") is not True:
        return keep("no_opportunity" if facts.get("opportunity") is False else "opportunity_unclear")
    if facts.get("input_conflict"):
        return keep("input_conflict")
    if facts.get("condition_valid") is not True:
        return keep("condition_unresolved")
    if review.get("mixed") is not False:
        return keep("mixed" if review.get("mixed") else "mixed_unchecked")
    if review["supervision"]["status"] != "pass":
        return keep("unverified_supervision")
    for field in ("source", "output"):
        ref = review["evidence"].get(field)
        if not ref or not key(row["messages"][int(ref.split("/")[-1])].get("content")):
            return keep("missing_text")
    delivery = review["delivery"]["status"]
    if facts.get("explicit_violation") is True:
        if verdict(facts, "hard_constraint") is not True:
            return keep("not_confirmed_hard")
        if delivery != "fail":
            return keep("corrected_or_unknown")
        return {"action": "exclude_candidate", "reason": "unresolved_hard_violation"}
    if review["local_candidate"]:
        return {"action": "prefer_candidate", "reason": "supported_choice"}
    return keep("insufficient_evidence")


def diagnostics(row, decision, issues):
    """Collect independent signals even if a stronger guard prevents nomination."""
    facts = row.get("review") or {}
    confirmed = verdict(facts, "confirmed") is True
    flags = []
    if issues:
        flags.append("event_gaps")
    if not confirmed:
        flags.append("unconfirmed")
    if not facts:
        flags.append("no_review")
    else:
        if verdict(facts, "input_conflict"):
            flags.append("input_conflict")
        if verdict(facts, "explicit_violation"):
            flags.append("violation_reported")
            if verdict(facts, "hard_constraint") is not True:
                flags.append("hardness_unconfirmed")
            if verdict(facts, "delivered") is True:
                flags.append("delivery_corrected")
        if verdict(facts, "mixed"):
            flags.append("mixed")
        if facts.get("opportunity") is not True:
            flags.append("no_opportunity" if facts.get("opportunity") is False else "opportunity_unclear")
        else:
            if facts.get("mixed") is None:
                flags.append("mixed_unchecked")
            if facts.get("condition_valid") is not True:
                flags.append("condition_unresolved")
            if "source_span" not in decision["evidence"]:
                flags.append("source_span_missing")
            elif facts.get("condition_quote") is None:
                flags.append("source_quote_unchecked")
            if decision["supervision"]["status"] != "pass":
                flags.append("unverified_supervision")
    # Only opaque per-row indexes cross the output boundary. Details stay in the sidecar.
    refs = facts.get("problem_refs", [])
    require(isinstance(refs, list) and all(type(i) is int and i >= 0 for i in refs)
            and len(set(refs)) == len(refs), "invalid_problem_refs")
    if refs:
        flags.append("problems_recorded")
    return {**suggest(row, decision, issues), "confirmed": confirmed,
            "flags": flags, "problem_refs": refs}


def nominate(diagnostic):
    if not diagnostic["confirmed"]:
        reason = diagnostic["reason"]
        return {"action": "keep", "reason": reason if reason in ("outside_pilot", "event_gaps") else "unconfirmed"}
    return {k: diagnostic[k] for k in ("action", "reason")}


def evaluate(row):
    scope = dict(zip(KEYS, identity(row)))
    events, issues, repeats = index(row)
    decision = personal(row, events)
    if issues:
        decision["local_candidate"] = False
    diagnostic = diagnostics(row, decision, issues)
    return {"scope": scope, "version": VERSION, "events": events, "issues": issues,
            "repeated_calls": repeats, "personalization": decision,
            "diagnostic": diagnostic, "nomination": nominate(diagnostic)}


def run(source, destination):
    seen, stats = set(), Counter()
    # Publish only after validating every row. Exclusive creation prevents overwriting inputs.
    with tempfile.TemporaryFile(mode="w+", encoding="utf8") as staging:
        with source.open(encoding="utf8") as stream:
            for line_no, line in enumerate(stream, 1):
                try:
                    row = json.loads(line, object_pairs_hook=unique_fields)
                    ref = identity(row)
                    require(ref not in seen, "duplicate_scope")
                    seen.add(ref)
                    result = evaluate(row)
                except (ValueError, TypeError, RecursionError) as err:
                    reason = str(err) if type(err) is ValueError else "invalid_record"
                    raise ValueError(f"line {line_no}: {reason}") from None
                print(json.dumps(result, ensure_ascii=False), file=staging)
                nomination = result["nomination"]
                stats["diagnostic." + result["diagnostic"]["action"]] += 1
                for flag in result["diagnostic"]["flags"]:
                    stats["flag." + flag] += 1
                stats["nomination." + nomination["action"]] += 1
                stats["reason." + nomination["reason"]] += 1
                stats["rows"] += 1
                stats["rows_with_issues"] += bool(result["issues"])
                stats["repeat_pairs"] += len(result["repeated_calls"])
                review = result["personalization"]
                stats["local_candidates"] += review["local_candidate"]
                for k in ("process", "delivery", "supervision"):
                    stats[k + "." + review[k]["status"]] += 1
        require(seen, "empty_input")
        staging.seek(0)
        with destination.open("x", encoding="utf8") as out:
            for line in staging:
                out.write(line)
    return dict(stats)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    try:
        print(json.dumps(run(args.source, args.destination), sort_keys=True))
    except (ValueError, OSError) as exc:
        sys.exit(str(exc))
