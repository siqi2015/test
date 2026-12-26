#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import json, html, os, re

JSONL = r"C:\eval-data\results\eval_detail_20261026.jsonl"
OUT = r"C:\eval-data\results\cases.html"
GOOD_IDX = [59, 6, 13, 105]
BAD_IDX = [31, 141, 132]

CASE_ANALYSIS = {}
DIM = {"D1":"无幻觉","D2":"守约束","D3":"时效性","D4":"可执行精炼","D5":"具体有用","D6":"相关性",
       "A1":"隐含需求","A2":"前瞻预判","A3":"结果与建议","A4":"证据可信","A5":"价值大小",
       # v11 新增：正文交付质量 C1-C3、上下文质量 X1-X3；D4 在 v11 中标题表达与精炼
       "C1":"关键证据","C2":"思考深度","C3":"内容呈现",
       "X1":"完整性","X2":"准确性","X3":"可用性",
       
       "G1":"需求相关","G2":"卡片呼应","G3":"说人话","S1":"需求覆盖","S2":"排序合理","S3":"不重复"}
DMAX = 4

def esc(s):
    if s is None: return ""
    return html.escape(str(s))

def score_cls(s):
    try: s = float(s)
    except: return ""
    if s >= DMAX: return "sf"
    if s >= DMAX*0.5: return "sm"
    if s == 0: return "sz"
    return "sl"

def clean_json(raw):
    """清理modeloutput中的HTML标签，使其可被json.loads解析"""
    if not raw: return ""
    # 去掉 </br> <br> <br/> 等HTML换行标签
    cleaned = re.sub(r'</?br\s*/?>', '', raw)
    return cleaned.strip()

def render_output(raw):
    if not raw: return '<div class="empty">(无输出)</div>'
    cleaned = clean_json(raw)
    try: obj = json.loads(cleaned)
    except: return f'<div class="raw-text">{esc(cleaned[:3000])}</div>'
    h = ""
    for i, card in enumerate(obj.get("cards", [])):
        it = card.get("modelIntent", {})
        its = " › ".join(v for v in [it.get("intentL1Tag"), it.get("intentL2Tag")] if v)
        h += '<div class="card-blk">'
        h += f'<div class="card-hd-bar">卡片 {i+1}'
        if its: h += f'<span class="tag">{esc(its)}</span>'
        if card.get("cardType"): h += f'<span class="tag2">{esc(card["cardType"])}</span>'
        h += '</div>'
        if card.get("greeting"):
            h += f'<div class="card-gr-box"><div class="card-gr">{esc(card["greeting"])}</div></div>'
        for j, chip in enumerate(card.get("chips", [])):
            h += '<div class="chip-it">'
            h += f'<div class="chip-num">推荐{j+1}</div><div class="chip-main">'
            h += f'<div class="chip-tx">{esc(chip.get("displayText",""))}</div>'
            if chip.get("clawAgentPrompt"):
                h += f'<div class="chip-cp">{esc(chip["clawAgentPrompt"])}</div>'
            if chip.get("referenceSkills"):
                h += f'<div class="chip-sk">🏷 {esc("、".join(chip["referenceSkills"]))}</div>'
            h += '</div>'
            h += '</div>'
        h += '</div>'
    if obj.get("toDeleteCardId"):
        h += f'<div class="card-hd-bar">待删除卡片: {esc(obj["toDeleteCardId"])}</div>'
    return h

def render_scores(p):
    h = ""
    for it in p.get("items", []):
        h += '<div class="item-blk">'
        h += f'<div class="item-hd">条目 {it.get("rank","?")}'
        if it.get("vetoes"):
            for v in it["vetoes"]:
                h += f'<span class="veto">门控: {esc(v.get("id",""))} — {esc(v.get("evidence",""))}</span>'
        h += '</div>'
        h += '<table class="sc-tbl"><tr><th>维度</th><th>得分</th><th>理由</th></tr>'
        for sec_key in ["scores", "advanced", "content_quality"]:
            sec = it.get(sec_key) or {}
            for k in sorted(sec.keys()):
                s = sec.get(k) or {}
                if not isinstance(s, dict) or "score" not in s:
                    continue
                sc = s.get("score", "-")
                h += f'<tr><td class="dim">{k} {DIM.get(k,k)}</td><td class="scr {score_cls(sc)}">{sc}/{DMAX}</td><td class="rsn">{esc(s.get("reason",""))}</td></tr>'
        h += '</table>'
        cq = it.get("content_quality") or {}
        if cq.get("status"):
            h += f'<div class="item-sum">正文状态: {esc(cq.get("status"))} — {esc(cq.get("status_reason",""))}</div>'
        ig = it.get("greeting") or {}
        if ig:
            h += '<table class="sc-tbl"><tr><th>本卡引导语</th><th>得分</th><th>理由</th></tr>'
            for k in sorted(ig.keys()):
                s = ig.get(k) or {}
                if isinstance(s, dict) and "score" in s:
                    sc = s.get("score", "-")
                    h += f'<tr><td class="dim">{k} {DIM.get(k,k)}</td><td class="scr {score_cls(sc)}">{sc}/{DMAX}</td><td class="rsn">{esc(s.get("reason",""))}</td></tr>'
            h += '</table>'
        h += '</div>'
    g = p.get("greeting", {})
    if g:
        h += '<div class="item-blk"><div class="item-hd">引导语评分</div>'
        h += '<table class="sc-tbl"><tr><th>维度</th><th>得分</th><th>理由</th></tr>'
        for k in ["G1","G2","G3"]:
            s = g.get(k) or {}
            if not s: continue
            sc = s.get("score", "-")
            h += f'<tr><td class="dim">{k} {DIM.get(k,k)}</td><td class="scr {score_cls(sc)}">{sc}/{DMAX}</td><td class="rsn">{esc(s.get("reason",""))}</td></tr>'
        h += '</table>'
        h += f'<div class="item-sum">greeting_score: {esc(g.get("greeting_score","-"))}</div></div>'
    dc = p.get("decision", {})
    if dc:
        h += '<div class="item-blk"><div class="item-hd">整组评分</div>'
        h += '<table class="sc-tbl"><tr><th>维度</th><th>得分</th><th>理由</th></tr>'
        for k in ["S1","S2","S3"]:
            s = dc.get(k) or {}
            if not s: continue
            sc = s.get("score", "-")
            h += f'<tr><td class="dim">{k} {DIM.get(k,k)}</td><td class="scr {score_cls(sc)}">{sc}/{DMAX}</td><td class="rsn">{esc(s.get("reason",""))}</td></tr>'
        h += '</table>'
        h += f'<div class="item-sum">decision_score: {esc(dc.get("decision_score","-"))}</div></div>'
    return h


def render_item_scores(it):
    h = '<div class="item-scores">'
    h += '<table class="sc-tbl"><tr><th>维度</th><th>得分</th><th>理由</th></tr>'
    for sec_key in ["scores", "advanced", "content_quality"]:
        sec = it.get(sec_key) or {}
        for k in sorted(sec.keys()):
            s = sec.get(k) or {}
            if not isinstance(s, dict) or "score" not in s:
                continue
            sc = s.get("score", "-")
            h += f'<tr><td class="dim">{k} {DIM.get(k,k)}</td><td class="scr {score_cls(sc)}">{sc}/{DMAX}</td><td class="rsn">{esc(s.get("reason",""))}</td></tr>'
    h += '</table>'
    h += '</div>'
    return h

def render_output_and_scores(modeloutput, parsed):
    if not modeloutput: return '<div class="empty">(无输出)</div>'
    cleaned = clean_json(modeloutput)
    try: obj = json.loads(cleaned)
    except: return f'<div class="raw-text">{esc(cleaned[:3000])}</div>'
    items_by_rank = {}
    for it in parsed.get("items", []):
        items_by_rank[it.get("rank", 0)] = it
    h = ""
    rank_counter = 0
    for i, card in enumerate(obj.get("cards", [])):
        it = card.get("modelIntent", {})
        its = " › ".join(v for v in [it.get("intentL1Tag"), it.get("intentL2Tag")] if v)
        h += '<div class="card-blk">'
        h += f'<div class="card-hd-bar">卡片 {i+1}'
        if its: h += f'<span class="tag">{esc(its)}</span>'
        if card.get("cardType"): h += f'<span class="tag2">{esc(card["cardType"])}</span>'
        h += '</div>'
        if card.get("greeting"):
            h += f'<div class="card-gr-box"><div class="card-gr">{esc(card["greeting"])}</div></div>'
        for j, chip in enumerate(card.get("chips", [])):
            rank_counter += 1
            item = items_by_rank.get(rank_counter)
            h += '<div class="chip-with-scores">'
            h += f'<div class="chip-num">推荐{rank_counter}</div>'
            h += '<div class="chip-main">'
            h += f'<div class="chip-tx">{esc(chip.get("displayText",""))}</div>'
            if chip.get("clawAgentPrompt"):
                h += f'<div class="chip-cp">{esc(chip["clawAgentPrompt"])}</div>'
            if chip.get("referenceSkills"):
                h += f'<div class="chip-sk">🏷 {esc("、".join(chip["referenceSkills"]))}</div>'
            h += '</div>'
            if item:
                if item.get("vetoes"):
                    for v in item["vetoes"]:
                        h += f'<div class="veto">门控: {esc(v.get("id",""))} — {esc(v.get("evidence",""))}</div>'
                h += render_item_scores(item)
            h += '</div>'
        h += '</div>'
    if obj.get("toDeleteCardId"):
        h += f'<div class="card-hd-bar">待删除卡片: {esc(obj["toDeleteCardId"])}</div>'
    g = parsed.get("greeting", {})
    if g:
        h += '<div class="item-blk"><div class="item-hd">引导语评分</div>'
        h += '<table class="sc-tbl"><tr><th>维度</th><th>得分</th><th>理由</th></tr>'
        for k in ["G1","G2","G3"]:
            s = g.get(k) or {}
            if not s: continue
            sc = s.get("score", "-")
            h += f'<tr><td class="dim">{k} {DIM.get(k,k)}</td><td class="scr {score_cls(sc)}">{sc}/{DMAX}</td><td class="rsn">{esc(s.get("reason",""))}</td></tr>'
        h += '</table>'
        h += f'<div class="item-sum">greeting_score: {esc(g.get("greeting_score","-"))}</div></div>'
    dc = parsed.get("decision", {})
    if dc:
        h += '<div class="item-blk"><div class="item-hd">整组评分</div>'
        h += '<table class="sc-tbl"><tr><th>维度</th><th>得分</th><th>理由</th></tr>'
        for k in ["S1","S2","S3"]:
            s = dc.get(k) or {}
            if not s: continue
            sc = s.get("score", "-")
            h += f'<tr><td class="dim">{k} {DIM.get(k,k)}</td><td class="scr {score_cls(sc)}">{sc}/{DMAX}</td><td class="rsn">{esc(s.get("reason",""))}</td></tr>'
        h += '</table>'
        h += f'<div class="item-sum">decision_score: {esc(dc.get("decision_score","-"))}</div></div>'
    return h


def render_content(content):
    if not content:
        return '<div class="empty">(无输入)</div>'
    marker = '# Agent技能'
    idx = content.find(marker)
    if idx == -1:
        return f'<div class="content-box">{esc(content)}</div>'
    after_marker = content[idx + len(marker):]
    m = re.search(r'^# [^#]', after_marker, re.MULTILINE)
    if m:
        end_idx = idx + len(marker) + m.start()
    else:
        end_idx = len(content)
    before = content[:idx]
    agent_sec = content[idx:end_idx]
    after = content[end_idx:]
    h = ''
    if before:
        h += f'<div class="content-box">{esc(before)}</div>'
    h += '<details class="content-collapse"><summary>Agent技能（各例相同，点击展开）</summary><div class="content-box content-sub">' + esc(agent_sec) + '</div></details>'
    if after:
        h += f'<div class="content-box">{esc(after)}</div>'
    return h

def render_case(rec, case_type, num):
    p = rec.get("parsed") or {}
    ts = p.get("total_score", "-")
    bs = p.get("basic_score", "-")
    as_ = p.get("advanced_score", "-")
    veto = p.get("veto_triggered")
    conf = p.get("confidence", "")
    summary = p.get("summary", "")
    content = rec.get("content", "")
    modeloutput = rec.get("modeloutput", "")
    cls = "good" if case_type == "Good" else "bad"
    icon = "✅" if case_type == "Good" else "❌"
    veto_badge = '<span class="veto-badge">门控触发</span>' if veto else ""
    idx = rec.get("row_index", 0)
    analysis = CASE_ANALYSIS.get(idx, {})
    good_items = "".join(f"<li>{esc(x)}</li>" for x in analysis.get("good", []))
    bad_items = "".join(f"<li>{esc(x)}</li>" for x in analysis.get("bad", []))
    space_match = re.search(r"为\[([^\]]+)\]空间", content)
    if not space_match:
        space_match = re.search(r"为(.+?)生成推荐卡片", content)
    space_name = space_match.group(1) if space_match else ""
    space_label = f' <span class="space-tag">[{space_name}]</span>' if space_name else ""
    return f"""
<div class="case {cls}">
<div class="case-hd">
<span class="case-icon">{icon}</span>
<span class="case-title">{case_type} Case {num}</span>
<span class="case-score">总分 {ts}</span>
<span class="case-sub">基础 {bs} · 高阶 {as_}</span>
{veto_badge}
<span class="case-conf">置信度 {esc(conf)}</span>
</div>
<div class="case-sum">{esc(summary)}</div>
<div class="analysis"><div class="analysis-col good"><h4>✓ 做得好的地方</h4><ul>{good_items}</ul></div><div class="analysis-col bad"><h4>✗ 不足之处</h4><ul>{bad_items}</ul></div></div>
<div class="case-body">
<div class="case-left">
<h4>📥 Content (输入)</h4>
{render_content(content)}
</div>
<div class="case-right">
<h4>📤 Output 与评分{space_label}</h4>
<div class="output-view">{render_output_and_scores(modeloutput, p)}</div>
</div>
</div>
</div>
"""

CSS = """
:root{--gn:#16a34a;--rd:#dc2626;--yl:#d97706;--mt:#718096;--bd:#e2e8f0;--bg:#f5f6fa;--card:#fff}
*{box-sizing:border-box;margin:0;padding:0}
body{font-family:-apple-system,"Microsoft YaHei",sans-serif;background:var(--bg);color:#1a202c;padding:20px;max-width:none}
h1{font-size:24px;margin-bottom:6px}
.sub{color:var(--mt);font-size:14px;margin-bottom:20px}
.case{background:var(--card);border:1px solid var(--bd);border-radius:12px;margin-bottom:20px;overflow:hidden;box-shadow:0 1px 4px rgba(0,0,0,.06)}
.case.good{border-left:5px solid var(--gn)}
.case.bad{border-left:5px solid var(--rd)}
.case-hd{padding:14px 20px;display:flex;align-items:center;gap:12px;flex-wrap:wrap;border-bottom:1px solid var(--bd)}
.case.good .case-hd{background:#f0fdf4}
.case.bad .case-hd{background:#fef2f2}
.case-icon{font-size:20px}
.case-title{font-weight:700;font-size:18px}
.case-score{font-size:22px;font-weight:800;color:#1e293b}
.case-sub{font-size:14px;color:var(--mt)}
.veto-badge{background:#fee2e2;color:var(--rd);padding:3px 10px;border-radius:12px;font-size:12px;font-weight:600}
.case-conf{margin-left:auto;font-size:13px;color:var(--mt)}
.case-sum{padding:12px 20px;font-size:14px;line-height:1.6;color:#374151;background:#fafafa;border-bottom:1px solid var(--bd)}
.analysis{display:flex;gap:16px;padding:12px 20px;border-bottom:1px solid var(--bd)}
.analysis-col{flex:1;min-width:0}
.analysis-col h4{font-size:13px;margin-bottom:6px;font-weight:700}
.analysis-col.good h4{color:var(--gn)}
.analysis-col.bad h4{color:var(--rd)}
.analysis-col ul{list-style:none;padding:0}
.analysis-col li{font-size:13px;line-height:1.6;margin-bottom:4px;padding-left:20px;position:relative}
.analysis-col.good li::before{content:'✓';position:absolute;left:0;color:var(--gn);font-weight:700}
.analysis-col.bad li::before{content:'✗';position:absolute;left:0;color:var(--rd);font-weight:700}
.case-body{display:grid;grid-template-columns:1fr 1fr;gap:0;border-top:1px solid var(--bd)}
.case-left{border-right:1px solid var(--bd);padding:14px 18px;max-height:80vh;overflow:auto}
.case-right{padding:14px 18px;max-height:80vh;overflow:auto}
.case-body.nw{display:block}
.case-body.nw .case-right{max-height:none;border-left:none}
.case-left h4,.case-right h4{font-size:14px;font-weight:700;color:#475569;margin-bottom:10px;padding-bottom:4px;border-bottom:2px solid var(--bd);position:sticky;top:0;background:var(--card);z-index:1}
details.content-collapse{margin:8px 0;border:1px dashed var(--bd);border-radius:6px;overflow:hidden}
details.content-collapse summary{padding:8px 12px;cursor:pointer;font-size:13px;color:var(--mt);background:#f1f5f9;font-weight:600;list-style:none}
details.content-collapse summary::before{content:"▸ "}
details.content-collapse[open] summary::before{content:"▾ "}
details.content-collapse summary::-webkit-details-marker{display:none}
.content-sub{border:none;border-radius:0;margin-top:0}
.content-box{background:#f8fafc;color:#1a202c;font-size:13px;line-height:1.7;white-space:pre-wrap;word-break:break-word;padding:12px;border-radius:6px}
.space-tag{background:#dbeafe;color:#1e40af;padding:2px 10px;border-radius:12px;font-size:13px;font-weight:600;margin-left:8px}
.output-view{margin-bottom:16px}
.chip-with-scores{padding:10px 12px;border-bottom:1px solid #f1f5f9}
.chip-with-scores:last-child{border-bottom:none}
.item-scores{margin-top:8px;margin-left:42px}
.item-scores .sc-tbl{font-size:11px}
.item-scores .sc-tbl td{padding:3px 6px}
.card-blk{border:1px solid var(--bd);border-radius:10px;margin-bottom:12px;overflow:hidden}
.card-hd-bar{background:#f1f5f9;padding:8px 12px;font-weight:700;color:#334155;font-size:13px;border-bottom:1px solid var(--bd)}
.card-hd-bar .tag{background:#e0e7ff;color:#4338ca;padding:2px 8px;border-radius:4px;font-size:11px;margin-left:6px}
.card-hd-bar .tag2{background:#e2e8f0;color:#475569;padding:2px 8px;border-radius:4px;font-size:11px;margin-left:4px}
.card-gr-box{padding:8px 12px;background:#fffbeb;border-bottom:1px solid var(--bd)}
.card-gr{font-size:13px;line-height:1.6;color:#92400e;white-space:pre-wrap;border-left:3px solid #fbbf24;padding-left:8px}
.chip-it{padding:10px 12px;border-bottom:1px solid #f1f5f9;display:flex;gap:8px;align-items:flex-start}
.chip-it:last-child{border-bottom:none}
.chip-num{background:#3b82f6;color:#fff;font-size:10px;font-weight:700;padding:2px 8px;border-radius:10px;flex-shrink:0;margin-top:2px}
.chip-main{flex:1;min-width:0}
.chip-tx{font-size:14px;font-weight:600;color:#1e293b;line-height:1.5}
.chip-det{margin-top:4px}
.chip-det summary{font-size:11px;color:var(--mt);cursor:pointer;list-style:none;user-select:none}
.chip-det summary::before{content:'展开任务详情 ▸'}
.chip-det[open] summary::before{content:'收起 ▾'}
.chip-det summary::-webkit-details-marker{display:none}
.chip-cp{font-size:12px;color:var(--mt);line-height:1.6;padding:6px 10px;background:#f8fafc;border-radius:4px;white-space:pre-wrap;margin-top:4px;border-left:2px solid var(--bd)}
.chip-sk{font-size:11px;color:#3b82f6;margin-top:4px}
.scores-view{}
.item-blk{border:1px solid var(--bd);border-radius:8px;padding:10px;margin-bottom:10px}
.item-hd{font-weight:600;margin-bottom:6px;color:#334155;font-size:13px;display:flex;align-items:center;gap:6px;flex-wrap:wrap}
.veto{background:#fef2f2;color:var(--rd);padding:2px 6px;border-radius:4px;font-size:10px;border-left:3px solid var(--rd)}
.sc-tbl{width:100%;border-collapse:collapse;font-size:11px;margin-bottom:6px}
.sc-tbl th{background:#f1f5f9;padding:4px 8px;text-align:left;font-weight:600;font-size:10px}
.sc-tbl td{padding:4px 8px;border-bottom:1px solid #edf2f7;vertical-align:top}
.sc-tbl td.dim{white-space:nowrap;font-weight:600;color:#475569;min-width:100px}
.sc-tbl td.scr{white-space:nowrap;text-align:center;min-width:40px;font-weight:700}
.sf{color:var(--gn)}.sm{color:var(--yl)}.sl{color:#ea580c}.sz{color:var(--rd)}
.sc-tbl td.rsn{line-height:1.4;max-width:500px}
.item-sum{font-size:11px;color:var(--mt);margin-top:4px}
.empty{color:var(--mt);padding:12px;font-style:italic}
.raw-text{padding:12px;white-space:pre-wrap;font-size:11px;font-family:monospace;background:#1e293b;color:#e2e8f0;border-radius:6px;max-height:300px;overflow:auto}
"""

def main():
    with open(JSONL, "r", encoding="utf-8") as f:
        all_records = [json.loads(line) for line in f]
    cases_html = ""
    for num, idx in enumerate(GOOD_IDX, 1):
        cases_html += render_case(all_records[idx], "Good", num)
    for num, idx in enumerate(BAD_IDX, 1):
        cases_html += render_case(all_records[idx], "Bad", num)
    doc = f"""<!DOCTYPE html><html lang="zh-CN"><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>主动推荐评测 — Good/Bad Case</title><style>{CSS}</style></head><body>
<h1>主动推荐评测 — Good/Bad Case 展示</h1>
<div class="sub">从 148 条评测结果中精选 2 个 Good Case 和 5 个 Bad Case，左右分栏展示输入与输出评测</div>
{cases_html}
</body></html>"""
    with open(OUT, "w", encoding="utf-8") as f:
        f.write(doc)
    print(f"OK: {OUT}")

    # Generate version without content (remove left column, full width)
    import re as _re
    doc2 = doc.replace('display:grid;grid-template-columns:1fr 1fr', 'display:block')
    doc2 = _re.sub(r'<div class="case-left">.*?</div>\s*</div>\s*<div class="case-right">', '<div class="case-right">', doc2, flags=_re.DOTALL)
    doc2 = doc2.replace('Good/Bad Case 展示', 'Good/Bad Case 展示（无输入）')
    doc2 = doc2.replace('.case-left{border-right:1px solid var(--bd);padding:14px 18px;max-height:80vh;overflow:auto}', '')
    out2 = OUT.replace("cases.html", "cases_no_input.html")
    with open(out2, "w", encoding="utf-8") as f:
        f.write(doc2)
    print(f"OK: {out2}")

if __name__ == "__main__":
    main()
