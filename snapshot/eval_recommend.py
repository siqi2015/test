#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
# 主动推荐评测脚本
# 读取CSV中content(输入)和modeloutput(输出)，直连本地 codeagent API（OpenAI Chat Completions 兼容格式）进行评测。
#
# 用法: python eval_recommend.py [start] [end]
#   无参数    评测全部行
#   5         只评测前5行
#   10 20     评测第10到20行(含)
#
# 结果输出:
#   results/eval_results_20261026.csv   每行评分摘要
#   results/eval_detail_20261026.jsonl  每行完整评测JSON(含raw_response)

import csv
import json
import os
import re
import sys
import time

import requests
from json_repair import repair_json
from tqdm import tqdm

CSV_PATH = r"C:\eval-data\20261031.csv"
PROMPT_PATH = "璇玑feed评测Prompt_feed.md"
OUTPUT_DIR = "results"
OUTPUT_CSV = os.path.join(OUTPUT_DIR, "eval_results_20261031.csv")
OUTPUT_DETAIL = os.path.join(OUTPUT_DIR, "eval_detail_20261031.jsonl")

API_URL = "http://127.0.0.1:8080/v1/chat/completions"
# 注意：GLM-5.3 系列"始终思考"且思考量会耗尽任意 max_tokens 预算（实测 16k/32k 均被
# 烧光、正文仅 3 字符），评测任务不可用；GLM-5.2 支持关闭思考，实测约 35s 出完整结果。
# 如需换模型：改为 5.3/推理型时须将 REQUEST_THINKING 置 None（否则上游 400）。
MODEL = "glm-5.2"
REQUEST_THINKING = {"type": "disabled"}  # 关闭思考，评测打分不需要推理链
MAX_OUTPUT_TOKENS = 16000
# 推理型模型在输出前会长时间思考（流上无字节流动），超时必须给足
REQUEST_TIMEOUT = 600
MAX_RETRIES = 3
RETRY_BACKOFF = 5


def load_eval_prompt() -> str:
    with open(PROMPT_PATH, "r", encoding="utf-8") as f:
        return f.read().strip()


def read_csv_rows() -> list[dict]:
    with open(CSV_PATH, "r", encoding="utf-8") as f:
        reader = csv.DictReader(f, delimiter="|")
        return list(reader)


def build_user_message(row: dict) -> str:
    content = row.get("content", "")
    modeloutput_raw = row.get("modeloutput", "")
    try:
        output_obj = json.loads(modeloutput_raw)
    except json.JSONDecodeError:
        output_obj = modeloutput_raw
    payload = {"input": content, "output": output_obj}
    return json.dumps(payload, ensure_ascii=False)


def call_codeagent(instructions: str, user_message: str) -> str:
    """直连本地 codeagent API（OpenAI Chat Completions 兼容），流式收集回复文本。"""
    body = {
        "model": MODEL,
        "messages": [
            {"role": "system", "content": instructions},
            {"role": "user", "content": user_message},
        ],
        "stream": True,
        "max_tokens": MAX_OUTPUT_TOKENS,
    }
    if REQUEST_THINKING:
        body["thinking"] = REQUEST_THINKING
    resp = requests.post(
        API_URL, json=body, stream=True, timeout=REQUEST_TIMEOUT,
        headers={"Content-Type": "application/json"},
    )
    # 关键：强制UTF-8编码，否则中文会被解码成Latin-1导致JSON损坏
    if not resp.encoding or resp.encoding.lower() == "iso-8859-1":
        resp.encoding = "utf-8"
    resp.raise_for_status()

    # 兼容两种返回：整包 JSON（服务器忽略 stream 时）与 SSE 流式
    content_type = (resp.headers.get("Content-Type") or "").lower()
    if "application/json" in content_type and "event-stream" not in content_type:
        data = resp.json()
        return data["choices"][0]["message"]["content"]

    text_parts: list[str] = []
    for line in resp.iter_lines(decode_unicode=True):
        if not line or not line.startswith("data:"):
            continue
        data_str = line[5:].strip()
        if data_str == "[DONE]":
            break
        try:
            evt = json.loads(data_str)
        except json.JSONDecodeError:
            continue
        try:
            delta = evt["choices"][0]["delta"]
        except (KeyError, IndexError, TypeError):
            continue
        # 只要 content 增量；reasoning_content（思考过程）不计入结果
        piece = delta.get("content") if isinstance(delta, dict) else None
        if piece:
            text_parts.append(piece)
    return "".join(text_parts)


def _fix_raw_quotes(s: str) -> str:
    """修复 JSON 字符串值内的未转义引号/换行（状态机：字符串内的裸 " 若其后首个
    非空白字符不是结构符（, } ] :），视为内容引号并转义；字符串内裸换行替换为 \\n）。
    典型场景：模型输出 "evidence": ["...制作"洛克王国"轻应用"] 这类值内裸引号。"""
    out = []
    in_str = False
    i, n = 0, len(s)
    while i < n:
        ch = s[i]
        if not in_str:
            if ch == '"':
                in_str = True
            out.append(ch)
            i += 1
            continue
        # 在字符串内
        if ch == "\\" and i + 1 < n:  # 合法转义原样保留
            out.append(ch)
            out.append(s[i + 1])
            i += 2
            continue
        if ch == '"':
            j = i + 1
            while j < n and s[j] in " \t\r\n":
                j += 1
            if j >= n or s[j] in ",}]:":  # 结构性收尾引号
                in_str = False
                out.append('"')
            else:  # 值内裸引号 → 转义
                out.append('\\"')
            i += 1
            continue
        if ch == "\n":  # 字符串内裸换行
            out.append("\\n")
            i += 1
            continue
        if ch == "\r":
            i += 1
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def _dict_quality(d) -> int:
    """候选结果质量分：必需键越多越好（多候选择优）。"""
    if not isinstance(d, dict):
        return -1
    keys = ("total_score", "basic_score", "advanced_score", "items", "greeting",
            "decision", "veto_triggered", "summary", "confidence")
    q = sum(1 for k in keys if k in d)
    if isinstance(d.get("items"), list) and d["items"]:
        q += 1
    return q


def extract_json(text: str) -> dict | None:
    text = text.strip()
    candidates = []

    def _try(block: str):
        block = block.strip()
        if not block:
            return
        try:
            candidates.append(json.loads(block))
        except json.JSONDecodeError:
            pass
        try:
            candidates.append(json.loads(_fix_raw_quotes(block)))
        except json.JSONDecodeError:
            pass
        try:
            repaired = repair_json(block, return_objects=True)
            if isinstance(repaired, dict):
                candidates.append(repaired)
        except Exception:
            pass

    # 1. 整体
    _try(text)
    # 2. markdown 代码块
    m = re.search(r"```(?:json)?\s*\n?(.*?)```", text, re.DOTALL)
    if m:
        _try(m.group(1))
    # 3. 花括号截取
    first = text.find("{")
    last = text.rfind("}")
    if first != -1 and last != -1 and last > first:
        _try(text[first : last + 1])

    if not candidates:
        return None
    return max(candidates, key=_dict_quality)


def evaluate_row(instructions: str, row: dict, idx: int) -> dict:
    clienttime = row.get("clienttime", "")
    user_message = build_user_message(row)
    last_error = None
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            raw_text = call_codeagent(instructions, user_message)
            parsed = extract_json(raw_text)
            return {
                "clienttime": clienttime,
                "row_index": idx,
                "raw_response": raw_text,
                "parsed": parsed,
                "error": None if parsed else "json_parse_failed",
            }
        except Exception as e:
            last_error = str(e)
            tqdm.write(f"  [行{idx}] 第{attempt}次失败: {e}")
            if attempt < MAX_RETRIES:
                time.sleep(RETRY_BACKOFF)
    return {
        "clienttime": clienttime,
        "row_index": idx,
        "raw_response": "",
        "parsed": None,
        "error": f"all_retries_failed: {last_error}",
    }


def get_val(parsed, *keys) -> str:
    if not parsed:
        return ""
    obj = parsed
    for k in keys:
        if isinstance(obj, dict):
            obj = obj.get(k)
        else:
            return ""
        if obj is None:
            return ""
    if isinstance(obj, dict):
        return str(obj.get("score", ""))
    return str(obj)


def main():
    start_idx = 0
    end_idx = None
    if len(sys.argv) >= 2:
        n = int(sys.argv[1])
        if len(sys.argv) >= 3:
            start_idx = n - 1
            end_idx = int(sys.argv[2])
        else:
            end_idx = n

    os.makedirs(OUTPUT_DIR, exist_ok=True)

    print("加载评测Prompt...")
    instructions = load_eval_prompt()
    print(f"  长度: {len(instructions)} 字符")

    print("读取CSV...")
    rows = read_csv_rows()
    if end_idx is not None:
        rows = rows[start_idx:end_idx]
    print(f"  本次评测 {len(rows)} 行 (index {start_idx}..{start_idx + len(rows) - 1})")

    done_keys: set[str] = set()
    if os.path.exists(OUTPUT_CSV):
        with open(OUTPUT_CSV, "r", encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                done_keys.add(r.get("clienttime", ""))
        if done_keys:
            print(f"  已完成 {len(done_keys)} 行，将跳过")

    csv_exists = os.path.exists(OUTPUT_CSV)
    fout_csv = open(OUTPUT_CSV, "a", encoding="utf-8-sig", newline="")
    fieldnames = [
        "clienttime", "basic_score", "advanced_score", "total_score",
        "veto_triggered", "confidence", "summary", "num_items",
        "greeting_score", "decision_score", "error",
        "content", "modeloutput",
    ]
    writer = csv.DictWriter(fout_csv, fieldnames=fieldnames)
    if not csv_exists:
        writer.writeheader()

    fout_jsonl = open(OUTPUT_DETAIL, "a", encoding="utf-8")

    success_count = 0
    fail_count = 0
    t0 = time.time()

    pbar = tqdm(rows, desc="评测", unit="行", ncols=90,
                bar_format="{l_bar}{bar}| {n_fmt}/{total_fmt} [{elapsed}<{remaining}, {rate_fmt} {postfix}]")
    for i, row in enumerate(pbar):
        global_idx = start_idx + i
        clienttime = row.get("clienttime", "")
        if clienttime in done_keys:
            continue

        row_start = time.time()
        result = evaluate_row(instructions, row, global_idx)
        row_time = time.time() - row_start
        parsed = result.get("parsed")
        error = result.get("error")

        fout_jsonl.write(json.dumps(result, ensure_ascii=False) + "\n")
        fout_jsonl.flush()

        row_out = {
            "clienttime": clienttime,
            "content": row.get("content", ""),
            "modeloutput": row.get("modeloutput", ""),
            "basic_score": get_val(parsed, "basic_score") if isinstance(parsed, dict) else "",
            "advanced_score": get_val(parsed, "advanced_score") if isinstance(parsed, dict) else "",
            "total_score": get_val(parsed, "total_score") if isinstance(parsed, dict) else "",
            "veto_triggered": str(parsed.get("veto_triggered", "")) if isinstance(parsed, dict) else "",
            "confidence": parsed.get("confidence", "") if isinstance(parsed, dict) else "",
            "summary": parsed.get("summary", "") if isinstance(parsed, dict) else "",
            "num_items": len(parsed.get("items", [])) if isinstance(parsed, dict) else "",
            "greeting_score": get_val(parsed, "greeting", "greeting_score") if isinstance(parsed, dict) else "",
            "decision_score": get_val(parsed, "decision", "decision_score") if isinstance(parsed, dict) else "",
            "error": error or "",
        }
        writer.writerow(row_out)
        fout_csv.flush()

        if parsed and isinstance(parsed, dict):
            success_count += 1
            ts = parsed.get("total_score", "?")
            pbar.set_postfix_str(f"行{global_idx} 总分{ts} 用时{row_time:.0f}s")
        else:
            fail_count += 1
            pbar.set_postfix_str(f"行{global_idx} 失败 err={error} 用时{row_time:.0f}s")

    pbar.close()
    fout_csv.close()
    fout_jsonl.close()

    elapsed = time.time() - t0
    total_done = success_count + fail_count
    print(f"\n{'='*50}")
    print(f"完成! 成功 {success_count}, 失败 {fail_count}, 耗时 {elapsed:.0f}s ({elapsed/60:.1f}min)")
    if total_done:
        print(f"平均每行 {elapsed/total_done:.1f}s")
    print(f"结果文件:\n  {OUTPUT_CSV}\n  {OUTPUT_DETAIL}")


if __name__ == "__main__":
    main()
