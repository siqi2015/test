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
