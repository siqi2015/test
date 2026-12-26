# -*- coding: utf-8 -*-
"""
build_eval_csv_pairs.py — 把 extract_output/content_N.md 与 model_a-result/output_content_N.md
配对整合成评测平台可直接上传的 CSV（列：clienttime / content / modeloutput）。

modeloutput 净化沿用 build_eval_csv.py 的策略：
  原样 → 去 markdown 围栏 → 数组包装拆首元素 → 花括号截取，取第一个含 cards 的合法 JSON 对象。
无有效产出的样本默认剔除并在报告中列出（--keep-bad 可保留）。

用法：python build_eval_csv_pairs.py [--keep-bad]
"""
import csv
import json
import os
import re
import sys

sys.stdout.reconfigure(encoding="utf-8")

EVAL_DIR = r"C:\eval-system"
IN_DIR = os.path.join(EVAL_DIR, "extract_output")
OUT_DIR = os.path.join(EVAL_DIR, "model_a-result", "model_a-result")
OUT_CSV = os.path.join(EVAL_DIR, "model_a_eval.csv")
FIELDS = ["clienttime", "content", "modeloutput"]


def strip_fence(t):
    t = t.strip()
    m = re.match(r"^```[a-zA-Z0-9_-]*\s*", t)
    if m:
        t = t[m.end():]
    if t.rstrip().endswith("```"):
        t = t.rstrip()[:-3]
    return t.strip()


def sanitize_output(text):
    """返回 (json_text|None, 策略名)。"""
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


def read_text(p):
    with open(p, "r", encoding="utf-8-sig", errors="replace") as f:
        return f.read()


def main():
    keep_bad = "--keep-bad" in sys.argv

    in_files = {int(m.group(1)): f for f in os.listdir(IN_DIR)
                if (m := re.fullmatch(r"content_(\d+)\.md", f))}
    out_files = {int(m.group(1)): f for f in os.listdir(OUT_DIR)
                 if (m := re.fullmatch(r"output_content_(\d+)\.md", f))}

    print(f"输入文件: {len(in_files)} | 输出文件: {len(out_files)}")
    only_in = sorted(set(in_files) - set(out_files))
    only_out = sorted(set(out_files) - set(in_files))
    if only_in or only_out:
        print(f"  仅有输入无输出: {only_in}")
        print(f"  仅有输出无输入: {only_out}")

    rows, bad = [], []
    ids = sorted(set(in_files) & set(out_files))
    for n in ids:
        content = read_text(os.path.join(IN_DIR, in_files[n])).strip()
        raw_out = read_text(os.path.join(OUT_DIR, out_files[n]))
        cleaned, how = sanitize_output(raw_out)

        if not content:
            bad.append((n, "content 为空"))
            continue
        if cleaned is None:
            bad.append((n, f"无有效产出 (策略={how}, 原文长度={len(raw_out)})"))
            if not keep_bad:
                continue
            cleaned = raw_out

        n_cards = len(json.loads(cleaned).get("cards", []))
        rows.append({"clienttime": str(n), "content": content, "modeloutput": cleaned})
        print(f"  #{n:<4} content={len(content):<6} output={len(cleaned):<6} cards={n_cards:<2} via={how}")

    with open(OUT_CSV, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(rows)

    print(f"\n已生成: {OUT_CSV}")
    print(f"可评测记录: {len(rows)} / {len(ids)} | 文件大小: {os.path.getsize(OUT_CSV)} bytes")
    if bad:
        print(f"\n剔除/异常 {len(bad)} 条:")
        for n, why in bad:
            print(f"  - #{n}: {why}")
    else:
        print("异常: 无")


if __name__ == "__main__":
    main()
