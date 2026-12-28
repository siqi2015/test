# 轨迹筛选研究 · 当前适用范围与证据

[项目首页](../README.md) · [试点方案](../02-design/trace-quality-lite-design.md) · [完整文献扫描与代码出处](../05-archive/trace-methods.md)

**应用顺序**　先确认样本与监督范围，再判断过程是否值得示范，最终用独立开发任务验证数据集收益。缺可靠结果时不能直接套用成功池过滤，单题单轨迹无法做同题择优。学生 NLL 只描述适配或难度，改动工具动作后要取得相应反馈。下文是方法适用性分析，未复现论文或验证本地收益。

<a name="service-evidence"></a>

## 个人 Agent 过程判据的依据与边界（2026-12-28）

以下为论文和官方仓库核读，未复现实验。[关键决策表](../02-design/evaluation-design.md#service-decisions)是面向本项目的归纳，五个维度的充分性仍待案例检验。

| 原始依据 | 用于解决什么问题 | 迁移限制 |
| --- | --- | --- |
| [Proactive Agent 附录 C.5](https://arxiv.org/pdf/2410.12361)及[官方评测说明](https://github.com/thunlp/ProactiveAgent) | 同时考虑主动提出帮助和不介入的机会，检查漏掉需求和打扰 | 论文评测依赖需求或接受判断。现有非空样本不能估计静默质量，未点击不代表拒绝 |
| [LongMemEval](https://arxiv.org/pdf/2410.10813)、[LongMemEval-V2](https://github.com/xiaowu0162/LongMemEval-V2) 与 [PrefEval 表 1](https://arxiv.org/pdf/2502.09597) | 检查信息更新、动态状态、错误前提、偏好误用和无依据推断 | 记忆问答与偏好遵循不能替代主动服务价值判断。检索到和改变行动分别核实 |
| [τ-bench 的 Reward 定义及限制](https://arxiv.org/pdf/2406.12045)与 [AgentDojo 的 Utility Under Attack](https://arxiv.org/pdf/2406.13352) | 任务结果可以正确但缺授权，过程需独立查权限与额外副作用 | 这些环境可读终态或有专门验证器。本项目缺少的外部结果保留未知，不能因无记录推定没有副作用 |
| [AI Agents That Matter](https://arxiv.org/abs/2407.01502) | 在相同用途和质量条件下比较成本 | 无法从轮数单独推算时延，未核业务时限前不设统一阈值 |

<a name="evidence"></a>

## 9. 现网推荐任务的证据复核（2026-12-18）

本轮按方法条件复查公开论文的相关段落和官方实现，未运行项目。[原第 6 节](../05-archive/trace-methods.md)“成功池”对照只适用于另有结果验证的数据。当前比较见[交付方案 §9](../02-design/teacher-trace-to-qwen-sft-plan.md)，检查项见[评估设计 §14](../02-design/evaluation-design.md)。下表右栏是迁移假设。

| 问题 | 原始依据及限制 | 本项目选择 |
| --- | --- | --- |
| 纯结构特征能直接过滤吗 | [TQS 论文及限制](https://arxiv.org/pdf/2610.13152v1)在单教师编码成功池、有限长度、每条件一次训练中比较。[评分实现说明](https://github.com/DuHeng0128/TQS/blob/main/docs/data-and-scoring.md)不把 outcome 放进公式，缺项重归一 | 区分“计算不需要 outcome”和“证明有效的数据已按 outcome 选择”。不删掉编码特征后直接重分权重。先测重复、错误和恢复对人审的增量预测力 |
| 工具任务有直接依据吗 | [ClawTrack §3.5、表 5](https://arxiv.org/pdf/2607.28037v1)逐轮查目标、效率、信息利用和验证，训练保留条件包括来源 oracle 正确；[SWE-Prime](https://arxiv.org/pdf/2608.27449v1)部分范围评价要参考补丁 | 借逐轮锚点，单列推荐内容与过程。任务未知结果时不能套成功阈值，不能把论文增益当成本项目预期 |
| 如何定位错误 | [TRAIL](https://arxiv.org/pdf/2505.08638v3)用人工标注的长轨迹测错误类别与位置。[Trace-Aligned Diagnostics](https://arxiv.org/pdf/2612.05659v1)在 TRAIL 上按轨迹切分，用局部文本及数值特征做轻量分类 | 比较局部证据检索加检查与整窗 judge。标签积累后可将线性分类作为低成本提名器。位置命中、类型命中、因果证明分开 |
| 如何设计并验证裁判 | [RLCF](https://arxiv.org/pdf/2507.18624v2)从指令提清单，[RaR](https://arxiv.org/pdf/2507.17746v2)在医学与科学任务比较实例级 rubric 聚合。[RuVerBench](https://arxiv.org/pdf/2606.29920v2)在研究与编码任务观察到提示、批量及投票的权衡。[AgentRewardBench](https://arxiv.org/pdf/2504.08942v2)以专家核对 Web 成功、副作用和重复 | 分开测清单覆盖、证据提取和单项判断。只对争议项追加复评。人工审核漏掉的必查项，避免只评生成出来的项目。未校准不直连奖励 |
| 路径是否必须完全一致 | [Google ADK](https://github.com/google/adk-python/blob/main/src/google/adk/evaluation/trajectory_evaluator.py)提供 EXACT、IN_ORDER、ANY_ORDER；[AgentEvals](https://github.com/langchain-ai/agentevals/blob/main/python/agentevals/trajectory/match.py)支持严格、无序、子集和超集匹配及参数规则 | 对有明确路径依据的局部约束用匹配，如先生成再引用。不可把唯一历史路径当全部正确解 |
| 有坏步是否整条丢弃 | [SRFT 方法](https://arxiv.org/pdf/2605.10674v1)对未解决轨迹中的 harmful 步停损失，保留 unnecessary。它依赖 critic 的判断。[ms-swift 源码](https://github.com/modelscope/ms-swift/blob/main/swift/loss_scale/base.py)按 get_last_user_round 决定 last_round，并读取响应的 loss 与 loss_scale | 先标索引再验收实际消费。上游支持某种配置不能证明部署版本和模板能逐调用屏蔽。无直接损失仍影响上下文 |
| 学生适配何时有意义 | [SmartAD §3](https://aclanthology.org/2026.findings-acl.1349.pdf)需要同输入多个正确候选。[FWS](https://arxiv.org/pdf/2610.02140v1)及[数学采样](https://github.com/aakaran/finetuning-with-sampling/blob/main/boost_math.py)以专家信息提议，按原问题下学生概率提升接受，详见 §2.1 | 同 fp 重试未必同状态。当前先诊断动作与终态 NLL。固定观察的终态重写须重新核实，改变动作需新反馈 |
| 选难度、目标分布还是影响力 | [IFD](https://arxiv.org/pdf/2308.12032v5)与[Superfiltering](https://arxiv.org/pdf/2402.00530v2)研究条件难度及小模型代理。[DSIR](https://arxiv.org/pdf/2302.03169v3)在降维特征空间匹配目标语料。[LESS](https://arxiv.org/pdf/2402.04333v3)依赖验证目标及梯度特征 | 先以可解释配额基线比较分布匹配。遮掉工具上下文可能让动作失去意义，IFD 需要局部验证。小模型排序先核验跨学生一致性。仅在有代表性开发集和训练协作后考虑梯度归因，不用冻结测试集选材 |
| 教师文本够做 OPD 吗 | [GKD](https://arxiv.org/pdf/2306.13649v3)及[TRL 实现](https://github.com/huggingface/trl/blob/main/trl/experimental/gkd/gkd_trainer.py)在 on-policy 路径使用学生采样及教师分布。[verl Agent Loop](https://github.com/verl-project/verl/blob/main/verl/experimental/agent_loop/agent_loop.py)的 response_mask 区分生成与工具响应 | 交付状态和允许反馈位置，检查 token 对齐。生成来源 mask 不代表步骤质量。只有静态教师答案时只能验证离线模仿路径 |
| 如何按反馈迭代 | [MetaCurate](https://arxiv.org/pdf/2610.23134v1)与[作者项目](https://github.com/furiosa-ai/MetaCurate)用成对评审演化规则。 [TopoCurate](https://arxiv.org/pdf/2603.01714v2)需同题多次 rollout，注意编号为 2603.01714。[ProVer](https://arxiv.org/pdf/2609.36178v1)用可疑段前后的续跑成功率验证。[FADE](https://arxiv.org/pdf/2611.03625v2)建模在线可验证奖励下的能力与难度 | 近期从人工分歧提候选规则，通过独立验收后再提新版。未来有同状态多尝试、可续跑和可信结果才评拓扑与关键段。开放连续评分未必符合二元成败模型 |

本轮核对官方 main 文件的 SHA-256 前 16 位，依次为 TQS 评分说明 2e7f980322569c96、ADK fc0fe3adc0ea20b3、AgentEvals 0ce53981d4e32256、ms-swift 46fb2959d1699850、FWS 0ba4a627d0445e86、TRL 45d4f62f65924dac、verl 63be6c85fbf4155c、MetaCurate README 40fbf3ca0fc864a2。均为本次读取内容，未核对业务部署版本。

### 9.1 跨模型渲染核验（2026-12-18）

用户确认现网 DeepSeek V4，目标 Qwen3.8 27B。已查 [DeepSeek V4 官方说明](https://huggingface.co/deepseek-ai/DeepSeek-V4-Pro#model-summary)所列不同变体与推理模式，不由系列推断实际来源档位。查 [Qwen3.8-27B 模型卡](https://huggingface.co/Qwen/Qwen3.8-27B)和[固定版本模板](https://huggingface.co/Qwen/Qwen3.8-27B/blob/37561816e66b5b9153b1b64c10968c18c1e6f4a0/chat_template.jinja#L106)，模板 SHA-256 前 16 位 af16f654968d47d0。只读源码，未运行目标训练器。

1. assistant 的 generation 区间包含思考渲染、正文、工具调用与结束标记。关闭 preserve_thinking 后仍可能保留最后一个真实 user 之后的思考。不能据此开关判断哪些 token 计算损失。
2. 模板按映射遍历 tool_call.arguments，返回按消息顺序渲染为 tool_response 块，未显式渲染调用 ID。若上游返回顺序与声明不一致且正文不能区分对象，可能损失原本可通过 ID 恢复的对应关系。需在实际消费路径检查有无预处理和重排。保留原始事实，不能按推测修改时序。
3. 原生模型窗口不能替代训练器实际长度限制。首轮优先做跨模板对拍与按监督范围分流，具体对照见[交付方案 §10](../02-design/teacher-trace-to-qwen-sft-plan.md)。

### 9.2 长短轨迹是否应分别评价（2026-12-18）

本轮针对[简易版场景适配](../02-design/evaluation-design.md)复核方法和适用条件。原文支持以下区分，尚无本地校准结果。

1. [ClawTrack 的 Rubric Generation 与 §3.5](https://arxiv.org/pdf/2607.28037v1)按探索、信息收集、工具使用、综合与验证等行为阶段调整逐轮评价锚点。阶段变化比轮次本身更能解释判据为何不同。训练筛选仍使用来源任务的结果验证。
2. [TRAIL §5.1.3，表 3](https://arxiv.org/pdf/2505.08638v3)在 GAIA 和 SWE-bench 观察到输入长度与错误定位等表现负相关。这里测的是诊断难度，无法据此推断长示范质量差。[TQS 长度匹配对照与限制](https://arxiv.org/pdf/2610.13152v1)也不支持直接选最短的编码轨迹。
3. [RecordRoute](https://arxiv.org/pdf/2611.33022v1)按轨迹内的记录排序定位后局部诊断，区分最初错误与重复症状。其受控故障数据上的局部诊断比较固定了定位预测。本文借鉴先找位置再评，不能据此假设本场景的定位或因果判断可靠。
4. [IBM Trace Comparison](https://arxiv.org/pdf/2612.04118v1)通过同题成功和失败运行找最早行为差异。当前单候选离线场景缺这种配对。以后若具备同状态的师生重跑与可靠结果，可研究错误差异聚类，不能把合理不同路径判为失败。
