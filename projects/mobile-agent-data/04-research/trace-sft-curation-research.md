# 轨迹筛选研究 · 当前适用范围与证据

[项目首页](../README.md) · [试点方案](../02-design/trace-quality-lite-design.md) · [完整文献扫描与代码出处](../05-archive/trace-methods.md)

**应用顺序**　先确认样本与监督范围，再判断过程是否值得示范，最终用独立开发任务验证数据集收益。缺可靠结果时不能直接套用成功池过滤，单题单轨迹无法做同题择优。学生 NLL 只描述适配或难度，改动工具动作后要取得相应反馈。下文是方法适用性分析，未复现论文或验证本地收益。

<a name="local-judge"></a>

## 任务七 · 怎样降低语义复核成本

| 原始依据 | 可借用的做法及边界 |
| --- | --- |
| [TRAIL 表 3](https://arxiv.org/pdf/2505.08638v3)与[Lost in the Middle](https://arxiv.org/abs/2307.03172) | 前者观察到输入长度与定位表现负相关，后者展示关键信息位置影响检索。试用局部上下文，同时查遗漏反证。没有证据说明截短必然更准 |
| [LongMemEval 官方实现](https://github.com/xiaowu0162/LongMemEval) | 单独提供仅含证据会话的 oracle 输入。先用已有位置验证评审，再测自动定位的漏失。手选证据下的表现不能当端到端效果 |
| [RLCF 论文](https://arxiv.org/pdf/2507.18624v2) | 指令相关检查结合模型与程序验证。这里只保留一项冻结条件，合并询问是否越界、如何落实。一次调用及证据格式是本地设计，未复现论文的 RL 结果 |
| [AgentEvals 提示](https://github.com/langchain-ai/agentevals/blob/main/python/agentevals/trajectory/llm.py)与[OpenEvals 结构化返回](https://github.com/langchain-ai/openevals/blob/main/python/openevals/llm.py) | 参考提示与结构校验解耦。通用整轨迹准确性评价无法直接定位某项条件，不沿用其总分 |

[本地原型](../../agent-evaluation/trace_quality/README.md#semantic)只做了构造回传检查。应分开记录定位时间、模型用量、无效或缺证回退和复核时间。若证据准备本身需要阅读全文，必须把准备时间计入，不将字符缩减直接当作节省。

## 任务五的方法取舍

<a name="positive-selection"></a>

### 第一步 · 预算有限时，哪些示范值得优先保留

**研究结论。** 同一输入通常只有一条轨迹，结果也缺少独立验证。现阶段最有价值的试验，是看能否在同样训练预算下，多覆盖几种有证据支持的决策。先在局部找到值得学的行为，再检查整行同时教了什么，最后看它给已有集合补了什么。三个判断分别需要过程证据、实际监督范围和候选池。当前没有学生训练收益结论。

#### 论文与作者实现的复核

| 方法 | 核对到的关键设计 | 本项目取舍 |
| --- | --- | --- |
| [TQS](https://arxiv.org/abs/2610.13152) · [作者选样说明](https://github.com/DuHeng0128/TQS/blob/main/docs/data-and-scoring.md) | 过程评分可以独立计算。发布的选样流程先限制成功、长度、步数和覆盖。高低分组按任务和仓库控制多样性，随机组按来源分层 | 保留错误后行为、重复操作等线索。对照时另做相同覆盖约束下的随机抽样，分清排序和覆盖的贡献 |
| [TopoCurate，式 4–6](https://arxiv.org/abs/2603.01714) · [ProVer](https://arxiv.org/abs/2609.36178) | 前者在交互图上结合恢复、路径效率和带局部成功率的分支稀有度。后者先对比成功与失败轨迹，再从关键段前后分别续跑估计成功率差 | 单轨迹可查反馈、改动、后续确认。缺同题分支及续跑时，无法证明最短路径、因果贡献或稀有动作有效 |
| [SmartAD，§3、表 3](https://aclanthology.org/2026.findings-acl.1349.pdf) | 同题采样，排除答错和工具失败，轮内取 token 平均损失，再在 Assistant 轮间等权平均。消融分开考察学生择样和分段训练权重 | 直接照搬会丢失我们想研究的失败后恢复。跨题按最低 NLL 选样缺依据。以后如能打分，分开报告轮均和 token 均，检查长写稿对排序的影响 |
| [IFD](https://arxiv.org/abs/2308.12032) · [Superfiltering，表 1](https://arxiv.org/abs/2402.00530) | 比较带指令和不带指令时预测回答的难度，后者检验不同模型对指令样本排序的相关性 | 拿掉工具观察会同时拿掉参数来源。小模型排序在多轮动作上要重新校验，当前不依此判定好坏 |
| [LESS](https://arxiv.org/abs/2402.04333) · [匹配代码](https://github.com/princeton-nlp/LESS/blob/main/less/data_selection/matching.py) | 论文处理梯度范数与回答长度的关联。代码跨检查点加权，按目标子任务聚合训练样本和验证样本的梯度匹配结果 | 等有独立能力开发集和学生梯度后再试。冻结测试集不参与选样。监督量只能说明暴露规模 |
| [MetaCurate，§5.4、表 3](https://arxiv.org/abs/2610.23134) · [作者流程](https://github.com/furiosa-ai/MetaCurate) | 用成对判断演进规则，另查留出对的一致性和训练后解题率。表 3 的一次搜索中，选择一致性从 0.845 到 0.912，平均解决率从 62.4% 到 64.0%，中间有回落 | 借用独立留出对检验规则，防止针对已知案例反复调参。评审偏好与学生收益分别验证，暂不自动演进 |
| [LIMO，第 3 节](https://arxiv.org/abs/2502.03387) · [s1，§5.1](https://arxiv.org/abs/2501.19393) | LIMO 用长度和验证、探索、连接词频率作数学解答的代理。s1 的最长轨迹组在个别任务表现突出，综合表现仍落后于组合选样 | “再核实一下”只适合检索候选。检查核实对象、证据及其对交付的影响。复杂长轨迹保留同层对照 |
| [DEITA](https://arxiv.org/abs/2312.15685) · [官方流水线](https://github.com/hkust-nlp/deita#deita-pipelines) | 先按复杂度与质量排序，再结合已选集合的向量近邻过滤 | 借用“加入以后多覆盖了什么”的思路。优先区分触发条件和决策，全文相似度容易受共用提示、工具描述和长模板主导 |

以上为原文及所链实现或说明的阅读结果，未运行作者训练代码。论文中的数字只描述各自实验。

#### 迁移假设与反例

以价格查询为例，下表是构造的对照，未统计现网占比。假设当前训练集合已有大量直接查价并生成卡片的样本。

| 观察到的轨迹 | 可以主张什么 | 还需保护或核查什么 |
| --- | --- | --- |
| 首次返回旧日期，随后限定目标日期重查，最终两次价格恰好相同 | 若新来源明确日期且交付采用对应口径，可示范识别时效缺口 | 只按数值去重会漏掉决策差异。无对应日期时保留未知 |
| 首次已满足全部条件，未见新增约束，再查同一来源 | 进入重复搜索复核 | 先排查刷新、独立验证、分页及日志重复。检查同一行是否另有稀缺正例 |
| 多个主题反复出现同一种工具拒绝和相同修复 | 可示范读懂反馈并修正动作，新增主题未必增加修复策略 | 初始错误也可能被监督。按整行记录利弊，区分工程故障和可控错误，不因恢复次数多就优先选入 |

脚本先定位可见反馈、参数变化、后续返回、交付引用及监督位置。语义复核只处理脚本难判断的必要性、口径和采用关系，要求指出支持或反驳的原文位置。无法定位就留未知。全轮 Assistant 计损的设置下，局部正例不能直接变成整行推荐，也不擅自改 mask。

#### 下一步怎样检验

1. 延续[重复搜索试算](../02-design/trace-quality-lite-design.md#selection-v01)，先保留原名单和同层随机替换对照。没有可回连的候选池时，只出证据清单。
2. 若条件具备，比较同层随机、仅按已复核质量、质量加决策覆盖三组。统一数据版本、候选资格、场景和长度分层、训练预算。另报编码 token、有效监督 token 和各段分布。若预算无法配平，列出差额。覆盖按同一批独立复核的判例计算，防止用自身规则证明自身有效。
3. 先看误替换、稀缺行为丢失、复杂任务覆盖和预算差异。后续在隔离近重复任务的独立开发集上同时看最终交付和过程行为。若只增加标签覆盖，尚不能宣称训练获益。若与同层随机相当，优先保留简单方案。

**待回执决定**　重复操作实际占多少监督、混合正负示范能否分清、有多少同层可替代样本。以上不预设权重、配额和淘汰率，不改变平台现有任务。

### 新增依据 · 行动理由、信息变化与集合覆盖

| 阅读材料 | 用在本轮的部分 | 适用边界 |
| --- | --- | --- |
| [Rewarding Progress](https://arxiv.org/abs/2410.08146) | 从动作前后继续得到正确答案的概率变化定义过程进展，提示我们关注单步贡献 | 本项目缺少可验证答案与同前缀续跑。新证据和后续修订只能作观察记录，不能冒充概率变化 |
| [On the Overthinking of o1-Like LLMs](https://arxiv.org/abs/2412.21187) | 区分首次得到正确解与后续解法的新颖性，提醒检查重复推理的功能 | 搜索还有时效、冲突核验、多来源要求。不能在首次搜到相同数字后把余下步骤都当冗余 |
| [s1，表 2](https://arxiv.org/abs/2501.19393) | 用质量、难度和多样性的选样消融启发集合对照 | 数学推理数据的结果不能外推至手机任务。此处仅要求对比任务覆盖和预算，未来用同层随机替换作对照 |

论文已查阅，未复现。下游学习收益须由学生模型的独立对照给出。[本项目判例](../02-design/trace-quality-lite-design.md#value-review)是设计假设。

<a name="fact-evidence"></a>

## 任务四 · 事实证据核对的依据

| 原始材料 | 借用部分 | 迁移限制 |
| --- | --- | --- |
| [FActScore 论文](https://aclanthology.org/2023.emnlp-main.741/)及[作者实现](https://github.com/shmsw25/FActScore/blob/main/factscore/factscorer.py) | 拆成原子事实，逐项对照来源。实现中有 True or False 提问和 is_supported 汇总 | 这里按当时可见的动态资料判断，二值支持率不能区分缺证和冲突，不能作为删除阈值 |
| [FEVER 论文](https://aclanthology.org/N18-1074/) | 支持、反驳、信息不足分开，要求证据定位 | 原任务基于百科，无法替我们确定动态价格、版本及地区是否同口径 |
| [RAGTruth 论文](https://aclanthology.org/2024.acl-long.585/)及[官方标注说明](https://github.com/ParticleMedia/RAGTruth) | 标注具体文本范围，区分冲突与无依据，implicit_true 保留上下文未提及但事实正确的情形 | 本项目没有独立真值，不能判定缺证内容在现实中一定正确或错误。工具调用链还须核对先后和归属 |

以上仅核对论文及公开实现或字段说明，没有复现实验。下述日期、价格可比条件、复核分工与处置均为[本项目设计假设](../02-design/trace-quality-lite-design.md#fact-rubric)，待平台走查验证。

<a name="service-evidence"></a>

## 个人 Agent 过程判据的依据与边界（2026-12-28）

以下为论文和官方仓库核读，未复现实验。[关键决策表](../02-design/evaluation-design.md#service-decisions)是面向本项目的归纳，五个维度的充分性仍待案例检验。

| 原始依据 | 用于解决什么问题 | 迁移限制 |
| --- | --- | --- |
| [Proactive Agent 附录 C.5](https://arxiv.org/pdf/2410.12361)及[官方评测说明](https://github.com/thunlp/ProactiveAgent) | 同时考虑主动提出帮助和不介入的机会，检查漏掉需求和打扰 | 论文评测依赖需求或接受判断。现有非空样本不能估计静默质量，未点击不代表拒绝 |
| [LongMemEval](https://arxiv.org/pdf/2410.10813)、[LongMemEval-V2](https://github.com/xiaowu0162/LongMemEval-V2) 与 [PrefEval 表 1](https://arxiv.org/pdf/2502.09597) | 检查信息更新、动态状态、错误前提、偏好误用和无依据推断 | 记忆问答与偏好遵循不能替代主动服务价值判断。检索到和改变行动分别核实 |
| [τ-bench 的 Reward 定义及限制](https://arxiv.org/pdf/2406.12045)与 [AgentDojo 的 Utility Under Attack](https://arxiv.org/pdf/2406.13352) | 任务结果可以正确但缺授权，过程需独立查权限与额外副作用 | 这些环境可读终态或有专门验证器。本项目缺少的外部结果保留未知，不能因无记录推定没有副作用 |
| [AI Agents That Matter](https://arxiv.org/abs/2407.01502) | 在相同用途和质量条件下比较成本 | 无法从轮数单独推算时延，未核业务时限前不设统一阈值 |

<a name="memory-evidence"></a>

### 用户理解的取证边界

- [LongMemEval 原文](https://arxiv.org/pdf/2410.10813)区分知识更新、时间推理和无法回答时的保留。[V2 官方说明](https://github.com/xiaowu0162/LongMemEval-V2)强调动态状态与错误前提。迁移到主动服务时，先判断变更是否真的覆盖原事项。无法问答与应该完全静默并不等价。
- [PrefEval 表 1](https://arxiv.org/pdf/2502.09597)区分承认偏好、违反偏好、虚构偏好与有用性。借鉴其区分“提到”和“遵守”的方法。原研究评价回复，不能据此定位工具决策或证明检索贡献。
- [PersonaMem，任务设计与选项构造](https://arxiv.org/abs/2504.14225)在不同时间点以用户当前状态出题，用过时或无关信息构造干扰选项。本项目借鉴其对照思路，允许多个合规答案。该论文的四选一设置不提供开放式推荐的唯一金标，也不证明历史动作依赖某条记忆。见[决策对照](../02-design/evaluation-design.md#memory-decision)。
- [本项目判例](../02-design/evaluation-design.md#user-understanding)中的事实与决策配对、可选范围对照和训练提名均为迁移建议。未复现论文，待用平台样本核对。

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
