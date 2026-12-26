# Agent 评测系统

[技术架构三图](../mobile-agent-data/01-overview/agent-system-review/README.md) · [评测总设计](../mobile-agent-data/02-design/evaluation-design.md#evaluation-system) · [分工与边界](../mobile-agent-data/02-design/evaluation-design.md#eval-collaboration)

本目录是自主评测系统的开发入口。当前处于设计与接入准备阶段。先用 FEED 详情核对最终输出评测，再按需接入轨迹过程和执行效率。各模块独立给出判断和证据，数据治理、训练与业务团队按用途使用。

| 模块 | 当前关注点 | 设计入口 |
| --- | --- | --- |
| 最终输出 | 摘要和同版详情合评一次，保留交付异常和缺证范围 | [V12 公开指南](../mobile-agent-data/02-design/v12/V12-public.md) · [FEED 同版取文](../mobile-agent-data/02-design/output-evaluation-feed.md#feed-input) |
| 轨迹过程 | 核对关键决策、工具反馈和错误恢复，说明可见窗口 | [过程判据](../mobile-agent-data/02-design/evaluation-design.md#process) |
| 执行效率 | 在可比任务上核对时延、轮次和资源用量 | [比较口径](../mobile-agent-data/02-design/evaluation-design.md#run-comparison) |

## 第一项工作

从一条含 FEED 的任务追踪原卡、详情、判分材料、计分副本和报告。优先核对[整组数据交付条件](../mobile-agent-data/03-statistics/feed-evidence-prompt.md#asset-check)。记录规范要求、代码支持、实际运行证据和未知项。用[仅摘要](../mobile-agent-data/02-design/feed-input-examples/summary.json)和[含详情](../mobile-agent-data/02-design/feed-input-examples/detail.json)两份虚构输入确认差异。两种输入都可能有正文分，评分状态不能单独证明看到了详情。

## 协作方式

- 从 `research/mobile-agent-data` 按任务开分支，开发成果合回该项目分支。已有设计沿用上方链接，后续按实际模块增加实现和测试。
- [原系统参考分支](https://github.com/siqi2015/test/tree/reference/eval)的 [snapshot/](https://github.com/siqi2015/test/tree/reference/eval/snapshot) 仅供阅读。引用时记录快照提交号。在本目录独立设计和实现，不从参考分支派生、合并或在其上修改。构建、测试和运行不依赖该副本。
- 按[仓库约定](../../AGENTS.md)维护[项目记录](../mobile-agent-data/README.md#history)。公开仓仅保存可公开的设计、代码和虚构样例。内部规范、真实数据和运行记录留在授权环境。
