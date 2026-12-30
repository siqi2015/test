"""T19 shadow experiment. Only source citations change. No provider or selection writes."""
from collections import Counter, defaultdict
import json
import re

import claim_local_audit as local
import claim_review as base
import claim_review_v2 as v2
from evaluate import KEYS, identity, index, key, require, unique_fields

VERSION = "claim-reference-1"
PROMPT = v2.PROMPT.replace(
    "每项含来源 id 和该段唯一连续短引文 quote，保留原对象和限定词。",
    "仅从 sources 选择能定位依据的短句 id，返回整数数组，禁止手写来源引文。"
    "parent 相同的短句属于同一来源，cut 表示长句切分，需查上下文。"
    "没有合适的短句可选时允许 unknown 和空数组，不得猜编号。"
).replace('"refs":[{"id":0,"quote":"昨天跑步一次"}]', '"refs":[0]')


def schema(size):
    require(type(size) is int and size > 0, "invalid_size")
    result = v2.schema()
    claim = result["properties"]["fields"]["items"]["properties"]["claims"]["items"]
    claim["properties"]["refs"]["items"] = dict(type="integer", minimum=0, maximum=size-1)
    return result


def fragments(evidence):
    """Keep source order and original message coordinates. Never merge distinct sources."""
    parts = []
    for src in evidence:
        text = src["text"]
        start = 0
        for match in re.finditer(r"[。！？；!?\n]+|\Z", text):
            end = match.end()
            for offset in range(start, end, 160):
                piece = text[offset:min(end, offset+160)]
                if key(piece):
                    a = src["span"][0] + offset
                    parts.append(dict(id=len(parts), parent=src["id"], message=src["message"],
                                      kind=src["kind"], span=[a, a+len(piece)], text=piece,
                                      cut=end-start > 160))
            start = end
    return parts


def coverage(evidence, retained):
    """Map T16 retained reference spans without seeing or changing model outputs."""
    candidates = defaultdict(list)
    for piece in fragments(evidence):
        candidates[piece["parent"]].append(piece)
    counts = Counter(dict.fromkeys(("within", "cut", "crosses", "no_ref_claims"), 0))
    for claim in retained:
        if not claim["refs"]:
            counts["no_ref_claims"] += 1
        for ref in claim["refs"]:
            i = ref["id"]
            a, b = ref["span"]
            require(type(i) is int and 0 <= i < len(evidence) and
                    evidence[i]["span"][0] <= a < b <= evidence[i]["span"][1], "bad_old_ref")
            match = next((p for p in candidates[i] if p["span"][0] <= a and b <= p["span"][1]), None)
            counts["crosses" if match is None else "cut" if match["cut"] else "within"] += 1
    return dict(counts)


def _audit(raw, fields, parts):
    require(isinstance(raw, str) and len(raw) <= 65536, "bad_response")
    obj = json.loads(raw, object_pairs_hook=unique_fields)
    require(isinstance(obj, dict) and isinstance(obj.get("fields"), list), "bad_response")
    for item in obj["fields"]:
        require(isinstance(item, dict) and isinstance(item.get("claims"), list), "bad_item")
        for claim in item["claims"]:
            require(isinstance(claim, dict) and isinstance(claim.get("refs"), list), "bad_claim")
            ids = claim["refs"]
            require(all(type(i) is int for i in ids), "bad_id")
            # Keep bad ids invalid for local isolation, never index with negative ids.
            claim["refs"] = [dict(id=i, quote=parts[i]["text"] if 0 <= i < len(parts) else "")
                             for i in ids]
    expanded = json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
    require(len(expanded) <= 65536, "expanded_over_budget")
    result = local.audit(expanded, fields, parts)
    if result["status"] in ("invalid_response", "invalid_packet"):
        return dict(status=result["status"])
    states = {item["id"]: item["state"] for item in obj["fields"]}
    for claim in result["retained"]:
        refs = [parts[r["id"]] for r in claim["refs"]]
        for ref, src in zip(claim["refs"], refs):
            ref["parent"] = src["parent"]
        flag = None
        if claim["model_label"] == "conflict" and len({r["parent"] for r in refs}) < 2:
            flag = "same_parent"
        elif any(r["cut"] for r in refs):
            flag = "split_context"
        if flag:
            claim.update(label="unknown", flag=flag)
    kept = result["retained"]
    return dict(status=result["status"], states=[states[i] for i in range(len(fields))],
                retained=kept, rejected=result["rejected"],
                risk_count=sum(c["label"] in local.RISK for c in kept),
                unknown_count=sum(c["label"] == "unknown" for c in kept),
                flags=dict(Counter(c["flag"] for c in kept if c["flag"])))


def probe(row, sources, judge=None, *, max_chars):
    """No judge means preflight. judge(system, packet, schema) must return raw JSON text."""
    out = dict(version=VERSION, status="invalid_input", calls=0, confirmed=False)
    try:
        out["scope"] = dict(zip(KEYS, identity(row)))
        if row.get("scene") != "space" or row["scope"]["split"] not in ("train", "train_candidate"):
            return dict(out, status="outside_pilot")
        require(type(max_chars) is int and max_chars > 0, "invalid_budget")
        _, issues, _ = index(row)
        fields = base.inventory(row)
        evidence = base.excerpts(row, sources)
        if issues or not fields or not evidence:
            return dict(out, status="need_context")
        parts = fragments(evidence)
        # Offsets are local book-keeping. The model only needs ids, context and content.
        packet = json.dumps(dict(fields=fields, sources=[
            {k: v for k, v in part.items() if k != "span"} for part in parts
        ]), ensure_ascii=False, separators=(",", ":"))
        out.update(source_count=len(evidence), fragment_count=len(parts),
                   cut_count=sum(p["cut"] for p in parts), input_chars=len(PROMPT)+len(packet))
    except (ValueError, TypeError, RecursionError):
        return out
    if out["input_chars"] > max_chars:
        return dict(out, status="over_budget")
    if judge is None:
        return dict(out, status="ready")
    out["calls"] = 1
    try:
        raw = judge(PROMPT, packet, schema(len(parts)))
    except Exception:
        return dict(out, status="call_failed")
    if isinstance(raw, str) and len(raw) > 65536:
        return dict(out, status="response_over_budget")
    try:
        return {**out, **_audit(raw, fields, parts)}
    except (ValueError, TypeError, RecursionError) as exc:
        status = "expanded_over_budget" if str(exc) == "expanded_over_budget" else "invalid_response"
        return dict(out, status=status)
