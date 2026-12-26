"""Deterministic scoring for v11-feed judge output — TITLE side only.

Follows 璇玑feed评测设计_feed.md §7.2 / §7.3 / §7.5 / §7.6 exactly.
C1-C3 (正文交付质量) is deliberately NOT scored: this dataset's chip protocol has
no `content` field at all, so scoring it would report a data-contract gap as a
quality failure. content_score is returned as None with coverage stats instead.

Weights and formulas are copied from the design doc, not invented.
"""
from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP
from fractions import Fraction as F

VERSION = "recommendation-standard-v11-feed/title-only"

D_WEIGHTS = {"D1": 20, "D2": 15, "D3": 15, "D4": 15, "D5": 15, "D6": 20}
A_WEIGHTS = {"A1": 1, "A2": 1, "A3": 1, "A5": 1}
S_WEIGHTS = {"S1": 50, "S2": 20, "S3": 30}
G_WEIGHTS = {"G1": 40, "G2": 30, "G3": 30}
X_WEIGHTS = {"X1": 1, "X2": 1, "X3": 1}
GATE_KEYS = ("D2", "D3", "D6")          # D1 fixed 4, not gated (design §2.3)


def _unit(scores, weights):
    return F(sum(scores[k] * w for k, w in weights.items()), 4 * sum(weights.values()))


def _disp(v):
    if v is None:
        return None
    v = F(v)
    return float((Decimal(v.numerator) / Decimal(v.denominator))
                 .quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def _read(group, weights, nullable=False):
    """Read dimension scores; missing/invalid -> None so one bad dim can't crash a batch."""
    out = {}
    group = group if isinstance(group, dict) else {}
    for k in weights:
        o = group.get(k)
        v = o.get("score") if isinstance(o, dict) else None
        if v is None and nullable:
            out[k] = None
        elif type(v) is int and 0 <= v <= 4:
            out[k] = v
        else:
            out[k] = None
    return out


def score_title(judge: dict, output: dict | None = None) -> dict:
    """Return computed aggregates. Never raises on malformed dims; reports gaps."""
    items = judge.get("items") or []
    n = len(items)
    gaps = []

    s = _read(judge.get("decision"), S_WEIGHTS)
    if any(v is None for v in s.values()):
        gaps.append("decision 维度缺失")
    s = {k: (0 if v is None else v) for k, v in s.items()}

    I, A, vetoes, details = [], [], [], []
    for idx, it in enumerate(items, 1):
        d = _read(it.get("scores"), D_WEIGHTS)
        a = _read(it.get("advanced"), A_WEIGHTS)
        if any(v is None for v in d.values()):
            gaps.append(f"item{idx} D 维度缺失")
        if any(v is None for v in a.values()):
            gaps.append(f"item{idx} A 维度缺失")
        # D1 is a fixed placeholder per design §2.3; do not let a stray value gate anything
        d = {k: (4 if k == "D1" else (0 if v is None else v)) for k, v in d.items()}
        a = {k: (0 if v is None else v) for k, v in a.items()}
        gates = [k for k in GATE_KEYS if d[k] == 0]
        raw_i, raw_a = _unit(d, D_WEIGHTS), _unit(a, A_WEIGHTS)
        i_val, a_val = (F(0), F(0)) if gates else (raw_i, raw_a)
        I.append(i_val)
        A.append(a_val)
        if gates:
            vetoes.append({"rank": it.get("rank", idx), "dims": gates})
        details.append({"rank": it.get("rank", idx),
                        "raw_item_score": _disp(raw_i), "item_score": _disp(i_val),
                        "raw_item_advanced_score": _disp(raw_a), "item_advanced_score": _disp(a_val),
                        "gated": bool(gates), "gate_dims": gates})

    S = _unit(s, S_WEIGHTS)
    mean_I = sum(I, F(0)) / n if n else F(0)
    mean_a = sum(A, F(0)) / n if n else F(0)
    basic = 36 * mean_I + 24 * S
    advanced = 40 * mean_a

    # Greeting §7.5 — global uses outer block; per_card averages item blocks
    outer = judge.get("greeting")
    per_card = [it.get("greeting") for it in items if isinstance(it.get("greeting"), dict)]
    g_vals = {"G1": [], "G2": [], "G3": []}
    if per_card:
        scope = "per_card"
        for blk in per_card:
            r = _read(blk, G_WEIGHTS)
            for k in g_vals:
                if r[k] is not None:
                    g_vals[k].append(r[k])
    elif isinstance(outer, dict):
        scope = "global"
        r = _read(outer, G_WEIGHTS)
        for k in g_vals:
            if r[k] is not None:
                g_vals[k].append(r[k])
    else:
        scope = "absent"
    g_mean = {k: (F(sum(v), len(v)) if v else None) for k, v in g_vals.items()}
    g = (_unit({k: v for k, v in g_mean.items()}, G_WEIGHTS)
         if all(v is not None for v in g_mean.values()) else None)

    # Context quality §7.6 — independent, never enters any total
    x = _read(judge.get("context_quality"), X_WEIGHTS, nullable=True)
    xv = [v for v in x.values() if v is not None]
    context = F(sum(xv), 12) if len(xv) == 3 else None

    # Content: deliberately not scored; expose coverage instead
    st = {"scored": 0, "missing": 0, "not_applicable": 0, "unknown": 0}
    for it in items:
        cq = it.get("content_quality") or {}
        st[cq.get("status") if cq.get("status") in st else "unknown"] += 1

    return {
        "score_version": VERSION,
        "greeting_scope_detected": scope,
        "n_items": n,
        "basic_score": _disp(basic),
        "advanced_score": _disp(advanced),
        "total_score": _disp(basic + advanced),
        "decision_score": _disp(S),
        "greeting_score": _disp(g),
        "context_score": _disp(context),
        "content_score": None,
        "content_not_scored_reason": "数据协议无 chips[].content 字段，正文交付质量本轮不评",
        "content_status_counts": st,
        "veto_triggered": bool(vetoes),
        "vetoes": vetoes,
        "item_details": details,
        "scoring_gaps": gaps[:20],
    }
