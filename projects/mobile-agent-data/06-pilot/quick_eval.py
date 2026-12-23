#!/usr/bin/env python3
"""本地检查 / 已有裁判结果复算 / 显式内网裁判试评。Python 3.10+，无第三方依赖。"""
import argparse
import ast
import hashlib
import http.client
import json
import os
import re
import urllib.parse
import urllib.request
from collections import Counter
from decimal import Decimal, ROUND_HALF_UP
from fractions import Fraction
from pathlib import Path

VERSION = "output-pilot-0.1"


class Issue(Exception):
    pass


def check(condition, code):
    if not condition:
        raise Issue(code)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def strict_loads(raw):
    def reject_constant(_):
        raise Issue("BAD_NUMBER")

    def unique(pairs):
        obj = dict(pairs)
        check(len(obj) == len(pairs), "DUPLICATE_KEY")
        return obj

    value = json.loads(raw, parse_constant=reject_constant, object_pairs_hook=unique)
    dump(value).encode("utf8")
    return value


def read_spec(path):
    """Only read literals and coefficients. Never execute embedded code."""
    text = path.read_text(encoding="utf-8-sig")
    first, second = text.split("# 第二部分 ·", 1)
    prompt = first.split("# 第一部分 ·", 1)[1].split("\n", 1)[1].strip()
    prompt = prompt.removesuffix("---").strip() + "\n"
    meta = dict(re.findall(r'([\d,]+) 字符，sha256 `([0-9a-f]{16})`', first))
    check(meta.get(f"{len(prompt):,}") == digest(prompt.encode())[:16], "PROMPT_VERSION")
    design = second.split("\n", 1)[1].strip() + "\n"
    check(meta.get(f"{len(design):,}") == digest(design.encode())[:16], "DESIGN_VERSION")
    tree = ast.parse(design.split("```python\n", 1)[1].split("```", 1)[0])
    weights = {}
    for node in tree.body:
        if isinstance(node, ast.Assign):
            name = getattr(node.targets[0], 'id', '')
            if name.endswith('_WEIGHTS') or name == 'GATE_KEYS':
                weights[name.split('_')[0]] = ast.literal_eval(node.value)
    for group in "DASCGX":
        check(weights[group] and all(type(w) is int and w > 0 for w in weights[group].values()),
              "INVALID_WEIGHTS")
    coefficients = [int(re.search(r'(\d+)\*' + term + r'\b', design).group(1))
                    for term in ("mean_I", "S", "mean_a")]
    check(sum(coefficients) == 100 and set(weights['GATE']) <= weights['D'].keys(), "BAD_SPEC")
    return prompt, weights, coefficients


def nonblank(s):
    return isinstance(s, str) and bool(s.strip())


def extract(row):
    check(isinstance(row, dict), "BAD_ROW")
    out = row.get("output", row if "cards" in row else None)
    if out is None and row.get("messages"):
        last = row["messages"][-1]
        check(last.get("role") == "assistant" and not last.get("tool_calls"), "NO_FINAL_OUTPUT")
        out = last.get("content")
    if isinstance(out, str):
        out = strict_loads(out)
    check(isinstance(out, dict) and isinstance(out.get("cards"), list), "BAD_CARDS")
    return out


def prepare(output, profile):
    """Keep only fields for output scoring. Free text still needs private handling."""
    view = {k: output[k] for k in ("decision", "greeting", "greetingScope") if k in output}
    view.setdefault("greetingScope", profile.get("greetingScope"))
    view["cards"] = []
    flat, flags = [], set()
    if view["greetingScope"] not in ("per_card", "global"):
        flags.add("SCOPE_UNKNOWN")
    if "greeting" in view:
        check(view["greeting"] is None or isinstance(view["greeting"], str), "BAD_GREETING")
    if "decision" in view:
        check(view["decision"] in ("recommend", "no_recommend", "need_more_info"), "BAD_DECISION")
    if "decision" not in view:
        flags.add("DECISION_ABSENT")
    for i, card in enumerate(output["cards"]):
        check(isinstance(card, dict) and nonblank(card.get("cardType")), "BAD_CARD")
        typ = card["cardType"]
        check(all(card.get(k) is None or isinstance(card[k], str) for k in ("pageType", "greeting")),
              "BAD_CARD_FIELDS")
        branch = typ + "@" + str(card.get("pageType", ""))
        if profile.get("known") is not None and branch not in profile["known"]:
            flags.add("NEW_BRANCH")
        target = {k: card[k] for k in ("cardType", "pageType", "greeting") if k in card}
        view["cards"].append(target)
        skip_g = branch in profile.get("noGreeting", [])
        if view["greetingScope"] == "per_card" and skip_g and nonblank(card.get("greeting")):
            flags.add("UNEXPECTED_GREETING")
        if typ == "FEED_CARD":
            feed = card.get("feedInfo")
            check(isinstance(feed, dict) and "chips" not in card, "BAD_FEED")
            check(nonblank(feed.get("title")), "MISSING_TITLE")
            target["feedInfo"] = {k: feed[k] for k in ("title", "summary", "detailContent") if k in feed}
            summary, detail = feed.get("summary"), feed.get("detailContent")
            check(all(s is None or isinstance(s, str) for s in [summary, detail]), "BAD_BODY")
            kind = "detail" if nonblank(detail) else "summary_only" if nonblank(summary) else "missing"
            flat.append((i, f"c{i}.feed", kind, skip_g))
        else:
            chips = card.get("chips")
            check("feedInfo" not in card and isinstance(chips, list) and chips, "UNSUPPORTED_CARD")
            target["chips"] = []
            for j, chip in enumerate(chips):
                check(isinstance(chip, dict) and nonblank(chip.get("displayText")), "MISSING_TITLE")
                item = {k: chip[k] for k in ("displayText", "content") if k in chip}
                body = chip.get("content")
                action = chip.get("action") or {}
                check(isinstance(action, dict) and (body is None or isinstance(body, str)), "BAD_CHIP")
                mode = action.get("type")
                if mode is None and branch in profile.get("delegate", []):
                    mode = "delegate_request"
                check(mode in (None, "delegate_request", "open_artifact"), "UNKNOWN_ACTION")
                if mode:
                    item["action"] = {"type": mode}
                target["chips"].append(item)
                kind = "text" if nonblank(body) else (
                    "delegated" if mode == "delegate_request" else "missing" if mode else "unresolved")
                if kind == "unresolved":
                    flags.add("BODY_MODE_UNKNOWN")
                flat.append((i, f"c{i}.chip{j}", kind, skip_g))
    if view["greetingScope"] == "per_card" and nonblank(view.get("greeting")):
        flags.add("SCOPE_CONFLICT")
    if view["greetingScope"] == "global" and any(nonblank(c.get("greeting")) for c in view["cards"]):
        flags.add("SCOPE_CONFLICT")
    if not flat:
        flags.add("EMPTY_CARDS")
    return view, flat, flags


def average(xs):
    return sum(xs, Fraction()) / len(xs) if xs else None


def display(x):
    if x is None:
        return None
    return float((Decimal(x.numerator) / Decimal(x.denominator)).quantize(
        Decimal("0.01"), rounding=ROUND_HALF_UP))


def score(judge, view, flat, context, spec, strict=False):
    _, weights, (base, group, advanced) = spec

    check(isinstance(judge, dict), "BAD_JUDGE")
    check(not ({"total_score", "vetoes", "item_score"} & judge.keys()), "PREAGGREGATED_JUDGE")

    def points(obj, key, nullable=False):
        values = {}
        for name in weights[key]:
            part = obj[name]
            v = part["score"]
            check(isinstance(part["reason"], str), "BAD_REASON")
            check(v is None if nullable else type(v) is int and 0 <= v <= 4, "BAD_" + key)
            values[name] = v
        return values

    def unit(values, key):
        ws = weights[key]
        return Fraction(sum(values[k] * w for k, w in ws.items()), 4 * sum(ws.values()))

    items = judge["items"]
    check(isinstance(items, list) and len(items) == len(flat), "COUNT_MISMATCH")
    s = points(judge["decision"], "S")
    check(flat or s["S2"] == s["S3"] == 0, "BAD_EMPTY_SET")
    check(len(flat) != 1 or s["S2"] == 4, "BAD_SINGLE_SET")
    scope = view["greetingScope"]
    check(scope in ("per_card", "global"), "SCOPE_UNKNOWN")
    basic, extra, bodies, greetings, rows = [], [], [], [], []
    seen = {}
    rank_only = False
    for rank, (item, (i, key, kind, skip)) in enumerate(zip(items, flat), 1):
        check(type(item.get("rank")) is int and item["rank"] == rank, "RANK_MISMATCH")
        if "item_key" in item or strict:
            check(item.get("item_key") == key, "KEY_MISMATCH")
        else:
            rank_only = True
        d, a = points(item["scores"], "D"), points(item["advanced"], "A")
        check(d["D1"] == 4 and "A4" not in item["advanced"], "WRONG_RUBRIC")
        veto = [k for k in weights["GATE"] if d[k] == 0]
        basic.append(0 if veto else unit(d, "D"))
        extra.append(0 if veto else unit(a, "A"))
        cq = item["content_quality"]
        status = cq["status"]
        expected = {"missing": "missing", "delegated": "not_applicable"}.get(kind, "scored")
        check(status == expected and isinstance(cq.get("status_reason"), str), "BODY_STATUS")
        c = points(cq, "C", status == "not_applicable")
        if status != "not_applicable":
            check(status != "missing" or not any(c.values()), "MISSING_NONZERO")
            bodies.append(100 * unit(c, "C"))
        if scope == "per_card":
            g = points(item["greeting"], "G")
            check(nonblank(view["cards"][i].get("greeting")) or not any(g.values()), "ABSENT_G")
            check(seen.setdefault(i, g) == g, "CARD_G_MISMATCH")
            if not skip:
                greetings.append(unit(g, "G"))
        else:
            check(item.get("greeting") is None, "BAD_GLOBAL")
        rows.append(dict(key=key, veto=veto, status=status, evidence=kind,
                         content=None if status == "not_applicable" else display(bodies[-1])))
    if scope == "global":
        g = points(judge["greeting"], "G")
        check(nonblank(view.get("greeting")) or not any(g.values()), "ABSENT_G")
        check(flat or g["G2"] == 0, "EMPTY_G2")
        greetings.append(unit(g, "G"))
    else:
        check(judge.get("greeting") is None, "BAD_PER_CARD")
    no_x = "extraInfo" not in context
    x = points(judge["context_quality"], "X", no_x)
    title = base * (average(basic) or 0) + group * unit(s, "S") + advanced * (average(extra) or 0)
    delivered = sum(r["status"] == "scored" for r in rows)
    return dict(title=display(title), content=display(average(bodies)),
                greeting=display(average(greetings)) if flat or scope == "global" else 0,
                context=None if no_x else display(unit(x, "X")),
                body_applicable=len(bodies), body_scored=delivered,
                alignment="rank_only" if rank_only else "keyed", items=rows)


def dump(obj):
    return json.dumps(obj, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def ask(args, prompt, context, view, flat):
    keys = [item[1] for item in flat]
    instruction = ("\n本次采用试用版传输协议。items 每项额外返回 item_key，依照以下展示顺序与对象位置逐一对应。"
                   "同卡共用引导语判定，其他维度和评分方法不变。位置列表为 " + dump(keys))
    payload = {"model": args.model, "temperature": 0, "messages": [
        {"role": "system", "content": prompt + instruction},
        {"role": "user", "content": dump({"input": context, "output": view})}]}
    headers = {"Content-Type": "application/json"}
    token = os.getenv("PILOT_API_KEY")
    if token:
        headers["Authorization"] = "Bearer " + token
    req = urllib.request.Request(args.endpoint, data=dump(payload).encode(), headers=headers)
    client = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect)
    with client.open(req, timeout=args.timeout) as response:
        result = strict_loads(response.read())
    choice = result["choices"][0]
    check(choice.get("finish_reason") in ("stop", None), "INCOMPLETE_RESPONSE")
    return strict_loads(choice["message"]["content"])


def run(args):
    spec = read_spec(args.spec) if args.spec else None
    profile = strict_loads(args.profile.read_text("utf-8-sig")) if args.profile else {}
    check(isinstance(profile, dict) and set(profile) <= {
        "version", "greetingScope", "noGreeting", "delegate", "known"}, "BAD_PROFILE")
    for name in ("noGreeting", "delegate", "known"):
        check(isinstance(profile.get(name, []), list) and
              all(nonblank(v) for v in profile.get(name, [])), "BAD_PROFILE")
    if profile:
        check(profile.get("greetingScope", "per_card") in ("per_card", "global"), "BAD_SCOPE")
        check(nonblank(profile.get("version")), "PROFILE_VERSION")
    if args.endpoint:
        check(args.timeout > 0, "TIMEOUT_INVALID")
        check(profile.get("known"), "NEED_KNOWN_BRANCHES")
        u = urllib.parse.urlsplit(args.endpoint)
        check(args.model and spec and args.limit > 0 and u.hostname and not u.username
              and not u.query and not u.fragment and (u.scheme == "https" or
              (u.scheme == "http" and u.hostname in ("127.0.0.1", "::1", "localhost"))),
              "NEED_HTTPS_MODEL_SPEC_LIMIT")
    args.out.mkdir(mode=0o700, parents=True, exist_ok=False)
    counts, reasons, flags, kinds, branches = (Counter() for _ in range(5))
    by_scene = {}
    body_scores = {}
    totals = Counter()
    raw_hash = hashlib.sha256()
    with args.source.open("rb") as src, (args.out / "rows.jsonl").open("x", encoding="utf8") as detail:
        for lineno, line in enumerate(src, 1):
            raw_hash.update(line)
            record = {"line": lineno}
            stage = "input"
            try:
                row = strict_loads(line.decode("utf-8-sig"))
                out = extract(row)
                for card in out["cards"]:
                    if isinstance(card, dict) and nonblank(card.get("cardType")):
                        branch = card["cardType"] + "@" + str(card.get("pageType", ""))
                        branches[branch] += 1
                view, flat, marks = prepare(out, profile)
                context = row.get("input")
                if not isinstance(context, dict) or not context:
                    marks.add("NO_CONTEXT")
                if not flat and not view.get("decision"):
                    marks.add("EMPTY_DECISION_UNKNOWN")
                scene = row.get("task_type")
                if scene not in ("home", "space"):
                    scene = "other_or_unknown"
                record.update(scene=scene, n=len(flat), flags=sorted(marks))
                totals["structurally_readable"] += 1
                totals["items"] += len(flat)
                kinds.update(k for _, _, k, _ in flat)
                flags.update(marks)
                stage = "judge"
                if not spec or ("judge" not in row and not args.endpoint):
                    raise Issue("NO_SPEC" if not spec else "NO_JUDGE")
                check(isinstance(context, dict) and bool(context), "NO_CONTEXT")
                check(not marks & {"SCOPE_UNKNOWN", "NEW_BRANCH", "BODY_MODE_UNKNOWN",
                                   "SCOPE_CONFLICT"}, "MAPPING_NEEDED")
                check(flat or view.get("decision") in ("no_recommend", "need_more_info", "recommend"),
                      "EMPTY_DECISION_UNKNOWN")
                live = "judge" not in row
                if live:
                    check(totals["calls"] < args.limit, "CALL_LIMIT")
                    totals["calls"] += 1
                    stage = "request"
                    judge = ask(args, spec[0], context, view, flat)
                else:
                    judge = row["judge"]
                stage = "judge"
                record["judge"] = judge
                record["source"] = "endpoint" if live else "replay"
                result = score(judge, view, flat, context, spec, strict=live)
                record.update(status="scored", result=result)
                totals["scored_items"] += len(flat)
                totals["applicable"] += result["body_applicable"]
                totals["delivered"] += result["body_scored"]
                bucket = (scene, "cards" if flat else "empty", record["source"], result["alignment"])
                by_scene.setdefault(bucket, []).append({k: result[k] for k in
                                                        ("title", "content", "greeting", "context")})
                for item in result["items"]:
                    if item["content"] is not None:
                        body_scores.setdefault((*bucket, item["evidence"]), []).append(item["content"])
            except (Issue, ValueError, TypeError, KeyError, AttributeError, IndexError, OSError,
                    RecursionError, http.client.HTTPException) as exc:
                reason = str(exc) if isinstance(exc, Issue) else stage.upper() + "_ERROR"
                waiting = reason in ("NO_SPEC", "NO_JUDGE", "MAPPING_NEEDED", "NO_CONTEXT",
                                     "CALL_LIMIT", "EMPTY_DECISION_UNKNOWN")
                record.update(status="not_evaluated" if waiting else stage + "_error", reason=reason)
                reasons[reason] += 1
            counts[record["status"]] += 1
            detail.write(dump(record) + "\n")
    def metric(rows, key):
        xs = [row[key] for row in rows if row[key] is not None]
        return dict(n=len(xs), mean=round(sum(xs)/len(xs), 2) if xs else None)

    summary = dict(version=VERSION, mode="trial", data_sha256=raw_hash.hexdigest(),
                   call_limit=args.limit, timeout=args.timeout,
                   spec_sha256=digest(args.spec.read_bytes()) if args.spec else None,
                   profile=profile, model=args.model, script_sha256=digest(Path(__file__).read_bytes()),
                   tasks=sum(counts.values()), statuses=counts, totals=totals, reasons=reasons,
                   flags=flags, body_kinds=kinds, card_branches=branches,
                   scores=[dict(scene=k[0], kind=k[1], source=k[2], alignment=k[3],
                                **{m: metric(v, m) for m in ("title", "content", "greeting", "context")})
                           for k, v in by_scene.items()],
                   content_by_evidence=[dict(scene=k[0], source=k[2], alignment=k[3], evidence=k[4],
                                             n=len(v), mean=round(sum(v)/len(v), 2))
                                        for k, v in body_scores.items()])
    (args.out / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), "utf8")
    lines = ["# 最终输出试评 · 仅供内部排查", "",
             f"共 {sum(counts.values())} 条，结构可读 {totals['structurally_readable']} 条，"
             f"评分成功 {counts['scored']} 条，裁判调用 {totals['calls']} 次。",
             "未评分行不补零。示例、不同版本和真实数据请分别运行。", "",
             "## 未评分原因（任务数）", ""]
    lines += [f"- {k} · {v}" for k,v in reasons.items()] or ["无"]
    lines += ["", "## 结构检查（任务数，可重叠）", ""]
    lines += [f"- {k} · {v}" for k,v in flags.items()] or ["无"]
    lines += ["", "## 结构可读条目的正文来源", ""]
    lines += [f"- {k} · {v}" for k,v in kinds.items()] or ["无条目"]
    lines += ["", "## 评分成功的任务", "",
              "各列显示任务均分和有效任务数，空卡单列。rank_only 仅核对顺序编号，无法排除等长错配。", "",
              "|场景|类型|来源|对齐|标题|正文|引导语|上下文|", "|---|---|---|---|---:|---:|---:|---:|"]
    for g in summary["scores"]:
        cols = [f"{m['mean']} ({m['n']})" if m['n'] else "—"
                for m in [g["title"], g["content"], g["greeting"], g["context"]]]
        lines.append("|{scene}|{kind}|{source}|{alignment}|".format(**g) + "|".join(cols) + "|")
    lines += ["", f"已评分条目 {totals['scored_items']}，正文适用 {totals['applicable']}，"
              f"有可评正文 {totals['delivered']}。仅摘要也属于有可评正文。按证据来源拆分的条目分见 summary.json，避免把摘要分当作全文分。"]
    (args.out / "report.md").write_text("\n".join(lines) + "\n", "utf8")
    print(lines[2], "详见 report.md")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("source", type=Path, help="只读 JSONL")
    ap.add_argument("--out", required=True, type=Path, help="新建私有输出目录")
    ap.add_argument("--spec", type=Path, help="本地完整规范 Markdown，不执行内嵌代码")
    ap.add_argument("--profile", type=Path, help="当前批次已确认的映射 JSON")
    ap.add_argument("--endpoint", help="显式授权的内网 Chat Completions 完整 URL，默认不联网")
    ap.add_argument("--model")
    ap.add_argument("--limit", type=int, default=0, help="本次最多请求次数，默认 0")
    ap.add_argument("--timeout", type=int, default=120)
    args = ap.parse_args()
    os.umask(0o077)
    try:
        run(args)
    except FileExistsError:
        ap.error("输出目录已存在，请另选新目录")
    except Issue as exc:
        ap.error(str(exc))
    except (ValueError, AttributeError, KeyError, SyntaxError, IndexError, TypeError):
        ap.error("规范或映射文件格式不匹配，请检查版本")


if __name__ == "__main__":
    main()
