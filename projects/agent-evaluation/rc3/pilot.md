# Agent B · RC3 首轮接入与三题试评

目标是用首页 FEED、首页普通入口、空间跨页混排三道开发题，确认评测方拿到的材料、判断理由和程序计分逐项对齐。FEED 做两份单变量对照，总共四份请求。沿用评测侧已有的裁判调用方式。本仓只提供离线工具，所有任务、规则、回传和运行文件留在授权环境。

## 1. 在内网生成配套文件

从同次提交取得相邻的 rc2 和 rc3 目录。进入它们的父目录，使用 Python 3.10+ 和 rc2/requirements.txt 依赖。保留旧版本和既有业务适配。用已授权的 V12 RC2 完整 Markdown，不能用公开指南、V11 或截图。先解压已有内部包。以下路径按实际环境替换，PRIVATE 是已存在的私有目录，位于 Git 工作树外。

```bash
set -eu
umask 077
export PRIVATE=/path/to/private
export RC2_SPEC=/path/to/RC2/V12.md
export PYTHONPATH="$PWD/rc2:$PWD/rc3"
export RC3_SPEC="$PRIVATE/rc3-runtime/score.py"
python3 -B rc3/upgrade.py "$RC2_SPEC" "$PRIVATE/rc3-runtime"
(cd "$PRIVATE/rc3-runtime" && sha256sum -c SHA256SUMS)
python3 -B -m unittest discover -s rc3 -v
python3 -B -m unittest discover -s rc2 -v
```

工具只读匹配的两个章节，校验修改前后的 SHA-256，不执行输入代码。生成 main-prompt.md、score.py 和校验清单，不生成整本说明。已有输出目录会被拒绝。更换新目录并同步更新 RC3_SPEC 后再试。完整稿路径下，预期两套各 19 项通过，无跳过。

- 只有原配的 main-prompt.md 和 score.py 时，把两者所在目录传给 upgrade.py，RC2_SPEC 指向原 score.py。此时只跳过依赖完整合订本的重建测试。
- 没有 RC2 但已有内部 RC3 运行文件时，直接核对 [固定摘要](adapter.py)，设置 RC3_SPEC 并保留 RC2 缺件说明。不要用新的摘要覆盖适配器常量。
- 两者都没有或版本不匹配时，回报文件版本和摘要，先做下面的制备与材料核对。不要自行补写提示或用旧计分器代替新版本。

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
