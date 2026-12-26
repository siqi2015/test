#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
build_eval_csv.py — 把原始轨迹 JSONL 转成评测平台可直接上传的 CSV。
（用于 test_v2.jsonl → test_v2.csv 这类「raw 轨迹」数据）

提取规则：
  content     = messages 第一轮的 system prompt + user prompt
                （丢弃后续 assistant / tool 工具调用轮次）
  modeloutput = llmoutput 的 choices[].delta.content，再做「剥离 markdown 围栏 +
                截取首个完整 JSON 对象」的净化，得到可被评分 Prompt 解析的纯 JSON 串
  clienttime  = "{day}_{fp}"（原数据无该字段，用 day+fp 保证可追溯）

输出：与输入文件同目录，同名 .csv（UTF-8 BOM + 逗号分隔，与平台 eval_results_*.csv 同构）

用法：
  python build_eval_csv.py [输入jsonl] [--keep-bad]
    --keep-bad  保留无有效产出的样本（默认剔除，并在报告里列出）
"""
import csv
import json
import os
import re
import sys

DEFAULT_IN = os.path.join(
    r"C:\workspace\inputs\dataset_a",
    "test_v2", "test_v2.jsonl")
FIELDS = ["clienttime", "content", "modeloutput"]
_DECODER = json.JSONDecoder()


def extract_content(msgs):
    """取第一轮 system + user 作为 content。"""
    sys_msg = user_msg = ""
    for m in msgs:
        role = m.get("role")
        c = m.get("content", "")
        if not isinstance(c, str):
            c = json.dumps(c, ensure_ascii=False)
        if role == "system" and not sys_msg:
            sys_msg = c
        elif role == "user" and not user_msg:
            user_msg = c
        if sys_msg and user_msg:
            break
    parts = [x.strip() for x in (sys_msg, user_msg) if x.strip()]
    return "\n\n".join(parts)


def extract_raw_output(raw_llmoutput):
    """从 llmoutput(OpenAI 流式响应) 抽出纯文本。"""
    try:
        lo = json.loads(raw_llmoutput)
    except (json.JSONDecodeError, TypeError):
        return str(raw_llmoutput or "")
    if isinstance(lo, dict) and "choices" in lo:
        chunks = []
        for ch in lo.get("choices", []):
            delta = ch.get("delta") or {}
            msg = ch.get("message") or {}
            txt = delta.get("content") or msg.get("content") or ch.get("text") or ""
            if isinstance(txt, list):
                txt = "".join(
                    x.get("text", "") if isinstance(x, dict) else str(x) for x in txt
                )
            chunks.append(txt or "")
        return "".join(chunks)
    return json.dumps(lo, ensure_ascii=False)


def strip_fence(t):
    t = t.strip()
    m = re.match(r"^```[a-zA-Z0-9_-]*\s*", t)
    if m:
        t = t[m.end():]
    if t.rstrip().endswith("```"):
        t = t.rstrip()[:-3]
    return t.strip()


def sanitize_output(text):
    """
    净化成可被 json.loads 直接解析的 JSON 串。返回 (json_text|None, 策略名)。
    策略顺序：原样 → 去 markdown 围栏 → 数组包装拆首元素 → 花括号截取。
    """
    if not text or not text.strip():
        return None, "empty"
    raw = text.strip()
    candidates = [("raw", raw)]
    fenced = strip_fence(raw)
    if fenced != raw:
        candidates.append(("fence", fenced))
    cand_map = dict(candidates)
    for name in ("raw", "fence"):
        s = cand_map.get(name)
        if not s:
            continue
        if s.startswith("[") and s.rstrip().endswith("]"):
            try:
                arr = json.loads(s)
                if isinstance(arr, list) and arr and isinstance(arr[0], dict) and "cards" in arr[0]:
                    candidates.append((name + "+unwrap", json.dumps(arr[0], ensure_ascii=False)))
            except (json.JSONDecodeError, TypeError):
                pass
    i, k = fenced.find("{"), fenced.rfind("}")
    if i != -1 and k > i:
        candidates.append(("brace_slice", fenced[i:k + 1]))
    for name, s in candidates:
        try:
            obj = json.loads(s)
        except (json.JSONDecodeError, TypeError):
            continue
        if isinstance(obj, dict) and "cards" in obj:
            return json.dumps(obj, ensure_ascii=False), name
    return None, "unparsable"


def main():
    argv = [a for a in sys.argv[1:] if not a.startswith("--")]
    keep_bad = "--keep-bad" in sys.argv
    src = argv[0] if argv else DEFAULT_IN

    if not os.path.exists(src):
        print(f"输入文件不存在: {src}")
        sys.exit(1)

    out_csv = os.path.splitext(src)[0] + ".csv"
    rows, bad = [], []

    with open(src, "r", encoding="utf-8-sig") as f:
        lines = [ln for ln in f if ln.strip()]

    for idx, line in enumerate(lines, 1):
        try:
            o = json.loads(line)
        except json.JSONDecodeError as e:
            bad.append((idx, "-", f"JSON解析失败: {e}"))
            continue
        try:
            msgs = json.loads(o["llminput"]).get("messages", [])
        except (json.JSONDecodeError, KeyError, TypeError) as e:
            bad.append((idx, "-", f"llminput 解析失败: {e}"))
            msgs = []

        content = extract_content(msgs)
        raw_out = extract_raw_output(o.get("llmoutput", ""))
        cleaned, how = sanitize_output(raw_out)
        clienttime = f'{o.get("day", "")}_{o.get("fp", "")}'

        if not content:
            bad.append((idx, clienttime, "content 为空"))
            continue
        if cleaned is None:
            fr = "-"
            try:
                fr = json.loads(o["llmoutput"])["choices"][0].get("finishReason", "-")
            except Exception:
                pass
            bad.append((idx, clienttime,
                        f"无有效产出 (策略={how}, finishReason={fr}, "
                        f"原文长度={len(raw_out)}, 顶层cards={o.get('n_cards')})"))
            if not keep_bad:
                continue
            cleaned = raw_out

        n_cards = len(json.loads(cleaned).get("cards", []))
        rows.append({"clienttime": clienttime, "content": content, "modeloutput": cleaned})
        print(f'  #{idx:<5} {clienttime:<26} {str(o.get("cospaceName"))[:8]:<10} '
              f'content={len(content):<6} output={len(cleaned):<6} cards={n_cards:<2} via={how}')

    with open(out_csv, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(rows)

    print(f"\n已生成: {out_csv}")
    print(f"可评测记录: {len(rows)} / {len(lines)} | 文件大小: {os.path.getsize(out_csv)} bytes")
    if bad:
        print(f"\n剔除/异常 {len(bad)} 条:")
        for idx, ct, why in bad:
            print(f"  - 行{idx} [{ct}] {why}")


if __name__ == "__main__":
    main()
