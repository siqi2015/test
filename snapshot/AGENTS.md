# eval 规则

只写**从代码和 README 读不出来、且会实质影响结果**的约束。目录结构与启动方式见 `README.md`。
工作区级通用规则见上一级 `AGENTS.md`（若存在）。

---

## 禁止

- **评测或跑批进行中，不在本目录创建或移动 `.py`**。
  历史上 `eval_server.py` 是 `debug=True`，热重载会重启并重置 `_BATCH_RUN_ID`，
  把评测明细 JSONL 拆成两个文件。曾因此拆出重复条目，事后合并去重才恢复。**临时脚本一律放 `../workspace/`。**
  2026-12-17 起 `debug=False`（热重载机制已消除，改代码需手动重启），
  本约定保留为纪律，且 workspace 的 E8 写锁会机械拦截。

- **评测不并行**。`_CSV_DATA`(:10) / `_CSV_TAG`(:11) / `_BATCH_RUN_ID`(:15) /
  `_PROMPT_OVERRIDE`(:18) 都是模块级全局，第二个上传会覆盖第一个的行索引。
  生成与评测可并行（不同服务），**评测之间不行**。

- **不提交真实用户会话数据**。`data/`、`extract_output/`、`2012-eval-v2/`、
  `model_a-result/`、`xy_1105_提取/`、`eval_回归验证/` 含 `llminput` 原文，已 gitignore。
  新增此类目录时同步加规则，只留 README。

- **切 Prompt 会改变后续所有评测**。`_PROMPT_OVERRIDE` 是全局，
  v7 与 v11 必须**串行**跑，不能一边评 v7 一边评 v11。

---

## 口径

- **v7 与 v11-feed 分数不可比**。差异来自标准本身（v11 无 A4、D1 固定 4 分不门控、高阶分母 16 而非 20），不是质量变化。

- **裁判行级不可复现**：同配置重评差 8–24 分，`temperature=0` 无效。
  做结论用聚合或同条多评取中位，**不比单行**。

- **正文 C1–C3 当前不评**。数据协议无 `chips[].content`（现有数据未出现该字段）。
  按设计 §7.4，`missing` 会 C 全 0 且计入分母，大量条目被判 0 会把均分稀释成假低分。
  `score_v11_title.py` 返回 `content_score=None` 并暴露 `content_status_counts`。
  **标题总分、Greeting、上下文分不受影响。**

- **裁判 items 不带 cardType**，只能按展平顺序对回 `cards[].chips[]`。
  实测有少量任务条目数对不上（±1–2 条），
  做卡类聚合时须严格对齐并排除，不能截断补齐（会错位）。

---

## 计分实现

- **模型只给维度分，聚合在 Python**。Prompt 明确禁止输出总分/权重/门控字段。
  `score_title()` 在 `/api/evaluate` 返回前补算，条件是 `"total_score" not in parsed`——
  **v7 裁判直接给总分，所以不会触发 v11 计分器**，两代可共存。

- **期望值要有出处**。设计 §7.3 规定 n=0 时 **S2=S3=0**，S=0.5 → 正确静默总分 **12**；
  S 全设 4 会得 24。`_disp` 取两位小数，断言用 `places=2`。

---

## 交付前

- 跑 `.\.venv\Scripts\python.exe -X utf8 run_tests.py`（39 项，零网络）。
  服务在跑时另跑 `smoke_test.py`（9 项 HTTP）。
- **新产出登记 README**。派生载体（MD→HTML）与源做小节比对，
  标签配平只证明「没坏」，不证明「没漏」。
- 表格数字从数据程序生成，不手写。

---

## 本机环境

- **Python 进程写不进本目录**（`PermissionError`，ACL 正常但被拒），
  Python 派生的 PowerShell 也写不进。改用 `write`/`edit` 工具或直接用 pwsh 工具。
- **内网 PyPI 镜像不可达**，`pip install` 超时。用标准库 `unittest`。
- **必须写 venv 全路径并带 `-X utf8`**，否则读不到中文文件名 Prompt。
- **裁判 API 8080 必须先起**（`judge-adapter.exe`），否则页面正常但评测报 Connection refused。

---

## 已知未处理

（无。原三项已于 2026-12-17 加固完成，见下表与 README「已处理的安全项」。）

| 项 | 现状 |
| --- | --- |
| `debug=True` | **已关**（`debug=False`）。调试器攻击面与热重载拆明细一并消除；改代码后需手动重启 |
| 上传大小 | **已设** `MAX_CONTENT_LENGTH = 256MB`（按历史最大合法上传取约 3 倍余量），超限 413 |
| 上传文件名 | **已净化** `safe_upload_name()`：保留中文、剥路径/控制字符/保留名，`_CSV_TAG` 与 Prompt 名均接线，报告 HTML 另转义 |

路径穿越已修（`safe_result_path`），两个接口越界返回 400。
验证：单元测试 39/39、冒烟 9/9（2026-12-17）。

---

## 维护

新错误同步写入 `../workspace/.agent/ERROR_CHECKLIST.md`，能脚本化的加进 `tests/`。
用户 2026-12-16 明确要求主动总结，不等指出。
