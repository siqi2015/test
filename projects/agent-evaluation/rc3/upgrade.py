"""Create RC3 runtime files from an authorized RC2 copy. Never execute input."""
import argparse
from hashlib import sha256
from pathlib import Path
import re

RC2_PROMPT = "d261505e0ea53173861d2a60300a7c76b8f7545a326fd078a207d356bc052420"
RC2_SCORE = "b6759c1c7c2a364d5085c50e6680a5f7f0cd65b6357365a23416b20dcbd5eb00"
RC3_PROMPT = "3600b2d4354e5e70bea650cb9c60e50601e5dae19d1ca350916c0c4a1e4ce4b4"
RC3_SCORE = "506b8d823fbf85332de578274c2320fa1d82715203b6cb4a690691594b2e63cd"


def digest(text):
    return sha256(text.encode("utf-8")).hexdigest()


def canonical(text):
    return text.strip() + "\n"


def read_pair(source):
    if source.is_dir():
        return tuple(canonical((source / name).read_text(encoding="utf-8-sig"))
                     for name in ("main-prompt.md", "score.py"))
    doc = source.read_text(encoding="utf-8-sig")
    prompts = re.findall(r"^# 主动服务评测 Prompt[^\n]*\n.*?(?=^---\s*$)", doc, re.M | re.S)
    blocks = re.findall(r"^```python\n(.*?)^```$", doc, re.M | re.S)
    match = []
    for parts, expected in [(prompts, RC2_PROMPT), (blocks, RC2_SCORE)]:
        valid = [canonical(x) for x in parts if digest(canonical(x)) == expected]
        if len(valid) != 1:
            raise ValueError("RC2 section missing, changed or ambiguous")
        match.append(valid[0])
    return tuple(match)


def convert(text, expected, edits, target):
    # Only the exact pinned source is accepted. Ranges use original 1-based line
    # numbers, inclusive. An empty range inserts before its start line.
    if digest(text) != expected:
        raise ValueError("source mismatch")
    lines = text.splitlines()
    for first, last, replacement in reversed(edits):
        lines[first-1:last] = replacement.split("\n") if replacement else []
    result = "\n".join(lines) + "\n"
    if digest(result) != target:
        raise ValueError("build mismatch")
    return result


PROMPT_EDITS = [
    (1, 1, '# 主动服务评测 Prompt（V12.0 RC3）'),
    (46, 45, '| `applicability` | 评测方生成的必填清单。按 rank 对齐 `items`，每项的 g、c 只规定该评什么。不要把它当成用户信息或模型能力证据，不在回传中复述。 |'),
    (48, 48, '| `cards[].greeting` | 按卡模式下受清单约束的引导语。 |'),
    (80, 80, '4. 按 `greetingScope` 和清单逐项处理 G1—G3，见第 8 节。'),
    (195, 195, '按 `output.applicability.items[rank-1].c` 填写 `content_quality.status`，用可见字段解释。清单由评测程序在送评前核实。禁止自行扩大豁免。保留全部条目及标题判断。'),
    (200, 201, '''| `missing` | 当步应交文字且已确认未交。采集不完整应在制备时单列。 | 均为 0 |
| `not_applicable` | 清单确认本步只交入口、跳转、待执行委派，或确定仅承担非文字交付且无可评文字。 | 均为 null |'''),
    (254, 255, '''- `per_card` 时按清单的 g 处理。每张要求引导语的卡只评一次。同卡每项复用完全相同的 G1–G3 对象和理由。外层 greeting 为 null。g 为 required 时正常判分，为 missing 时返回零分对象，为 exempt 时对应 items[].greeting 显式返回 null。global 时清单 g 一律为 global。
- 仅对要求却缺失或为空的引导语将 G1—G3 均记 0。无条目时 global 的 G2 固定 0，G1 和 G3 正常评分。无条目且 per_card 时不生成条目，外层仍为 null。'''),
    (374, 374, '''| 按动作分流且正文为空、action 为 delegate_request | 清单确认待执行时 status=not_applicable，C1—C3 均为 null。 |
| 当前仅交入口，且清单为 g=required、c=not_applicable | 正常评 G 和标题，C 各项为 null。 |'''),
    (384, 384, '只输出合法 JSON，不输出 Markdown、额外说明、权重、加权计算结果或门控字段。每个评分对象先 reason 后 score。以下展示 global Greeting 格式的结构示例。按卡模式见第 8 节。示例分数仅为格式占位，真实回传需写出理由。'),
    (442, 442, '- 每项都要返回 greeting 键。按卡模式仅 exempt 项为 null，其余为 G1—G3 对象，外层为 null。全局模式只在外层给 G 对象。无条目时返回空 items，仍返回 decision 与适用的全局引导语判断。'),
]

SCORE_EDITS = [
    (4, 4, 'VERSION = "recommendation-standard-v12.0-rc3"          # feed 版本串'),
    (99, 109, '''def validate_plan(output, flat):
    plan = output["applicability"]
    require(isinstance(plan["version"], str) and plan["version"].strip(), "需提供适用规则版本")
    rows = plan["items"]
    require(isinstance(rows, list) and len(rows) == len(flat), "清单与条目数不同")
    seen = {}
    for rank, (r, obj) in enumerate(zip(rows, flat), 1):
        require(type(r["rank"]) is int and r["rank"] == rank, "清单顺序错误")
        index = obj["card_idx"]
        g = r["g"]
        require(seen.setdefault(index, g) == g, "同卡 G 义务不同")
        if output["greetingScope"] == "global":
            require(g == "global", "全局范围冲突")
        elif g != "exempt":
            required = "required" if (obj["greeting"] or "").strip() else "missing"
            require(g == required, "G 材料与清单不符")
        text = (obj["body"] or "").strip() or (obj["summary"] or "").strip()
        if r["c"] == "not_applicable":
            require(obj["card_type"] != FEED_CARD and not text
                    and obj["action"] != "open_artifact", "正文豁免冲突")
        else:
            require(r["c"] == ("scored" if text else "missing"), "正文材料与清单不符")
    return rows'''),
    (116, 115, '    rows = validate_plan(output, flat)'),
    (147, 147, '        require(status == rows[index - 1]["c"],'),
    (161, 162, '''        obligation = rows[index - 1]["g"]
        if obligation in ("global", "exempt"):
            require(item["greeting"] is None, "全局或豁免条目的 G 必须为 null")'''),
    (166, 165, '''            if obligation == "missing":
                require(not any(g.values()), "缺失引导语 G 必须全为 0")'''),
    (194, 193, '''        if not (output.get("greeting") or "").strip():
            require(not any(g.values()), "缺失全局引导语 G 必须全为 0")'''),
    (199, 200, '''        require(judge["greeting"] is None, "per_card 外层 greeting 必须为 null")
        greeting_dims = {k: mean([F(g[k]) for g in greeting_values]) if n else F(0)'''),
    (203, 203, '                               for g in greeting_values]) if n else F(0)'),
    (212, 211, '''        "policy_version": output["applicability"]["version"],
        "greeting_applicable_items": len(greeting_values) if scope == "per_card" else None,
        "greeting_excluded_items": n-len(greeting_values) if scope == "per_card" else None,'''),
]


def private_directory(dest):
    # A new directory outside a working tree. Do not follow an existing target.
    if any((parent / ".git").exists() for parent in dest.resolve().parents):
        raise ValueError("choose a destination outside version control")
    if dest.exists() or dest.is_symlink():
        raise FileExistsError("destination exists")
    dest.mkdir(mode=0o700, exist_ok=False)


def rc3_files(prompt, score):
    return {
        "main-prompt.md": convert(prompt, RC2_PROMPT, PROMPT_EDITS, RC3_PROMPT),
        "score.py": convert(score, RC2_SCORE, SCORE_EDITS, RC3_SCORE),
    }


def write_runtime(dest, upgraded):
    private_directory(dest)
    for name, data in upgraded.items():
        with (dest / name).open("xb") as out:
            out.write(data.encode("utf-8"))
    hashes = "".join(f"{digest(data)}  {name}\n" for name, data in upgraded.items())
    (dest / "SHA256SUMS").write_bytes(hashes.encode("ascii"))
    return hashes


def build(source, dest):
    return write_runtime(dest, rc3_files(*read_pair(source)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="RC2 complete Markdown or runtime directory")
    parser.add_argument("dest", type=Path, help="new private folder outside version control")
    args = parser.parse_args()
    try:
        print(build(args.source, args.dest), end="")
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
