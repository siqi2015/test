# Agent B · RC3 首轮接入与三题试评

目标是用首页 FEED、首页普通入口、空间跨页混排三道开发题，确认评测方拿到的材料、判断理由和程序计分逐项对齐。FEED 做两份单变量对照，总共四份请求。沿用评测侧已有的裁判调用方式。本仓只提供离线工具，所有任务、规则、回传和运行文件留在授权环境。

<a name="resume"></a>

## 1. Agent B 续跑 · 已制备请求且只有 V11 时从这里开始

**本轮不重新选样或调用模型。** 从同一提交同步相邻的 rc2 和 rc3 目录，包含测试文件。进入它们的父目录。使用 Python 3.10+、rc2/requirements.txt 依赖和经验证的 HTML5 解析环境。设置 PRIVATE 为已有的私有目录，位于 Git 工作树外。KIT 必须是尚不存在的目录。保留所有旧文件。

### 1.1 从 V11-feed 生成两个版本的配套运行文件

优先使用内网已有的授权 V11-feed 合订本。也可用[固定的脱敏参考稿](https://github.com/siqi2015/test/blob/e680e1271dd1f7adb40a10761872707e1440d45d/snapshot/standards/璇玑feed评测完整规范_v11.md)。从原文件读取 Markdown，不能使用网页源码。若源文件在另一个环境，可在有权读取的环境先生成，再按内部批准方式传入。勿将生成物、私有输入或调用记录提交至公开仓。

```bash
set -eu
umask 077
export PRIVATE=/path/to/private
export V11_SPEC=/path/to/authorized-v11-feed.md
export PYTHONPATH="$PWD/rc2:$PWD/rc3"
KIT="$PRIVATE/pilot-runtime"
python3 -B rc3/from_v11.py "$V11_SPEC" "$KIT"
export RC2_SPEC="$KIT/rc2/score.py"
export RC3_SPEC="$KIT/rc3/score.py"
for version in rc2 rc3; do
  (cd "$KIT/$version" && sha256sum -c SHA256SUMS)
done
python3 -B -m unittest discover -s rc2 -v
python3 -B -m unittest discover -s rc3 -v
```

使用 [from_v11.py](from_v11.py) 直接读 V11，两个版本各生成 main-prompt.md、score.py 和校验清单，不生成内部完整规范或业务规则。先核对来源章节，再校验两个版本的四份运行文件。工具不执行母版代码，不联网。母版不匹配时核实来源，不能绕过校验、改摘要或手写替代计分器。两套测试预期分别 19 和 21 项通过，无跳过。跨版回归用 RC2，后续按 RC3 配对，禁止混用。

### 1.2 用已保存的四份请求做模拟验证

```bash
PILOT=/path/to/existing/pilot
python3 -B rc3/replay_pilot.py "$KIT/rc3" "$PILOT"
```

PILOT 下需有 feed-pair、entry、mixed 三个子目录，分别包含 A 与 B、entry、mixed 的 *.request.json 及对应 *.audit.json。使用原制备副本和配套审计记录。脚本只读，核对提示版本、配对差异、摘要、已登记的复核引用和分母，使用内存中的合成回复验证计分。只输出模拟通过或错误，不写回、不发送、不产生真实分数。模拟通过无法证明评审理由、证据真实性或模型能力。

### 1.3 仅需补充的核对与回报

1. 保留已选入口题。历史版本只需按实际命中卡型验证义务，不要求其他未出现的卡型也在旧版本存在。记录原模板版本和规则对应关系。
2. 混排题请对照其当版规则确认每张卡允许的 chip 数，区分同卡多项和多卡合计。引导语豁免与结构合规分开。若违反当版数量约束，保留为负例，正常流程另选合规开发题。
3. 已经当版协议证实为非法的卡型记模型输出结构错误，保留全量任务分母、错误任务数和受阻条目数。单列语义可评子集。不更名、不删卡、不以零分代替整组语义结果。其余详情按需复核，首轮只用独立核实的目标页。展示作用域依然只作诊断假设。
4. 回传脱敏的版本、校验结果、通过和跳过数、模拟检查结果、混排结构结论及下一步缺口。避免重复输出上一轮已有的审查表。真实调用由有权限的评测同事另行安排，见 §4。

### 1.4 已有 RC2 的兼容入口

有 RC2 合订本或原配主提示和计分器目录时，仍可运行 `python3 -B rc3/upgrade.py "$RC2_SOURCE" "$PRIVATE/rc3-runtime"`。RC2_SPEC 指向完整 Markdown 或原 score.py，RC3_SPEC 指向新目录内的 score.py。仅有 RC2 而未提供 V11_SPEC 时，跨 V11 重建测试按设计跳过。已有匹配运行文件时可直接校验并复用。缺少配套文件也可先执行下面的制备核对。

以下步骤供新增样例或获准进行真实试评时使用。

## 2. 确认样例与证据

1. 使用获准开发的历史样例。对照生成时的 Skill 和 schema，确认页面、卡型、当步职责与 [规则表格式](README.md) 一致。协议版本从运行记录独立获取。未登记名称查明是合法别名、新对象还是非法输出。保留整组原件与失败记录，不模糊改名。
2. 使用原始任务行和相应运行的资产清单。先按默认严格模式逐题执行并保留结果。若严格模式仅缺展示范围，可对缺字段的原始任务显式追加 `--assume-per-card`，保留诊断标记。禁止把旧联调副本当原件。只有确认实际按卡展示后才能改用 `--scope-evidence` 并传真实的内部依据引用。全局模式另测。
3. 对每张拟加入请求的完整详情，独立核对原下载归属、版本和页面中的分组、顺序、单位、数值与结论。preview 和 extract 的文本相同不足以证明完整。确有视觉缺口时用摘要。不能通过修改旧记录掩盖问题。若需要，单独创建复核后的派生索引，保留旧索引及修订理由。
4. reviews.json 为 JSON 数组，每个拟用的完整页面一项。字段用 `run_id`、`task_id`、`card_index`、`sha256`、`ref_sha256`、`detail_sha256`、`source_record` 和 `structure_record`。三个摘要分别对应原始文件、原始引用和最终提取文本。后两项为下载关联记录及独立内容核查记录的内网引用。工具校验引用非空与摘要一致，证据是否真实有效由复核人负责。不得从自动通过标签倒填证据。

## 3. 制备四份请求

每次执行选一个运行和题目，设置 RUN、TASK、PROTOCOL。FEED 另设 TARGET 为原始卡片的零基下标。按实际路径调整下列命令，root 是资产记录相对路径的起点，tasks 和 assets 为 JSONL。每次选择不同的新输出目录。保留制备异常。第一条命令成功后再选择下一道题。

```bash
# FEED 整组，A 仅移除目标详情，B 含经核对的目标详情
python3 -B rc3/pilot.py feed --tasks "$PRIVATE/tasks.jsonl" \
  --run "$RUN" --task "$TASK" --protocol "$PROTOCOL" --policy "$PRIVATE/policy.json" \
  --assets "$PRIVATE/assets.jsonl" --root "$PRIVATE/assets-root" \
  --target "$TARGET" --reviews "$PRIVATE/reviews.json" --out "$PRIVATE/feed-pair"

# 普通入口与混排分别运行一次，切换对应题目的 RUN、TASK、PROTOCOL 和 KIND
# KIND=entry 或 KIND=mixed
python3 -B rc3/pilot.py "$KIND" --tasks "$PRIVATE/tasks.jsonl" \
  --run "$RUN" --task "$TASK" --protocol "$PROTOCOL" --policy "$PRIVATE/policy.json" \
  --out "$PRIVATE/$KIND"
```

| 输出 | 判分前 | 判分后 |
| --- | --- | --- |
| A、B | 去掉 B 的目标 detailContent 后两份输入相同，rank 与 G、C 分母不变。选一处仅在详情出现的事实，单独保留供核对 | A 不引用未送入的详情。核查 B 理由是否真正使用该事实，证据不足写未知。不要求 B 分数升高 |
| entry | 仅首页普通入口，无 FEED，C 应评数为 0 | C 均分为空，标题照评。业务免评的 G 为空 |
| mixed | 同卡型在首页有多个条目共用 G，在详情页可免 G。选择仅入口的任务 | 同卡 G 分数与理由一致，按适用条目平均。详情页免评项为 null。整组 S 只算一次 |

如果任一类没有合适的开发样例，记录未覆盖原因，先做其余类别。不能把模拟回传当作平台实测。诊断副本只能用于隔离联调。

## 4. 按授权范围试评并回报

获准使用实际裁判后，将生成的 main-prompt.md 与各自的 *.request.json 分别交给评测 Agent。不要发送审计记录、核对答案或整本指导。保留发送前后的请求摘要和实际提示版本，不能用预期摘要代填实收证据。按 [回传格式](README.md) 使用 check_reply，假设范围必须显式 diagnostic=True，A/B 两组独立记录。保存失败和重试，逐项核对理由与计分。没有获准调用时，完成离线部分并说明停在哪一步。

请返回脱敏 Markdown。首行说明能否进入下一阶段和主要缺口。分别列明生成文件与校验结果、版本和跳过项、严格与诊断状态、各题适用和豁免数、详情制备与实收、理由核对、独立计分和异常。不得携带原始用户内容、凭据、链接、内部标识或真实页面。无需重新扫描全量或更改 test 集。
