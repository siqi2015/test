#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import csv, json, os, glob, re, io
from flask import Flask, request, jsonify, send_from_directory
from eval_recommend import load_eval_prompt, call_codeagent, extract_json, OUTPUT_DIR
from score_v11_title import score_title
from gen_cases import CSS as CASE_CSS, render_output_and_scores, render_content, esc as esc_html, DIM, score_cls

app = Flask(__name__)
# 安全加固（2026-12-17）：上传大小上限。按历史最大合法上传取 256MB（约 3 倍余量）；
# 超限 Flask 自动回 413。上传接口是整文件
# f.read() 进内存（api_upload_csv / api_upload_prompt），无上限可被超大上传打死。
app.config["MAX_CONTENT_LENGTH"] = 256 * 1024 * 1024
_CSV_DATA = []
_CSV_TAG = "unknown"
_CSV_RAW_ROWS = []
_CSV_DELIM = ","
_CSV_HEADER = []
_BATCH_RUN_ID = ""
_CSV_CACHE_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "results", "_csv_data.json")
_PROMPT = None
_PROMPT_OVERRIDE = None
_PROMPT_OVERRIDE_NAME = None

def _ensure_csv_data():
    global _CSV_DATA, _CSV_TAG
    if _CSV_DATA: return
    if os.path.exists(_CSV_CACHE_PATH):
        with open(_CSV_CACHE_PATH, "r", encoding="utf-8") as f:
            cached = json.load(f)
            _CSV_DATA = cached.get("data", [])
            _CSV_TAG = cached.get("tag", "unknown")
        print(f"[CSV] Reloaded {len(_CSV_DATA)} rows from cache, tag={_CSV_TAG}")

def get_prompt():
    global _PROMPT, _PROMPT_OVERRIDE
    if _PROMPT_OVERRIDE is not None: return _PROMPT_OVERRIDE
    if _PROMPT is None: _PROMPT = load_eval_prompt()
    return _PROMPT

def auto_analysis(parsed):
    good, bad = [], []
    if not parsed: return good, bad
    # Support new format: greeting.{tone,value,express,rel}, chips.{dtQuality,...}
    if isinstance(parsed, list):
        parsed = parsed[0] if parsed else {}
    g = parsed.get("greeting", {})
    if isinstance(g, dict):
        for k in ["tone","value","express","rel"]:
            d = g.get(k, {})
            if isinstance(d, dict):
                sc = float(d.get("score", 0) or 0)
                if sc >= 4: good.append(f"Greeting {k} {int(sc)}分")
                elif sc <= 2: bad.append(f"Greeting {k} 仅{int(sc)}分")
    ch = parsed.get("chips", {})
    if isinstance(ch, dict):
        for k in ["dtQuality","cmdValue","expMatch","user","extend"]:
            d = ch.get(k, {})
            if isinstance(d, dict):
                sc = float(d.get("score", 0) or 0)
                if sc >= 4: good.append(f"Chips {k} {int(sc)}分")
                elif sc <= 2: bad.append(f"Chips {k} 仅{int(sc)}分")
    # Also support old format
    for it in parsed.get("items", []) or []:
        rank = it.get("rank", "?")
        # v11: scores D1-D6, advanced A1/A2/A3/A5 (no A4), content_quality C1-C3
        for sec in ["scores", "advanced", "content_quality"]:
            s = it.get(sec) or {}
            for k in sorted(s.keys()):
                d = s.get(k) or {}
                if not isinstance(d, dict) or not isinstance(d.get("score"), (int, float)):
                    continue
                sc = float(d["score"])
                if sc >= 4: good.append(f"条目{rank} {k} {DIM.get(k,k)} 满分: {d.get('reason','')[:60]}")
                elif sc >= 3 and sec != "scores": good.append(f"条目{rank} {k} {DIM.get(k,k)} 得{int(sc)}分")
                elif sc == 0: bad.append(f"条目{rank} {k} {DIM.get(k,k)} 0分: {d.get('reason','')[:60]}")
        cq = it.get("content_quality") or {}
        if cq.get("status") in ("missing", "not_applicable"):
            bad.append(f"条目{rank} 正文{cq.get('status')}: {cq.get('status_reason','')[:60]}")
        if it.get("vetoes"):
            for v in it["vetoes"]: bad.append(f"条目{rank} 门控: {v.get('id','')} - {v.get('evidence','')[:60]}")
    # v11 per_card 模式下外层 greeting 为 null；且不再输出 *_score 聚合字段
    g = parsed.get("greeting") or {}
    if isinstance(g.get("greeting_score"), (int, float)):
        gs = float(g["greeting_score"])
        if gs >= 0.9: good.append(f"greeting_score {gs:.2f} 引导语质量高")
        elif gs < 0.5: bad.append(f"greeting_score 仅 {gs:.2f}")
    dc = parsed.get("decision") or {}
    if isinstance(dc.get("decision_score"), (int, float)):
        ds = float(dc["decision_score"])
        if ds >= 0.9: good.append(f"decision_score {ds:.2f} 整组评分高")
        elif ds < 0.5: bad.append(f"decision_score 仅 {ds:.2f}")
    if isinstance(parsed.get("total_score"), (int, float)):
        ts = float(parsed["total_score"])
        if ts >= 80: good.append(f"总分 {ts} 表现优秀")
        elif ts < 40: bad.append(f"总分仅 {ts} 表现较差")
    return good[:6], bad[:6]

def render_case_auto(rec, case_type, num, show_content=True):
    """渲染单个结果（折叠式，不区分good/bad）"""
    p = rec.get("parsed") or {}
    ts = p.get("total_score", "-")
    bs = p.get("basic_score", "-")
    as_ = p.get("advanced_score", "-")
    veto = p.get("veto_triggered")
    conf = p.get("confidence", "")
    summary = p.get("summary", "")
    content = rec.get("content", "")
    modeloutput = rec.get("modeloutput", "")
    veto_badge = ' <span class="veto-badge">门控</span>' if veto else ""
    sm = re.search(r'为\[([^\]]+)\]空间', content)
    if not sm: sm = re.search(r'为(.+?)生成推荐卡片', content)
    space_name = sm.group(1).strip() if sm else ""
    space_label = f'<span class="space-tag">[{esc_html(space_name)}]</span>' if space_name else ""
    good_pts, bad_pts = auto_analysis(p)
    good_items = "".join(f"<li>{esc_html(x)}</li>" for x in good_pts)
    bad_items = "".join(f"<li>{esc_html(x)}</li>" for x in bad_pts)
    ts_num = float(ts) if str(ts).replace('.','').replace('-','').isdigit() else 0
    score_color = '#16a34a' if ts_num >= 70 else ('#d97706' if ts_num >= 50 else '#dc2626')
    return f"""<details class="result-item">
<summary class="result-summary">
<span class="result-rank">#{num}</span>
{space_label}
<span class="result-score" style="color:{score_color};font-weight:800;font-size:18px">{ts}</span>
<span class="result-sub" style="color:#718096;font-size:13px">基础 {bs} · 高阶 {as_}{veto_badge}</span>
<span style="flex:1"></span>
<span style="color:#718096;font-size:12px">{esc_html(summary[:60])}</span>
</summary>
<div class="result-detail">
<div class="analysis"><div class="analysis-col good"><h4>✓ 亮点</h4><ul>{good_items}</ul></div><div class="analysis-col bad"><h4>✗ 问题</h4><ul>{bad_items}</ul></div></div>
{f'<div class="case-body"><div class="case-left"><h4>Content (输入)</h4>{render_content(content)}</div><div class="case-right"><h4>Output 与评分</h4>' if show_content else '<div class="output-section"><h4>Output 与评分</h4>'}<div class="output-view">{render_output_and_scores(modeloutput, p)}</div></div></div>
</div>
</details>"""

def generate_report(jsonl_path, out_path, out_path_no_input=None):
    with open(jsonl_path, "r", encoding="utf-8") as f:
        records = [json.loads(line) for line in f if line.strip()]
    scored = [(r, float(r.get("parsed",{}).get("total_score",0) or 0)) for r in records if r.get("parsed") and isinstance(r.get("parsed"), dict)]
    # v11 prompt outputs dimension scores only (no total_score / weights); keep file
    # order in that case instead of sorting by an absent total.
    has_total = any(isinstance(r.get("parsed", {}).get("total_score"), (int, float)) for r, _ in scored)
    if has_total:
        scored.sort(key=lambda x: -x[1])
    scores = [s for _, s in scored]
    n = len(scores)
    avg = sum(scores) / n if n else 0
    high = sum(1 for s in scores if s >= 70)
    mid = sum(1 for s in scores if 50 <= s < 70)
    low = sum(1 for s in scores if s < 50)
    dim_stats = {}
    n_items = 0
    for k in DIM:
        vals = []
        for r, _ in scored:
            p = r.get("parsed", {})
            for it in p.get("items", []):
                for sec in ["scores", "advanced", "content_quality"]:
                    d = (it.get(sec) or {}).get(k)
                    if d and isinstance(d, dict) and isinstance(d.get("score"), (int, float)):
                        vals.append(float(d["score"]))
                ig = it.get("greeting") or {}
                d = ig.get(k)
                if d and isinstance(d, dict) and isinstance(d.get("score"), (int, float)):
                    vals.append(float(d["score"]))
            for grp in ["greeting", "decision", "context_quality"]:
                d = (p.get(grp) or {}).get(k)
                if d and isinstance(d, dict) and isinstance(d.get("score"), (int, float)):
                    vals.append(float(d["score"]))
        if vals: dim_stats[k] = round(sum(vals) / len(vals), 2)
    for r, _ in scored:
        n_items += len(r.get("parsed", {}).get("items") or [])
    if has_total:
        cards = [("总评测数",n,"#1a202c"),("平均分",f"{avg:.1f}","#1a202c"),("≥70分",high,"#16a34a"),
                 ("50-70分",mid,"#d97706"),("<50分",low,"#dc2626"),
                 ("最高分",f"{max(scores):.1f}" if scores else "0","#16a34a"),
                 ("最低分",f"{min(scores):.1f}" if scores else "0","#dc2626")]
    else:
        cards = [("总评测数",n,"#1a202c"),("评分条目数",n_items,"#1a202c"),
                 ("已评维度数",len(dim_stats),"#1a202c"),
                 ("总分","未计算","#64748b")]
    stats = "".join(f'<div class="stat-card"><div class="stat-label">{l}</div><div class="stat-val" style="color:{c}">{v}</div></div>' for l, v, c in cards)
    if not has_total:
        stats += '<div style="margin:8px 0 16px;padding:10px 14px;background:#fffbeb;border:1px solid #fbbf24;border-radius:8px;font-size:13px;color:#92400e">当前 Prompt 只输出维度分，不输出总分与门控（权重公式由外部计分程序提供，尚未配置）。下表为各维度均分，未做任何加权。</div>'
    dim_rows = "".join(f'<tr><td class="dim-name">{k} {DIM.get(k,k)}</td><td class="dim-val" style="color:{"#dc2626" if dim_stats[k]<2 else ("#d97706" if dim_stats[k]<3 else "#16a34a")}">{dim_stats[k]}</td></tr>' for k in sorted(dim_stats))
    results_html = "".join(render_case_auto(r, "Result", i+1) for i, (r, _) in enumerate(scored))
    extra_css = """
.stat-card{flex:1;min-width:100px;text-align:center;padding:14px;border:1px solid var(--bd);border-radius:10px;background:#fff;box-shadow:0 1px 3px rgba(0,0,0,.05)}
.stat-label{font-size:12px;color:var(--mt);margin-bottom:4px}
.stat-val{font-size:28px;font-weight:800}
details.result-item{border:1px solid var(--bd);border-radius:10px;margin-bottom:8px;overflow:hidden;background:#fff;box-shadow:0 1px 2px rgba(0,0,0,.03)}
details.result-item summary{padding:12px 16px;cursor:pointer;display:flex;align-items:center;gap:12px;font-size:14px;list-style:none;user-select:none;border-bottom:1px solid transparent;transition:background .15s}
details.result-item summary:hover{background:#f8fafc}
details.result-item summary::-webkit-details-marker{display:none}
details.result-item summary::before{content:'▶';font-size:10px;color:var(--mt);transition:transform .2s}
details.result-item[open] summary::before{content:'▼'}
details.result-item[open] summary{border-bottom-color:var(--bd)}
.result-rank{font-weight:700;color:var(--mt);min-width:30px}
.result-detail{padding:0}
.dim-name{padding:6px 12px;font-weight:600;color:#475569;font-size:12px;white-space:nowrap}
.dim-val{padding:6px 12px;font-weight:700;text-align:center;font-size:14px}
"""
    doc = f'''<!DOCTYPE html><html lang="zh-CN"><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>评测报告 - {esc_html(_CSV_TAG)}</title><style>{CASE_CSS}\n{extra_css}</style></head><body style="max-width:none;padding:24px">
<h1>主动推荐评测报告</h1>
<div style="color:var(--mt);font-size:14px;margin-bottom:20px">数据: {esc_html(_CSV_TAG)} · 共 {n} 条结果 · 按总分降序排列 · 点击展开详情</div>
<div style="display:flex;gap:12px;flex-wrap:wrap;margin-bottom:24px">{stats}</div>
<details open style="margin-bottom:20px;border:1px solid var(--bd);border-radius:10px;overflow:hidden"><summary style="padding:12px 16px;cursor:pointer;font-weight:700;font-size:15px;background:#f8fafc;list-style:none">各维度均分</summary><table style="width:100%;border-collapse:collapse;font-size:13px"><tr><th style="background:#f1f5f9;padding:8px 12px;text-align:left">维度</th><th style="background:#f1f5f9;padding:8px 12px;text-align:center">均分</th></tr>{dim_rows}</table></details>
<h3 style="margin-bottom:12px">全部结果（{n}条，按总分排序）</h3>
{results_html}
</body></html>'''
    with open(out_path, "w", encoding="utf-8") as f: f.write(doc)
    if out_path_no_input:
        results_without = "".join(render_case_auto(r, "Result", i+1, False) for i, (r, _) in enumerate(scored))
        doc2 = doc.replace(results_html, results_without)
        with open(out_path_no_input, "w", encoding="utf-8") as f: f.write(doc2)
    return n

HTML = r'''<!DOCTYPE html><html lang="zh-CN"><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>主动推荐评测台</title>
<style>
:root{--bg:#f5f6fa;--card:#fff;--bd:#e2e8f0;--tx:#1a202c;--mt:#718096;--ac:#3b82f6;--gn:#16a34a;--yl:#d97706;--rd:#dc2626;--hv:#f1f5f9}
*{box-sizing:border-box;margin:0;padding:0}
body{font-family:-apple-system,"Microsoft YaHei",sans-serif;background:var(--bg);color:var(--tx);padding:20px;font-size:14px}
h1{font-size:22px;margin-bottom:12px}
.prompt-bar{display:flex;align-items:center;gap:8px;margin-bottom:16px;padding:10px 14px;background:#f8fafc;border:1px solid var(--bd);border-radius:8px}
.tabs{display:flex;gap:4px;margin-bottom:0}
.tb{padding:8px 20px;border:1px solid var(--bd);background:var(--card);border-radius:8px 8px 0 0;cursor:pointer;font-size:14px;color:var(--mt);border-bottom:none}
.tb.on{background:var(--ac);color:#fff;border-color:var(--ac)}
.tc{display:none;background:var(--card);border:1px solid var(--bd);border-radius:0 8px 8px 8px;padding:20px;box-shadow:0 1px 3px rgba(0,0,0,.1)}
.tc.on{display:block}
table{width:100%;border-collapse:collapse;font-size:13px}
th,td{padding:7px 10px;text-align:left;border-bottom:1px solid var(--bd)}
th{background:#f8fafc;font-weight:600;position:sticky;top:0;z-index:1}
tr:hover{background:var(--hv)}
.sc{font-weight:700}.sf{color:var(--gn)}.sm{color:var(--yl)}.sl{color:var(--rd)}.sz{color:var(--rd)}
.sum{max-width:350px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;color:var(--mt)}
.dr{display:none}.dr.on{display:table-row}.dr td{background:#f8fafc;padding:12px}
textarea{width:100%;min-height:100px;padding:10px;border:1px solid var(--bd);border-radius:6px;font-family:"Consolas",monospace;font-size:13px;resize:vertical}
textarea:focus{outline:none;border-color:var(--ac)}
label{display:block;font-weight:600;margin:10px 0 4px}
.btn{padding:8px 18px;border:none;border-radius:6px;cursor:pointer;font-size:14px;font-weight:600}
.bp{background:var(--ac);color:#fff}.bp:hover{background:#2563eb}.bp:disabled{background:#93c5fd;cursor:not-allowed}
.bs{background:#e2e8f0;color:var(--tx)}.bs:hover{background:#cbd5e1}
.tbar{display:flex;gap:8px;margin-bottom:12px;align-items:center;flex-wrap:wrap}
.rbox{margin-top:16px;padding:16px;border:1px solid var(--bd);border-radius:8px;background:#f8fafc}
.cards{display:flex;gap:10px;margin-bottom:12px;flex-wrap:wrap}
.card{flex:1;min-width:90px;text-align:center;padding:10px;border-radius:8px;border:1px solid var(--bd)}
.card .l{font-size:12px;color:var(--mt)}.card .v{font-size:22px;font-weight:800}
.pbar{width:100%;height:6px;background:#e2e8f0;border-radius:3px;overflow:hidden;margin:8px 0}
.pfill{height:100%;background:var(--ac);transition:width .3s}
.ld{display:inline-block;width:16px;height:16px;border:2px solid var(--bd);border-top-color:var(--ac);border-radius:50%;animation:sp .6s linear infinite}
@keyframes sp{to{transform:rotate(360deg)}}
.ck{width:32px;text-align:center}
.pv{max-width:180px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;color:var(--mt);font-size:12px}
select{padding:6px 10px;border:1px solid var(--bd);border-radius:6px;font-size:13px}
.space-tag{background:#dbeafe;color:#1e40af;padding:2px 10px;border-radius:12px;font-size:13px;font-weight:600;margin-left:8px}
</style></head><body>
<h1>主动推荐评测台</h1>
<div class="prompt-bar"><span id="prompt-name" style="font-size:13px;color:var(--mt);">加载中...</span><input type="file" id="prompt-up" accept=".md,.txt" style="display:none" onchange="uploadPrompt(event)"><button class="btn bs" onclick="document.getElementById('prompt-up').click()">上传Prompt</button><button class="btn bs" onclick="resetPrompt()">恢复默认</button></div>
<div class="tabs">
<button class="tb on" data-t="res">评测结果</button>
<button class="tb" data-t="man">单条评测</button>
<button class="tb" data-t="bat">CSV批量评测</button>
</div>
<div id="t-res" class="tc on">
<div class="tbar"><select id="jl-sel" style="min-width:280px;"><option value="">-- 选择JSONL文件 --</option></select><button class="btn bp" onclick="loadJL()">加载</button><button class="btn bp" onclick="genReportFromJL()">生成报告</button><input type="file" id="jl-up" accept=".jsonl" style="display:none" onchange="uploadJL(event)"><button class="btn bs" onclick="document.getElementById('jl-up').click()">上传JSONL</button><span id="res-cnt" style="color:var(--mt);font-size:13px;"></span></div>
<div style="overflow:auto;max-height:65vh;"><table><thead><tr><th>#</th><th>clienttime</th><th>总分</th><th>基础</th><th>高阶</th><th>门控</th><th>条目</th><th>置信</th><th>摘要</th></tr></thead><tbody id="res-tb"></tbody></table></div>
</div>
<div id="t-man" class="tc">
<label>Content (输入)</label><textarea id="m-c" placeholder="粘贴输入..."></textarea>
<label>Modeloutput (输出)</label><textarea id="m-o" placeholder="粘贴输出JSON..."></textarea>
<div style="margin-top:10px;"><button class="btn bp" id="ev-btn" onclick="evMan()">开始评测</button><button class="btn bs" onclick="clrMan()">清空</button></div>
<div id="ev-res"></div></div>
<div id="t-bat" class="tc">
<div class="tbar"><input type="file" id="csv-up" accept=".csv,.jsonl,.txt" style="display:none" onchange="uploadCSV(event)"><button class="btn bs" onclick="document.getElementById('csv-up').click()">上传CSV</button><button class="btn bs" onclick="selAll(1)">全选</button><button class="btn bs" onclick="selAll(0)">取消</button><label style="font-size:13px;display:flex;align-items:center;gap:4px;">首页<input type="number" id="sample-home" value="10" style="width:50px;padding:4px;border:1px solid var(--bd);border-radius:4px;"></label><label style="font-size:13px;display:flex;align-items:center;gap:4px;">空间<input type="number" id="sample-space" value="20" style="width:50px;padding:4px;border:1px solid var(--bd);border-radius:4px;"></label><button class="btn bs" onclick="sampleRows()">抽样</button><button class="btn bp" id="bt-btn" onclick="evBat()">评测选中行</button><button class="btn bs" id="bt-pause" onclick="pauseBatch()" style="display:none">暂停</button><button class="btn bs" id="bt-stop" onclick="stopBatch()" style="display:none">结束</button><button class="btn bs" id="bt-dl" onclick="downloadResults()" disabled>下载结果</button><button class="btn bp" onclick="genReport()">生成报告</button><span id="bt-prg" style="font-size:13px;color:var(--mt);"></span></div>
<div class="pbar" id="bt-bar" style="display:none"><div class="pfill" style="width:0%"></div></div>
<div style="overflow:auto;max-height:45vh;"><table><thead><tr><th class="ck">选</th><th>#</th><th>clienttime</th><th>content预览</th><th>output预览</th></tr></thead><tbody id="csv-tb"></tbody></table></div>
<div id="bt-res"></div></div>
<script>
document.querySelectorAll('.tb').forEach(b=>b.onclick=()=>{document.querySelectorAll('.tb').forEach(x=>x.classList.toggle('on',x.dataset.t===b.dataset.t));document.querySelectorAll('.tc').forEach(x=>x.classList.toggle('on',x.id==='t-'+b.dataset.t));});
function esc(s){if(s==null)return'';return String(s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;');}
function sCls(v,m){v=parseFloat(v)||0;return v>=m?'sf':v>=m*0.5?'sm':v===0?'sz':'sl';}
function sFmt(s,m){s=parseFloat(s);return isNaN(s)?'-':s+(m?'/'+m:'');}
const DIM={tone:'语气感受',value:'内容',express:'表达质量',rel:'页面关联性',dtQuality:'内容相关性',cmdValue:'话题价值',expMatch:'语言表达',user:'用户视角',extend:'话题延展性',D1:'无幻觉',D2:'守约束',D3:'时效性',D4:'可执行精炼',D5:'具体有用',D6:'相关性',A1:'隐含需求',A2:'前瞻预判',A3:'结果与建议',A4:'证据可信',A5:'价值大小',G1:'需求相关',G2:'卡片呼应',G3:'说人话',S1:'需求覆盖',S2:'排序合理',S3:'不重复'};
const DMAX={D1:4,D2:4,D3:4,D4:4,D5:4,D6:4,A1:4,A2:4,A3:4,A4:4,A5:4,A6:4,A7:4,A8:4,G1:4,G2:4,G3:4,S1:4,S2:4,S3:4};
function renderOutput(raw){try{var obj=JSON.parse(raw.replace(/<\/?br\s*\/?>/gi,''));}catch(e){return '<div style="padding:12px;white-space:pre-wrap;font-size:12px;background:#1e293b;color:#e2e8f0;border-radius:6px">'+esc(raw.substring(0,3000))+'</div>';}var h='';if(obj.cards){obj.cards.forEach(function(card,i){var it=card.modelIntent||{};var its=[it.intentL1Tag,it.intentL2Tag].filter(Boolean).join(' > ');h+='<div style="border:1px solid #e2e8f0;border-radius:8px;margin-bottom:12px;overflow:hidden"><div style="background:#f1f5f9;padding:8px 12px;font-weight:700;color:#334155;font-size:13px">卡片'+(i+1);if(its)h+='<span style="background:#e0e7ff;color:#4338ca;padding:2px 8px;border-radius:4px;font-size:11px;margin-left:6px">'+esc(its)+'</span>';h+='</div>';if(card.greeting)h+='<div style="padding:8px 12px;background:#fffbeb;font-size:13px;color:#92400e;white-space:pre-wrap;border-left:3px solid #fbbf24;padding-left:8px">'+esc(card.greeting)+'</div>';if(card.chips){card.chips.forEach(function(chip,j){h+='<div style="padding:10px 12px;border-top:1px solid #f1f5f9;display:flex;gap:8px"><div style="background:#3b82f6;color:#fff;font-size:10px;font-weight:700;padding:2px 8px;border-radius:10px;flex-shrink:0;margin-top:2px">推荐'+(j+1)+'</div><div style="flex:1"><div style="font-size:14px;font-weight:600;color:#1e293b">'+esc(chip.displayText||'')+'</div>';if(chip.clawAgentPrompt)h+='<div style="color:#718096;font-size:12px;padding-left:18px;line-height:1.6;white-space:pre-wrap;margin-top:4px">'+esc(chip.clawAgentPrompt)+'</div>';h+='</div></div>';});}h+='</div>';});}return h;}
async function loadJLlist(){try{const r=await fetch('/api/jsonl-files');const d=await r.json();const sel=document.getElementById('jl-sel');sel.innerHTML='<option value="">-- 选择JSONL文件 --</option>';d.forEach(f=>{const o=document.createElement('option');o.value=f;o.textContent=f;sel.appendChild(o);});}catch(e){}}
async function loadJL(){const f=document.getElementById('jl-sel').value;if(!f){alert('请选择或上传JSONL文件');return;}const tb=document.getElementById('res-tb');tb.innerHTML='<tr><td colspan="9"><span class="ld"></span> 加载中...</td></tr>';try{const r=await fetch('/api/load-jsonl?file='+encodeURIComponent(f));const d=await r.json();document.getElementById('res-cnt').innerHTML='共 '+d.length+' 条';tb.innerHTML='';d.forEach((rec,i)=>{const p=rec.parsed||{};const ts=p.total_score||'';const tr=document.createElement('tr');tr.style.cursor='pointer';tr.innerHTML='<td>'+(i+1)+'</td><td>'+esc(rec.clienttime||'')+'</td><td class="sc '+sCls(ts,100)+'">'+esc(ts)+'</td><td>'+esc(p.basic_score||'-')+'</td><td>'+esc(p.advanced_score||'-')+'</td><td>'+(p.veto_triggered?'<span style="background:#fee2e2;color:#dc2626;padding:2px 8px;border-radius:12px;font-size:11px">触发</span>':'<span style="background:#dcfce7;color:#16a34a;padding:2px 8px;border-radius:12px;font-size:11px">无</span>')+'</td><td>'+((p.items||[]).length)+'</td><td>'+esc(p.confidence||'')+'</td><td class="sum" title="'+esc((p.summary||'').substring(0,300))+'">'+esc(p.summary||'')+'</td>';tb.appendChild(tr);});}catch(e){tb.innerHTML='<tr><td colspan="9" style="color:#dc2626;">'+e+'</td></tr>';}}
async function uploadJL(ev){const file=ev.target.files[0];if(!file)return;const text=await file.text();const lines=text.trim().split('\n').filter(l=>l.trim());const records=[];for(const l of lines){try{records.push(JSON.parse(l));}catch(e){}}document.getElementById('res-cnt').innerHTML='上传: '+records.length+' 条';const tb=document.getElementById('res-tb');tb.innerHTML='';records.forEach((rec,i)=>{const p=rec.parsed||{};const ts=p.total_score||'';const tr=document.createElement('tr');tr.style.cursor='pointer';tr.innerHTML='<td>'+(i+1)+'</td><td>'+esc(rec.clienttime||'')+'</td><td class="sc '+sCls(ts,100)+'">'+esc(ts)+'</td><td>'+esc(p.basic_score||'-')+'</td><td>'+esc(p.advanced_score||'-')+'</td><td>'+esc(p.veto_triggered||'')+'</td><td>'+((p.items||[]).length)+'</td><td>'+esc(p.confidence||'')+'</td><td class="sum">'+esc(p.summary||'')+'</td>';tb.appendChild(tr);});}
function clrMan(){document.getElementById('m-c').value='';document.getElementById('m-o').value='';document.getElementById('ev-res').innerHTML='';}
async function evMan(){const c=document.getElementById('m-c').value.trim(),o=document.getElementById('m-o').value.trim();if(!c||!o){alert('请填写content和modeloutput');return;}const btn=document.getElementById('ev-btn');btn.disabled=true;btn.innerHTML='<span class="ld"></span> 评测中...';const box=document.getElementById('ev-res');box.innerHTML='<div style="background:#dbeafe;color:#1e40af;padding:8px 12px;border-radius:6px;margin:8px 0;font-size:13px"><span class="ld"></span> 正在调用codeagent评测，推理型模型约需2-6分钟，请勿关闭页面...</div>';const t0=Date.now();try{const r=await fetch('/api/evaluate',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({content:c,modeloutput:o})});const d=await r.json();const dt=((Date.now()-t0)/1000).toFixed(1);if(d.success){const p=d.parsed;box.innerHTML='<div class="rbox"><div class="cards"><div class="card"><div class="l">总分</div><div class="v '+sCls(p.total_score,100)+'">'+(p.total_score||'-')+'</div></div><div class="card"><div class="l">基础分</div><div class="v">'+(p.basic_score||'-')+'</div></div><div class="card"><div class="l">高阶分</div><div class="v">'+(p.advanced_score||'-')+'</div></div><div class="card"><div class="l">条目数</div><div class="v">'+((p.items||[]).length)+'</div></div><div class="card"><div class="l">耗时</div><div class="v" style="font-size:18px;">'+dt+'s</div></div></div><div style="margin-top:12px"><b>Output</b></div><div style="margin-top:8px">'+renderOutput(o)+'</div></div>';}else{box.innerHTML='<div style="background:#fee2e2;color:#dc2626;padding:8px 12px;border-radius:6px;margin:8px 0;font-size:13px">评测失败: '+(d.error||'')+'</div>';}}catch(e){box.innerHTML='<div style="background:#fee2e2;color:#dc2626;padding:8px 12px;border-radius:6px;margin:8px 0;font-size:13px">请求失败: '+e+'</div>';}btn.disabled=false;btn.innerHTML='开始评测';}
let csvR=[];
function renderCSVTable(){const tb=document.getElementById('csv-tb');tb.innerHTML='';csvR.forEach((row,i)=>{const tr=document.createElement('tr');tr.innerHTML='<td class="ck"><input type="checkbox" class="ck-i" data-i="'+i+'" checked></td><td>'+(i+1)+'</td><td>'+esc(row.clienttime||'')+'</td><td class="pv">'+esc((row.content_preview||'').substring(0,70))+'</td><td class="pv">'+esc((row.modeloutput_preview||'').substring(0,70))+'</td>';tb.appendChild(tr);});}
async function uploadCSV(ev){const file=ev.target.files[0];if(!file)return;const tb=document.getElementById('csv-tb');tb.innerHTML='<tr><td colspan="5"><span class="ld"></span> 解析中...</td></tr>';const fd=new FormData();fd.append('file',file);try{const r=await fetch('/api/upload-csv',{method:'POST',body:fd});csvR=await r.json();renderCSVTable();document.getElementById('bt-prg').innerHTML='上传: '+csvR.length+' 行';}catch(e){tb.innerHTML='<tr><td colspan="5" style="color:#dc2626;">'+e+'</td></tr>';}}
function selAll(v){document.querySelectorAll('.ck-i').forEach(c=>c.checked=v);}
let batchState='idle';
function setBtns(s){const btn=document.getElementById('bt-btn'),pa=document.getElementById('bt-pause'),sp=document.getElementById('bt-stop');btn.style.display=(s==='idle'||s==='done')?'':'none';pa.style.display=(s==='running'||s==='paused')?'':'none';pa.textContent=s==='paused'?'继续':'暂停';sp.style.display=(s==='running'||s==='paused')?'':'none';if(s==='idle'||s==='done'){btn.disabled=false;btn.textContent='评测选中行';}}
function pauseBatch(){if(batchState==='running'){batchState='paused';setBtns('paused');}else if(batchState==='paused'){batchState='running';setBtns('running');}}
function stopBatch(){batchState='stopped';}
async function evBat(){if(batchState==='running'||batchState==='paused')return;const cks=[...document.querySelectorAll('.ck-i:checked')];if(!cks.length){alert('请至少选择一行');return;}batchState='running';setBtns('running');await fetch('/api/start-batch',{method:'POST'});const bar=document.getElementById('bt-bar');bar.style.display='block';const fill=bar.querySelector('.pfill');const txt=document.getElementById('bt-prg');document.getElementById('bt-res').innerHTML='<table><thead><tr><th>#</th><th>总分</th><th>基础</th><th>高阶</th><th>摘要</th></tr></thead><tbody id="bt-tb"></tbody></table>';const bt=document.getElementById('bt-tb');let done=0;const total=cks.length;for(const ck of cks){while(batchState==='paused'){await new Promise(r=>setTimeout(r,300));}if(batchState==='stopped')break;const idx=parseInt(ck.dataset.i);fill.style.width=(done/total*100)+'%';txt.textContent=done+'/'+total+' 评测中: 行'+(idx+1);try{const r=await fetch('/api/evaluate',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({row_index:idx})});const d=await r.json();done++;const tr=document.createElement('tr');if(d.success){const p=d.parsed;tr.innerHTML='<td>'+(idx+1)+'</td><td class="sc '+sCls(p.total_score,100)+'">'+esc(p.total_score||'-')+'</td><td>'+esc(p.basic_score||'-')+'</td><td>'+esc(p.advanced_score||'-')+'</td><td class="sum">'+esc(p.summary||'')+'</td>';fetch('/api/save-batch-result',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({row_index:idx,raw_response:d.raw||'',parsed:d.parsed,error:null})});}else{tr.innerHTML='<td>'+(idx+1)+'</td><td colspan="4" style="color:#dc2626;">失败: '+esc(d.error||'')+'</td>';fetch('/api/save-batch-result',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({row_index:idx,raw_response:d.raw||'',parsed:null,error:d.error})});}bt.appendChild(tr);document.getElementById('bt-dl').disabled=false;}catch(e){done++;const tr=document.createElement('tr');tr.innerHTML='<td>'+(idx+1)+'</td><td colspan="4" style="color:#dc2626;">'+e+'</td>';bt.appendChild(tr);}fill.style.width=(done/total*100)+'%';}const finished=batchState!=='stopped';batchState='idle';setBtns('done');txt.textContent=done+'/'+total+(finished?' 全部完成':' 已结束');}
async function downloadResults(){try{const r=await fetch('/api/download-results');if(!r.ok){alert('download failed');return;}const blob=await r.blob();const cd=r.headers.get('content-disposition')||'';let fn='results.csv';const m2=cd.match(/filename="?([^"]+)"?/);if(m2)fn=m2[1];const a=document.createElement('a');a.href=URL.createObjectURL(blob);a.download=fn;document.body.appendChild(a);a.click();document.body.removeChild(a);URL.revokeObjectURL(a.href);}catch(e){alert('download failed: '+e);}}
async function genReport(){try{const r=await fetch('/api/generate-report');const d=await r.json();if(!d.success){alert(d.error||'failed');return;}const r2=await fetch('/results/'+d.file);const blob=await r2.blob();const a=document.createElement('a');a.href=URL.createObjectURL(blob);a.download=d.file;document.body.appendChild(a);a.click();document.body.removeChild(a);URL.revokeObjectURL(a.href);document.getElementById('bt-prg').textContent='('+d.count+'items)';}catch(e){alert('failed: '+e);}}
async function genReportFromJL(){const f=document.getElementById('jl-sel').value;if(!f){alert('select JSONL first');return;}try{const r=await fetch('/api/generate-report?file='+encodeURIComponent(f));const d=await r.json();if(!d.success){alert(d.error||'failed');return;}const r2=await fetch('/results/'+d.file);const blob=await r2.blob();const a=document.createElement('a');a.href=URL.createObjectURL(blob);a.download=d.file;document.body.appendChild(a);a.click();document.body.removeChild(a);URL.revokeObjectURL(a.href);document.getElementById('res-cnt').textContent='('+d.count+'items)';}catch(e){alert('failed: '+e);}}
async function loadPromptInfo(){try{const r=await fetch('/api/prompt-info');const d=await r.json();document.getElementById('prompt-name').textContent=(d.is_default?'默认Prompt: ':'自定义Prompt: ')+d.name;}catch(e){}}
async function uploadPrompt(ev){const file=ev.target.files[0];if(!file)return;const fd=new FormData();fd.append('file',file);try{const r=await fetch('/api/upload-prompt',{method:'POST',body:fd});const d=await r.json();if(d.success){document.getElementById('prompt-name').textContent='自定义Prompt: '+d.name;}}catch(e){alert('上传失败');}}
async function resetPrompt(){try{await fetch('/api/reset-prompt',{method:'POST'});loadPromptInfo();}catch(e){}}
// === Added functions for results detail ===
async function loadJL(){const f=document.getElementById('jl-sel').value;if(!f){alert('请选择或上传JSONL文件');return;}await fetchJL('/api/load-jsonl?file='+encodeURIComponent(f));}
async function fetchJL(url){const tb=document.getElementById('res-tb');tb.innerHTML='<tr><td colspan="9"><span class="ld"></span> 加载中...</td></tr>';try{const r=await fetch(url);const d=await r.json();document.getElementById('res-cnt').textContent='共 '+d.length+' 条';renderResults(d);}catch(e){tb.innerHTML='<tr><td colspan="9" style="color:#dc2626;">'+e+'</td></tr>';}}
function renderResults(records){const tb=document.getElementById('res-tb');tb.innerHTML='';records.forEach((rec,i)=>{const p=rec.parsed||{};const ts=p.total_score||'';const tr=document.createElement('tr');tr.style.cursor='pointer';tr.innerHTML='<td>'+(i+1)+'</td><td>'+esc(rec.clienttime||'')+'</td><td class="sc '+sCls(ts,100)+'">'+esc(ts)+'</td><td>'+esc(p.basic_score||'-')+'</td><td>'+esc(p.advanced_score||'-')+'</td><td>'+(p.veto_triggered?'<span style="background:#fee2e2;color:#dc2626;padding:2px 8px;border-radius:12px;font-size:11px">触发</span>':'<span style="background:#dcfce7;color:#16a34a;padding:2px 8px;border-radius:12px;font-size:11px">无</span>')+'</td><td>'+((p.items||[]).length)+'</td><td>'+esc(p.confidence||'')+'</td><td class="sum" title="'+esc((p.summary||'').substring(0,300))+'">'+esc(p.summary||'')+'</td>';tr.onclick=()=>toggleD(i,rec);tb.appendChild(tr);const dr=document.createElement('tr');dr.className='dr';dr.id='d-'+i;tb.appendChild(dr);});}
function toggleD(idx,rec){const el=document.getElementById('d-'+idx);if(el.classList.contains('on')){el.classList.remove('on');el.innerHTML='';return;}el.classList.add('on');const p=rec.parsed||{};let c=rec.content||'(无)';let o=rec.modeloutput||'(无)';el.innerHTML='<td colspan="9"><div style="margin-bottom:8px"><b>Content</b></div><div style="background:#f8fafc;padding:12px;border-radius:6px;font-size:13px;line-height:1.7;white-space:pre-wrap;max-height:300px;overflow:auto">'+esc(c)+'</div><div style="margin:12px 0"><b>Output</b></div><div>'+renderOutput(o)+'</div>'+renderDetailScores(p)+'</td>';}
function renderDetailScores(p){let h='<div style="margin:12px 0"><b>评分明细</b></div>';if(p.items){p.items.forEach(function(it){h+='<div style="border:1px solid #e2e8f0;border-radius:6px;padding:8px;margin-bottom:8px"><div style="font-weight:600;margin-bottom:4px;font-size:13px">条目 '+esc(it.rank||'?')+'</div>';h+='<table style="width:100%;border-collapse:collapse;font-size:11px"><tr><th style="background:#f1f5f9;padding:3px 6px;text-align:left">维度</th><th style="background:#f1f5f9;padding:3px 6px">得分</th><th style="background:#f1f5f9;padding:3px 6px;text-align:left">理由</th></tr>';['D1','D2','D3','D4','D5','D6'].forEach(function(k){var s=(it.scores||{})[k]||{};var sc=parseFloat(s.score);h+='<tr><td style="padding:3px 6px;font-weight:600">'+k+' '+(DIM[k]||'')+'</td><td style="padding:3px 6px;text-align:center;font-weight:700;color:'+(sc>=4?'#16a34a':sc<=1?'#dc2626':'#718096')+'">'+sFmt(s.score,4)+'</td><td style="padding:3px 6px;font-size:11px;color:#718096">'+esc(s.reason||'')+'</td></tr>';});['A1','A2','A3','A4','A5'].forEach(function(k){var s=(it.advanced||{})[k]||{};var sc=parseFloat(s.score);h+='<tr><td style="padding:3px 6px;font-weight:600">'+k+' '+(DIM[k]||'')+'</td><td style="padding:3px 6px;text-align:center;font-weight:700;color:'+(sc>=4?'#16a34a':sc<=1?'#dc2626':'#718096')+'">'+sFmt(s.score,4)+'</td><td style="padding:3px 6px;font-size:11px;color:#718096">'+esc(s.reason||'')+'</td></tr>';});h+='</table></div>';});}if(p.greeting){var g=p.greeting;h+='<div style="border:1px solid #e2e8f0;border-radius:6px;padding:8px;margin-bottom:8px"><div style="font-weight:600;font-size:13px;margin-bottom:4px">引导语评分</div><table style="width:100%;border-collapse:collapse;font-size:11px"><tr><th style="background:#f1f5f9;padding:3px 6px;text-align:left">维度</th><th style="background:#f1f5f9;padding:3px 6px">得分</th></tr>';['G1','G2','G3'].forEach(function(k){var s=g[k]||{};h+='<tr><td style="padding:3px 6px;font-weight:600">'+k+' '+(DIM[k]||'')+'</td><td style="padding:3px 6px;text-align:center;font-weight:700">'+sFmt(s.score,4)+'</td></tr>';});h+='</table></div>';}if(p.decision){var dc=p.decision;h+='<div style="border:1px solid #e2e8f0;border-radius:6px;padding:8px;margin-bottom:8px"><div style="font-weight:600;font-size:13px;margin-bottom:4px">整组评分</div><table style="width:100%;border-collapse:collapse;font-size:11px"><tr><th style="background:#f1f5f9;padding:3px 6px;text-align:left">维度</th><th style="background:#f1f5f9;padding:3px 6px">得分</th></tr>';['S1','S2','S3'].forEach(function(k){var s=dc[k]||{};h+='<tr><td style="padding:3px 6px;font-weight:600">'+k+' '+(DIM[k]||'')+'</td><td style="padding:3px 6px;text-align:center;font-weight:700">'+sFmt(s.score,4)+'</td></tr>';});h+='</table></div>';}return h;}
async function uploadJL(ev){const file=ev.target.files[0];if(!file)return;const text=await file.text();const lines=text.trim().split('\n').filter(l=>l.trim());const records=[];for(const l of lines){try{records.push(JSON.parse(l));}catch(e){}}document.getElementById('res-cnt').textContent='上传: '+records.length+' 条';renderResults(records);}
function sampleRows(){const x=parseInt(document.getElementById('sample-home').value)||0;const y=parseInt(document.getElementById('sample-space').value)||0;const home=[],space=[];csvR.forEach((row,i)=>{const c=(row.content_preview||'');if(c.includes('首页')||c.includes('AI桌面')){home.push(i);}else{space.push(i);}});function pick(arr,n){const s=[...arr].sort(()=>Math.random()-0.5);return new Set(s.slice(0,Math.min(n,arr.length)));}const hp=pick(home,x),sp=pick(space,y);const sel=new Set([...hp,...sp]);document.querySelectorAll('.ck-i').forEach(c=>{c.checked=sel.has(parseInt(c.dataset.i));});document.getElementById('bt-prg').textContent='抽样: 首页'+hp.size+'/'+home.length+' 空间'+sp.size+'/'+space.length+' 共'+sel.size+'条';}
loadPromptInfo();loadJLlist();
</script></body></html>'''

@app.route("/")
def index(): return HTML

@app.route("/results/<path:filename>")
def serve_result(filename):
    return send_from_directory(OUTPUT_DIR, filename)

@app.route("/api/jsonl-files")
def api_jsonl_files():
    files = sorted(glob.glob(os.path.join(OUTPUT_DIR, "*.jsonl")))
    return jsonify([os.path.basename(f) for f in files])

_WIN_RESERVED = {"CON", "PRN", "AUX", "NUL",
                 *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}


def safe_upload_name(name, fallback="unknown"):
    """Sanitize an uploaded file name, preserving Unicode.

    werkzeug.secure_filename 只留 ASCII，会把中文 Prompt 名（如
    「璇玑feed评测Prompt_feed.md」）整个剥没，故自写净化：
    剥路径分量（两种分隔符）、控制字符、Windows 保留字符 <>:"/\\|?*、
    首尾点与空格、保留设备名（CON/NUL/COM1…），限长 120。
    用于 _CSV_TAG（会进输出文件名与报告 HTML）与 _PROMPT_OVERRIDE_NAME。
    """
    if not isinstance(name, str) or not name.strip():
        return fallback
    name = name.replace("\\", "/").rsplit("/", 1)[-1]
    name = "".join(ch for ch in name if ord(ch) >= 32 and ch != "\x7f")
    name = re.sub(r'[<>:"/\\|?*]', "_", name)
    name = name.strip(" .")
    if len(name) > 120:
        stem, dot, ext = name.rpartition(".")
        name = (stem[:120 - len(ext) - 1] + "." + ext) if dot and len(ext) <= 10 else name[:120]
    if name.split(".")[0].upper() in _WIN_RESERVED:
        name = "_" + name
    return name or fallback


def safe_result_path(name):
    """Resolve a client-supplied file name inside OUTPUT_DIR, or return None.

    os.path.join discards the base when the second part is absolute, and it
    does not stop '..'. Both /api/load-jsonl and /api/generate-report used it
    directly on a query parameter, which allowed reading files outside
    results/ (verified 2026-12-16: '..\\README.md' returned 500, not 404,
    proving the file was opened). Reject anything that escapes the directory.
    """
    if not name or not isinstance(name, str):
        return None
    if "\x00" in name:
        return None
    base = os.path.realpath(OUTPUT_DIR)
    target = os.path.realpath(os.path.join(base, name))
    if target != base and not target.startswith(base + os.sep):
        return None
    return target


@app.route("/api/load-jsonl")
def api_load_jsonl():
    fname = request.args.get("file", "")
    fpath = safe_result_path(fname)
    if fpath is None:
        return jsonify({"error": "invalid file name"}), 400
    if not os.path.exists(fpath): return jsonify({"error": "file not found"}), 404
    records = []
    with open(fpath, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                obj = json.loads(line)
                obj.pop("raw_response", None)
                records.append(obj)
    return jsonify(records)

@app.route("/api/upload-csv", methods=["POST"])
def api_upload_csv():
    global _CSV_DATA, _CSV_TAG, _CSV_RAW_ROWS, _CSV_DELIM, _CSV_HEADER
    f = request.files.get("file")
    if not f: return jsonify({"error": "no file"}), 400
    _CSV_TAG = safe_upload_name(os.path.splitext(os.path.basename(f.filename or "unknown"))[0])
    raw = f.read().decode("utf-8-sig")
    # Detect format: JSONL or CSV
    first_line = raw.strip().split('\n')[0].strip()
    is_jsonl = first_line.startswith('{') and '"modelinput"' in first_line[:200]
    _CSV_DATA = []
    if is_jsonl:
        _CSV_DELIM = "|"
        _CSV_HEADER = ["clienttime", "modelinput", "modeloutput"]
        _CSV_RAW_ROWS = []
        for line in raw.strip().split('\n'):
            line = line.strip()
            if not line: continue
            try:
                obj = json.loads(line)
            except: continue
            mi = obj.get("modelinput", "")
            try:
                mi_obj = json.loads(mi)
                content = mi_obj.get("content", "")
            except:
                content = mi
            modeloutput = obj.get("modeloutput", "")
            clienttime = str(obj.get("clienttime", ""))
            _CSV_DATA.append({"clienttime": clienttime, "content": content, "modeloutput": modeloutput})
            _CSV_RAW_ROWS.append({"clienttime": clienttime, "modelinput": mi, "modeloutput": modeloutput})
    else:
        first_line = raw.split('\n')[0].strip().lstrip('\ufeff')
        delim = '|' if '|' in first_line else ','
        _CSV_DELIM = delim
        reader = csv.DictReader(io.StringIO(raw, newline=""), delimiter=delim)
        rows = list(reader)
        if not rows or (len(rows[0]) <= 1 and len(rows) > 1):
            other = ',' if delim == '|' else '|'
            reader = csv.DictReader(io.StringIO(raw, newline=""), delimiter=other)
            rows = list(reader)
        _CSV_RAW_ROWS = rows
        _CSV_HEADER = reader.fieldnames or []
        for r in rows:
            mi = r.get("modelinput", "")
            if mi:
                try:
                    mi_obj = json.loads(mi)
                    content = mi_obj.get("content", r.get("input", r.get("content", "")))
                except (json.JSONDecodeError, TypeError):
                    content = r.get("input", r.get("content", mi))
            else:
                content = r.get("input", r.get("content", ""))
            modeloutput = r.get("modeloutput", r.get("output", ""))
            clienttime = r.get("clienttime", r.get("row_index", ""))
            _CSV_DATA.append({"clienttime": clienttime, "content": content, "modeloutput": modeloutput})
    previews = [{"clienttime": d["clienttime"], "content_preview": d["content"][:80], "modeloutput_preview": d["modeloutput"][:80]} for d in _CSV_DATA]
    os.makedirs(os.path.dirname(_CSV_CACHE_PATH), exist_ok=True)
    with open(_CSV_CACHE_PATH, "w", encoding="utf-8") as f:
        json.dump({"data": _CSV_DATA, "tag": _CSV_TAG}, f, ensure_ascii=False)
    return jsonify(previews)

@app.route("/api/evaluate", methods=["POST"])
def api_evaluate():
    data = request.get_json()
    row_index = data.get("row_index")
    if row_index is not None:
        _ensure_csv_data()  # 服务重启/热重载后，从 results/_csv_data.json 自动恢复上传的数据
        if 0 <= row_index < len(_CSV_DATA):
            row = _CSV_DATA[row_index]
            content = row.get("content", "")
            modeloutput = row.get("modeloutput", "")
        else:
            # 不再静默降级为空输入评测（会浪费LLM调用并产出无条目的无效结果）
            return jsonify({"success": False, "parsed": None, "raw": "",
                            "error": f"行号 {row_index} 不在已加载的 {len(_CSV_DATA)} 行数据中（服务可能已重启清空内存）。请刷新页面、重新上传CSV后再评测"})
    else:
        content = data.get("content", "")
        modeloutput = data.get("modeloutput", "")
    # 生产数据中 109/148 行的 modeloutput 混有 </br> 畸形标签，先清洗再解析，
    # 否则整串作为纯文本发给裁判模型，影响其对输出结构的理解
    cleaned = re.sub(r"</?br\s*/?>", "", modeloutput)
    try:
        output_obj = json.loads(cleaned)
    except json.JSONDecodeError:
        output_obj = modeloutput
    user_msg = json.dumps({"input": content, "output": output_obj}, ensure_ascii=False)
    # 最多重试2次：LLM 偶发偏离输出格式（json_parse_failed）时自动重评
    try:
        prompt_text = get_prompt()
    except Exception as e:
        # Prompt 文件缺失/不可读时给出明确错误，而不是裸 500
        return jsonify({"success": False, "parsed": None, "raw": "",
                        "error": f"加载评分Prompt失败（{e}）。请检查工作目录下是否存在 璇玑feed评测Prompt_feed.md，或重启服务时先 cd 到 eval 目录；也可在页面上传自定义Prompt"})
    if "{card_content}" in prompt_text:
        prompt_text = prompt_text.replace("{card_content}", user_msg)
        user_msg = "请按步骤评分并输出JSON"
    raw_text, parsed, err = "", None, None
    for _attempt in range(2):
        try:
            raw_text = call_codeagent(prompt_text, user_msg)
            parsed = extract_json(raw_text)
            if parsed is not None:
                break
            err = "json_parse_failed"
        except Exception as e:
            err = str(e)
    # v11 prompt outputs dimension scores only; aggregates are computed here.
    # Title side (D/A/S) + Greeting + context; C (正文) intentionally not scored.
    if isinstance(parsed, dict) and "items" in parsed and "total_score" not in parsed:
        try:
            agg = score_title(parsed, output_obj if isinstance(output_obj, dict) else None)
            parsed.update({k: v for k, v in agg.items() if k != "item_details"})
            for it, det in zip(parsed.get("items") or [], agg.get("item_details") or []):
                if isinstance(it, dict):
                    it["item_score"] = det["item_score"]
                    it["item_advanced_score"] = det["item_advanced_score"]
                    it["gated"] = det["gated"]
                    it["gate_dims"] = det["gate_dims"]
        except Exception as exc:
            parsed["scoring_error"] = f"{type(exc).__name__}: {exc}"
    return jsonify({"success": parsed is not None, "parsed": parsed, "raw": raw_text,
                    "error": None if parsed else (err or "json_parse_failed")})

@app.route("/api/save-batch-result", methods=["POST"])
def api_save_batch_result():
    global _BATCH_RUN_ID
    _ensure_csv_data()  # 热重载后恢复数据，保证 content/clienttime 能正确附带
    data = request.get_json()
    idx = data.get("row_index", 0)
    if 0 <= idx < len(_CSV_DATA):
        row = _CSV_DATA[idx]
        data["clienttime"] = row.get("clienttime", "")
        data["content"] = row.get("content", "")
        data["modeloutput"] = row.get("modeloutput", "")
    data["row_index"] = idx
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    jsonl_path = os.path.join(OUTPUT_DIR, f"eval_detail_{_CSV_TAG}_{_BATCH_RUN_ID}.jsonl")
    with open(jsonl_path, "a", encoding="utf-8") as f:
        f.write(json.dumps(data, ensure_ascii=False) + "\n")
    return jsonify({"success": True})
    return jsonify({"success": True})

@app.route("/api/start-batch", methods=["POST"])
def api_start_batch():
    global _BATCH_RUN_ID
    import time as _time
    _BATCH_RUN_ID = _time.strftime("%Y%m%d_%H%M%S")
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    return jsonify({"success": True, "run_id": _BATCH_RUN_ID})

@app.route("/api/upload-prompt", methods=["POST"])
def api_upload_prompt():
    global _PROMPT_OVERRIDE, _PROMPT_OVERRIDE_NAME
    f = request.files.get("file")
    if not f: return jsonify({"error": "no file"}), 400
    _PROMPT_OVERRIDE = f.read().decode("utf-8")
    _PROMPT_OVERRIDE_NAME = safe_upload_name(f.filename, fallback="prompt.md")
    return jsonify({"success": True, "name": _PROMPT_OVERRIDE_NAME})

@app.route("/api/prompt-info")
def api_prompt_info():
    from eval_recommend import PROMPT_PATH
    return jsonify({"name": _PROMPT_OVERRIDE_NAME if _PROMPT_OVERRIDE_NAME else os.path.basename(PROMPT_PATH), "is_default": _PROMPT_OVERRIDE is None})

@app.route("/api/reset-prompt", methods=["POST"])
def api_reset_prompt():
    global _PROMPT_OVERRIDE, _PROMPT_OVERRIDE_NAME
    _PROMPT_OVERRIDE = None
    _PROMPT_OVERRIDE_NAME = None
    return jsonify({"success": True})

@app.route("/api/generate-report")
def api_generate_report():
    file_param = request.args.get("file", "")
    # Determine JSONL path
    if file_param:
        jsonl_path = safe_result_path(file_param)
        if jsonl_path is None:
            return jsonify({"error": "invalid file name"}), 400
        tag = os.path.basename(file_param).replace("eval_detail_", "").replace(".jsonl", "")
    else:
        # Try with _CSV_TAG and _BATCH_RUN_ID first
        import glob as _g
        if _BATCH_RUN_ID:
            candidate = os.path.join(OUTPUT_DIR, f"eval_detail_{_CSV_TAG}_{_BATCH_RUN_ID}.jsonl")
            if os.path.exists(candidate):
                jsonl_path = candidate
                tag = f"{_CSV_TAG}_{_BATCH_RUN_ID}"
            else:
                # Find most recent matching _CSV_TAG
                pattern = os.path.join(OUTPUT_DIR, f"eval_detail_{_CSV_TAG}*.jsonl")
                matches = sorted(_g.glob(pattern), key=os.path.getmtime, reverse=True)
                if matches:
                    jsonl_path = matches[0]
                    tag = os.path.basename(jsonl_path).replace("eval_detail_", "").replace(".jsonl", "")
                else:
                    # Find most recent any
                    all_matches = sorted(_g.glob(os.path.join(OUTPUT_DIR, "eval_detail_*.jsonl")), key=os.path.getmtime, reverse=True)
                    if not all_matches:
                        return jsonify({"error": "no eval_detail_*.jsonl found"})
                    jsonl_path = all_matches[0]
                    tag = os.path.basename(jsonl_path).replace("eval_detail_", "").replace(".jsonl", "")
        else:
            all_matches = sorted(_g.glob(os.path.join(OUTPUT_DIR, "eval_detail_*.jsonl")), key=os.path.getmtime, reverse=True)
            if not all_matches:
                return jsonify({"error": "no eval_detail_*.jsonl found"})
            jsonl_path = all_matches[0]
            tag = os.path.basename(jsonl_path).replace("eval_detail_", "").replace(".jsonl", "")
    if not os.path.exists(jsonl_path):
        return jsonify({"error": f"file not found: {os.path.basename(jsonl_path)}"})
    out_path = os.path.join(OUTPUT_DIR, f"cases_{tag}.html")
    out_path2 = os.path.join(OUTPUT_DIR, f"cases_{tag}_no_input.html")
    count = generate_report(jsonl_path, out_path, out_path2)
    return jsonify({"success": True, "file": os.path.basename(out_path), "file_no_input": os.path.basename(out_path2), "count": count, "tag": tag})


@app.route("/api/download-results")
def api_download_results():
    import glob as _g
    pattern = os.path.join(OUTPUT_DIR, f"eval_detail_{_CSV_TAG}_*.jsonl")
    matches = sorted(_g.glob(pattern), key=os.path.getmtime, reverse=True)
    if not matches:
        pattern2 = os.path.join(OUTPUT_DIR, "eval_detail_*.jsonl")
        matches = sorted(_g.glob(pattern2), key=os.path.getmtime, reverse=True)
    if not matches:
        return jsonify({"error": "no results file found"}), 404
    return send_from_directory(OUTPUT_DIR, os.path.basename(matches[0]), as_attachment=True)

if __name__ == "__main__":
    print("\n  评测台: http://127.0.0.1:5050\n")
    # debug=False（2026-12-17 加固）：关掉 Werkzeug 调试器攻击面与热重载。
    # 热重载曾在评测中重启服务、重置 _BATCH_RUN_ID，把评测明细拆成两个文件（E8）。
    # 代价：改本文件后需手动重启服务。
    app.run(host="127.0.0.1", port=5050, debug=False)
