"""Build isolated V12 RC2 judge requests and an audit ledger. No network access."""
import argparse
import csv
import hashlib
import json
import math
import re
from collections import Counter
from datetime import datetime
from pathlib import Path

from page_text import EXTRACTOR_VERSION, Gap, extract, require

VERSION = "rc2-prep-1"
MAX_FILE = 8 * 1024 * 1024
FEED = "FEED_CARD"


def digest(data):
    if isinstance(data, str):
        data = data.encode("utf-8")
    return hashlib.sha256(data).hexdigest()


def encode(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def loads(s):
    def unique(pairs):
        obj = dict(pairs)
        require(len(pairs) == len(obj), "duplicate_key")
        return obj

    def number(token):
        value = float(token)
        require(math.isfinite(value), "nonfinite")
        return value

    value = json.loads(s, object_pairs_hook=unique, parse_constant=number, parse_float=number)
    encode(value).encode("utf8")  # Reject lone escaped surrogates before writing JSONL.
    return value


def obj(value, reason):
    if isinstance(value, str):
        try:
            value = loads(value)
        except ValueError:
            raise Gap(reason) from None
    require(isinstance(value, dict), reason)
    return value


def key(row):
    values = (row.get("run_id"), row.get("task_id"))
    require(all(isinstance(v, str) and v.strip() for v in values), "need_run_task")
    return values


def read_rows(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        if path.suffix.lower() == ".csv":
            reader = csv.DictReader(f)
            require(reader.fieldnames and len(set(reader.fieldnames)) == len(reader.fieldnames),
                    "bad_csv_header")
            yield from enumerate(reader, 1)
        else:
            for i, line in enumerate(f, 1):
                if line.strip():
                    try:
                        row = obj(line, "bad_row")
                    except (ValueError, RecursionError):
                        row = None
                    yield i, row


def index_assets(path):
    assets = {}
    if path:
        for i, row in read_rows(path):
            require(row is not None, f"bad_manifest_row_{i}")
            n = row.get("card_index")
            require(type(n) is int and n >= 0, f"bad_card_index_row_{i}")
            k = (*key(row), n)
            # Reject ambiguous candidates rather than guessing which retry won.
            assets[k] = None if k in assets else row
    return assets


def read_detail(record, feed, root):
    require(record is not None, "ambiguous_asset")
    require(record.get("binding") == "same", "binding_unverified")
    ref = feed.get("downLoadUrl")
    require(isinstance(ref, str) and ref.strip(), "missing_reference")
    require(digest(ref) == record.get("ref_sha256"), "reference_mismatch")
    kind = record.get("source")
    require(kind in ("html", "text", "inline"), "unsupported_source")
    if kind == "inline":
        value = feed.get("detailContent")
        require(isinstance(value, str), "missing_inline")
        raw = value.encode()
    else:
        name = record.get("file")
        require(isinstance(name, str) and name and not Path(name).is_absolute(), "bad_asset_path")
        path = (root / name).resolve()
        require(path.is_relative_to(root), "outside_assets")
        require(path.is_file(), "missing_file")
        with path.open("rb") as f:
            raw = f.read(MAX_FILE + 1)
    require(len(raw) <= MAX_FILE, "file_too_large")
    require(digest(raw) == record.get("sha256"), "version_mismatch")
    require(record.get("text_status") == "complete", "unverified_completeness")
    value = raw.decode("utf-8-sig")
    require("\x00" not in value, "invalid_text")
    if kind == "html":
        value = extract(value, record.get("visual"))
    require(value.strip() and not re.search(r'<(?:html|script|body)\b', value, re.I),
            "invalid_detail")
    require(not re.search(r'https?://\S*\?\S+|data:image/|\bBearer\s+\S+', value, re.I),
            "unsafe_detail")
    return value


def allowed(data, keys):
    return {k: data[k] for k in keys if k in data}


def context(row):
    raw = row.get("input", row.get("modelinput", row.get("content")))
    data = obj(raw, "need_structured_input")
    if "modelinput" in row and "input" not in row and "content" in data and "timestamp" not in data:
        data = obj(data["content"], "need_structured_input")
    data = allowed(data, ("timestamp", "memory", "dialogue", "perception", "cospace",
                          "active_list", "deleted_list", "existingChipsContent", "extraInfo"))
    try:
        stamp = datetime.fromisoformat(data["timestamp"].replace("Z", "+00:00"))
        require(stamp.utcoffset() is not None, "need_zoned_timestamp")
    except (ValueError, KeyError, TypeError, AttributeError, OverflowError):
        raise Gap("need_zoned_timestamp") from None
    return data


def prepare(row, assets, root, scope=None, max_chars=None):
    identity = key(row)
    source = obj(row.get("output", row.get("modeloutput")), "bad_output")
    cards = source.get("cards")
    require(isinstance(cards, list), "missing_cards")
    if "decision" in source:
        require(source["decision"] in ("recommend", "no_recommend", "need_more_info"), "bad_decision")
    require(source.get("greeting") is None or isinstance(source["greeting"], str), "bad_greeting")
    output = allowed(source, ("decision", "greetingScope", "greeting"))
    actual_scope = output.get("greetingScope", scope)
    require(actual_scope in ("global", "per_card"), "unknown_greeting_scope")
    require(not scope or scope == actual_scope, "scope_conflict")
    output["greetingScope"] = actual_scope
    output["cards"] = []
    request = {"input": context(row), "output": output}
    mapping, evidence = [], []
    for i, original in enumerate(cards):
        require(isinstance(original, dict), "invalid_card")
        path = f"cards[{i}]"
        require(original.get("greeting") is None or isinstance(original["greeting"], str), "bad_greeting")
        require(isinstance(original.get("cardType"), str) and original["cardType"].strip(),
                "unknown_card_type")
        card = allowed(original, ("cardType", "pageType", "greeting"))
        output["cards"].append(card)
        if card.get("cardType") != FEED:
            chips = original.get("chips")
            require(isinstance(chips, list) and chips and "feedInfo" not in original,
                    "unmapped_card")
            card["chips"] = []
            for j, item in enumerate(chips):
                require(isinstance(item, dict) and isinstance(item.get("displayText"), str),
                        "bad_chip")
                chip = allowed(item, ("displayText", "content"))
                if item.get("action") is not None:
                    require(isinstance(item["action"], dict), "bad_action")
                    require(isinstance(item["action"].get("type"), str), "bad_action")
                    chip["action"] = allowed(item["action"], ("type",))
                require(chip.get("content") is None or isinstance(chip["content"], str), "bad_content")
                card["chips"].append(chip)
                mapping.append({"path": f"{path}.chips[{j}]", "rank": len(mapping)+1})
            continue
        feed = original.get("feedInfo")
        require(isinstance(feed, dict) and isinstance(feed.get("title"), str)
                and not original.get("chips"), "invalid_feed")
        require(feed.get("summary") is None or isinstance(feed["summary"], str), "bad_summary")
        target = allowed(feed, ("title", "summary"))
        card["feedInfo"] = target
        for field in ("downLoadUrl", "iconUrl"):
            if feed.get(field):
                target[field] = f"https://example.invalid/{field}/{i}"
        item = {"path": path, "rank": len(mapping)+1}
        mapping.append(item)
        link = (*identity, i)
        info = dict(item, card_index=i)
        evidence.append(info)
        if link not in assets:
            info["reason"] = "unverified_inline" if feed.get("detailContent") else "no_asset"
            continue
        record = assets[link]
        try:
            target["detailContent"] = read_detail(record, feed, root)
            info.update(source=record["source"], asset_sha256=record["sha256"],
                        ref_sha256=record["ref_sha256"], reason="verified")
        except Gap as exc:
            info["reason"] = str(exc)
        except (OSError, ValueError, RuntimeError, OverflowError):
            info["reason"] = "asset_read_or_parse_failed"
    # Reject the entire set of additions on overflow to avoid a card-order preference.
    if max_chars and len(encode(request)) > max_chars:
        for info in evidence:
            feed = output["cards"][info["card_index"]]["feedInfo"]
            if feed.pop("detailContent", None):
                info["reason"] = "budget_fallback"
        require(len(encode(request)) <= max_chars, "base_over_budget")
    for info in evidence:
        feed = output["cards"][info["card_index"]]["feedInfo"]
        if "detailContent" in feed:
            info.update(prepared="detail", detail_chars=len(feed["detailContent"]),
                        detail_sha256=digest(feed["detailContent"]))
        else:
            info["prepared"] = "summary" if (feed.get("summary") or "").strip() else "empty"
    payload = encode(request)
    require(not re.search(r'(?i)(?:https?://[^"\s]*[?&](?:x-amz-|x-obs-|signature=|token=|access_token=)|\bBearer\s+\S+)', payload),
            "sensitive_request")
    return request, dict(mapping=mapping, feeds=evidence, request_sha256=digest(payload),
                         chars=len(payload), greeting_source="output" if source.get("greetingScope")
                         else "protocol", delivery="unknown")


def batch(tasks, manifest, out, scope=None, max_chars=None):
    require(not manifest or manifest.suffix.lower() == ".jsonl", "manifest_must_be_jsonl")
    require(max_chars is None or max_chars > 0, "bad_budget")
    csv.field_size_limit(64 * 1024 * 1024)
    assets = index_assets(manifest)
    root = manifest.parent.resolve() if manifest else None
    counts = Counter()
    def identity(row):
        if row is not None:
            try:
                return key(row)
            except Gap:
                pass
        return None
    identities = Counter(identity(row) for _, row in read_rows(tasks))
    require(identities, "empty_input")
    out.mkdir(mode=0o700, parents=True, exist_ok=False)
    seen, reasons, gaps = set(), Counter(), Counter()
    with (out/"requests.jsonl").open("x", encoding="utf8") as req, \
         (out/"ledger.jsonl").open("x", encoding="utf8") as ledger:
        for line, row in read_rows(tasks):
            counts["tasks"] += 1
            entry = {"input_row": line, "status": "blocked"}
            try:
                require(row is not None and None not in row, "bad_row")
                ids = key(row)
                entry.update(run_id=ids[0], task_id=ids[1])
                require(identities[ids] == 1, "duplicate_task")
                request, details = prepare(row, assets, root, scope, max_chars)
                entry["source_sha256"] = digest(encode(row))
                data = encode(request)
                data.encode("utf8")
            except Gap as exc:
                entry["reason"] = str(exc)
            except (ValueError, RecursionError, OverflowError):
                entry["reason"] = "malformed_task"
            else:
                counts["ready"] += 1
                entry.update(details, status="ready", request_line=counts["ready"])
                for ev in details["feeds"]:
                    seen.add((*ids, ev["card_index"]))
                    counts[ev["prepared"]] += 1
                    reasons[ev["reason"]] += 1
                req.write(data + "\n")
            if entry["status"] == "blocked":
                counts["blocked"] += 1
                gaps[entry["reason"]] += 1
            ledger.write(json.dumps(entry, ensure_ascii=True) + "\n")
    summary = {"version": VERSION, "extractor": EXTRACTOR_VERSION,
               "scope_override": scope, "max_chars": max_chars,
               **{k: counts[k] for k in ("tasks", "ready", "blocked", "detail", "summary", "empty")},
               "feed_reasons": dict(reasons), "blocked_reasons": dict(gaps),
               "unused_asset_keys": len(assets.keys()-seen), "judge_called": False}
    (out/"summary.json").write_text(json.dumps(summary, indent=2)+"\n", encoding="utf8")
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tasks", type=Path)
    parser.add_argument("--assets", type=Path, help="Trusted snapshot JSONL index")
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--greeting-scope", choices=["global", "per_card"])
    parser.add_argument("--max-chars", type=int)
    args = parser.parse_args()
    try:
        result = batch(args.tasks, args.assets, args.out, args.greeting_scope, args.max_chars)
    except (OSError, ValueError, csv.Error) as exc:
        parser.error(str(exc) if isinstance(exc, Gap) else type(exc).__name__)
    print(encode(result))


if __name__ == "__main__":
    main()
