# Agent 数据研究

工作分支 `research/mobile-agent-data` · [项目导航与进度](projects/mobile-agent-data/README.md) · [待确认问题](projects/mobile-agent-data/README.md#questions) · [讨论记录](projects/mobile-agent-data/README.md#history)

## 手机主动服务 Agent

**技术架构评审**　[直接查看三张图](projects/mobile-agent-data/01-overview/agent-system-review/README.md) · [三页 PDF](projects/mobile-agent-data/01-overview/agent-system-review.pdf) · [离线演示 HTML](projects/mobile-agent-data/01-overview/agent-system-review.html)

[V12 最终输出评测规范草案](projects/mobile-agent-data/02-design/output-evaluation-v12.md) · 复用 V11 评测脚本，优先补充详情页产物的评测。

[工程审查](projects/mobile-agent-data/05-archive/engineering-review-2026-12-21.md)与数据审查均已收到。下一步评审[候选复用和训练消费设计](projects/mobile-agent-data/01-overview/data-governance.md#data-decisions)，按[补证清单](projects/mobile-agent-data/02-design/governance-handoff.md#follow-up)核验关键缺口。

| 我想做什么 | 从这里开始 |
| --- | --- |
| 了解治理全貌、安排模块开发 | [数据治理总设计](projects/mobile-agent-data/01-overview/data-governance.md) · [分工与验收](projects/mobile-agent-data/02-design/governance-handoff.md) |
| 快速了解两版筛选方案 | [架构图与设计思路](projects/mobile-agent-data/01-overview/trace-quality-architecture.md) · [三页 PDF](projects/mobile-agent-data/01-overview/trace-quality-brief.pdf) |
| 设计和实现简易版 | [筛选流程与案例](projects/mobile-agent-data/02-design/trace-quality-lite-design.md) · [评估标准](projects/mobile-agent-data/02-design/evaluation-design.md#process) |
| 把现有数据审查交给负责人 | [详细任务书](projects/mobile-agent-data/03-statistics/data-review-requirements.md) · [Agent 指令与 Markdown 报告模板](projects/mobile-agent-data/03-statistics/data-review-prompt.md) |
| 核对轨迹分布统计 | [指标口径](projects/mobile-agent-data/03-statistics/trace-quality-data-request.md) · [Excel 空表](projects/mobile-agent-data/03-statistics/trace-quality-stats-template.xlsx) |
| 核对训练数据交付与对照 | [SFT 交付方案](projects/mobile-agent-data/02-design/teacher-trace-to-qwen-sft-plan.md#delivery) · [单规则试点](projects/mobile-agent-data/02-design/teacher-trace-to-qwen-sft-plan.md#pilot) |
| 查研究出处或回顾旧方案 | [研究依据](projects/mobile-agent-data/04-research/trace-sft-curation-research.md#evidence) · [早期项目背景](projects/mobile-agent-data/05-archive/project-background.md) |

## 仓库结构

```text
projects/mobile-agent-data/     项目入口、当前进展、待确认问题和讨论记录
├── 01-overview/                架构图与汇报材料
├── 02-design/                  实施、评估与训练数据交付
├── 03-statistics/              统计任务书与空白模板
├── 04-research/                论文、官方实现与适用边界
├── 05-archive/                 工程审查、早期方案与会议材料
└── 06-pilot/                   独立试评脚本、虚构自检和交接说明
skills/agent-research-workflow/ 通用研究规范、参考和示例
AGENTS.md                       本分支协作约定
```

公开仓库只放可公开的方法、模板、试用工具和虚构案例。原始数据、填写后的统计表和运行日志保留在获准的私有环境。旧路径可在[整理前的快照](https://github.com/siqi2015/test/tree/46b0724d80f88f3f75ad2b01bd671aec3c41e2c7/projects/mobile-agent-data)中查找。

## 研究与协作

[项目工作约定](AGENTS.md) · [研究工作规范](skills/agent-research-workflow/SKILL.md) · [使用说明](skills/agent-research-workflow/README.md)

<details>
<summary>展开研究规范的阅读顺序和使用原则</summary>

当前为 **v0.1 草稿**，已完成文档检查，尚未在真实任务或具体工具中验证。

### 阅读顺序

1. [主规则](skills/agent-research-workflow/SKILL.md)：研究与协作的通用要求。
2. [按任务选择工作方式](skills/agent-research-workflow/references/workflows.md)：探索、设计、实验、实现、检查及阶段整理。
3. [数据与验证](skills/agent-research-workflow/references/data-and-evidence.md)：完整采集、随机结果、公平比较和结论依据。
4. [表达要求](skills/agent-research-workflow/references/writing.md)：直接易懂地讨论、逐项推进和总结。
5. [模型路由案例](skills/agent-research-workflow/examples/model-routing.md)：示范如何应用规范；案例条件不是通用限制。
6. [使用说明](skills/agent-research-workflow/README.md)：草稿状态与后续适配事项。

### 使用原则

- 主动寻找不同可行方向，不把当前模型、成本和环境当作研究边界。
- 研究数据完整采集优先，保留失败记录和结论变化的依据。
- 先讨论并确认方案，再实现和验证；确认范围内不逐步重复询问。
- 阶段结束整理现有文档，减少重复，保留原始研究材料。

计划支持多个工具。具体安装位置、加载和触发方式需按工具适配；仅上传本仓库不会自动启用 skill。

</details>
