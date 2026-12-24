"""V12 交付核查参考实现。只读本地 JSON，绝不执行指令、访问链接或渲染页面。"""
import json
import sys
from collections import Counter
from pathlib import Path
from html.parser import HTMLParser

VERSION = "v12.0-rc1"
STATES = ("pass", "fail", "unknown", "not_applicable", "not_evaluated")
SEMANTIC = {"handoff": "E2", "external": "L2", "app": "W2"}


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def loads(text):
    def unique(pairs):
        obj = dict(pairs)
        require(len(pairs) == len(obj), "JSON 键重复")
        return obj

    def reject(value):
        raise ValueError("无效 JSON 数值")

    return json.loads(text, object_pairs_hook=unique, parse_constant=reject)


def present(value):
    return isinstance(value, str) and bool(value.strip())


def format_state(raw):
    if raw is None:
        return "unknown"
    require(isinstance(raw, str), "raw 应为原始字符串")
    try:
        obj = loads(raw)
    except (ValueError, RecursionError):
        return "fail"
    return "pass" if isinstance(obj, dict) else "fail"


class SourceProbe(HTMLParser):
    """只识别 img/script 的显式网络 src。保留动态或相对引用的不确定性。"""
    def __init__(self):
        super().__init__()
        self.remote = self.ambiguous = False

    def handle_starttag(self, tag, attrs):
        if tag not in ("img", "script"):
            return
        for key, value in attrs:
            if key == "srcset":
                self.ambiguous = True
            if key == "src":
                value = (value or "").strip().lower()
                if value.startswith(("http://", "https://", "//")):
                    self.remote = True
                elif not value.startswith("data:"):
                    self.ambiguous = True


def static_src(item, bound):
    policy = item.get("ban_network_src")
    if policy is False:
        return "not_applicable", "no_src_rule"
    if policy is not True:
        return "unknown", "policy_not_confirmed"
    if not bound or not present(item.get("html_source")):
        return "unknown", "no_bound_source"
    probe = SourceProbe()
    try:
        probe.feed(item["html_source"])
        probe.close()
    except (ValueError, AssertionError):
        return "unknown", "parse_error"
    if probe.remote:
        return "fail", "explicit_network_src"
    if probe.ambiguous or item.get("html_complete") is not True:
        return "unknown", "uncertain_source"
    return "pass", "no_explicit_network_img_or_script_src"


def check_task(task):
    require(isinstance(task, dict) and present(task.get("id")), "缺少任务标识")
    targets = task.get("targets")
    require(isinstance(targets, list), "缺少核查对象清单")
    result = {"id": task["id"], "version": VERSION, "checks": [], "requests": []}
    seen = set()

    def add(path, code, state, reason):
        require(state in STATES and (path, code) not in seen, "未知状态或重复检查")
        seen.add((path, code))
        result["checks"].append(dict(path=path, check=code, state=state, reason=reason))

    add("$", "F1", format_state(task.get("raw")), "strict_json_object")
    for item in targets:
        require(isinstance(item, dict) and present(item.get("path")), "缺少对象路径")
        path, kind = item["path"], item.get("kind")
        require(kind in ("html", "handoff", "app", "external", "unresolved"), "未知对象类型")
        if kind == "unresolved":
            add(path, "route", "unknown", "unresolved_obligation")
            continue
        # 对象来自独立的任务要求或已核定路由。不能只枚举已有的成功回执。
        if kind == "html":
            # 证据提取与页面匹配由受信任的数据适配器完成。
            link, match = item.get("ref"), item.get("match")
            require(match in (None, "same", "different", "absent"), "未知页面关联状态")
            if not present(link):
                add(path, "H0", "fail" if item.get("source_complete") is True else "unknown",
                    "reference_missing")
            elif match in ("different", "absent"):
                add(path, "H0", "fail", "wrong_or_confirmed_absent")
            elif match != "same":
                add(path, "H0", "unknown", "unverified_binding")
            else:
                add(path, "H0", "pass", "same_version_bound")
            bound = result["checks"][-1]["state"] == "pass"
            add(path, "H1", *static_src(item, bound))
            mode = item.get("text_mode")
            require(mode in (None, "complete", "partial", "verified_empty"), "未知正文状态")
            text = item.get("detail")
            require(text is None or isinstance(text, str), "正文应为字符串")
            require(mode != "verified_empty" or not present(text), "空壳声明与正文冲突")
            if bound and mode == "complete" and present(text):
                add(path, "H2", "pass", "readable_detail")
            elif bound and mode == "verified_empty":
                add(path, "H2", "fail", "confirmed_empty_detail")
            else:
                add(path, "H2", "unknown", "insufficient_page_evidence")
            # 不传播未绑定、截断或未验证的详情。摘要由主评测按原字段保留。
            if result["checks"][-1]["state"] == "pass":
                result.setdefault("verified_text", {})[path] = text
            continue
        proof = item.get("evidence")
        if kind == "handoff":
            if not present(proof):
                state = "fail" if item.get("source_complete") is True else "unknown"
                add(path, "E1", state, "instruction_missing")
            else:
                add(path, "E1", "pass", "instruction_present")
            names, allowed = item.get("skills"), item.get("allowed")
            for value in (names, allowed):
                require(value is None or (isinstance(value, list) and all(map(present, value))),
                        "技能名应为非空字符串数组")
            if item.get("require_skill") is False and not names:
                add(path, "E3", "not_applicable", "skill_optional")
            elif not names and item.get("require_skill") is True and item.get("source_complete") is True:
                add(path, "E3", "fail", "required_skill_missing")
            elif not names and item.get("require_skill") is None:
                add(path, "E3", "unknown", "skill_obligation_unknown")
            elif not names or allowed is None:
                add(path, "E3", "unknown", "skill_evidence_incomplete")
            else:
                add(path, "E3", "pass" if set(names) <= set(allowed) else "fail", "catalog_membership")
            eligible = present(proof)
        elif kind == "app":
            receipt = item.get("receipt")
            require(receipt in (None, "success", "failure", "unmatched"), "未知回执状态")
            state = {"success": "pass", "failure": "fail"}.get(receipt, "unknown")
            add(path, "W1", state, "receipt_" + (receipt or "missing"))
            eligible = state == "pass" and present(proof)
        else:
            ref = item.get("ref")
            match = item.get("match")
            require(match in (None, "same", "different", "absent"), "未知目标关联状态")
            if not present(ref):
                state = "fail" if item.get("source_complete") is True else "unknown"
            else:
                state = {"same": "pass", "different": "fail", "absent": "fail"}.get(match, "unknown")
            add(path, "L1", state, "target_binding")
            eligible = state == "pass" and present(proof)
        code = SEMANTIC[kind]
        answer = item.get("review")
        if not eligible or not present(item.get("promise")):
            require(answer is None, "证据不足却提供语义结果")
            add(path, code, "unknown", "insufficient_evidence")
        elif answer is None:
            add(path, code, "not_evaluated", "pending_semantic_review")
            result["requests"].append(dict(task=task["id"], path=path, check=code,
                                           promise=item["promise"], evidence=proof))
        else:
            require(isinstance(answer, dict) and answer.get("task") == task["id"]
                    and answer.get("path") == path and answer.get("check") == code
                    and answer.get("state") in ("pass", "fail", "unknown")
                    and present(answer.get("reason")), "专项返回对象、状态或理由错误")
            add(path, code, answer["state"], answer["reason"])
    return result


def run(tasks):
    require(isinstance(tasks, list), "输入为任务数组")
    rows, ids, by_check = [], set(), {}
    uncertain = Counter()
    for task in tasks:
        row = check_task(task)
        require(row["id"] not in ids, "重复任务标识")
        ids.add(row["id"])
        rows.append(row)
        for check in row["checks"]:
            if check["reason"] in ("policy_not_confirmed", "skill_obligation_unknown", "unresolved_obligation") and check["check"] in ("H1", "E3", "route"):
                uncertain[check["check"]] += 1
            by_check.setdefault(check["check"], Counter())[check["state"]] += 1
    summary = {}
    for code, counts in by_check.items():
        judged = counts["pass"] + counts["fail"]
        applicable = judged + counts["unknown"] + counts["not_evaluated"] - uncertain[code]
        summary[code] = {s: counts[s] for s in STATES}
        summary[code].update(applicability_unknown=uncertain[code], applicable=applicable,
                             coverage=judged / applicable if applicable else None,
                             fail_rate=counts["fail"] / judged if judged else None)
    return dict(version=VERSION, tasks=len(rows), summary=summary, rows=rows)


if __name__ == "__main__":
    print(json.dumps(run(loads(Path(sys.argv[1]).read_text(encoding="utf8"))),
                     ensure_ascii=False, indent=2))
