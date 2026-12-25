# 历史归档与复审入口

[返回项目首页](../README.md) · [历次讨论与依据](discussion-history.md) · [本次整理前的完整快照](https://github.com/siqi2015/test/tree/96493078bf9d818e3e2df95379817ccb9ae92193/projects/mobile-agent-data) · [最早平铺目录快照](https://github.com/siqi2015/test/tree/46b0724d80f88f3f75ad2b01bd671aec3c41e2c7/projects/mobile-agent-data)

本页供回查。归档表示已退出当前执行路径。保留的历史假设、判例与未验证方向，不能据此认定已证伪或已部署。为保持旧链接和脚本有效，部分材料留在原路径。

## 旧方案中哪些仍在使用

| 旧材料 | 保留的内容与变化 | 当前依据 |
| --- | --- | --- |
| [项目背景 §1–8](project-background.md) · [技术路线](architecture-and-technical-options.md) · [早期汇报](discussion-brief-2026-11-05.md) | 保留主动服务场景和记忆诊断。工作范围已扩展到数据治理与独立评估 | [系统协作图](../01-overview/agent-system-review/README.md) |
| [推荐与记忆评估 §1–13](evaluation-early.md) | 继承逐项证据、复核与校准。原推荐入口只能覆盖部分输出 | [评估架构](../02-design/evaluation-design.md#evaluation-system) |
| [SFT demo 和筛选 v0.1](sft-demo.md) | 保留调用关联、渲染对拍和有效监督检查。逐请求成样和早期排期已退出 | [stop 与训练消费](../02-design/teacher-trace-to-qwen-sft-plan.md#delivery) · [试点](../02-design/trace-quality-lite-design.md#pilot-scope) |
| [完整文献与代码扫描](trace-methods.md) | 保留文献与实现依据。是否有可信结果、同题多候选等前提需重新判断 | [当前适用性复核](../04-research/trace-sft-curation-research.md#evidence) |
| [初次评审](output-evaluation-notes.md#first-review) · [早期提示及交接讨论](output-evaluation-notes.md) | 维度继承、缺证处理与校准仍有用。提示替换和试评均未获验证 | [RC2 修订说明](../02-design/output-evaluation-v12.md#rc2) · [FEED 专项](../02-design/output-evaluation-feed.md) |
| [试评原型](../06-pilot/README.md) · [RC1 合订与核查工具](../02-design/v12/README.md) | 原型仅排障。合订工具生成 RC1，独立交付核查代码仍被 RC2 参考 | [现行交付形式](../02-design/output-evaluation-v12.md#handoff) |

## 复审时再用

- **工程与数据。** [工程结论](engineering-review-2026-12-21.md)和[复审模板](engineering-review-2026-12-21.md#template)保留在一起。[数据任务书](../03-statistics/data-review-requirements.md)与[执行指令](../03-statistics/data-review-prompt.md)供换版复审。首轮已有反馈，当前仅按[剩余缺口](../02-design/governance-handoff.md#follow-up)定向补证。
- **统计。** [轨迹统计口径](../03-statistics/trace-quality-data-request.md) · [Excel 空表](../03-statistics/trace-quality-stats-template.xlsx)。分布口径仍可复用，旧试点范围不代表全量运行。
- **FEED。** [走查与样例导出指令](../03-statistics/feed-evidence-prompt.md#sample)已执行。[对照试评](../03-statistics/feed-evidence-prompt.md#trial)暂缓，未执行。
- **旧版图稿。** [原筛选架构](../01-overview/trace-quality-architecture.md) · [筛选 PDF](../01-overview/trace-quality-brief.pdf) · [筛选 HTML](../01-overview/trace-quality-brief.html) · [原 FEED 汇报 PDF](../01-overview/output-evaluation-brief.pdf) · [原 FEED 汇报 HTML](../01-overview/output-evaluation-brief.html)。技术评审优先用[三图版](../01-overview/agent-system-review/README.md)。

原始业务材料、平台报告全文、内部合订本、真实样本和运行记录均留在授权环境。公开仓库只保留允许披露的方法、证据边界与入口。
