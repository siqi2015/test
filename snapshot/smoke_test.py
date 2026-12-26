#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""eval_server.py 冒烟测试：不起真实端口，用 Flask test_client 验证所有接口。"""
import sys, json

sys.path.insert(0, r"C:\eval-system")
import eval_server

c = eval_server.app.test_client()
results = []

def check(name, cond):
    results.append((name, bool(cond)))
    print(f"  [{'PASS' if cond else 'FAIL'}] {name}")

print("== 1) GET / (内嵌前端HTML) ==")
r = c.get("/")
check("GET / 返回200且含中文标题", r.status_code == 200 and "评测台" in r.get_data(as_text=True)[:3000])

print("== 2) GET /api/prompt-info ==")
r = c.get("/api/prompt-info")
j = r.get_json()
print("   ", j)
check("prompt-info 返回200", r.status_code == 200)
check("识别默认Prompt名(璇玑feed评测Prompt_feed.md)", j and j.get("name") == "璇玑feed评测Prompt_feed.md")

print("== 3) GET /api/jsonl-files ==")
r = c.get("/api/jsonl-files")
check("jsonl-files 返回200且为列表(含历史结果文件)", r.status_code == 200 and isinstance(r.get_json(), list))
if r.get_json():
    print("   ", r.get_json())

print("== 4) GET /api/generate-report?file=不存在的文件 ==")
r = c.get("/api/generate-report?file=eval_detail_notexist.jsonl")
check("generate-report 对不存在文件返回明确错误", r.status_code == 200 and "not found" in str(r.get_json().get("error", "")))
# 真实报告生成涉及写 results/，受限沙箱可能无权限，由单独的验证脚本覆盖

print("== 5) POST /api/evaluate（真实调用，需本地 codeagent API 8080 在线） ==")
import os, socket
if os.environ.get("SKIP_LLM"):
    print("   [SKIP] SKIP_LLM=1 已设置，跳过真实调用")
    check("SKIP_LLM 模式占位", True)
else:
    def _port_open(p):
        with socket.socket() as s:
            s.settimeout(1.0)
            return s.connect_ex(("127.0.0.1", p)) == 0
    api_online = _port_open(8080)
    print("   8080 在线:", api_online, "（在线时本项将真实调用 LLM，推理型模型约 2-6 分钟）")
    r = c.post("/api/evaluate", json={"content": "测试输入", "modeloutput": "{\"cards\":[]}"})
    j = r.get_json()
    print("   status:", r.status_code, "| success:", (j or {}).get("success"))
    if api_online:
        check("后端在线时 evaluate 返回200且可解析(或明确的解析失败信息)", r.status_code == 200 and j is not None)
    else:
        check("后端离线时 evaluate 返回JSON且success=false", r.status_code == 200 and j and j.get("success") is False)
        check("错误信息指向 8080 连接失败", j and ("8080" in str(j.get("error")) or "Connection" in str(j.get("error")) or "Max retries" in str(j.get("error"))))

print("== 6) 上传自定义Prompt ==")
from io import BytesIO
data = {"file": (BytesIO("你是评测裁判，输出JSON: {card_content}".encode("utf-8")), "custom_prompt.md")}
r = c.post("/api/upload-prompt", data=data, content_type="multipart/form-data")
print("   upload-prompt:", r.get_json())
check("上传自定义Prompt成功", r.get_json().get("success") is True)
r2 = c.get("/api/prompt-info")
check("prompt-info 显示自定义名称", r2.get_json().get("is_default") is False)

print("== 7) 重置Prompt ==")
r = c.post("/api/reset-prompt")
check("reset-prompt 成功", r.get_json().get("success") is True)

print()
failed = [n for n, ok in results if not ok]
print(f"总测试: {len(results)} | 通过: {len(results) - len(failed)} | 失败: {len(failed)}")
if failed:
    print("失败项:", failed)
sys.exit(1 if failed else 0)
