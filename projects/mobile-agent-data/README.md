# 手机主动服务 Agent · 数据治理与评估

[三张技术架构图](01-overview/agent-system-review/README.md) · [待确认问题](#questions) · [最近调整](#history) · [历史归档](05-archive/README.md)

<a name="checkpoint-1228"></a>

## 2026-12-28 · 轨迹过程评估与 SFT 选样试点

**当前主线**　[轨迹评估长期原则](02-design/evaluation-design.md#trace-principles)是后续设计的统一入口。过程与最终输出共同关注用户任务。过程评估负责定位可观察的决策偏差，发现被结果掩盖的问题，寻找更好的示范。数据治理另行决定训练用途。

**当前进度**　已整理[适用场景与边界](02-design/evaluation-design.md#current-service-scope)、[输出与过程对照](02-design/evaluation-design.md#trace-output-alignment)和[虚构验收用例](02-design/trace-quality-lite-design.md#paired-retries)。下一阶段再拆解能力。已有[平台核查指令](02-design/governance-handoff.md#train-probe)，尚未取得本轮回执、执行现网筛选或验证训练收益。

**最终输出评测**　据 Agent B 回执，RC3 完整规范和工程已交付内部候选分支，平台离线模拟与项目回归通过。真实裁判接入由评测侧负责。详见[交付边界](../agent-evaluation/rc3/pilot.md#handoff-status)与[历史决策](05-archive/discussion-history.md#rc3-history)。

<a name="evaluation-map"></a>
<a name="evaluation-meeting"></a>

## 两套系统，三条接口

数据治理负责证据、选样、物化与发布。评估系统独立判断过程、最终输出和效率。**A** 从治理提供评估证据，**B** 把样本明细交给配方选样，**C** 把开发评测反馈关联到作业与检查点。不能将模型版本的退化直接归因到某条训练样本。

[技术评审 PDF](01-overview/agent-system-review.pdf) · [离线翻页 HTML](01-overview/agent-system-review.html) · [接口与重算边界](01-overview/data-governance.md#evaluation-integration)

## 按任务进入

| 要做的事 | 主文档 | 需要细节时 |
| --- | --- | --- |
| 设计治理、分配工程工作 | [治理总设计](01-overview/data-governance.md) | [M0–M7 分工与验收](02-design/governance-handoff.md#packages) · [两份审查后待补证据](02-design/governance-handoff.md#follow-up) |
| 统一评估与模型比较 | [评估系统总设计](02-design/evaluation-design.md) | [过程](02-design/evaluation-design.md#process) · [效率](02-design/evaluation-design.md#run-comparison) · [控制复杂度](02-design/evaluation-design.md#simplicity) |
| 评最终输出和交付物 | [RC3 当前交付](../agent-evaluation/rc3/pilot.md#handoff-status) · [RC2 历史接入指南](02-design/v12/V12-public.md) · [设计与版本边界](02-design/output-evaluation-v12.md) | [FEED 取证与对照](02-design/output-evaluation-feed.md#feed-input) · [日常报告](02-design/output-evaluation-feed.md#feed-report) |
| 设计和审查轨迹评估 | [长期原则](02-design/evaluation-design.md#trace-principles) | [判断与示范](02-design/evaluation-design.md#decision-comparison) · [已替代做法](05-archive/README.md#trace-retired) |
| 选训练样本与核对监督 | [单规则筛选试点](02-design/trace-quality-lite-design.md#pilot-scope) | [分用途交付](02-design/teacher-trace-to-qwen-sft-plan.md#delivery) · [长短轨迹](02-design/evaluation-design.md#routing) · [研究依据](04-research/trace-sft-curation-research.md#evidence) |

**协作边界。** 数据侧维护数据方案和评估设计。现网来源为 DeepSeek V4，SFT 和 OPD 目标为 Qwen3.8 27B。训练团队维护训练设施与算法，评测侧维护现有脚本。Agent B 指能访问平台数据、参与原治理设计和两次审查的协作 Agent。业务能力持续变化，评测变更先核对任务义务与实际输入。

<a name="questions"></a>

## 9. 待确认问题

保留原编号。对齐接口时优先核实 **2、4、9**，由实际证据确定能联用的范围。

| 编号 | 主题 | 尚需确认 |
| --- | --- | --- |
| 1 | 业务要求 | 在目标训练版本中，推荐、Feed、委派和第三方入口分别能核验到哪一步？哪些决策由模型自主选择，哪些由上游指定？何时应介入、可静默、须确认或可代办？有哪些当版依据和等价路径？ |
| 2 | 数据身份 | 快照、候选池与未入选行保留多久，能否按键回取和训练？窗口是否完整？ |
| 3 | 结果与环境 | 是否有可恢复状态、独立结果验证和复核预算？委派目前只能评到交接。 |
| 4 | 训练消费 | 作业实际读了哪些版本？模板、截断、打包和 mask 如何影响有效监督？开发与验收如何隔离？ |
| 5 | 运行条件 | 如何在只读输入上试算、独立审计、审批发布并回滚？ |
| 6 | 轨迹评估与选样 | 现有训练池能否找到可比正例，定位到值得学的具体动作？成对案例能否验证过程判断不受监督范围影响？能否区分合理恢复与无效重复，按监督位置回连同版 SFT，关闭规则复现名单、开启后解释差异和补位缺口？跨进程复选与物化待实测。 |
| 7 | 图片与 HTML | 历史归档能回连原卡，新模型多次运行的资产能否独立绑定？哪些资产在运行起点可见，哪些只供事后评测？能否在有效期内留存授权证据，核实重试覆盖、同版绑定、实际送评及客户端呈现？ |
| 8 | Agent 权限 | 分析与策略 Agent 各能读取什么、试算哪些参数、使用多少预算，谁审批？ |
| 9 | 评估联用 | 六项修订与平台回归已由 Agent B 回报。按补交回执，正文摘要与平台复验已确认。正式评测如何查证展示范围、同卡正文送达与理由引用？同一运行内哪些过程检查对应目标输出项，哪些只保护独立风险或效率？ |

<a name="history"></a>

## 10. 最近调整

[此前讨论及判断依据](05-archive/discussion-history.md) · [旧方案与现行替代关系](05-archive/README.md)

| 日期与讨论 | 来源／依据 | 原认识与本次调整 | 状态与影响 |
| --- | --- | --- | --- |
| 2026-12-28，回到轨迹与治理主线 | 负责人要求恢复主线，结合既有数据审查 | 补充成对验收草案和一版训练输入的只读核查指令 | 待核对真实监督和过程证据，再定首条选样规则 |
| 2026-12-28，过程质量适用范围 | 负责人明确长期任务范围与当前业务和数据边界 | 按模型可控决策和证据界定当前检查范围，补充不同任务下的停止条件对照 | 沿用五个维度，待核实训练版本。未把未来能力或不可见结果计入当前评分 |
| 2026-12-28，过程与输出对齐 | 负责人提出训练后依据最终输出验收，核对 RC3 的对象隔离要求 | 建议从交付目标反推过程检查，分别取证并按实际监督选样 | 未改评分。映射和训练收益待开发对照验证 |
| 2026-12-28，定位缺陷与寻找示范 | 负责人提出回查结果缺陷、识别隐性过程错误并找更优轨迹 | 将决策位置、恢复情况和可比正例纳入已有明细 | 未确认同题多轨或真实正例。相似示范只用于能力对照，不能推断因果 |
| 2026-12-28，能力拆解前整理 | 负责人要求长期遵守必要原则，归档旧思路 | 评估设计统一维护原则和证据边界，试点保留候选方法，阶段记录移入归档 | 能力清单、判据及阈值未定稿，未改变评测规范或训练配方 |

同一主题更新主文档，本页只维护当前状态、第 9 节问题和第 10 节变更依据。跨阶段记录转入归档。遵循[研究工作规范](../../skills/agent-research-workflow/SKILL.md)。原始数据、内部完整规范和运行记录留在授权环境。
