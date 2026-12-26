# 璇玑主动服务评测体系设计（feed 版，基于 v11）

日期：2026-12-03  
基线：用户提供的 `recommendation-standard-v10` 评测规范  
配套文件：`璇玑feed评测Prompt_feed.md`

本版本性质：在 v11 基础上的最小补充，不重构——v11 的维度定义、锚点、权重、门控与计分结构全部保留；新增 FEED_CARD 条目接入、`extraInfo` 输入字段与上下文质量 X1—X3 独立诊断块。版本号 `recommendation-standard-v11-feed`，与 v10/v11 分数不可混作趋势线。

## 1. 核心结论：标题发现价值，正文创造价值

主动服务不是单纯的推荐排序，也不是用户提问后的答案质量评测，而是一个从**发现值得做的事，到把事情做好**的服务过程。用户在首屏看到标题时决定是否点击，点击之后才接触完整交付物。这两个阶段面对的信息、体验目标和模型能力不同，必须拆开评测。

| 体验阶段 | 用户需要回答的问题 | 评测对象 | 核心指标 |
| --- | --- | --- | --- |
| 首屏推荐 | 这与我有关吗？值得点开吗？ | displayText | 基础能力 60 分 + 高阶智力 40 分 |
| 点击阅读 | 这件事情是否真正帮我做好了？ | content | 交付质量 100 分，独立统计 |
| 首屏引导 | 是否自然、贴心、与推荐相关？ | Greeting | 独立指标，不计入两类总分 |
| （feed）生产底座 | 生成依据本身可用、正确、合理吗？ | input.extraInfo | 独立 X 分，不计入任何总分 |

**理想的主动服务：标题总分高、高阶分高，正文的思考深度高，同时具有充分的关键证据和清晰的呈现；生产所用的上下文完整、自洽、有增量。**

评测架构将模型判断和确定性计算分离。评测模型只负责理解内容、依据 Rubric 输出各维度原始分数及理由；Python 程序统一负责校验、门控、权重、归一化及聚合。修改权重时不需要改动模型的评分 Prompt。

```mermaid
flowchart LR
    IN[用户上下文 input] --> T[标题价值评测]
    DT[displayText / feedInfo.title] --> T
    T --> D[D1-D6 / A1 A2 A3 A5 / S1-S3]
    IN --> C[正文交付评测]
    DT -->|仅提供交付目标| C
    CT[content / FEED 合并正文] --> C
    C --> E[C1 证据 / C2 深度 / C3 呈现]
    G[Greeting] --> H[G1-G3]
    EX[extraInfo] --> X[X1-X3 上下文质量评测]
    D --> P[Python 确定性计算]
    E --> P
    H --> P
    X --> P
    P --> V[标题基础60 + 高阶40]
    P --> Q[正文交付100]
    P --> U[独立引导语分]
    P --> CX[独立上下文质量分]
```

## 2. 现有体系的逻辑及其局限

### 2.1 v10 已有的合理结构

原规范将主动推荐拆成基础能力、高阶智力和独立 Greeting：

- 基础能力：条目 D1—D6 评价单条质量；整组 S1—S3 评价需求覆盖、排序及推荐组合。二者按 60%/40% 组成基础分 60 分。
- 高阶智力：A1 隐含需求、A2 前瞻预判、A3 结果与建议、A4 证据可信、A5 价值大小等权组成高阶分 40 分。
- 防御门控：D1、D2、D3、D6 任一为 0，该条目的基础条目分和高阶分归零，但不直接归零整组分或 Greeting。
- 除 D4 外，多数条目与整组维度共同读取 displayText 和 content；Greeting 根据其展示范围独立评价。原规范还包含平台结构化评分配置，用于平台重算。

这些维度覆盖了从需求识别到推荐组织的关键能力，尤其是高阶四项（除证据外），适合衡量首屏推荐能否发现值得做的事。此次不重构整套标题体系，而是重新划定对象、调整证据归属、增加正文质量维度、清理计算职责。

### 2.2 为什么必须拆开标题与正文

原规范在标题和正文联合评分时存在三种混淆：

| 混淆 | 典型表现 | 对优化的影响 |
| --- | --- | --- |
| 正文掩盖标题问题 | 标题仅“为你整理好了”，正文却有完整比较，联合评测可能给高阶高分。 | 用户首屏无法识别价值，但标题模型不承担问题。 |
| 标题掩盖正文问题 | 标题承诺节省 420 元，正文却只有泛泛购票建议。 | 吸引用户点击不等于兑现交付；无法定位正文生成能力不足。 |
| 细节挤占标题 | 为满足 A4，标题堆入数字、参数、来源和解释。 | 首屏认知负荷增大，破坏简洁性，可能牺牲点击意愿。 |

新版本的基本不变量是：**一个评价维度应该归属用户实际感知该能力的阶段。** 在首屏不可见的正文信息，不应替标题加分；只在标题中承诺的成果，也不应替正文加分。

此处的“点击价值”是基于文本的离线代理指标，不等同于真实点击率；“交付质量”也是对可读正文的评价，不等同于已在外部系统实际完成任务。真实点击、任务推进和用户满意度需要现网观测补充。

### 2.3 D1 固定 4 分的原因与边界

Feed 推荐系统可能已经经历多轮推理、多跳检索、跨源信息融合、外部网页查询和工具调用。离线评测器只拿到有限的输入快照与最终结果，无法完整复现生成时的外部信息状态；随时间变化的价格、政策、天气等事实也难以在评测时重放。

因此，D1 不再承担真伪判断。对每条实际推荐固定 4 分，原维度编号及权重保留以减少结构变更，从门控中移除 D1。不要求模型搜索或求证，也不能在其他维度变相执行幻觉判定。

仍然可以评价明确的约束冲突（D2）、已知的时效失效（D3）、需求错配（D6），以及正文证据是否真正支撑结论（C1）、交付是否可用（C2）。这些判断评价的是上下文适配、逻辑和服务结果，而非外部事实的真实性。

**注意：D1=4 是不检查的固定占位分，不代表系统无幻觉，更不代表真实性已获得验证。** 数据看板应标注“固定满分/不评测”，避免将其解释成质量指标的提升。

### 2.4（feed 补充）真实生产输出的条目形态与数据契约

当前生产输出为扁平的 cards 数组，含两类卡片，评测条目随之扩展：

| 卡型 | 条目单元 | title（D/A/S） | 正文（C） | greeting（G） |
| --- | --- | --- | --- | --- |
| chips 卡（话题/技能等） | 每个 chip 一条 | `chips[].displayText` | `chips[].content`（可为 null） | 卡级 `cards[].greeting`，卡内条目复用 |
| FEED_CARD | 整卡一条（无 chips） | `feedInfo.title`（8—30 字） | `feedInfo.summary` 与详情页可读文字（`feedInfo.detailContent`）的合并内容 | 卡级 `cards[].greeting` |

**评测条目 = 一个 chip 或一张 FEED_CARD 整卡**，按 cards 顺序、卡内按 chips 顺序展平，rank 从 1 连续编号；FEED_CARD 条目与 chips 条目同权重、同门控、同计分公式。

**input 契约**：沿用 v11 字段表，新增 `extraInfo`（额外提供的用户昨日主要行为和重要事件、用户行为推测、场景记忆导航等补充信息，各部分以标题区分；数据可能不完整或存在错误）。真实评测数据的输入为字符串字段（场景时间实际为 `currentTime`、对话历史实际为 `chatHistory`，空字符串表示未提供）；Prompt 字段表沿用 v11 命名，字段语义对应由数据管线保证。

## 3. 标题评测：保留 60+40，去除细节负担

### 3.1 维度迁移

| 维度 | v10 | v11 |
| --- | --- | --- |
| D1 无幻觉 | 联合评价、参与门控 | 固定 4，不检查、不参与门控 |
| D2 守约束 | 标题+正文 | 仅判断标题是否指向违反明确约束的推荐 |
| D3 时效性 | 标题+正文 | 仅基于标题与场景时间，保留附件原时效口径 |
| D4 标题表达与精炼 | 标题 | 保留原 36 字及表达要求，不评价正文 |
| D5 具体有用 | 标题+正文 | 判断标题表达的对象、问题及点击收益，不强制写细节 |
| D6 相关性 | 标题+正文 | 判断标题所表达需求与用户上下文的契合 |
| A1 隐含需求 | 标题+正文 | 标题是否呈现了未明确表达但可推导的需求 |
| A2 前瞻预判 | 标题+正文 | 标题是否表达未来机会、风险与应对 |
| A3 结果与建议 | 标题+正文 | 标题表达的预期交付层级，不验证真实成果，不要求写证据 |
| A4 证据可信 | 高阶加分，依赖 A3≥1 | 从标题删除，升级为正文 C1，不保留旧联动条件 |
| A5 价值大小 | 标题+正文 | 标题是否表达针对用户的有意义收益 |
| S1—S3 整组 | 标题+正文 | 只看标题的需求覆盖、排序、组合和增量 |
| G1—G3 Greeting | 独立，呼应标题+正文 | 保持独立，呼应首屏标题而非隐藏正文 |

保留 A5 的原编号，不将其重命名为 A4，避免历史看板把“价值大小”和旧“证据可信”混为一谈。正文证据另起 C1。

A3 的边界需要特别明确：标题可以写“帮你选好最省时的路线”，这表达了较高的预期交付层级；正文是否确实给出路线、比较和依据，由 C1/C2 负责。否则仍会把两个体验阶段重新合并。标题中的模糊“准备好了”不等同于明确的交付物。

（feed 补充）标题评价对象扩展为 `displayText` 或 `feedInfo.title`，同规则、同锚点；D1 对每个实际条目（含 FEED_CARD）固定 4 分；D4 的 36 字上限对 FEED_CARD 的 `feedInfo.title` 收紧为 30 字（对齐产品规格，超限同样本项最高 2 分）。

### 3.2 标题计分权重

保留 v10 基础能力内部结构，D1 原权重 20 不重分配。高阶删除 A4 后，剩余四维等权归一，延续原先不偏置单项高阶能力的逻辑。

| 分组 | 维度及组内权重 | 对标题满分的最高贡献 |
| --- | --- | ---: |
| 条目基础 D | D1=20%、D2=15%、D3=15%、D4=15%、D5=15%、D6=20% | 36 |
| 整组基础 S | S1=50%、S2=20%、S3=30% | 24 |
| 高阶 A | A1=25%、A2=25%、A3=25%、A5=25% | 40 |

每条未门控推荐的 D1 固定贡献 7.2 个标题基础分（若所有条目未门控）；每个 D 维度最高贡献依次为 7.2/5.4/5.4/5.4/5.4/7.2 分。S 各维最高贡献为 12/4.8/7.2 分。每个高阶维度最高贡献 10 分（原来每维 8 分）。

D1 仍占 20% 条目权重意味着标题基础分有固定底座，其区分能力下降；这是保留原有权重结构的有意选择，并非新的真实性能力提升。后续如需优化辨别力，可另做消融实验后再分配 D1 权重，本次不擅自重构基础权重。

## 4. 正文评测：证据、深度、呈现共同构成交付质量

### 4.1 从交付目标推导三个正交维度

用户点击之后，需要确认三个问题：**为什么可信、是否想得足够深并把事做好、是否容易看懂和使用**。正文评分因此不再复用标题的吸引力维度。

| 维度 | 核心问题 | 评价证据 | 不评价什么 |
| --- | --- | --- | --- |
| C1 关键证据 | 为什么这个结论值得相信？ | 事实、数据、来源、关键条件、结论之间的支撑关系 | 外部事实真伪核验、链接数量 |
| C2 思考深度 | 是否发现更深层机会并形成有用的结果？ | 逻辑依赖、多跳推导、个性化、预判、比较权衡、交付兑现 | 文字长度、内部思维过程、工具调用次数 |
| C3 内容呈现 | 用户能否快速理解和使用？ | 观点、语义层次、证据组织、信息密度、文字排版、表格和图表文字 | 图像审美、CSS、视觉布局、多模态质量 |

三者相互补充，而非替代：一篇内容可能证据充分但只是简单复述（C1 高、C2 低）；也可能洞察深刻但外部来源缺失（C2 高、C1 低）；还可能两者均好但难以阅读（C3 低）。分开打分才能定位应优化的模块。

### 4.2 C1：从数字可信升级为证据链完整

旧 A4 的本质是判断建议是否有一两个数字或硬事实支撑，它适合短推荐，但不足以评价一份研究、攻略、对比或个性化方案。新 C1 的核心不再是“有没有数字”，而是“关键结论是否有完整、适当、可追溯的论证依据”。

证据链抽象为：**事实/来源 → 判断 → 结论 →（需要时）行动建议**。

- 用户私有事实与明确约束：依赖 input 与正文中呈现的合理推导关系。
- 稳定常识、简单创作和整理：不强制外部检索；关键事实、组织依据和结论自洽即可满分。
- 外部变化事实、复杂选择与具体收益：如交通班次、费用、政策、价格、活动时间等，若直接决定结论，应给出可定位来源及必要时间和条件。单独写“网上查到”或罗列链接，不能构成完整证据链。

来源评测不等于事实求证。裁判判断的是正文中的来源表达和论证关系，不重新执行互联网检索，也不假定某来源真实或已被读取。任务深度越高、依赖的外部事实越多，证据链要求自然更高，而不是机械规定所有任务必须引用若干网页。对关键外部事实无可定位来源的正文，C1 上限 2；这属于证据交付不足，不是幻觉判定。

### 4.3 C2：多跳思考的实质是连续创造有用判断

深度并非文本变长、调用工具更多或把一个动作拆成很多步骤。深度来自**前一项事实或判断能够支持后一项新的、对用户有用的判断**。

| 深度档 | 有效推导特征 | 典型交付 |
| --- | --- | --- |
| 0 | 无有效推导、无关或空壳交付 | “已经准备好，请点击”而无实际结果 |
| 1 | 通用复述、建议列表，未形成针对性结果 | “早点出门、关注天气” |
| 2 | 一至两次有效推导，直接解决显性需求 | 根据已知清单生成采购表；按固定行程给出常规提醒 |
| 3 | 两至三次有效推导或等效综合判断，形成个性化、基本可用结果 | 会议时间+酒店位置→识别通勤风险→给出出发方案 |
| 4 | 通常三次及以上有实质价值的依赖推导或等效的复杂整合，处理关键限制与风险并交付可用结果 | 通勤风险→核对活动封路/实时交通→比较路线→结合会议签到时间选择方案并提供备选 |

上述例子是示意，不要求所有任务经过相同节点；可以分支、汇合，也可以由简洁的最终结论体现足够深的综合判断。任务的实际深度由质量和价值决定，不由机械计数决定。

以出差为例，模型拿到酒店、会议时间和城市交通信息，逐步产生的有效判断可能如下：

| 逻辑阶段 | 判断示例 | 新增价值 |
| --- | --- | --- |
| 识别显性需要 | 从酒店到会议地点，需要准时抵达 | 基础通勤需求 |
| 发现隐含限制 | 签到需要提前、早高峰可能延误 | 识别迟到风险 |
| 获取外部条件 | 检查相关道路活动与交通方式的适用条件 | 发现常规路线可能不适用 |
| 比较决策 | 对比路线、耗时、费用及不确定性 | 减少用户决策负担 |
| 形成可用结果 | 给出出门时间、首选方案、触发备选的条件 | 直接支撑执行 |

不要求正文展示模型私有推理链；只评价用户可见的关键判断、证据关系和结果。高深度必须产生实际增量并兑现标题的任务目标。单步任务直接完成通常是 C2=2 的合理表现，不应为追求 C2=4 刻意扩展无关信息。这里的 C2 是绝对思考深度，而不是单纯的任务完成率，所以简单而正确的任务不必拿到正文满分。对于复杂任务，正文若未兑现核心承诺或不可用，应限制 C2 得分，防止仅凭推导丰富获得高分。

### 4.4 C3：减少用户认知负担，而非评审设计美学

主动服务的用户已经通过标题形成预期，点击后应尽快看到结论、结果和必要支撑。C3 评价的是信息组织的体验，而非美术质量。

按三个相互关联的方面观察：

| 观察面 | 好的表现 | 典型问题 |
| --- | --- | --- |
| 观点与逻辑 | 关键结论、推荐项、行动路径明确，证据归属于相应观点 | 先铺大量背景、结论藏在文末、因果关系不清 |
| 信息密度 | 必要信息完整，补充信息服务于决策，避免无关或重复展开 | 大段重复、通用科普挤占核心结果、信息过载 |
| 文字结构 | 合理标题层级、段落、列表；比较信息用清晰表格；图表文字标签和单位明确 | 一大段连续文字、层级混乱、表格列名或单位不清 |

不强制固定模板、字数、表格数量。短正文可以用少量自然段表达清楚；复杂正文则需要更好的分层。HTML 仅评价可读文字与语义结构；不判断渲染后的颜色、图片构图、图文位置、视觉美感。非文字生成物（如图片）本身的质量由未来专门的多模态评测器评价，不由 C3 代替。

### 4.5 正文权重设计：C1 35、C2 45、C3 20

| 维度 | 权重 / 最高得分 | 权重选择理由 |
| --- | ---: | --- |
| C1 关键证据 | 35 | 没有可靠支撑的结论难以采信；深入交付尤其依赖充分证据。 |
| C2 思考深度 | 45 | 主动服务的核心差异是发现新机会、完成多跳决策与可用交付，因此权重最高。 |
| C3 内容呈现 | 20 | 决定阅读与使用成本，但不能让漂亮排版掩盖低价值或无证据的内容。 |
| 合计 | 100 | 独立于标题的 100 分。 |

三个维度均采用 0—4 原始整数评分，单条正文满分 100。以上权重是初始设计判断，非基于已完成的线上数据拟合；应在实际数据回归后验证权重敏感性。

### 4.6（feed 补充）FEED_CARD 正文协议与详情页补采契约

- **C 的对象**：`feedInfo.summary` 与详情页可读文字的合并内容。已知取舍：summary 取正文第一句，与详情页正文合并评 C 存在同段文字计入两次、首屏预览进入点击后交付评分的问题；本版接受该取舍，换取 C 对 FEED_CARD 的完整交付信号。
- **状态规则**：summary 非空或详情页有可读文字 → `scored`；两者均空 → `missing`（C 全 0）；FEED_CARD 不使用 `not_applicable`。
- **详情页文字的数据契约（补采）**：评测数据管线在 feed 生成后、HTML 上传前抓取详情页可读文字，写入 `feedInfo.detailContent`（HTML 提取的纯文本）；评测模型不自行访问 `downLoadUrl`。未补采到时仅按 `summary` 评分，并在 `status_reason` 中标注覆盖范围有限，同时以补采覆盖率统计暴露管线缺口。
- chips 卡仍按 v11 口径以 `action` 判定适用状态；FEED_CARD 无 `action` 字段，按本节规则路由。

## 5. 上下文质量评测（X1—X3，feed 新增）

### 5.1 对象与维度

评测对象为 `input.extraInfo`（昨日主要行为和重要事件、用户行为推测、场景记忆导航等分节内容）。这些数据是模型推理的基础输入，可能不可用、错误或矛盾；上下文质量差不应门控其他分数，但应作为独立信号定位“推荐差是因为模型差还是上下文差”。

| 维度 | 核心问题 | 评价证据 | 不评价什么 |
| --- | --- | --- | --- |
| X1 完整性 | extraInfo 是否存在且有实质内容，各部分是否齐全？ | 各分节的存在与厚度 | 不评其余 input 字段的完整性 |
| X2 准确性 | 各部分是否内部自洽、有无时间或逻辑矛盾？ | 事件时间、事实自洽、推测依据 | 不做外部事实核验（与 D1 固定满分为同一哲学） |
| X3 可用性 | 对生产推荐有实际增量价值吗？ | 增量信息 vs 噪声、过期、重复 | 不推定推荐系统实际如何使用 |

### 5.2 可评边界与独立性

- **可评边界**：离线无法重放用户真实行为，X 只评内部一致性、推断依据与增量价值，不判绝对真伪。
- **独立性**：X 不参与标题、正文、Greeting 任何总分计算，不门控任何维度；上下文矛盾记在 X，输出维度以事实类证据为准评分，不重复扣分。
- **空值口径**：仅当 input 不含 `extraInfo` 字段时 X1—X3 全记 null；字段存在但为**空字符串**视为“存在但未建设”，正常评分（X1 按 0 档“extraInfo 为空”评低分，作为数据建设进度的诊断信号）。

### 5.3 计分

```text
context_score = (X1 + X2 + X3) / 12     # 0—1，等权初始值
```

接口保留 0—1，看板用百分制展示 `100*context_score`；X1—X3 全 null 时 context_score 记 null。等权为初始设计判断，需固定评测集校准。

## 6. 标题高阶分与正文深度的一致性

### 6.1 高阶分高，通常应当有较高深度的正文

标题高阶能力强调从显性需求走向隐含需求、前瞻预判、明确结果和高价值收益。若标题对用户承诺了这类价值，那么正文理应给出相应的推导和可用成果：

| 标题传递的高阶价值 | 正文期望体现的深度 |
| --- | --- |
| A1 高：发现隐含需求 | 结合多条用户线索说明需求如何成立，落实对应方案 |
| A2 高：识别未来风险或机会 | 解释关键条件、影响、准备期与实际应对方案 |
| A3 高：明确结果或决策 | 给出实际可用成果，复杂决策体现关键权衡 |
| A5 高：高价值收益 | 说明收益如何产生、适用条件与关键限制，真正实现可用增量 |

这是一种**体验上的一致性期望，而非数值上的强制等式**。高价值事项也可能很简单，例如及时提醒用户携带身份证；高阶分较低的显性任务也可能有复杂正文。不能简单地认为 A 高就必须 C2 满分。

### 6.2 不将一致性纳入总分

以下均不执行：用标题高阶分乘正文分、用正文深度乘高阶分、设置基于标题分的正文动态权重、增加一致性扣分项。每个模块都保留独立诊断信号。

可在数据看板中额外观察每条标题的有效高阶分 a 与正文 C2 原始分（仅对可评价正文）。重点抽查高阶高、C2 低的条目，定位“有吸引力但没有兑现深层价值”的问题；必要时按任务复杂度或交付类型分层。C1 和 C3 是通用交付能力，不设置与高阶分绑定的期望阈值。

## 7. 确定性计分算法

### 7.1 输入与计算职责

输入包括原始 output（用来对齐条目及 Greeting 范围）和模型原始评分 JSON。模型只输出每维的 reason、score 及正文适用状态等必要元信息，不输出任何聚合分、权重或门控字段。程序对合法性做严格校验；错误评分应进入重试/异常流程，不能把失败当作无推荐或零分。

设实际条目数为 n（chips 条目 + FEED_CARD 整卡条目，见 §2.4），所有 D、A、S、G 原始分及适用的 C 原始分均为 0—4 整数，X1—X3 为 0—4 整数或 null。条目分母使用全部实际条目，不删除门控条目。

### 7.2 标题条目分与门控

对第 i 条推荐：

```text
D1_i = 4
raw_I_i = (20*D1_i + 15*D2_i + 15*D3_i + 15*D4_i + 15*D5_i + 20*D6_i) / 400
raw_a_i = (A1_i + A2_i + A3_i + A5_i) / 16

veto_i = (D2_i == 0 or D3_i == 0 or D6_i == 0)
I_i = 0 if veto_i else raw_I_i
a_i = 0 if veto_i else raw_a_i
```

门控由 Python 判断，不让模型同时做联动归零。保留原始 A 分和原始 D 分以便定位问题，另生成有效条目分 I、a 以及门控列表。D1 不参与门控。门控不影响该条正文质量分或独立 Greeting 分，不额外归零整组分。

### 7.3 单次推荐的标题总分

```text
S = (50*S1 + 20*S2 + 30*S3) / 400
mean_I = sum(I_i) / n  if n > 0 else 0
mean_a = sum(a_i) / n  if n > 0 else 0

basic_score    = 36*mean_I + 24*S   # 0—60
advanced_score = 40*mean_a          # 0—40
total_score    = basic_score + advanced_score  # 0—100
```

无推荐时 n=0，mean_I=mean_a=0，S2=S3=0，保留 S1 对需求是否遗漏的判断。例如：正确静默（S1=4）总分 12；漏 1 个 should（S1=3）总分 9；漏多个 should（S1=2）总分 6；漏任一 must（S1=0）总分 0。这沿用附件正文的计算口径，并非认为正确静默的真实体验只有 12% 好。正确静默与推荐质量的跨样本比较仍需单独按决策类型分层。

### 7.4 正文独立计分及聚合

```text
content_item_score_i = (35*C1_i + 45*C2_i + 20*C3_i) / 4
```

对全部实际条目（chips 与 FEED_CARD）区分三类状态：

| 状态 | 进入正文均分分母 | 处理 |
| --- | --- | --- |
| scored | 是 | 正常计算 C1—C3 |
| missing | 是 | C1—C3 均为 0（预期交付正文却未提供） |
| not_applicable | 否 | C1—C3 为 null；待执行型无正文，或明确仅有非文字生成物 |

设 m 为 scored 和 missing 的条目数：

```text
content_score = sum(content_item_score_i for applicable items) / m   if m > 0 else null
content_evaluable_rate = m / n                                     if n > 0 else null
content_delivery_rate = count(scored) / m                           if m > 0 else null
```

content_evaluable_rate 表示属于本次文字交付评价范围的比例（含应交付但缺失）；content_delivery_rate 表示该范围内有可评正文的比例，不等同于任务完成率。同时输出 scored/missing/not_applicable 的数量及 C1、C2、C3 各自的均值，以避免只看正文均分时掩盖正文缺失或适用样本过少。无适用正文时用 null，不用 0 或 100 虚构正文质量。标题门控不改变正文适用状态。

对于缺少 action 且正文为空的推荐，默认视为 missing；明确为待执行型才排除。这是防止通过缺失字段规避评价的保守约定，需要与实际数据协议对齐。若原系统确实有合法的空正文且没有 action，应补齐 action 或根据业务协议修改适用规则，不能在分析中混用。（feed 补充）FEED_CARD 无 action 字段，不适用本约定，按 4.6 节规则路由。

### 7.5 Greeting 独立统计

保留原有归一化口径：

```text
g = (40*G1 + 30*G2 + 30*G3) / 400   # 0—1
```

- global：使用外层 Greeting 的三个维度计算一次；每个 item 的 Greeting 为 null。无条目时 G2=0。
- per_card：对实际含 chip 或为 FEED_CARD 的每张卡片的 `cards[].greeting` 评价一次（FEED_CARD 视为单条目卡片，greeting 评一次写入该条目）；同一卡片多条目时复用原始分，按所有 item 计算 G1、G2、G3 及 g 的算术均值，以兼容原附件平台约定；无条目时各项为 0。
- Greeting 不计入任何标题或正文总分。看板如使用百分制，展示 `100*g` 即可，但接口保留 0—1。

### 7.6 上下文质量独立计分（feed 新增）

```text
context_score = (X1 + X2 + X3) / 12   # 0—1，等权，见 5.3
```

仅当 input 含 `extraInfo` 字段时评价（空字符串正常评分，见 5.2）；X1—X3 全 null 时 context_score 记 null。X 独立返回，不与标题、正文、Greeting 做任何联动或合并。

### 7.7 数值与版本管理

所有计算使用原始整数分和未提前舍入的中间值。仅在最终展示时保留两位小数，建议使用 Decimal 的 ROUND_HALF_UP，避免半分舍入不一致。标题、正文、Greeting、上下文质量（feed）各自返回，不能相加。

本版本将旧 `platform-score-config` 从评测 Prompt 移出，转为外部计分程序配置。旧平台的 A4 条件、D1 门控、自动汇总逻辑均须移除或替换；不能同时套用 v10 配置和 v11 Python 公式。保留原始 reason 与 score，聚合输出单独存储，并标记版本 `recommendation-standard-v11-feed`。

旧版本分数不可直接与新版本混作一条趋势线：D1 固定满分、A4 移出后权重变化、标题评价范围缩小，均可能导致分数结构性变化。建议对同一批样本同时运行 v10/v11 与 feed 版，建立 feed 基线（新增 X 块与 FEED_CARD 路由为结构性变化）。

## 8. Python 参考实现

以下代码仅依赖 Python 标准库。接收 `judge`（配套 Prompt 产出的原始 JSON 字典）和 `output`（推荐系统实际 output 字典），返回独立的标题分、正文分、Greeting、上下文质量分、门控和诊断统计。计分常量集中定义，便于后续独立调整；原始评分不会被修改。


```python
from decimal import Decimal, ROUND_HALF_UP
from fractions import Fraction as F

VERSION = "recommendation-standard-v11-feed"          # feed 版本串
D_WEIGHTS = {"D1": 20, "D2": 15, "D3": 15,
             "D4": 15, "D5": 15, "D6": 20}
A_WEIGHTS = {"A1": 1, "A2": 1, "A3": 1, "A5": 1}
S_WEIGHTS = {"S1": 50, "S2": 20, "S3": 30}
C_WEIGHTS = {"C1": 35, "C2": 45, "C3": 20}
G_WEIGHTS = {"G1": 40, "G2": 30, "G3": 30}
X_WEIGHTS = {"X1": 1, "X2": 1, "X3": 1}               # feed 新增：X 等权
GATE_KEYS = ("D2", "D3", "D6")

FEED_CARD = "FEED_CARD"                               # feed 新增


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read_scores(group, weights, *, nullable=False):
    require(isinstance(group, dict), "评分组必须为对象")
    result = {}
    for key in weights:
        obj = group.get(key)
        require(isinstance(obj, dict) and isinstance(obj.get("reason"), str)
                and "score" in obj, f"缺少合法评分对象: {key}")
        value = obj["score"]
        if nullable:
            require(value is None, f"不适用正文的 {key} 必须为 null")
        else:
            require(type(value) is int and 0 <= value <= 4,
                    f"{key} 必须为 0—4 整数")
        result[key] = value
    return result


def weighted_unit(scores, weights):
    return F(sum(scores[k] * w for k, w in weights.items()),
             4 * sum(weights.values()))


def mean(values):
    return sum(values, F(0)) / len(values) if values else None


def display(value):
    if value is None:
        return None
    value = F(value)
    return float((Decimal(value.numerator) / Decimal(value.denominator))
                 .quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def read_x_scores(context_quality):                     # feed 新增
    require(isinstance(context_quality, dict), "context_quality 必须为对象")
    result = {}
    for key in X_WEIGHTS:
        obj = context_quality.get(key)
        require(isinstance(obj, dict) and isinstance(obj.get("reason"), str)
                and "score" in obj, f"缺少合法评分对象: {key}")
        value = obj["score"]
        require(value is None or (type(value) is int and 0 <= value <= 4),
                f"{key} 必须为 0—4 整数或 null")
        result[key] = value
    require(all(v is not None for v in result.values())
            or all(v is None for v in result.values()),
            "X1—X3 必须同时有分或同时为 null")
    return result


def flatten_items(output):                              # feed 新增
    """条目展平：chips 卡每 chip 一条；FEED_CARD 整卡一条。"""
    items = []
    for card_idx, card in enumerate(output["cards"]):
        if card.get("cardType") == FEED_CARD:
            feed = card.get("feedInfo") or {}
            items.append({
                "card_idx": card_idx, "card_type": FEED_CARD,
                "greeting": card.get("greeting"),
                "body": feed.get("detailContent"),
                "summary": feed.get("summary"),
                "action": None,
            })
        else:
            for chip in card.get("chips", []):
                items.append({
                    "card_idx": card_idx,
                    "card_type": card.get("cardType"),
                    "greeting": card.get("greeting"),
                    "body": chip.get("content"),
                    "summary": None,
                    "action": (chip.get("action") or {}).get("type"),
                })
    return items


def expected_status(flat_item):                         # feed 新增
    """正文适用状态：chips 卡按 v11 的 action 判定；FEED_CARD 按 4.6 节规则。"""
    if flat_item["card_type"] == FEED_CARD:
        summary = flat_item["summary"] or ""
        body = flat_item["body"] or ""
        return "scored" if (summary.strip() or body.strip()) else "missing"
    body = flat_item["body"]
    blank = body is None or (isinstance(body, str) and not body.strip())
    if not blank:
        return "scored"
    return "not_applicable" if flat_item["action"] == "delegate_request" else "missing"


def score_recommendation(judge, output):
    scope = output.get("greetingScope")
    require(scope in ("global", "per_card"), "未知 greetingScope")
    flat = flatten_items(output)                        # feed：条目=chip 或 FEED_CARD
    items = judge["items"]
    n = len(flat)
    require(len(items) == n, "评分条目数与实际条目数不一致")
    s = read_scores(judge["decision"], S_WEIGHTS)
    if n == 0:
        require(s["S2"] == s["S3"] == 0, "无推荐时 S2/S3 必须为 0")
    if n == 1:
        require(s["S2"] == 4, "单条推荐 S2 必须为 4")

    i_values, a_values, content_values = [], [], []
    c_dims = {key: [] for key in C_WEIGHTS}
    counts = {"scored": 0, "missing": 0, "not_applicable": 0}
    details, greeting_values, card_greetings = [], [], {}

    for index, (item, flat_item) in enumerate(zip(items, flat), 1):
        card_idx = flat_item["card_idx"]
        require(type(item.get("rank")) is int and item["rank"] == index,
                "rank 必须按实际 chip 顺序从 1 连续编号")
        d = read_scores(item["scores"], D_WEIGHTS)
        a = read_scores(item["advanced"], A_WEIGHTS)
        require(d["D1"] == 4, "D1 必须固定为 4")
        require("A4" not in item["advanced"], "v11 不允许旧 A4")
        gates = [k for k in GATE_KEYS if d[k] == 0]
        raw_i, raw_a = weighted_unit(d, D_WEIGHTS), weighted_unit(a, A_WEIGHTS)
        i, adv = (F(0), F(0)) if gates else (raw_i, raw_a)
        i_values.append(i)
        a_values.append(adv)

        cq = item["content_quality"]
        status = cq.get("status")
        require(status in counts, "未知 content status")
        require(status == expected_status(flat_item),   # feed：按卡型路由
                "content status 与卡型/正文状态不一致")
        require(isinstance(cq.get("status_reason"), str), "缺少状态理由")
        counts[status] += 1
        c = read_scores(cq, C_WEIGHTS, nullable=status == "not_applicable")
        content_item = None
        if status != "not_applicable":
            if status == "missing":
                require(all(v == 0 for v in c.values()), "缺失正文 C 分必须全为 0")
            content_item = 100 * weighted_unit(c, C_WEIGHTS)
            content_values.append(content_item)
            for k, v in c.items():
                c_dims[k].append(F(v))

        if scope == "global":
            require(item.get("greeting") is None, "global item greeting 必须为 null")
            item_greeting = None
        else:
            g = read_scores(item["greeting"], G_WEIGHTS)
            if card_idx in card_greetings:
                require(item["greeting"] == card_greetings[card_idx],
                        "同一卡片必须复用相同 Greeting 评分对象")
            card_greetings[card_idx] = item["greeting"]
            greeting_values.append(g)
            item_greeting = weighted_unit(g, G_WEIGHTS)

        details.append({
            "rank": index,
            "card_type": flat_item["card_type"],        # feed 新增
            "raw_item_score": display(raw_i),
            "raw_item_advanced_score": display(raw_a),
            "item_score": display(i),
            "item_advanced_score": display(adv),
            "vetoes": [{"id": k, "evidence": item["scores"][k]["reason"]}
                       for k in gates],
            "content_status": status,
            "content_item_score": display(content_item),
            "greeting_score": display(item_greeting),
        })

    group_s = weighted_unit(s, S_WEIGHTS)
    basic = 36 * (mean(i_values) or F(0)) + 24 * group_s
    advanced = 40 * (mean(a_values) or F(0))
    m = len(content_values)

    if scope == "global":
        g = read_scores(judge["greeting"], G_WEIGHTS)
        if n == 0:
            require(g["G2"] == 0, "无推荐时 global G2 必须为 0")
        greeting_dims = {k: F(v) for k, v in g.items()}
        greeting_score = weighted_unit(g, G_WEIGHTS)
    else:
        require(judge.get("greeting") is None, "per_card 外层 greeting 必须为 null")
        greeting_dims = {k: mean([F(g[k]) for g in greeting_values]) or F(0)
                         for k in G_WEIGHTS}
        greeting_score = mean([weighted_unit(g, G_WEIGHTS)
                               for g in greeting_values]) or F(0)

    x = read_x_scores(judge["context_quality"])          # feed 新增
    context_score = (None if all(v is None for v in x.values())
                     else weighted_unit(x, X_WEIGHTS))

    return {
        "version": VERSION,
        "item_count": n,
        "items": details,
        "veto_triggered": any(item["vetoes"] for item in details),
        "decision_score": display(group_s),
        "basic_score": display(basic),
        "advanced_score": display(advanced),
        "total_score": display(basic + advanced),
        "content_score": display(mean(content_values)),
        "content_dimension_means": {k: display(mean(v)) for k, v in c_dims.items()},
        "content_counts": counts,
        "content_evaluable_rate": display(F(m, n)) if n else None,
        "content_delivery_rate": display(F(counts["scored"], m)) if m else None,
        "greeting": {**{k: display(v) for k, v in greeting_dims.items()},
                     "greeting_score": display(greeting_score)},
        "context_quality": {**{k: display(v) for k, v in x.items()},   # feed 新增
                            "context_score": display(context_score)},
    }
```

说明：正文中的图片、HTML 语义结构及实质文字是否可评，仍需模型或上游内容解析器判断，Python 只校验可确定的空值状态与分数协议；没有实际评测数据或图像解析器时，不能声称自动检查了多模态成果。生产接入还应在调用模型前完成 JSON Schema 校验和 HTML 可读文本提取；该参考代码不代替平台已有的完整校验框架。

## 9. 算分校验与设计预期

| 场景 | 标题计算 | 正文计算 |
| --- | --- | --- |
| 单条，D/A/S 全满分，C 全满分 | 60+40=100 | 100 |
| 单条，D/A/S 全满分，C1=3、C2=4、C3=2 | 100 | 26.25+45+10=81.25 |
| 单条，D2=0，其他原始分满分 | 条目基础、高阶归零；若 S 全满分，标题总分 24 | 若 C 全满分，正文仍为 100 |
| 两条，第一条所有 D/A 满分，第二条被门控，S 全满分 | 36×0.5+24+40×0.5=62 | 按两条的实际适用正文独立统计 |
| 两条，正文一条全满分，一条缺失 | 标题独立计算 | (100+0)/2=50；交付率 0.50 |
| 两条，正文一条全满分，一条明确待执行无正文 | 标题独立计算 | 100；正文评价范围比例 0.50 |
| 无 chip，正确静默 | 12 | null |
| 全部 chip 均待执行，无预生成正文 | 标题独立计算 | null，不视为满分或零分 |
| per_card 两条 G 分别为 4/3/3 和 2/2/2 | 标题不受影响 | Greeting=(0.85+0.50)/2=0.68（展示舍入），G 均值为 3.00/2.50/2.50 |
| （feed）单条 FEED_CARD，D/A/S 全满分，C 评合并内容全满分 | 100 | 100 |
| （feed）FEED_CARD 的 summary 与 detailContent 均空 | 标题独立 | missing→0；补采覆盖率统计暴露管线缺口 |
| （feed）chips 卡+FEED_CARD 各一，FEED 正文满分 | 标题独立 | content_score=100；可评率 0.5 |
| （feed）X1=X2=X3=4（extraInfo 完整自洽有增量） | 标题不受影响 | context_score=1.00；X 全 null 时为 null |

这些例子用于校验计算规则，不是实测模型成绩。单条标题门控但整组 S 满分的例子仅用于校验门控作用域，并不表示错误推荐理应获得满分整组评分。

## 10. 接入与回归验证建议

1. **接口迁移。** 模型输出原始 D/A/S/G/C/X 维度及理由；平台移除旧 A4 条件和 D1 门控，采用本版本计算函数，保持 rank 与实际条目（chips 与 FEED_CARD）一一对应；将正文分、上下文质量分及适用统计写入独立字段。
2. **隔离性验证。** 固定 input 和 displayText，只修改 content，标题 D/A/S 及 Greeting 的评分依据不应变化；固定任务目标和正文实质内容，仅改变标题表达，C 分不应因标题措辞好坏机械变化。若标题改变实际交付目标，C2 的兑现程度可以变化。
3. **证据与深度验证。** 构造同一结论的有/无来源版本、浅层复述/多跳决策版本、结构清晰/冗长混乱版本，确保相应 C 维度的排序正确，其他维度不被无关因素显著扰动。
4. **边界与稳定性验证。** 覆盖无推荐、正文缺失、待执行、纯非文字成果、标题门控、多 chip 卡片、两种 Greeting 范围；固定样本重复评测，统计维度一致性、人工标注差异和分数分布。
5. **验证标题与正文深度一致性。** 在有适用正文的条目上观察有效高阶分与 C2 的联合分布，抽查高阶高而深度低的样本，按任务复杂度区分合理例外与未兑现承诺。该观察只做诊断，不改变得分。
6. **版本对照。** v10/v11 在同一批样本上双跑，记录维度变化的结构性影响；再建立 v11 基线。权重调整需通过固定评测集及人工偏好校准，不把初始 35/45/20 视为已经验证的最优比例。
7. **（feed）数据管线。** 在 feed 生成后、HTML 上传前补采 `feedInfo.detailContent`，统计补采覆盖率；缺采样本按 summary 评并在 `status_reason` 标注。
8. **（feed）X 的独立性验证。** 注入上下文矛盾样本，验证 X1/X2 下降而输出维度不联动变化；注入空 `extraInfo`，验证“空串正常评分、字段缺失记 null”两条口径各自归位。

## 11. 本次设计决策及待确认事项

- 保留 v11 全部维度锚点、权重（D/S/A/C/G）、门控作用域与输出协议字段名；本版为 v11 最小补充：FEED_CARD 条目接入（同权重同门控）、`extraInfo` 字段与 X1—X3 独立块、FEED 正文协议（summary+detailContent 合并评）。
- `feedInfo.detailContent` 由管线生成侧补采；未补采仅按 summary 评并标注，补采覆盖率单独统计。合并评 C 的双计取舍（summary 即正文第一句）为有意保留，看板解读需知悉。
- `extraInfo` 空字符串视为“存在但未建设”正常评分（X1 低分为数据建设进度信号），区别于字段缺失（X 全 null）。
- X1—X3 等权为初始判断，需固定评测集校准；X 不门控、不并入任何总分。
- 待与 Prompt 同步两句话：①Prompt §7.1 补 `detailContent` 来源定义（本设计 4.6 已定契约）；②Prompt §8 per_card 覆盖扩展为“含 chip 或为 FEED_CARD”（本设计 7.5 已定口径）。
- 沿用 v11 待确认：C 权重 35/45/20 无样本回归；不提供运行时外部事实核验、真实点击率、用户满意度、图像审美评测（缩略图仅记录存在性）。
