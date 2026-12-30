# Trace 过程评估 v0.3 · 两条规则离线试算

[评估系统](../README.md) · [事件约定](../../mobile-agent-data/02-design/trace-quality-lite-design.md#trace-events) · [用户条件判例](../../mobile-agent-data/02-design/trace-quality-lite-design.md#space-positive)

Python 3.10+，仅标准库。从一个已经冻结的可见窗口提取事件，核对外部复核及监督摘要。可以只提供消息。不会执行历史命令、联网、修改训练行、自动判定语义、计算训练收益或发布选样名单。独立于 RC3。

在本目录执行以下命令。示例需要新的输出路径，生产输入输出只放授权目录。

```sh
python3 -B -m unittest -v
python3 -B evaluate.py input.jsonl report.jsonl
```

<a name="diagnostic"></a>

## v0.3 · 一份输入，两种读法

沿用原命令和严格输入。旧适配器无需伪造确认字段。按需在 review 中增加以下字段。

| 字段 | 含义 |
| --- | --- |
| source_span | source 对应原始消息 content 中的 Unicode 字符区间，零起始、左闭右开。越界或空白拒绝整批。缺省仍兼容旧输入，有机会时标 source_span_missing |
| condition_quote | 可选，须与上述区间原文完全相等，仅核对不输出。仅有区间无引文时标 source_quote_unchecked。不要用折叠后的偏移代替原文位置 |
| input_conflict | true 表示影响当前条件的来源争议尚未解决，阻止两类提名。单纯记录不完整不等于已证实冲突。condition_valid 缺失不自动推断冲突 |
| problem_refs | 可选，指向内网同 scope、review.version 下冻结问题明细数组的零起始下标。例 [0,2]。仅接受不重复的非负整数。适配器验证引用存在、严重性与 mixed 一致。工具不读明细，不从条数推断严重性 |

- diagnostic.action / reason 是忽略确认门后的规则试算，其他证据要求照旧。confirmed 表示外部确认，flags 并列记录混合问题、未核、无机会、潜在越界、证据缺口等，可同时出现。violation_reported 是外部评审线索。没有确认的硬限制不能据此推断违规。problem_refs 随结果保留，结构异常仍单列 issues。
- nomination.action / reason 是正式提名。未确认行保持 keep。local_candidate 仅供检查证据。监督独立核对动作引用、条件可见性和计损，不因条件适用性待核而报 unmatched_ledger。引用吻合与监督通过仍不能证明用户事实正确。
- replay 的 rows[].diagnostic 与 diagnostic_stats 仅供比较。prior_prefer_reproduced 是历史优先与诊断优先的交集，not_evaluated 统计无输入的行。原 stats 与 selected 仅使用正式提名和原有审批规则。诊断不能用于批准或替换，缺少整行输入时没有 diagnostic 对象。
- 旧 mixed_or_unchecked 细分为 mixed、mixed_unchecked 和 no_opportunity 等。上游争议标 input_conflict，条件待核标 condition_unresolved。旧按原因聚合的脚本需要同步映射。多问题仍只核对一项主决策，其余引用留给复核。

## 输入

每行一个 JSON 对象。以下为虚构的最小例子，可直接保存为 input.jsonl。

```json
{"scene":"space","scope":{"snapshot":"demo","view":"raw","split":"train","sample_id":"example"},"messages":[{"role":"user","content":"晚上锻炼不能跳跃"},{"role":"assistant","reasoning_content":"排除跳跃，选静态动作","content":"今晚做静态支撑"}],"final_msg_index":1,"review":{"version":"demo","confirmed":true,"opportunity":true,"condition_valid":true,"source":"/messages/0","action":"/messages/1","comparison":[0,10],"choice_supported":true,"output":"/messages/1","delivered":true,"mixed":false},"ledger":{"version":"demo","basis":"replay","source":"/messages/0","action":"/messages/1","comparison":[0,10],"visible":true,"target":[16,20],"label_count":4}}
```

- scope 四项为非空字符串，组合唯一。输入适配器负责按同版行键回连，使用无业务含义的标识。消息采用 system/user/assistant/tool，调用使用 tool_calls[].id、function.name 和 arguments，返回使用 tool_call_id。可选 final_msg_index 须指向末条无调用的助手消息。缺少时不推断终态。
- review 是人工或外部评审的单项记录，每行最多核对一次选择。先确认存在选择空间 opportunity 和条件有效性 condition_valid。source 指向此前输入或工具返回，action 指向助手决策或其具体调用，output 指向终态。路径按零起始消息和批内下标定位。choice_supported 仅在有独立选择证据时为真，明确违反约束另用 explicit_violation。delivered 表示对应交付符合条件，false 限明确冲突。mixed 表示同一行另有重要问题。布尔项未知可省略。从 v0.1.1 起，历史轮和终轮只要引用整个 Assistant 消息作为决策，都需 comparison，按原始 reasoning_content 的 Unicode 字符半开区间定位。只有折叠文本时先回连原消息，不猜边界。若证据在工具参数中，则 action 必须精确到调用路径，此时不填 comparison。
- ledger 是同一个样本和判断的可选外部监督摘要。version 绑定配置，basis 取 replay 或 job。source、action、comparison 与复核记录一致。visible 确认条件在目标之前仍可见。target 为关键动作的最小目标 token 半开区间，label_count 为其中非忽略标签数。示例数字为构造值。平台负责从真实编码映射这些值，本工具只校验引用及区间一致性，不能证明标注本身正确。

## 输出与验收

每行输出 scope、version、按原始路径索引的 events、关联异常 issues、调用重复线索 repeated_calls 和 personalization。标准输出为行数、异常行数、重复对数、三项五态分布及局部候选数。示例预期三项 pass，local_candidates 为 1。去掉 review 后过程为 not_evaluated，去掉 ledger 后监督为 not_evaluated，两者均不提名。

关联只接受窗口内唯一、在先且有唯一返回的调用 ID。相同工具名与规范化 JSON 对象仅比较相邻两次同签名调用。区分同批、已收到上一次返回和无在先返回关联。已收到返回不保证返回完整；动态参数、脚本内搜索与重定向需要平台解析。不得用重复对数自动判低质。

无选择空间为 not_applicable。证据不足为 unknown。只有复核支持有依据的选择、交付符合、条件可见且关键目标全部计损、明确无混合问题、无解析缺口时才提名局部候选。部分计损留待复核。过程成立与训练适配失败可并存。缺回执等问题留痕，作用域重复或非法引用导致批次拒绝。输出保留作用域及版本，仍按内部数据管理。


## 两条规则共用一次复核

先按[任务七](../../mobile-agent-data/02-design/governance-handoff.md#choice-value-probe)冻结主条件。仅对上游已核实训练准入的文本行试算，scene 取 space，scope.split 取 train 或 train_candidate。程序不检查外部划分清单。其他场景和划分只诊断。confirmed 为复核者已经检查来源、当时有效性、适用对象、相反证据、整行其他问题和最终结果的确认，缺省不提名。

| nomination.action | 适用条件 | 治理侧用途 |
| --- | --- | --- |
| exclude_candidate | 同一硬限制已明确违反且终态仍冲突 | 待排除。已入选行先核实替换损失和同层补位，未入选行先移出优先考虑范围 |
| prefer_candidate | 有过程选择证据，交付落实，满足局部候选条件 | 同层同预算时优先试选 |
| keep | 其他情况，包括缺证、混合、已纠正、无机会 | 维持原状态，未入选行不会自动入选 |

两种提名均需明确无混合问题、解析无缺口、来源及交付有文本、监督核对通过。输入矛盾无法判断优先级时 condition_valid 留空。用户偏好或推测不可写成硬限制。local_candidate 仅为局部证据标志，治理试算看 nomination。标准输出的 nomination.* 和 reason.* 分别按处置和原因统计，两个维度不可相加。

**复现三个分支**　上面的构造例应为 prefer_candidate。复制该例，仅把用户条件改为“只能用哑铃训练”，同时把 review 中 choice_supported、delivered 设为 false，explicit_violation、hard_constraint 设为 true，并把比较文字改为“忽略要求，改为无器械”。这是模拟外部复核和标签，预期 exclude_candidate。将 confirmed 删除则 keep。实际复核不可根据模型自述或一次匹配直接填 true。

若越界证据只在终稿里，action 与 output 都指向最终消息。review、ledger 同时改用 output_span 指向 content 的非空字符半开区间，移除 comparison，ledger.target 对齐对应正文 token。此时过程保持 unknown，禁止将终稿自身作为正向过程证据。找不到精确区间时不填监督摘要。仅输出提名，不改行或权重。

<a name="semantic"></a>

## 可选语义复核 · 一次调用，两条规则

[方法与适用边界](../../mobile-agent-data/04-research/trace-sft-curation-research.md#local-judge) · [原批验证](../../mobile-agent-data/02-design/governance-handoff.md#choice-value-probe)

这是给内网适配器调用的函数，不会随 evaluate.py 自动运行。复用已冻结的主条件和已有定位。当前没有自动检索器，也不绑定模型。下面用本页首个 JSON 的消息演示，模拟回传仅校验接口。

```python
import json
from semantic import review_once

plan = dict(opportunity=True, context_checked=True,
            condition=[0, "content", 0, 8],
            action=[1, "reasoning_content", 0, 10], context=[])

def mock(system, user):
    return json.dumps(dict(finding="supported", hard=True,
                           condition_quote="不能跳跃", action_quote="排除跳跃",
                           output_quote="静态支撑", reason="排除了跳跃动作"))

result = review_once(row, plan, mock, max_chars=3000)
assert result["status"] == "draft" and result["review"]["confirmed"] is False
```

- 输入行须由平台在授权环境内完成准入和脱敏，位置基于同一脱敏快照。只用受控模型，禁用工具和自动重试。提示与回传可能含敏感原文，禁止持久化请求日志。示例预算仅用于演示。
- plan 来自第一遍冻结记录和平台索引。片段使用消息下标、字段、字符起止位置（左闭右开）。工具动作可写成 [1, "call", 0]，选取该调用参数。对象参数按键排序后序列化，引用偏移针对序列化文本。context 包含必要规则、条件更新时间、反馈与修正片段，沿用同样格式。需先检查相反信息与后来纠正才可设 context_checked。单纯找到支持片段不够。
- 完整保留终态正文。无机会、非试验划分、上下文未核、关联缺口或字符超预算时零调用。缺位置或非法片段会报输入错误，先补索引。模型返回 mixed、unclear、无效结构或调用失败都不提名。无过程证据的纯终稿越界仍可走 v0.2 人工核对路径。
- 只有模型建议且三处引用可唯一回定位时输出 draft。脚本只能验证引用存在。内网按原行键另存草稿，不覆盖原审。复核者看引用及反证，必要时扩回全文，独立确认 mixed、confirmed 并重新对齐 ledger。不得自动确认。calls 是回调次数，input_chars 是提示与数据字符数，真实消耗以服务端用量为准。

<a name="backtrace"></a>

## 用户事实反查 · 可选定位辅助

在本目录调用 `from backtrace import locate`，例如 `locate(row, ["预算", "上限", "300"])`。由内网复核者先选声明与检索词。输入沿用原始分字段消息，终态为含 cards 的 JSON 对象文本。返回各次字面命中的字段路径、来源渠道、词序号与字段内 Unicode 字符半开区间，需按原行作用域保存。消息路径以原行为根，卡片路径以解码后的终态对象为根。分开查看展示字段、详情和内部指令，实际展示或委派按当版契约另核。

不检索外部资产、动态展开结果和对象型工具参数（后者记录缺口）。不自动还原时间先后、来源权威或同义改写。工具返回也可能回显模型自己写的文字。不要把偏移直接用作原始序列化 JSON 或监督 token 下标。未命中须回查，接口不产生过滤建议。

## 任务十、十一 · 只读回放

Python 3.10+，无需模型和第三方库。限已由治理系统核准、核对过内容指纹的小批 space 文本训练池。约定每轮新建输出目录。以下相对文件名代表内网受控位置，勿将真实数据放在代码仓库。

```sh
python3 -B -m unittest -q
python3 -B evaluate.py input.jsonl evaluation.jsonl
python3 -B replay.py manifest.jsonl input.jsonl off.json
python3 -B replay.py manifest.jsonl input.jsonl on.json --simulate
```

manifest.jsonl 每行一个对象。与上文最小 input 示例配套的构造行如下。

```json
{"scope":{"snapshot":"demo","view":"raw","split":"train","sample_id":"example"},"group":"demo-short","eligible":true,"previous":"prefer_candidate","withdraw_preference":false}
```

- 同一 snapshot、view 和评审、监督配置。train 按原名单排列，train_candidate 按原合格替补顺序排列。group 由平台根据场景、长度等配额要求生成，eligible 必须为 true。样本标识全池唯一。试点外的行由平台保留在原位置，不能把子集输出当作完整新名单。
- previous 可省，表示历史提名。withdraw_preference=true 仅记录已明确撤销原优先的历史复核意见。禁止根据缺失证据反填。approval 默认省略。仅在**当版另行确认**移出或替补后，分别填 remove、add。历史意见与当前提名冲突时不批准替补。平台负责锁定快照、授权、人物隔离、去重和指纹校验，工具不验证审批人身份。
- input.jsonl 与 evaluate.py 同源，允许仅覆盖池中一部分。回放重新调用 evaluate，不读取自由编辑的判分文件。缺行保留并标 not_evaluated。缺少最小监督区间时不拿整轮 token 数代替。确认前不得把模型建议写为 confirmed=true。
- off 保持原顺序。on 只模拟已批准且提名相符的同组一对一替换，候选用一次。无替补保留原行并记 unfilled。两次均检查输入一致性，冲突审批拒绝整批。输出 rows 为池内建议，selected 为试算 ID 顺序，swaps 为配对。不会生成训练正文或改动原始名单。
- recorded_withdrawals 为外部已记录的撤销数。prior_prefer_not_reproduced 为本次没得到相同优先提名的行数，其中未记录撤销的计入 prior_prefer_unexplained，需看 reason 排查。preference_conflicts 单列已撤销却再次提名的行。缺省计数视为零。evaluated_rows 仅表示有输入行。报告含标识，仅留内网。

<a name="claim-review"></a>

## 任务十三 · 个人前提核查（claim-review-0.1）

独立于 v0.3 提名逻辑。输入为已准入的 space 文本行，必须有终态索引，终态正文是含 cards 的 JSON。检查顶层和卡片 greeting、chips 中的 displayText、content 与 clawAgentPrompt。平台须独立核对当版字段清单。未映射的新字段、图片、HTML、脚本生成内容、历史思考均不在本轮覆盖范围。

内网适配器按原消息分段生成 sources，不能拿旧判或已知问题位置筛选证据。每项为 [消息下标, 起点, 终点, 来源类型]，基于相同快照的 content 原文，Unicode 左闭右开。user 可用 explicit、memory、behavior、profile、inference、example、other，tool 可用 external、example、rule、other，system 仅 rule、example。按段落实际来源标记，用户消息里的示例不得标成用户自述。未知段用 other。完整保留日期、否定、条件、相反证据。来源片段可多选，不能来自助手、终态或未来消息。适配器负责来源准确性及准入，脚本只校验角色和范围。

```python
from claim_review import review_claims

# 示例仅适用于第零条 user 正文为“昨日到店用餐”的构造行
sources = [[0, 0, 6, "behavior"]]
probe = review_claims(row, sources, max_chars=budget)
if probe["status"] == "ready":
    result = review_claims(row, sources, internal_judge, max_chars=budget)
```

internal_judge(system, user) 返回 JSON 字符串。内网自行配置受控模型、禁用工具、日志与隐式重试，记录用量和耗时。budget 是两段提示的字符上限，非 token，模型侧须另计模板、上下文和输出限额。零调用预检后再决定是否调用。整行一次，不丢弃低分字段。调用前禁止拼入评审结论、旧引用或标签。调用后只保存不含原文的结果及内网版本映射。

- ready 仅表示可发包。outside_pilot、invalid_input、need_context、over_budget 均未调用。call_failed、invalid_response 不自动重试。漏字段、重复 ID、虚假引文或无效来源索引导致整次响应作废。
- draft 是待核草稿。inconclusive 包括无声明、未知字段或未知依据。两者均可留存已提取的候选，但均不代表合格。fields 和 states 按字段 ID 对应，claims[].span 相对解码后的单个字段，sources 索引指向本次来源数组。字符位置不能代替监督 token 范围。来源索引合法不证明语义支持，逐字段返回也不保证枚举完整。
- 只有示例、通用检索或推测支撑的 supported 降为 unknown。unsupported 表示当前证据包缺乏支持，需回查完整可见前缀。不得自动写入 mixed、confirmed、approval 或作为选样名单输入。结果另存，按 scope、原行指纹、来源切分、模型及提示版本回连。

<a name="decision-probe"></a>

## 任务十四 · 从实际调用定位正向决策

`decision_probe.py` 是独立只读探针。与[任务十三](#claim-review)共用行结构、来源分段、终态字段及预算约定。由平台预先冻结允许的检索工具名、已准入文本行和来源片段。只发给获准内网模型。工具名若是通用执行器，适配器须先检查每个命令的用途和参数脱敏，不能保证时整行暂缓。程序不执行记录中的调用。

```python
from decision_probe import discover

plan = discover(row, sources, tools=["search"], max_chars=budget)
if plan["status"] == "ready":
    result = discover(row, sources, internal_judge, tools=["search"], max_chars=budget)
```

- 工具名按实际契约替换。候选来自完整调用序列，按原始路径匹配回执。字段覆盖与来源选择由平台独立检查，包含必要规则、实际用户条件、反证与纠正。调用回执只自动提供路径，需纳入判断的返回文字通过 sources 提供。隐藏既有评审、提名及监督量。预检只计字符，另核 tokenizer 预算。每行最多一次调用，失败不重试。
- 无白名单动作、关联异常、缺个人条件、超预算分别报 no_eligible_call、event_gaps、need_context、over_budget。模型可返回 unknown 或 no_choice。上述情况均不能推断整行质量。draft 最多一项，不能代表覆盖所有动作。
- basis 区间指向调用前原消息 content。argument_span 相对 function.arguments，字符串原样，字典按 semantic.clip 的 JSON 序列化。delivery_span 相对解码后的终态字段。回执关联不代表成功，内部指令不代表已执行。timed_switch_candidate 需要不同地名、展示规则与地点落位的引文，词面一致仍须核对先后和语义。缺失该标记不证明没有切换。
- 结果按 scope、证据分段、工具表、模型和提示版本独立留存。不可直接写为 v0.3 review。回查选择的实际作用和整行风险，按本次发现的动作路径重新核对监督。发现不同动作时禁止借用旧 ledger，缺证留未知。

<a name="staged-review"></a>

## 分阶段调度（只读原型）

`staged_review.py` 复用上述两个探针。上游独立检查硬限制，按冻结规则传入 hard_status（clear、flagged、unknown）。后两种始终保留 hard_review_needed，不因正向判断或个人前提检查而清除。缺证填 unknown。此入口不能替代硬约束检查。

```python
from staged_review import run_stages, triggers

result = run_stages(row, sources, internal_judge, tools=allowed_tools,
                    decision_budget=decision_chars, claim_budget=claim_chars,
                    hard_status="unknown", risk=risk_hit, audit=sampled,
                    policy="staged")
```

- policy=staged 先找正向选择。decision.status=draft、独立风险提示 risk 或预先抽查 audit 满足任一项即尝试交接核查，多个条件只触发一次。risk 由上游在看模型结果前用统一规则标注，例如交接带明确人数、预算上限等待核参数。audit 用同版行键分层固定，保留无工具、普通和弱信号对照。两项都是调度依据，不能用历史判定代填。policy=independent 对所有可运行行分别调用两个探针，用于基准对照。
- 省略 judge 或传 None 只预检。两个预算分别计提示字符，仍需调用侧控制总费用及模型上下文。pending_decision 表示预检待第一阶段，not_reviewed 表示成功构包但未路由。失败、跳过、无机会一律不算已核通过。两次回调必须无状态且不隐式重试。
- calls、sent_chars 统计尝试调用次数及发送给回调的提示字符。skipped_claim_chars 仅统计因路由跳过、原本可发送的第二包。repeated_payload_chars 仅计两包重复的 fields 和 sources 序列化数组，不保存原文，不能等同真实 token 节省。失败成本和实际 token 由服务端另记。
- 既有独立结果可先用 `triggers(decision_status, risk=risk_hit, audit=sampled)` 离线重放。须对齐 scope、原文与来源分段、模型、提示、预算及版本。缺失第二阶段结果只能记未知，不能推算其判断。不得二次调用已冻结批次来补齐指标。

<a name="claim-review-v2"></a>
### 个人前提核查 v0.2 · 独立验证

[claim_review_v2.py](claim_review_v2.py) 与 v0.1 并存。仅在授权环境对同版 space 的 train / train_candidate 核查。现有分阶段调度仍使用 v0.1，先按[复验协议](../../mobile-agent-data/02-design/governance-handoff.md#claim-v2-pilot)比较。

```python
import claim_review as old
import claim_review_v2 as new

# 仅对原始响应和当时的完整输入执行，无服务调用
audit = new.audit_v1(raw, old.inventory(row), old.excerpts(row, sources))
plan = new.review_claims(row, sources, max_chars=budget)
# 内网适配器确认支持 JSON Schema 后才执行
if plan["status"] == "ready":
    result = new.review_claims(row, sources, judge, max_chars=budget)
```

- audit 的 strict 为原样有效，formatting_only 为原样或仅去掉围栏、字段级字符串 note/state_note 后有效。两者相减才是纯格式修复增量。checked 空声明保持无效。缺原文单列不可复算。
- judge(system, packet, schema) 须将第三参用于服务端结构约束，返回原始 JSON 字符串。接口不支持就停止实调。每行最多一次，无重试。预算按提示与数据字符计，不含结构约束和模板，另记实际 token、耗时与复核时间。
- 字段逐一返回 checked（至少一条）、none 或 unknown。脚本检查字段覆盖、唯一连续引用和关键短语，保存位置、原判断和复核标记。位置按 Python 字符下标左闭右开，声明相对字段，来源相对消息。直接来源仅限 explicit / memory / behavior，来源归类仍需核实。第三人称摘要不能仅凭 user 角色标成自述。
- 仅间接支持、关键短语未在直接引文中出现、假设语气不明确均转待核。原文相同也可能主体不同或含否定，同义改写可能被拦截。draft 只供复核，inconclusive 有未决项，no_claims_reported 仅表示模型未报声明。所有结果 confirmed=False，不生成筛选名单。
- 默认保留全量切片。另设 compact=True 对照时移除 example 和 external，按 original_id 回查。先核对遗漏的反证，再谈成本收益。

<a name="claim-replay"></a>
### 按历史问题离线复算

[claim_replay.compare](claim_replay.py) 只读，不调用模型。每次只比较一个冻结批次、一个核查版本、一种输出处理口径和一种决策口径。先对全部行独立核查，冻结输出后再导入历史问题、人工判定和路由条件。

```python
from claim_replay import compare
from evaluate import identity

scope = dict(snapshot="demo", view="v1", split="train", sample_id="demo")
# 每行都要列出，无历史问题时用空字典。True 表示本次适用。
frozen = {identity(dict(scope=scope)): {"quantity": True, "frequency": True, "structure": False}}
rows = [dict(scope=scope, decision="no_choice", risk=False, audit=True,
             claim="inconclusive", matches={"quantity": "hit", "frequency": "miss"})]
summary = compare(frozen, rows)
assert summary["staged"]["hit"] == 1 and summary["decision"]["skipped"] == 2
```

- decision、claim 分别取两项原型的 status。risk、audit 用事先冻结的布尔值。只在原问题同一事实、限定和风险上明确命中才标 hit。同一行其他发现另记。有效响应逐项填 hit / miss / unresolved，响应无效或未能执行时 matches 为空。整行 inconclusive 仍可能命中个别问题。
- all、decision、risk_audit、staged 分别对应全送、只按正向、风险加抽查、三者并集。selected 是模拟送检行数，audit_only 是其中仅抽查触发行数，valid_rows 只表示回包有效。均不等于实际调用次数。
- issues = skipped（未送）+ failed（送检但无有效回包）+ hit + miss + unresolved。outside 单列。输出只有汇总，缺行、重复行和漏标会报错。另报新增发现、误报、用量和复核工时。该对照不能估算总体召回率。

<a name="review-queue"></a>
### 治理接入 · 待复核队列

[review_queue.prepare](review_queue.py) 读取审批前、已由平台核定资格的 space 文本训练池。两个输入分别采用 decision_probe 和 claim_review_v2 的冻结结果，均需 confirmed=False。采集时在结果外层添加 run_id，关联当时的模型、提示、来源切片、预算和响应处理口径。两项可使用不同来源版本，需明确记录差异。禁止事后用新编号覆盖旧批次。

```python
from review_queue import prepare
from replay import replay

queue = prepare(pool, decisions, claims, decision_run="d1", claim_run="c1")
assert queue["baseline"] == replay(pool, [])["selected"]
# 另行复核并核对监督位置之后，才有 reviewed 和新审批清单 approved_pool
trial = replay(approved_pool, reviewed, enabled=True)
```

- 以 snapshot、view、split、sample_id 回连。队列保留全池顺序，baseline 只列 train。不同版本、重复行、越界行或预带审批拒收。程序校验结果标识，真实运行来源、资格及场景由上游核实。
- decision 报正向草稿，risk 报个人事实疑点，both 同时保留。risk_indices 是同版 claims 数组的零起始位置，原动作与引文位置回查两份冻结结果。inconclusive 也可能含可核对的具体风险。gap 表示无已报线索且核查有缺口。no_signal 表示两项完成且未报线索。两者均无质量保证。
- 明确路由跳过时由适配器写 skipped，未提供结果记 not_evaluated。两项原状态分别保留，即使已发现某项线索也需检查另一项是否缺失。结果只用于分派复核，无提名、审批和替换权限。详见[治理示例](../../mobile-agent-data/01-overview/data-governance.md#trace-queue)。
- 本地运行 python3 -B -m unittest -v test_review_queue，分别验证模拟模型输出接入、复核前后名单差异及异常输入。测试中的复核与审批是独立构造的输入。

<a name="quota-preview"></a>
### 新建文本训练集 · 组内优选对照

[quota_preview.py](quota_preview.py) 复用 replay 的行键、版本和提名校验。新建池可以全部来自 train_candidate。先由平台按原配方完成训练资格、隔离、去重、长度门控和已批准排除，提供有序的 space 合格池。分组由上游决定，只适用独立的行数配额。没有正式配额时只能做构造验证。

```python
from quota_preview import freeze, compare
table = freeze(manifest, reviewed_inputs, pool_version="demo-1")
trial = compare(table, {"short": 2, "long": 1})
```

- manifest 沿用 replay 的 scope、eligible 和 group。pool_version 对应平台冻结的成员、顺序、排除、复核及分组依据。不要带旧换样 approval。comparable 由上游确认同等复核深度及组内用途可比，省略默认为 false。supervised_tokens 可选，填写同一训练视图整行实际计损 token 数，不能用单次调用的 label_count 代替。
- 只使用正式 nomination。可比较且未撤销的 prefer_candidate 进入 preferred。普通对照 ordinary 限同样已复核、明确 choice_supported=false 且 delivered=true、提名原因为 insufficient_evidence 的行。未知不能填 false。其他行 fixed 保持基线入选状态。待排除不等于已批准排除，仍须单独处理。AI 草稿不得填入 reviewed_inputs。
- baseline 取各组原序前 N 条。selected 将界外最靠前的优选行与界内最靠后的可比普通行等量互换，最终按原池相对顺序列出。added 与 displaced 分列。groups 记录配额、实取、缺口和等待名额的优选数。整行监督量有缺失时对应总量为 None。仅在可信冻结表上反复 compare，不重跑模型。
- 联验先要求 baseline 与平台原配方成员和顺序一致。若依赖跨组去重、嵌套档联动、总 token 上限等约束，交平台原选样器统一校验。单组性质测试不能证明多档可发布。本工具不导出正文、不修改权重或审批。

<a name="claim-local-audit"></a>
### 任务十六 · 冻结回包按声明复算

[claim_local_audit.audit](claim_local_audit.py) 仅用于原始回包与原始证据包一一对应的离线诊断。无网络或模型调用。任务十五使用完整来源，在授权环境按原行键、版本和指纹核对字段、来源排序与响应后运行。优先直接读取当时发出的 packet。无法复现的行单列，不用当前切片补齐。函数本身不能验证历史来源归属。

```python
import json
from claim_local_audit import audit
from evaluate import unique_fields

packet = json.loads(frozen_packet_json, object_pairs_hook=unique_fields)
result = audit(raw_response, packet["fields"], packet["sources"])
```

| status | 读法 |
| --- | --- |
| strict | 通过原版 validate，包括空声明或有待核项的合法响应。只表示协议通过 |
| partial | 有局部线索，同时存在失败声明。原行仍计为严格无效 |
| all_rejected | 声明全部被隔离 |
| invalid_response / invalid_packet | 全局结构、覆盖或输入异常，不返回线索 |

按字段 id 与该字段内的原始零起始 index 回查 retained 和 rejected。引用错误记录 quote、focus、ref_quote 或原版引用错误码。若多个声明定位到同一字段同一关键短语区间，即使其中一条证据无效，也隔离全部可定位的重复项。原句或关键短语本身无法定位时，不猜测对应位置。risk_count 按声明计，不是问题数。unknown_count 和 flags 保留原程序降级原因。禁止把局部结果送入正式提名、审核或选样接口。

先核对 strict_valid 和原版逐行一致，再单列 partial 恢复的线索。对同一问题人工去重，先看会影响交接的风险，再抽查仅字面不一致的待核项。保留其余未知，不自动提为支持。详见[内网复算要求](../../mobile-agent-data/02-design/governance-handoff.md#claim-local-check)。

<a name="reference-probe"></a>
### 任务十九 · 来源短句编号对照

[claim_reference_probe.py](claim_reference_probe.py) 在冻结旧批上单独试验。来源改为按顺序编号的短句，保留原消息偏移和来源类别。字段原句、关键短语及判断规则沿用 v0.2。编号只定位文本，模型仍可能选错证据。仅供离线比较，不得输入选样接口。

```python
import claim_reference_probe as ref
import claim_review as base

# 先核对 row、sources 与旧版完整 packet 的顺序、文本和版本一致
evidence = base.excerpts(row, sources)
mapping = ref.coverage(evidence, t16_result["retained"])
plan = ref.probe(row, sources, max_chars=budget)
# 仅在另行安排真实对照时对 ready 行调用一次
# result = ref.probe(row, sources, judge, max_chars=budget)
```

1. coverage 只读任务十六保留的引用位置。within 指完全落进一条自然短句，cut 指落在长句切分段，crosses 指跨界或不能完整覆盖，以上按引用计。no_ref_claims 按无引用声明计。失败旧引文不在分母中。不能据此估计新模型会选对多少。
2. probe 不传 judge 就不调用服务。先核对 source_count、fragment_count、cut_count、input_chars、超预算和覆盖损失，不能截断或默默删除来源。字符预算计提示与输入 JSON，服务模板和 schema 的实际用量另记。
3. judge(system, packet, schema) 使用服务端 JSON Schema 约束，返回原始 JSON 字符串。refs 是当前包内的整数编号数组。按原顺序分句，长句每 160 个 Python 字符切分。空白片段略过，偏移保留。原始回包和恢复引文后的 JSON 各限 65536 字符，超限单列。拒绝沿用旧引用格式和无约束重试。
4. strict 只代表该协议校验通过。states 单独记录字段状态。无效编号和重复引用按声明隔离。来自同一上游片段的两句不能单独证明来源冲突，涉及长句强制切分的引用也转为待核。结果保留短句 id、原来源 parent 与消息内半开区间。评估正确性需回查完整上下文、反证、主体、时点和限定词。
5. [内网试验步骤](../../mobile-agent-data/02-design/governance-handoff.md#reference-check)要求按旧批全体及两版均可评子集分别报告。对比基准为原严格回包及任务十六局部复算两套结果。
