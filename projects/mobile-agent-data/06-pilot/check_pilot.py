"""虚构输入及模拟评分。只做离线协议回归。运行方式见 README。"""
import argparse
import copy
from pathlib import Path
import quick_eval as q


def points(group, values):
    return {group + str(n): {"score": val, "reason": "虚构占位，非真实评价"}
            for n, val in enumerate(values, 1)}


def item(rank, key, status):
    advanced = points("A", [4]*4)
    advanced["A5"] = advanced.pop("A4")
    c = {"scored": 4, "missing": 0, "not_applicable": None}[status]
    return dict(rank=rank, item_key=key, scores=points("D", [4]*6), advanced=advanced,
                content_quality=dict(status=status, status_reason="模拟", **points("C", [c]*3)),
                greeting=points("G", [4]*3))


def fixture():
    return dict(task_type="home", input={"memory": "只想了解通勤方式"},
                output={"decision": "recommend", "greetingScope": "per_card", "cards": [
                    {"cardType": "DEMO", "pageType": "home", "greeting": "比较通勤方案",
                     "chips": [{"displayText": "生成骑车路线", "action": {"type": "delegate_request"}},
                               {"displayText": "看公交清单", "content": "示意线路表"}]},
                    {"cardType": "FEED_CARD", "pageType": "home", "greeting": "看看附近步道",
                     "feedInfo": {"title": "步行建议", "summary": "沿河步行"}}]},
                judge=dict(items=[item(1, "c0.chip0", "not_applicable"),
                                  item(2, "c0.chip1", "scored"), item(3, "c1.feed", "scored")],
                           decision=points("S", [4]*3), context_quality=points("X", [None]*3),
                           greeting=None))


def examples():
    full = fixture()
    empty = fixture()
    empty["output"].update(cards=[], decision="no_recommend")
    empty["judge"].update(items=[], decision=points("S", [4, 0, 0]))
    wrong = fixture()
    wrong["judge"]["items"][0]["item_key"] = "c0.chip1"
    other = {"output": {"cards": [{"cardType": "FUTURE", "panel": {}}]}}
    return [full, empty, wrong, other]


def test(spec):
    def evaluate(row):
        view, flat, _ = q.prepare(q.extract(row), {})
        return q.score(row["judge"], view, flat, row["input"], spec)

    def expect(row, code):
        try:
            evaluate(row)
        except q.Issue as e:
            assert str(e) == code, (str(e), code)
        else:
            raise AssertionError(code)

    full, empty, wrong, other = examples()
    s = evaluate(full)
    assert (s["title"], s["content"], s["body_applicable"], s["context"]) == (100, 100, 2, None)
    assert evaluate(empty)["title"] == 12 and evaluate(empty)["content"] is None
    expect(wrong, "KEY_MISMATCH")
    expect(other, "UNSUPPORTED_CARD")
    row = fixture()
    row["judge"]["items"].pop()
    expect(row, "COUNT_MISMATCH")
    row = fixture()
    row["judge"]["items"][0]["rank"] = 2
    expect(row, "RANK_MISMATCH")
    row = fixture()
    row["judge"]["items"][0]["greeting"]["G1"]["score"] = 0
    expect(row, "CARD_G_MISMATCH")
    row = fixture()
    row["judge"]["items"][1]["scores"]["D2"]["score"] = 0
    assert evaluate(row)["content"] == 100 and evaluate(row)["title"] < 100
    row = fixture()
    row["output"]["cards"][1]["feedInfo"]["summary"] = ""
    expect(row, "BODY_STATUS")
    row["judge"]["items"][2] = item(3, "c1.feed", "missing")
    assert evaluate(row)["content"] == 50
    row["judge"]["items"][2]["content_quality"]["C1"]["score"] = 1
    expect(row, "MISSING_NONZERO")
    row = fixture()
    row["input"]["extraInfo"] = ""
    expect(row, "BAD_X")
    row["judge"]["context_quality"] = points("X", [0]*3)
    assert evaluate(row)["context"] == 0
    row = copy.deepcopy(full)
    row["output"]["cards"][0]["chips"][0].pop("action")
    _, _, flags = q.prepare(row["output"], {})
    assert "BODY_MODE_UNKNOWN" in flags
    view, flat, flags = q.prepare(row["output"], {"delegate": ["DEMO@home"]})
    assert "BODY_MODE_UNKNOWN" not in flags and flat[0][2] == "delegated"
    assert "action" not in row["output"]["cards"][0]["chips"][0]
    print("模拟回归通过。未调用真实裁判。")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--spec", type=Path)
    parser.add_argument("--examples", type=Path)
    args = parser.parse_args()
    if args.examples:
        with args.examples.open("x", encoding="utf8") as out:
            for sample in examples():
                print(q.dump(sample), file=out)
    if args.spec:
        test(q.read_spec(args.spec))
    if not args.examples and not args.spec:
        parser.print_help()
