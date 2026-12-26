# V12 RC2 · 离线送评准备与结果核对

[项目架构](../README.md#architecture) · [评测口径](../../mobile-agent-data/02-design/v12/V12-public.md) · [平台核对](../../mobile-agent-data/03-statistics/feed-evidence-prompt.md#convert-task)

本工具保持已评审的 RC2 规范、主提示和计分代码不变。转换时不访问链接、不执行 HTML 脚本、不调用模型。评测侧仍按原方式调用 Agent。把真实材料留在授权环境，以下例子全部虚构。

## 先跑一次

在本目录用 Python 3.10+ 和 lxml 运行。已有依赖时可跳过安装。在全新输出目录中运行，避免覆盖过去结果。

```bash
python3 -m pip install -r requirements.txt
python3 -B page_text.py --check
export PRIVATE=../../../work/private
python3 -B prepare.py examples/tasks.jsonl --assets examples/assets.jsonl --out "$PRIVATE/demo-01"
python3 -B -m unittest -v
```

先检查实际安装的 lxml 和 libxml2 能否严格读取 HTML5。若出现 `parser_unsupported_html5`，换用通过自检的解释器或构建，重新跑示例。单看 lxml 版本不足以确认兼容性。

预期两条任务均可组装。一条的第 2 张卡是 FEED，展开后对应排名 3，正文有表头、单位、三行数据、理由和来源。另一条只保留摘要。两条均未调用裁判。无私有规范时最后的计分集成测试自动跳过。

| 产物 | 去向 |
| --- | --- |
| `requests.jsonl` | 每行仅有 input 和 output。每次取一行，配合已冻结的第一部分主提示。不要把整个文件、原始 HTML 或核查结论交给裁判 |
| `ledger.jsonl` | 评测侧保存，按 request_line（从 1 起）取任务身份与请求摘要。含被拦截行、条目映射、各卡取文原因和版本。禁止拿任务文件行号直接对应请求文件 |
| `summary.json` | 成功完成转换后写入。没有该文件请勿消费半成品。检查 ready、blocked、未用资产、准备好的详情、仅摘要及两者空的数量与原因。仅统计可组装任务中的卡 |

## 数据侧只需对接两份输入

**任务表**　参照 [tasks.jsonl](examples/tasks.jsonl)。每行用 `run_id` 与 `task_id` 两个非空字符串标识一次生成的任务，组合键必须唯一，重复行全部拦截。两次模型运行用不同的 run_id。保留整组卡序，包括未下载页面的卡。任务表在处理期间只读，工具会扫描两遍检查重复键。

- 支持 UTF-8 JSONL、逗号分隔 CSV。优先用 `input` 和 `output`，也接受 `modelinput` 与 `modeloutput`。值可以是对象或其 JSON 字符串。可解包 modelinput.content 或顶层 content 中的结构化对象。
- input 需要带时区的 ISO 场景时间 timestamp。按 RC2 字段白名单保留记忆、对话、感知、主题、需求、历史推荐和 extraInfo。原始长提示、messages、裸文本及 parquet 需上游先映射。不会猜测用户事实。兼容字段有歧义时请先归一。数据提供方负责授权、字段完整性和脱敏，工具不代替隐私审查。
- output 需要 cards 数组和可证实的 greetingScope。同批次仅当展示协议统一且源字段缺失时可传 `--greeting-scope per_card` 或 `global`。不确定或冲突就单列。空数组合法，结构无法解析不算空数组。未识别的条目结构阻断整组。仅保留主评测字段，内部委派指令、核查材料及未核实的 detailContent 不进入请求。FEED 引用替换为不可用占位符，原始引用仅在核对时使用。
- 可选 `--max-chars N` 限制紧凑 JSON 字符数。超限时整组撤下此次补入的详情并标记 budget_fallback，仍超限则阻断该任务。字符数不能替代模型 token 预算，评测侧还要检查最终请求。

**下载索引**　参照 [assets.jsonl](examples/assets.jsonl)。以 JSONL 传入，和任务分开提供，不能从待测模型自报内容直接构造核实结论。不传索引可先统计按摘要可处理的范围。索引字段如下。

| 字段 | 来源 |
| --- | --- |
| run_id、task_id、card_index | 同一次输出及原 cards 数组从 0 开始的位置。每个键仅给一份已确定的最终版本，有多个候选时不猜 |
| ref_sha256 | 下载记录中原始最终引用的 UTF-8 SHA-256 小写十六进制。含签名时也要在脱敏前逐字匹配。不能只对任务字段自己求值当作下载证据 |
| sha256 | 归档快照的原始文件字节摘要。inline 使用原字段的 UTF-8 字节。与取用时内容复核，不证明页面在用户端可打开 |
| binding | 仅当已有记录能确定同次同卡、最终引用和版本一致时填 same。下载次序、标题近似或第几次工具调用都不够 |
| source、file | html 或 text 指向索引所在目录内的 UTF-8 相对路径。inline 使用终态已带的 detailContent。单个资产上限 8 MiB。不允许跨目录取文件 |
| text_status | complete 表示上游已确认可读证据完整，可来自已校验模板与自动检查。缺证或部分取文不补正文。不得给全批未知页面统一填 complete |
| visual | 已核实文字、分组、顺序与同版展示对应的受支持图表用 verified_widget。图与正文确实等价或装饰性时用 redundant。其余含图页面保留缺证状态 |

### 先取文核对，再按证据制备

```bash
python3 -B page_text.py examples/brief.html --review --out "$PRIVATE/preview-01.md"
```

`--review` 将候选文字写入新文件，标准输出只含版本、文件摘要、字符数、视觉核对项和未送评标记。核对项为空也不代表可送评。原 HTML 保留图片字节，预览用零基 figure 位置及 src 字符串摘要定位图片，不把图片或脚本放进正文。没有 figure 的图片位置为 null。不可直接把预览输出标成完整 text 绕过核对。

- 支持静态正文、简单表格、经审阅的挂载脚本内单一固定 HTML 字符串及已知图片查看器。按嵌套结构保留步骤、箭头、组名、印出的数值和来源。未知脚本、挂载不唯一、复杂表格等保留失败原因。脚本外壳变动后要重新审核，不能放行任意表达式。
- `widget` 要求核实图中信息。只有形状没有明确标注的关系记为 `visual_relation_unverified`，即便填 verified_widget 也不按完整详情送评。图片等记为 `visual_unverified`，仅当确认装饰性或证据等价才用 redundant。visual 适用于整页，混合页面不能只核对一处。
- `prepare.py` 只走严格提取。用原页及已核索引生成请求，保留合格正文，缺口按原规则回退。解析版本记录在 summary.json 的 extractor，输入及计分契约不变。

**整组对照。** 在同一私有目录保留 B 的完整索引，另存一份 A 的索引，只去掉目标卡那一行。确认任务、其他卡和预算均相同。分别对同一 tasks.jsonl 执行下面两条命令，目录名为示例。

```bash
python3 -B prepare.py "$PRIVATE/tasks.jsonl" --assets "$PRIVATE/assets-a.jsonl" --out "$PRIVATE/arm-a"
python3 -B prepare.py "$PRIVATE/tasks.jsonl" --assets "$PRIVATE/assets.jsonl" --out "$PRIVATE/arm-b"
```

按任务键查 ledger，再按 request_line 取出请求。B 中原卡应有完整详情，移除该字段后请求与 A 相同。A 的缺索引是对照操作，不能记作线上缺件。两组都只读到摘要、出现预算回退或任务拦截时，记录原因，不报告对照通过。实际试评时分开存放两组回传。

## 评测侧如何回传

判分时保留第一部分主提示、同一整组输入、模型配置与原始返回。无需修改主裁判的 JSON 输出。由评测 Agent 或外围程序另外写一份回传 JSONL，每次尝试一行，字段如下。

- `run_id`、`task_id` 对应 ledger，`attempt` 是从 1 开始的正整数。不同配置请分批。多次尝试保留首个通过校验的结果，重复编号不自动选择。
- `sent_sha256` 从最终实际判分请求中的 input/output 对象按 `prepare.digest(prepare.encode(payload))` 计算。保持原键序，使用 UTF-8、紧凑 JSON，不含末尾换行。只有确认按此副本送达才填。不能从准备记录复制摘要冒充送达。若平台会重排键或不可见，先保留未知，后续再对齐。
- `prompt_sha256` 对本次实际主提示正文统一 LF，去除首尾空白并追加一个换行后按 UTF-8 计算。仅接受冻结版本。单纯设定使用某版提示无法证明送达。
- `judge` 保存原始解析后的逐项 JSON 对象。无返回可省略，不得填模拟分。

在授权环境可直接使用已冻结内部合订本或相同的 score.py。脚本只在内存中执行与锁定的 SHA-256 完全一致的计分代码，拒绝其他版本。不读取参考分支，不运行其他代码块。没有可信原件仍可做数据转换。

```bash
export RC2_SPEC="$PRIVATE/v12-rc2/V12.md"
python3 -B -m unittest -v
python3 -B reconcile.py "$PRIVATE/run-01" "$PRIVATE/replies.jsonl" --spec "$RC2_SPEC" --out "$PRIVATE/report-01"
```

`results.jsonl` 按原任务顺序给出阻断、未计分或成功计分状态，保留原卡位置、尝试记录、选中判断及独立正文分。`report.json` 给出范围、失败原因、未对齐回传数。错误不补零，未取得业务交付异常证据时异常数保持 null。收件摘要来自可信执行侧，不验证模型是否实际利用了某段证据。相同项数下的语义错位仍需核对理由。回传应为结构有效的 JSONL，缺少任务键或尝试编号时整批报错。输入文件及全部原始响应另外只读保存。

当前未接模型服务、未自动判断页面可达性、未做线上试评。第一步只需核实当前批次能否生成两份表，不能提供的字段明确记为缺口。
