"""从获准的 V11 合订本生成内部 V12 交付包。只读文本，不执行输入中的代码。"""
import argparse
import re
import shutil
from hashlib import sha256
from pathlib import Path

HERE = Path(__file__).resolve().parent


def read(path):
    return path.read_text(encoding="utf-8-sig")


def section(text, start, end):
    return text[text.index(start):text.index(end, text.index(start) + len(start))].strip()


def before(text, marker, addition):
    if text.count(marker) != 1:
        raise ValueError(f"请核对母版章节 {marker}")
    return text.replace(marker, addition.strip() + "\n\n" + marker)


def build(source, dest):
    base = read(source)
    guide = read(HERE.parent / "output-evaluation-v12.md")
    main, design = base.split("# 第二部分 ·", 1)
    prompt = main.split("# 第一部分 ·", 1)[1].split("\n# ", 1)[1].split("\n---", 1)[0]
    prompt = "# " + prompt.strip() + "\n"
    design = "# " + design.split("\n# ", 1)[1].strip() + "\n"
    if len(prompt) != 16584 or len(design) != 25039:
        raise ValueError("母版内容长度不符，请核对来源")
    if not (sha256(prompt.encode()).hexdigest().startswith("b3053e3f9c88996e")
            and sha256(design.encode()).hexdigest().startswith("d37688624788d863")):
        raise ValueError("两部分与已复核的 V11 母版不一致")
    prompt = ("# 主动服务评测 Prompt（V12.0 RC1）\n" + prompt.split("\n", 1)[1]).strip()
    prompt = before(prompt, "## 3. 评分步骤", """### 2.4 混排与证据范围

同一任务可以混排多个页面。保留原卡和条目顺序，整组只评一次。页面位置与任务场景分别理解。不要用未展示的交接指令、技能名、生成日志或页面引用给标题补分。先区分用户明确要求、推测、已产生内容与已完成行为。不得仅凭预测要求必须推荐。缺失图片或关键信息影响判定时，标低置信度并写明受影响的项，不推测图片内容。""")
    detail = next(line[2:] for line in guide.splitlines() if line.startswith("> 对详情型条目"))
    prompt = before(prompt, "## 8. Greeting", "### 7.2 详情页判例\n\n" + detail)
    prompt = before(prompt, "## 11. 校准边界", """### 10.1 空推荐的判断

看到有效的空列表，先依据输入判断有没有仍应覆盖的需求。明确拒绝仅作用于对应范围。画像非空不自动意味着有需求，画像为空也不排除可用的即时信息。无有效需求且业务允许静默才判正确静默。漏掉需求仍按 S1 档位给分。若业务 decision 未提供，不推测决策动机，也不判声明与卡片矛盾。关键证据不足时仅按可见信息评价，降低置信度并在 S1 理由中声明限制。没有推荐条目时 S2、S3 为零。裁判返回的 decision 始终是 S1 至 S3 评分组。""")
    design = "# 主动服务评测设计与计分（V12.0 RC1）\n\n本版沿用 V11-feed 的评分结构。下文关于 v10 和 v11 的迁移说明仅作历史解释。交付专项单列。\n\n" + design[design.index("## 1. 核心结论"):]
    design = re.sub(r"^\*\*input 契约.*$", "沿用第一部分的 input 字段表。历史数据可能使用 currentTime、chatHistory 表示场景时间与对话，核对语义后映射。extraInfo 字段缺失与提供空串仍分别处理。", design, flags=re.M)
    design = before(design, "## 3. 标题评测", """### 2.5 V12 送评前处理

以生成当时的任务版本为准。先保存原始终态，再制备主评测 input、output 和独立的交付清单。主评测只接收原评分对象所需字段。将模型指令、技能说明和用户数据分开。未确认引导语范围、关键对象无法对应或主协议不满足时，标明受影响的模块和原因，禁止伪造默认值或静默去样。

""" + section(guide, "| 对象 | 建议先做", "### 6.4") + """

例如，从 feedInfo.downLoadUrl 找到同一任务、同一张卡且版本一致的快照。仅将核实的可读文本补入送评副本的 detailContent。对已确认的委派，以对应 chip 的 clawAgentPrompt 作为 E1/E2 证据，referenceSkills 和该版目录用于 E3。外跳目标由 associatedCardInfo 与实际跳转记录核对。轻应用按 webappGeneration 的操作逐条关联可信回执。缺少实际回执时不凭命令推断成功。业务 decision 缺失时允许省略并记录缺口。greetingScope 必须能由该版展示协议确定。旧 G 按原式保留，另报按业务无需显示的项目。

严格 JSON 检查先看原始字符串，平台能容错与否另记。使用当版结构定义按页面和卡型核对必填字段、长度及数量。检查时间需提供时区和参照日期。是否允许生成详情卡由任务场景和输入开关共同决定。未确认必须生成时不能因缺卡扣分。缺少版本依据时将专属校验标为未知。结构检查由平台接入，附件程序仅实现列出的通用项目。""")
    design = re.sub(r"^- \*\*C 的对象\*\*.*$", "- **C 的对象**为摘要和同版可读详情的合并内容。重复首句只作一份依据。", design, flags=re.M)
    design = before(design, "## 5. 上下文质量评测", "### 4.7 V12 详情取证与判例\n\n" +
                    section(guide, "1. 每张资讯卡仍为", "### 3.2") + "\n\n" +
                    section(guide, "| 原维度 | 详情页", "**可复制") + "\n\n" +
                    section(guide, "以下均为虚构。固定标题", "## 4. 其他能力"))
    design = (design[:design.index("本版本将旧")] +
              "主评分版本为 recommendation-standard-v12.0-rc1。单独保存生成协议、输入快照、裁判配置、原始评分及交付核查版本。按同一批输入、相同证据和算法比较。\n\n" +
              design[design.index("## 8. Python 参考实现"):])
    design = design.replace("recommendation-standard-v11-feed", "recommendation-standard-v12.0-rc1")
    design = re.sub(r"^6. \*\*版本对照.*$", "6. **版本对照。** 固定裁判返回，除版本字段外按原公式复算应一致。再分开比较补证与改提示造成的变化。", design, flags=re.M)
    design = design[:design.index("## 11. 本次设计决策")].strip()
    score = design.split("```python\n", 1)[1].split("\n```", 1)[0] + "\n"
    aux = read(HERE / "review.md").strip()
    rules = read(HERE / "README.md").split("## 先对照输出",1)[1].strip()
    design += """

## 11. V12 交付专项与试用

使用经过固定的输入生成一次交付清单。页面文字质量仍由 C 评一次。其余专项输出状态与原因，保留证据位置，均不并入标题、正文、引导语或上下文评分。内容安全和页面真实可用性仍需相应证据。试用结果不能单独作为产品准出、训练淘汰或奖励信号。

### 11.1 先对照输出""" + rules.replace("## 判分与回传","### 11.2 判分与回传") + """

### 11.3 试用自检

""" + section(guide, "优先从运行 V11 的环境", "依据为 V11") + """

### 11.4 可单独使用的专项提示

仅当需要判断交付语义时，与单个 requests 对象一起发送。不要并入第一部分。

""" + aux.replace("# V12 交付一致性复核提示","**V12 交付一致性复核提示**") + """

### 11.5 虚构样例

下例 review 是预设判断，仅用于核对接入。
```json
""" + read(HERE / "examples.json") + """```

### 11.6 交付核查参考程序

保存为 delivery.py，将上面的任务数组保存为 examples.json，运行 python3 delivery.py examples.json。该程序只处理核查清单，不调用裁判。

```python
""" + read(HERE / "delivery.py") + "```"
    intro = """# 主动服务评测完整规范 · V12.0 RC1

2026-12-24 · 内部试用稿 · 以 V11-feed 为基线。未完成真实平台试跑。

## 一页接入指南

**目标**　评估推荐展示之后，用户能获得的详情、交接、轻应用或外跳内容是否与承诺相符。原始六组分数和 JSON 结构保持兼容。未取到的证据如实标注。

| 评测同事要做的事 | 使用材料 | 成果 |
| --- | --- | --- |
| 继续评价标题、正文、组合、引导语、上下文 | 只将第一部分或 main-prompt.md 用于主裁判 | 原结构的逐维分数和理由。空推荐、混排和详情判例已补充 |
| 拿到实际交付的证据 | 第二部分 §2.5、§4.6–4.7、§11 | 按任务和对象位置关联，保留证据范围与缺口 |
| 核算分数 | 第二部分 §7–9 或 score.py 的 score_recommendation(judge, output) | 标题、正文、引导语、上下文分开统计 |
| 增加交付核查 | 第二部分 §11 或 delivery.py | 格式、详情、交接、轻应用、跳转的独立结果 |
| 按需复核语义 | 只给单独的专项裁判 review.md 和一条请求 | 返回对象、状态与理由，回填后重跑核查 |

**第一次试用**　先运行合成例，检查技能合法但交接错误、缺证和操作失败能否分开。再从同一批开发任务保留原文并整理核查清单，先用 delivery.py 确认详情关联，将 verified_text 按原路径填入送评副本，运行主评测。其余专项按需复核。报告同时列出总任务、可对齐任务、排除原因、各检查覆盖和失败数。只替换主提示无法取得新增证据。

**版本边界**　与 V11-feed 相比，原权重、门控、条目展开、聚合算法均保留。改提示或补证可能改变模型判分。涉及历史对比时先冻结相同输入。完整合订本供人阅读，切勿整体送给裁判。

---

# 第一部分 · 主评分 Prompt

"""
    full = intro + prompt + "\n\n---\n\n# 第二部分 · 计分设计与算法\n\n" + design + "\n"
    dest.mkdir(parents=True, exist_ok=False)
    for name, body in [("V12.md", full), ("main-prompt.md", prompt + "\n"), ("score.py", score)]:
        (dest/name).write_text(body, encoding="utf8")
    for name in ("examples.json", "delivery.py", "review.md", "test_delivery.py"):
        shutil.copyfile(HERE/name, dest/name)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("source", type=Path)
    cli.add_argument("dest", type=Path)
    args = cli.parse_args()
    build(args.source, args.dest)
