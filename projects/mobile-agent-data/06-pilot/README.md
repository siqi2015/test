# 最终输出试评 0.1 · 单人交付

[项目入口](../README.md) · [评测方法和长期方案](../02-design/output-evaluation-review.md)

**状态更新**　已确认平台存在 V11 配套脚本。[V12 评测规范](../02-design/output-evaluation-v12.md)沿用该脚本。本目录是此前的独立原型，仅供离线故障排查参考，无需作为 V12 部署或维护。当前交接见 V12 第 6 节。

### 第一步 · 在新数据上只检查结构

将本目录复制到内网。在仓库内运行时把输入、映射、原规范和结果放到已忽略的私有目录。以下在本目录执行，变量 PRIVATE 指向可写的私有工作区。每次选一个新输出目录。

```bash
export PRIVATE=../../../work/private
python3 quick_eval.py "$PRIVATE/new.jsonl" --out "$PRIVATE/scan-01"
```

一行一个 JSON 对象。支持顶层 cards、output 对象或其 JSON 字符串，也支持交付 messages 最后一条无工具调用的 assistant.content。脚本不从任意中间帧猜终态。若只有原始 parquet、其他嵌套格式或新版业务字段，先在平台导出一小份所需字段的 JSONL。不要把完整原始 trace 直接当裁判上下文。

先看 report.md 中的结构和未评分原因。summary.json 内的 card_branches 用于核对卡型和页面的实际组合。离线检查阶段评分数为零是预期结果。没有完整上下文、未确定引导语作用范围、缺少交付动作且正文为空等情况都会留下记录。

### 第二步 · 接入已存在的评分

同一行放原送评 input、原推荐 output 和对应的原始 judge 对象。先在平台按唯一任务键关联并核实版本，不能靠两个文件的行号拼接。可选 task_type 用于场景分组。input 必须是非空对象，保留原场景时间、原先可见的相关上下文和额外上下文的缺失语义。judge 需要是原始逐维评分和理由，汇总分无法还原。

```bash
export SPEC="$PRIVATE/baseline.md"
python3 quick_eval.py "$PRIVATE/replay.jsonl" --spec "$SPEC" --out "$PRIVATE/replay-01"
```

SPEC 是已有的完整 v11-feed 合订本，文件名可改。脚本核对两节内容与文内摘要，只读提示、权重与计分系数，不执行内嵌代码。请使用受信任原件。没有评分也可直接用下列虚构数据验证流程。

```bash
python3 -B check_pilot.py --spec "$SPEC" --examples "$PRIVATE/toy.jsonl"
python3 quick_eval.py "$PRIVATE/toy.jsonl" --spec "$SPEC" --out "$PRIVATE/toy-01"
```

预期共四条。混合卡和空卡按模拟分复算，条目位置错配和未知结构各拦一条。虚构分数只检验程序。原返回没有 item_key 时允许按 rank 复算，单列 rank_only，不能排除等长错配。存在判据歧义、缺证、错配时不补零。遇到纯链接或非文字成果等不能仅凭空值区分的形态，先核实是否符合本工具支持的正文范围。

### 第三步 · 只在需要时调用内网模型

如旧平台可跑，优先走旧平台，再用第二步核对。本入口适用于没有旧脚本、已有获准 Chat Completions 接口的情形。每行必须有适合送评的 input 和 output。示例结构完全虚构。

```json
{"task_type":"home","input":{"memory":"希望了解通勤方案"},"output":{"decision":"recommend","cards":[{"cardType":"DEMO","pageType":"home","greeting":"出行前比一比","chips":[{"displayText":"比较三条通勤路线"}]}]}}
```

假设已确认这个分支以卡为单位展示引导语，点击后委派下游处理。为当前版本准备一个映射 profile.json，示例如下。

```json
{"version":"demo-1","greetingScope":"per_card","known":["DEMO@home","FEED_CARD@home"],"delegate":["DEMO@home"],"noGreeting":[]}
```

- known 仅收录业务确认为受支持的 卡型@页面。线上调用要求提供该列表。未知分支暂停该任务的整组评分，保留其他任务。新增字段未必被使用，新交付形态不能直接加白名单。
- greetingScope 只在源字段缺失时补入。delegate 只在 action.type 缺失且确属待执行型时补入，不要把全部非资讯卡视为委派。noGreeting 仅用于明确不展示引导语的分支。按条目聚合时排除这些分支，仍要求裁判按原返回结构填卡级评分。这样得到的是试评口径，不能和原始历史分混用。旧返回复算也可显式指定同一映射。
- 同一分支内若动作随具体样本变化，在上游逐条填 action.type。卡片有可读正文时依然评正文。详情页只读已提供的可读文本。没有页面文字时按摘要评并标注，不能推断页面质量。
- 用获准平台的密钥管理方式提供 PILOT_API_KEY。ENDPOINT 是获准的完整内网 HTTPS 地址，MODEL 是模型名。脚本无法判断目标是否真的属于内网。仅在明确授权目标、内容和预算后使用。不要将私有输入发往外部服务。

```bash
python3 quick_eval.py "$PRIVATE/new.jsonl" --spec "$SPEC" --profile "$PRIVATE/profile.json" \
  --endpoint "$ENDPOINT" --model "$MODEL" --limit 5 --out "$PRIVATE/trial-01"
```

每任务最多调用一次，不自动重试。示例最多请求五次，已有 judge 的行直接复算。仅向指定接口发送原评分提示、位置对应要求、显式 input 和裁剪后的待评输出。input 整体发送，事先移除不该送评的内容。程序不发工具轨迹、不跟随重定向、不抓页面。返回须为严格 JSON，items 额外原样返回 item_key。工具在原始评分外核对预分配位置，无法证明裁判语义上读对了对象。

## 试用时只看三件事

1. 总共多少任务、多少可评、哪些场景漏掉。输出目录内 report.md 给出分组结果，summary.json 包含版本与分母，rows.jsonl 按源文件行号保留具体原判、状态和错误。原始理由可能含敏感信息，所有产物留在内网。
2. 同配置、同场景、同证据范围下，查看熟悉的标题、正文、引导语和上下文读数。空卡单列。正文适用含确认缺交，缺交按原规则记零，明确委派且无正文不进入正文均分。技术故障整条未出分。总览按任务展示值平均，按正文来源的条目均值在 summary.json，均仅供试用。
3. 请试用同事只反馈一条最影响使用的问题，附批次别名、结构位置、观察到什么和期望什么。先修影响最多的映射或错位。若业务变化只是字段改名，修上游映射即可。新能力暂时记覆盖缺口。本版不做自动选模、训练过滤、实际交付成功判断、完整业务协议校验或全量视觉评估。
