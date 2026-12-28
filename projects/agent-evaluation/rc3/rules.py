"""Build a judge-independent applicability manifest on a prepared output copy."""


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


def present(value):
    check(value is None or isinstance(value, str), "invalid_text")
    return bool(value and value.strip())


def make_plan(output, policy, confirmed_missing=()):
    """Policy and missing confirmations come from the evaluator, never the model."""
    version = policy["version"]
    check(isinstance(version, str) and version.strip(), "missing_policy_version")
    scope = output["greetingScope"]
    check(scope in ("global", "per_card"), "unknown_scope")
    rules = {}
    for page, kind, g, c in policy["rules"]:
        check((page, kind) not in rules, "duplicate_rule")
        check(g in ("required", "exempt") and c in ("body", "entry", "action"),
              "invalid_rule")
        rules[page, kind] = g, c

    rows, missing = [], set()
    if scope == "global" and not present(output.get("greeting")):
        missing.add("greeting")
    for i, card in enumerate(output["cards"]):
        path = f"cards[{i}]"
        kind = card["cardType"]
        key = card.get("pageType"), kind
        check(key in rules, "unknown_rule:" + path)
        g, c = rules[key]
        if scope == "global":
            g = "global"
        elif g == "required" and not present(card.get("greeting")):
            missing.add(path + ".greeting")
            g = "missing"
        is_feed = kind == "FEED_CARD"
        if is_feed:
            check(c == "body", "feed_requires_body")
        for j, item in enumerate([card["feedInfo"]] if is_feed else card["chips"]):
            loc = path if is_feed else f"{path}.chips[{j}]"
            if is_feed:
                has_text = present(item.get("detailContent")) or present(item.get("summary"))
                exempt = False
            else:
                has_text = present(item.get("content"))
                action = (item.get("action") or {}).get("type")
                exempt = c == "entry" or (c == "action" and not has_text
                                          and action == "delegate_request")
                check(not (exempt and (has_text or action == "open_artifact")),
                      "content_conflict:" + loc)
            state = "not_applicable" if exempt else "scored" if has_text else "missing"
            if state == "missing":
                missing.add(loc)
            rows.append({"rank": len(rows) + 1, "g": g, "c": state})
    check(missing == set(confirmed_missing), "verify_source_missing:" + ",".join(sorted(missing)))
    return {"version": version, "items": rows}


def compare_counts(output):
    """Static denominator comparison only. No judge output or production scores."""
    rows = output["applicability"]["items"]
    per_card = output["greetingScope"] == "per_card"
    counts = {"rc2": {"g": len(rows) if per_card else None, "c": 0},
              "rc3": {"g": 0 if per_card else None, "c": 0}}
    changes = []
    index = 0
    for card in output["cards"]:
        feed = card["cardType"] == "FEED_CARD"
        for chip in [None] if feed else card["chips"]:
            row = rows[index]
            index += 1
            check(row["rank"] == index, "invalid_rank")
            old_c = feed or present(chip.get("content")) or (
                (chip.get("action") or {}).get("type") != "delegate_request")
            new_c = row["c"] != "not_applicable"
            counts["rc2"]["c"] += int(old_c)
            counts["rc3"]["c"] += int(new_c)
            if per_card:
                counts["rc3"]["g"] += int(row["g"] != "exempt")
                if row["g"] == "exempt":
                    changes.append({"rank": index, "dimension": "G", "change": "exclude"})
            if old_c != new_c:
                changes.append({"rank": index, "dimension": "C",
                                "change": "include" if new_c else "exclude"})
    check(index == len(rows), "invalid_count")
    return {"item_counts": counts, "changes": changes}
