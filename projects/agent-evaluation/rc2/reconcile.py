"""Reconcile offline RC2 replies against exact prepared copies, without model calls."""
import argparse
import re
from collections import Counter, defaultdict
from pathlib import Path

from prepare import VERSION, Gap, digest, encode, key, loads, obj, read_rows, require

# Permit only the exact reviewed RC2 reference scorer, never arbitrary embedded code.
SCORE_SHA = "b6759c1c7c2a364d5085c50e6680a5f7f0cd65b6357365a23416b20dcbd5eb00"
PROMPT_SHA = "d261505e0ea53173861d2a60300a7c76b8f7545a326fd078a207d356bc052420"


def frozen_scorer(path):
    source = path.read_text(encoding="utf-8-sig")
    candidates = [source] + re.findall(r"^```python\n(.*?)^```$", source, re.M | re.S)
    for candidate in candidates:
        code = candidate.strip() + "\n"
        if digest(code) == SCORE_SHA:
            namespace = {}
            exec(compile(code, "<verified RC2 score.py>", "exec"), namespace)
            return namespace["score_recommendation"]
    raise Gap("score_version_mismatch")


def score_reply(score, request, reply, mapping):
    judge = reply["judge"]
    require(isinstance(judge, dict) and isinstance(judge.get("items"), list), "invalid_judge")
    require(isinstance(judge.get("context_analysis"), dict)
            and judge.get("confidence") in ("high", "low")
            and isinstance(judge.get("summary"), str), "incomplete_judge")
    require(len(judge["items"]) == len(mapping), "rank_count")
    require(not {"total_score", "content_score", "veto_triggered"}.intersection(judge),
            "unexpected_aggregate")
    result = score(judge, request["output"])
    for item in judge["items"]:
        require(item["content_quality"]["status_reason"].strip(), "missing_reason")
    for part in [judge["decision"], judge["context_quality"], judge.get("greeting")] + [
        item.get(group) for item in judge["items"]
        for group in ("scores", "advanced", "content_quality", "greeting")
    ]:
        if part:
            for dim in part.values():
                if isinstance(dim, dict) and "score" in dim:
                    require(dim.get("reason", "").strip(), "missing_reason")
    require(("extraInfo" in request["input"]) == (result["context_quality"]["X1"] is not None),
            "context_status")
    return result


def reconcile(prepared, replies, spec, out):
    score = frozen_scorer(spec)
    summary = loads((prepared/"summary.json").read_text(encoding="utf8"))
    require(summary["version"] == VERSION, "unknown_prepare_version")
    records = defaultdict(list)
    for line, row in read_rows(replies):
        require(row is not None and type(row.get("attempt")) is int and row["attempt"] > 0,
                f"bad_reply_row_{line}")
        records[key(row)].append(row)

    out.mkdir(mode=0o700, parents=True, exist_ok=False)
    totals, coverage, errors = Counter(), Counter(), Counter()
    request_no = 0
    with (out/"results.jsonl").open("x", encoding="utf8") as dest, \
         (prepared/"requests.jsonl").open(encoding="utf8") as requests:
        for _, entry in read_rows(prepared/"ledger.jsonl"):
            require(entry and entry.get("status") in ("blocked", "ready"), "bad_ledger")
            totals["tasks"] += 1
            if entry["status"] == "blocked":
                totals["blocked"] += 1
                dest.write(encode(entry)+"\n")
                continue
            request_no += 1
            request = obj(next(requests, ""), "missing_request")
            require(request_no == entry["request_line"]
                    and digest(encode(request)) == entry["request_sha256"], "request_changed")
            candidates = records.pop(key(entry), [])
            attempts = entry["attempts"] = []
            duplicate = len({r["attempt"] for r in candidates}) != len(candidates)
            entry["status"] = "unscored"
            for reply in sorted(candidates, key=lambda r: r["attempt"]):
                attempt = {"attempt": reply["attempt"]}
                attempts.append(attempt)
                try:
                    require(not duplicate, "duplicate_attempt")
                    require(reply.get("sent_sha256") == entry["request_sha256"], "delivery_unconfirmed")
                    require(reply.get("prompt_sha256") == PROMPT_SHA, "prompt_unconfirmed")
                    entry["delivery"] = "confirmed"
                    if "judge" not in reply:
                        raise Gap("no_judge")
                    result = score_reply(score, request, reply, entry["mapping"])
                except Gap as exc:
                    attempt["error"] = str(exc)
                except (ValueError, TypeError, KeyError, IndexError, AttributeError):
                    attempt["error"] = "invalid_score_shape"
                else:
                    if entry["status"] == "scored":
                        attempt["skipped"] = "already_selected"
                        continue
                    attempt["selected"] = True
                    entry.update(status="scored", scores=result, judge=reply["judge"])
                if "error" in attempt:
                    errors[attempt["error"]] += 1
            if not candidates:
                errors["no_reply"] += 1
            totals[entry["status"]] += 1
            for ev in entry["feeds"]:
                coverage[ev["prepared"] if entry["delivery"] == "confirmed" else "unknown"] += 1
            dest.write(encode(entry)+"\n")
        require(not requests.read().strip() and request_no == summary["ready"]
                and totals["tasks"] == summary["tasks"], "incomplete_batch")
    report = {"version": VERSION, "prompt_sha256": PROMPT_SHA, "score_sha256": SCORE_SHA,
              "tasks": totals["tasks"], "blocked": totals["blocked"], "scored": totals["scored"],
              "unscored": totals["unscored"], "delivery_ready_feeds": dict(coverage),
              "errors": dict(errors), "unmatched_replies": sum(map(len, records.values())),
              "confirmed_delivery_defects": None}
    (out/"report.json").write_text(encode(report)+"\n", encoding="utf8")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("prepared", type=Path)
    parser.add_argument("replies", type=Path)
    parser.add_argument("--spec", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    try:
        print(encode(reconcile(args.prepared, args.replies, args.spec, args.out)))
    except (OSError, ValueError) as exc:
        parser.error(str(exc) if isinstance(exc, Gap) else type(exc).__name__)
