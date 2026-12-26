# Agent 评测系统

[技术架构三图](../mobile-agent-data/01-overview/agent-system-review/README.md) · [评测总设计](../mobile-agent-data/02-design/evaluation-design.md#evaluation-system) · [分工与边界](../mobile-agent-data/02-design/evaluation-design.md#eval-collaboration)

本目录是自主评测系统的开发入口。当前处于设计与接入准备阶段。先用 FEED 详情核对最终输出评测，再按需接入轨迹过程和执行效率。各模块独立给出判断和证据，数据治理、训练与业务团队按用途使用。

| 模块 | 当前关注点 | 设计入口 |
| --- | --- | --- |
| 最终输出 | 摘要和同版详情合评一次，保留交付异常和缺证范围 | [V12 公开指南](../mobile-agent-data/02-design/v12/V12-public.md) · [FEED 同版取文](../mobile-agent-data/02-design/output-evaluation-feed.md#feed-input) |
| 轨迹过程 | 核对关键决策、工具反馈和错误恢复，说明可见窗口 | [过程判据](../mobile-agent-data/02-design/evaluation-design.md#process) |
| 执行效率 | 在可比任务上核对时延、轮次和资源用量 | [比较口径](../mobile-agent-data/02-design/evaluation-design.md#run-comparison) |

<a name="snapshot-review"></a>

## 首次参考快照核对 · 2026-12-26

**结论**　V12 可以沿用 V11-feed 的评分维度和公式。接入必须分别确认判分材料、正文聚合和报告对齐。仅替换提示或补入详情，不能保证三者都完成。

**范围**　只读检查 `reference/eval` 的 `e680e12`，父提交 `d799c0b`。清单与交接说明相符，快照含 28 个文件，共 556,876 字节。说明列明剔除的真实案例、回归记录和历史产物未见于快照。合订本与此前收到的 V11-feed 完整规范逐字节一致，独立提示和设计正文均能在合订本中定位。没有原始私有仓的逐文件比对条件，未运行参考代码或调用裁判。以下结论只描述该版本的静态路径，评测 Agent 可另做处理。

| 环节 | 可直接核对的证据（路径相对 snapshot/） | 对自主系统的要求 |
| --- | --- | --- |
| 送评 | 根目录评分提示第 58、68、73–74 行约定摘要与详情合评。服务 `eval_server.py:455–492` 和批处理 `eval_recommend.py:57–65` 将输入与解析后的终态组装给裁判，未见根据链接取文或补入详情 | 可复用已有同版正文。只有链接时，由能接触同版页面的一方补入副本。区分原始终态、准备好的副本和最终判分可见内容 |
| 明细与聚合 | `eval_server.py:499–514` 在有 items 且无 total_score 时调用标题计分器。`score_v11_title.py:121–143` 统计正文状态，将 content_score 设为空，`tests/test_score_v11.py:97–99` 也有该断言。报告仍可读取 C 维度数值（服务第 150–169 行） | 明细、正文聚合和详情覆盖分别核对。没有聚合不记零，维度均值不冒充任务正文分 |
| 完整计分 | `tools/score_v11_feed.py:73–118,130–149,209–226` 展平 FEED 与 chip 并校验引导语范围、数量、排名及正文状态。与内部 RC2 计分参考文本去除首尾空白并统一版本标识后一致。默认服务未接入此函数 | 按完整规范核对实现，优先确认 greetingScope 与 action 依据。普通 chip 正文和动作均缺时该实现预期 missing，不能自动当作待执行。不得为通过校验而补造动作 |
| 报告对齐 | `eval_server.py:131` 调用 `gen_cases.py:142–180`。这条明细渲染路径只在遍历 chip 时推进 rank，可能漏展 FEED 并使后续 chip 错配。服务第 135–148、172–180 行在混有数字总分的批次可能将缺失总分按零计入 | 送评、计分和展示共享同一份原卡路径到 rank 的映射。保留全量尝试数，缺分、解析失败和未对齐分开报告 |

**最小验收例（设计预期）**　同一任务按顺序放一个 chip、一张 FEED、一个 chip。三个条目依次对应排名 1、2、3。仅改中间卡的详情，分别准备仅摘要和带同版正文两份副本。两次都应只评一条 FEED，末尾 chip 始终显示第 3 条的理由。两种输入均可为 scored，详情覆盖必须可区分。若正文未聚合，应报告未计算。无需预设分数高低。

**待评测侧确认**　用一条获准的混排任务说明判分可见范围、是否产出独立正文分以及报告是否按卡对齐。已有记录即可，无记录则标未知。该项与数据侧核对文件可读性分开。

## 接入准备

从一条含 FEED 的任务追踪原卡、详情、判分材料、计分副本和报告。优先核对[整组数据交付条件](../mobile-agent-data/03-statistics/feed-evidence-prompt.md#asset-check)。记录规范要求、代码支持、实际运行证据和未知项。用[仅摘要](../mobile-agent-data/02-design/feed-input-examples/summary.json)和[含详情](../mobile-agent-data/02-design/feed-input-examples/detail.json)两份虚构输入确认差异。两种输入都可能有正文分，评分状态不能单独证明看到了详情。

## 协作方式

- 从 `research/mobile-agent-data` 按任务开分支，开发成果合回该项目分支。已有设计沿用上方链接，后续按实际模块增加实现和测试。
- [原系统参考分支](https://github.com/siqi2015/test/tree/reference/eval)的 [snapshot/](https://github.com/siqi2015/test/tree/reference/eval/snapshot) 仅供阅读。引用时记录快照提交号。在本目录独立设计和实现，不从参考分支派生、合并或在其上修改。构建、测试和运行不依赖该副本。
- 按[仓库约定](../../AGENTS.md)维护[项目记录](../mobile-agent-data/README.md#history)。公开仓仅保存可公开的设计、代码和虚构样例。内部规范、真实数据和运行记录留在授权环境。
