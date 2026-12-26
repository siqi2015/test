# 璇玑主动服务评测台 使用手册（v11-feed）

> **2026-12-15 已切换到 v11-feed 标准。** 旧的 v7（`夜间生产.md` / `主动推荐评测标准_v7.md`）保留在目录里备查，但**不再是默认**，两代分数不可混比。

## 一、启动（就这两步）

```powershell
cd "C:\eval-system"
.\.venv\Scripts\python.exe -X utf8 eval_server.py
```

打开 http://127.0.0.1:5050 ，运行期间不要关终端。

**前置**：裁判 API `127.0.0.1:8080` 必须在跑（`judge-adapter.exe`）。检查：

```powershell
Test-NetConnection 127.0.0.1 -Port 8080
```

### 四个必踩坑

| 坑 | 原因与处理 |
| --- | --- |
| 不能用裸 `python` | PATH 中是 Microsoft Store 占位程序，必须写全路径 `.\.venv\Scripts\python.exe` |
| 必须带 `-X utf8` | 中文 Windows 默认 GBK，缺参读不到中文文件名 Prompt |
| 先启动 8080 裁判 API | 未启动时页面正常但评测报 `Connection refused` / `Max retries` |
| 裁判模型用 `glm-5.2`（关思考） | 5.3 系列思考会烧尽 max_tokens（实测正文仅 3 字符，全部解析失败）；换模型须同步改 `eval_recommend.py` 的 `MODEL` 与 `REQUEST_THINKING` |

---

## 二、当前标准：v11-feed

| 项 | 值 |
| --- | --- |
| 默认 Prompt | **`璇玑feed评测Prompt_feed.md`**（v11，16,584 字符） |
| 配套设计文档 | **`standards/璇玑feed评测设计_feed.md`**（权重、门控、计分算法 + Python 参考实现） |
| 完整规范合订本 | **`standards/璇玑feed评测完整规范_v11.md`**（Prompt + 设计，人读；不作 PROMPT_PATH） |
| 版本串 | `recommendation-standard-v11-feed` |
| 裁判模型 | `glm-5.2`，`REQUEST_THINKING={"type":"disabled"}` |
| 计分实现 | **`score_v11_title.py`**（本项目实现，标题侧）；`score_v11_feed.py`（设计文档 §8 原样提取，含正文，暂未启用；评测跑完后迁入 `tools/`） |

### 架构：模型判断与确定性计算分离

设计文档 §1 原文：

> 评测模型只负责理解内容、依据 Rubric 输出各维度原始分数及理由；Python 程序统一负责校验、门控、权重、归一化及聚合。修改权重时不需要改动模型的评分 Prompt。

所以 **Prompt 不输出任何总分**。`eval_server.py` 的 `/api/evaluate` 在拿到裁判 JSON 后调用 `score_title()` 补算聚合分，再返回给前端与报告。

### 维度体系（22 个）

| 组 | 维度 | 说明 |
| --- | --- | --- |
| 标题基础 | D1–D6 | D1 **固定 4 分、不检查、不参与门控**（设计 §2.3）；D4 在 v11 叫「标题表达与精炼」 |
| 标题高阶 | **A1 / A2 / A3 / A5** | **没有 A4**（v7 的「证据可信」已移到正文侧 C1） |
| 正文交付 | C1 / C2 / C3 | 关键证据 / 思考深度 / 内容呈现 |
| 引导语 | G1–G3 | 独立指标，不计入任何总分 |
| 整组标题 | S1–S3 | 需求覆盖 / 排序合理 / 多样不重复 |
| 上下文质量 | X1–X3 | feed 新增，评 `input.extraInfo`，**独立、不参与任何总分、不门控** |

### 计分公式（设计文档 §7，逐字实现）

```text
raw_I_i = (20*D1 + 15*D2 + 15*D3 + 15*D4 + 15*D5 + 20*D6) / 400
raw_a_i = (A1 + A2 + A3 + A5) / 16
veto_i  = (D2==0 or D3==0 or D6==0)          # D1 不门控
I_i = 0 if veto else raw_I_i
a_i = 0 if veto else raw_a_i

S = (50*S1 + 20*S2 + 30*S3) / 400
basic_score    = 36*mean_I + 24*S             # 0—60
advanced_score = 40*mean_a                    # 0—40
total_score    = basic_score + advanced_score # 0—100

content_item_score = (35*C1 + 45*C2 + 20*C3) / 4   # 独立 100 分
greeting g         = (40*G1 + 30*G2 + 30*G3) / 400 # 0—1
context_score      = (X1 + X2 + X3) / 12           # 0—1
```

**标题总分与正文分是两个并列的 100 分**，正文不参与标题总分（设计 §1 表格、§7.4、第 262 行明确禁止耦合）。

**与 v7 的关键差异**：高阶分母 16（v7 是 20，每维最高贡献 10 分而非 8）；门控去掉 D1；无 A4；新增 C/X。

---

## 三、⚠️ 正文（C1–C3）本轮不评

**原因是数据契约，不是质量问题。**

现有数据（评测数据集）的 chip 协议是「标题 + 给 agent 的指令」：

```json
{"clawAgentPrompt": "...帮我查一下...", "displayText": "...", "expectRecTime": "...", "timeSensitivity": 2}
```

**没有 `chips[].content` 字段**（现有数据中未出现该字段），也没有 `action`、`feedInfo.detailContent`、`output.greetingScope`。

而设计文档 §7.4 规定 `missing` 状态 **C 全 0 且计入分母**。若照此计分，绝大多数条目会被判 0，正文均分被严重稀释——那反映的是「数据协议没有正文字段」，不是「交付质量差」。文档同节明确警告：

> 若原系统确实有合法的空正文且没有 action，应补齐 action 或根据业务协议修改适用规则，**不能在分析中混用**。

**当前处理**：`score_v11_title.py` 返回 `content_score = null`，并输出 `content_status_counts` 与 `content_not_scored_reason` 暴露缺口。**标题总分、Greeting、上下文分照常计算，不受影响。**

要启用正文评分，需数据管线补采：agent 执行后的 chip 正文、feed 详情页纯文本（写入 `feedInfo.detailContent`），并补 `action` 与 `greetingScope`。届时改用 `score_v11_feed.py`。

---

## 四、三种用法

- **批量评测**（最常用）：上传 CSV → 勾选/抽样 →「评测选中行」→ 下载 JSONL / 生成报告
- **单条评测**：粘贴 content 与 modeloutput（参考 `mock_input.json`）→ 开始评测
- **历史结果**：「评测结果」Tab 选 JSONL → 加载 → 重出报告

也可用脚本驱动，无需点页面：

```powershell
cd "C:\workspace"
.\.venv\Scripts\python.exe run_eval.py --input <csv> --out <目标目录>
```

---

## 四之二、测试

### 纯函数单元测试（39 项，约 1 秒，零网络依赖）

```powershell
cd "C:\eval-system"
.\.venv\Scripts\python.exe -X utf8 run_tests.py
```

标准库 `unittest`，无需 pytest。

| 文件 | 项数 | 覆盖 |
| --- | ---: | --- |
| `tests/test_score_v11.py` | 15 | 计分公式（全满分/门控/D1不门控/正确静默12/漏must 0/高阶全0/加权D/正文不计分）、`Fraction(float)` 崩溃回归、`auto_analysis` 吃 v11 与 v7 两种结构 |
| `tests/test_security.py` | 24 | `safe_result_path` 穿越防护、只绑 127.0.0.1、真实 HTTP 断言（服务没起自动跳过）；**2026-12-17 加固**：上传上限配置、`safe_upload_name` 净化（保留中文/剥路径/保留名/控制字符/限长）、413 行为（test client）、两处上传接线、报告 HTML 转义 |

### HTTP 冒烟（9 项，需服务在跑）

```powershell
.\.venv\Scripts\python.exe -X utf8 smoke_test.py     # SKIP_LLM=1 可跳过 LLM 调用
```

两者互补：单元测试不启服务、毫秒级；冒烟测试验证端到端路由。详见 `tests/README.md`。

### 🔴 已修复的路径穿越漏洞（2026-12-16）

`/api/load-jsonl` 与 `/api/generate-report` 曾直接把查询参数拼到 `OUTPUT_DIR`：

```python
fpath = os.path.join(OUTPUT_DIR, fname)   # 旧代码，无校验
```

`os.path.join` 遇绝对路径**丢弃基目录**，也不拦 `..`。
**实测**：`file=..\README.md` 返回 **500**（文件被打开、JSON 解析失败），不存在的文件返回 404
——500 证明文件确实被读取了。

**已修**：新增 `safe_result_path()`，`realpath` 归一后校验是否仍在 `OUTPUT_DIR` 内，越界返回 400。
修复后实测：穿越全 400、不存在 404、正常文件 200。

### ✅ 已处理的安全项（2026-12-17 三项加固）

| 项 | 处理 | 说明 |
| --- | --- | --- |
| `debug=True` | **已关**（`debug=False`） | 调试器攻击面与热重载拆明细（E8）机制一并消除；**改代码后需手动重启服务** |
| 上传大小 | **`MAX_CONTENT_LENGTH = 256MB`** | 按历史最大合法上传取约 3 倍余量；超限自动 413 |
| 上传文件名 | **`safe_upload_name()`** | 自写净化保留中文（werkzeug `secure_filename` 只留 ASCII 会剥没中文 Prompt 名）；剥路径/控制字符/Windows 保留字符与设备名/首尾点空格，限长 120；`_CSV_TAG` 与 `_PROMPT_OVERRIDE_NAME` 均接线，报告 HTML 中 tag 另做 `esc_html` 转义 |

验证：单元测试 39/39、冒烟 9/9（含真实裁判调用与 Prompt 上传/复位）。

## 五、目录组成（2026-12-15 已按类型整理）

```
eval/
├── eval_server.py                  入口：Flask + 13 路由 + 报告生成
├── eval_recommend.py               Prompt 加载 / 裁判调用 / JSON 解析
├── gen_cases.py                    CSS / DIM / 渲染
├── score_v11_title.py              ★ 启用中的确定性计分（标题侧）
├── 璇玑feed评测Prompt_feed.md       ★ 默认 Prompt（PROMPT_PATH 指向它）
├── AGENTS.md                       本仓 agent 规则（会话自动加载）
├── smoke_test.py                   HTTP 冒烟测试（9 项，需服务在跑）
├── run_tests.py                    单元测试入口（39 项，零网络）
├── tests/                          纯函数单元测试 + README
├── README.md
├── results/                        产物：CSV 缓存 / 评测明细 JSONL / HTML 报告
├── standards/                      标准文档
│   ├── 璇玑feed评测完整规范_v11.md   ★ 合订本（Prompt + 设计，人读）
│   ├── 璇玑feed评测设计_feed.md      权重 / 门控 / 计分算法 / Python 参考实现
│   └── archive_v7/                 旧标准备查（6 份）
├── samples/                        mock_input.{json,md} / case_train.md / case_val.md
├── data/                           data_first_10.{csv,jsonl} / model_a_eval.csv
├── archives/                       2012-eval-v2.zip / model_a-result.zip / cases_20261030.html
├── tools/                          辅助脚本（已迁入）
├── 专题子目录                       2012-eval-v2 / extract_output / model_a-result /
│                                   xy_1105_提取 / eval_回归验证（各自带 README）
└── _bak_before_v11/                切换前备份
```

### 为什么这几个文件必须留在根目录

| 文件 | 原因 |
| --- | --- |
| `eval_server.py` | 启动入口 |
| `eval_recommend.py` / `gen_cases.py` / `score_v11_title.py` | 被 `eval_server.py` **同级 import**，移动会 ImportError |
| `璇玑feed评测Prompt_feed.md` | `PROMPT_PATH` 是**相对文件名**，移动会读不到 |
| `results/` | `OUTPUT_DIR` 与 `_CSV_CACHE_PATH` 都指向它 |

### tools/ 已就位（2026-12-16 评测全部结束后迁入）

`build_eval_csv.py`、`build_eval_csv_pairs.py`、`extract_csv.py`、`score_v11_feed.py` 已迁入 `tools/`。
迁移后 `py_compile` 全通过、冒烟测试 9/9、默认 Prompt 正常。

🔴 **运行期间不要在本目录创建或移动 .py**：历史上 Flask `debug=True` 热重载监视 .py，
会触发重启并丢失 `_BATCH_RUN_ID`，把明细 JSONL 拆成两个文件。
**本项目曾因此在 eval 目录放临时脚本，导致一次评测明细被拆成两个文件（含 1 条重复），
事后合并去重才恢复。临时脚本请放到 `workspace/`。**
2026-12-17 起 `debug=False`，热重载机制已消除，但本约定保留为纪律，
且 `workspace/process_guards.py` 的 E8 写锁会在跑批/评测期间机械拦截。

## 五之二、合订本与 Prompt 的关系

`standards/璇玑feed评测完整规范_v11.md`（81,498 B）把**评分 Prompt + 计分设计**逐字合并成一份完整规范，供通读与评审。

🔴 **它不作为 `PROMPT_PATH`**。运行时送模型的仍只有 `璇玑feed评测Prompt_feed.md`。原因：

1. 设计 §1 要求**模型判断与确定性计算分离**——"修改权重时不需要改动模型的评分 Prompt"；
2. Prompt 第 12 节要求"**不输出**权重、加权计算结果或门控字段"，把权重表与公式喂进去会自相矛盾；
3. 输入体积会从 16,584 涨到 42,789 字符（约 2.6 倍），增加 token 成本与超时风险。

**合订本给人看，Prompt 给模型看，权重与聚合在 Python 里。**

## 六、本次切换改了什么（2026-12-15）

| 文件 | 改动 |
| --- | --- |
| `eval_recommend.py` | `PROMPT_PATH` → `璇玑feed评测Prompt_feed.md` |
| `eval_server.py` | 引入 `score_title`；`/api/evaluate` 返回前补算聚合分；`generate_report` 统计纳入 `content_quality` / `context_quality`，无总分时显示维度均分；`auto_analysis` 修两处崩溃（外层 `greeting` 为 null、聚合字段缺失）；错误提示改指新 Prompt |
| `gen_cases.py` | `DIM` 补 C1–C3 / X1–X3；渲染改为**按实际字段遍历**，不再硬编码 A4；支持 per_card greeting 与正文状态 |
| `smoke_test.py` | 默认 Prompt 名断言更新 |
| 新增 | `score_v11_title.py`、`score_v11_feed.py` |

**验证**：`smoke_test.py` 9/9 通过；计分单元测试通过（全 4 分 → total 100 / basic 60 / adv 40；D2=0 门控 → 24；无推荐正确静默 → 12，与设计文档 §7.3 举例一致；高阶全 0 → adv 0 / total 60）；1 条端到端评测成功并出报告。

---

## 六之三、裁判输出不完整的实例（2026-12-16）

某轮评测中，**有裁判只返回了 `context_analysis`，没有 `items`**，
`score_title()` 因此算不出 `total_score`（返回 None）。

**这不是计分器缺陷，是裁判输出被截断**。做对比时必须显式排除该行并注明，
不能让 None 参与均值。

**检查方式**：聚合前过滤 `isinstance(parsed.get("total_score"), (int, float))`，
并打印被排除的 task_id。

## 七、注意事项

- **跨代不可比**：v11-feed 与 v7 / v10 分数不可混作趋势线（设计文档第 7 行明确要求）。
- **行级分数不可复现**：实测同配置重评差 8–24 分，`temperature=0` 无效。做结论用**聚合统计**或同条多评取中位。
- **D1 固定满分不是质量提升**：设计 §2.3 要求看板标注「固定满分/不评测」，避免误读为无幻觉。
- `eval_server.py` 自 2026-12-17 起 `debug=False`：**改代码后需手动重启**；运行期间改本目录文件不再触发重启（热重载已关）。内存态：上传数据可从 `results/_csv_data.json` 恢复，Prompt 覆盖与批次号不恢复。
- 更换默认 Prompt：改 `eval_recommend.py` 的 `PROMPT_PATH` 后重启；页面上传只对当次会话生效。
