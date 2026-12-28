# V12 RC3 · 单任务离线适配

候选版本。用同一份应评清单制备请求和校验回传。内部完整规范、主提示、计分器与业务规则表独立分发。RC2 保持冻结，不要把两版请求、提示和评分程序混用。无网络调用。

**[离线验收与评测侧交接](pilot.md)**。只有 V11-feed 合订本时，用 [from_v11.py](from_v11.py) 在内网生成两版运行文件。已有 RC2 时仍可用 upgrade.py。已有请求用 [只读模拟检查](replay_pilot.py) 复核。三类任务使用 pilot.py 做材料检查，本阶段已通过 mock。评测侧负责实际模型、接口和调用链路。

## 最短接入路径

使用 Python 3.10+ 与相邻 rc2/requirements.txt 依赖。从包含 rc2、rc3 的目录执行。两个规范路径均指向授权本地副本。

```bash
PYTHONPATH=rc2 RC3_SPEC=/path/to/V12-RC3.md RC2_SPEC=/path/to/RC2.md \
  python3 -m unittest discover -s rc3 -v
```

未提供 V11_SPEC 时跳过 V11 端到端重建测试。不提供 RC2_SPEC 时跳过 RC2 重建测试和两版分数一致性对照。不提供 RC3_SPEC 时不执行配套计分测试。完整规范亦可换成配套 score.py。接入程序将 rc2 和 rc3 加入 PYTHONPATH。

```python
from adapter import prepare_candidate, check_reply
from prepare import index_assets

# 虚构表。生产规则从评测侧的版本化配置读取，不能由待评模型声明。
policy = {"version": "demo-1", "protocol": "demo", "rules": [
    ["home", "TOPIC", "required", "entry"],
    ["detail", "TOPIC", "exempt", "entry"],
    ["home", "FEED_CARD", "required", "body"],
]}
request, audit = prepare_candidate(row, index_assets(manifest), root, policy,
                                   protocol_version="demo")
# 在已核实发送和返回后，每次尝试单独校验
result = check_reply(request, audit, reply, spec_path)
```

1. row 为 RC2 任务行，manifest 为同次运行的资产索引路径，root 为资产根目录。原件只读。调用方按发生顺序保存每次输入、原始回传、审计记录、异常和选择依据。不能用 RC2 的批量回传脚本处理 RC3。
2. 规则按页面、卡型精确匹配。每行的后两项为按卡 G 义务与当步 C 职责。G 用 required 或 exempt，全局只评顶层。C 用 entry 表示只交入口，body 表示负责正文，action 用于有明确动作协议的旧场景，只有空正文且明确 delegate_request 才排除。FEED 只允许 body。若相同页面与卡型有多种职责，先区分协议或在业务适配层复核。规则冲突、未知卡型、未分类的非文字交付和上下文缺口单列。不要用字段缺失反推规则。
3. 未提供作用域时严格制备阻断。只有协议明确时才传 scope 和已核实的 scope_evidence 引用。单独传 scope 在源无范围时只允许诊断，回传需显式 diagnostic=True。实际展示和业务是否接受仍需单独核实。
4. 对应交但空白的材料，先核实原件。只有确认源头漏交才传 confirmed_missing，按卡 G 用 cards[0].greeting，全局用 greeting，C 用 cards[0].chips[0] 或 cards[1]。清单必须精确匹配。提取失败或绑定未知不能作为漏交证明。摘要仍在时 FEED 沿用 scored 并标注仅摘要。若加入清单后超限，重做预算，不能截断正文。
5. audit.comparison 展示同一份材料的静态分母和差异排名，global 的 G 条目数为空。按卡时每项复用，按适用条目聚合。audit.feeds 中 prepared 标记 detail、summary 或 empty，reason 是取文原因。对照组主动移除资产需另附实验记录。未实际送达时不报告为实收。
6. 评测侧后续接入时发送内部 main-prompt.md 与完整 request。保留可信发送日志。reply 包括 run_id、task_id、sent_sha256、prompt_sha256、judge。用 prepare.encode 序列化实际发送的任务对象再取 SHA-256，提示按 UTF-8 原文计算。禁止拿预期值补造实收记录。check_reply 核对关联、版本、清单、回传及分母，返回单次结果，不承担批次汇总、语义有效性或平台准出。失败保留原因，不进均值。RC3 验证器只加载与已审计摘要一致的配套代码。
