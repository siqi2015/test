import os
import unittest
from copy import deepcopy
from pathlib import Path

from adapter import PROMPT_SHA, check_reply, load_scorer, prepare_candidate
from prepare import digest, encode, index_assets, read_rows
from reconcile import frozen_scorer

HERE = Path(__file__).resolve().parent
EX = HERE.parent / "rc2" / "examples"
SPEC = os.getenv("RC3_SPEC")
POLICY = {"version":"demo-1", "protocol":"demo",
          "rules":[["home","TOPIC","required","entry"],
                   ["detail","TOPIC","exempt","entry"],
                   ["home","FEED_CARD","required","body"],
                   ["home","TEXT","required","body"]]}


def card(page="home", n=1):
    result = dict(pageType=page, cardType="TOPIC", chips=[{"displayText":"入口"} for _ in range(n)])
    if page == "home":
        result["greeting"] = "今日推荐"
    return result


def feed():
    return dict(cardType="FEED_CARD", pageType="home", greeting="通勤提醒",
                feedInfo={"title":"背包对比","summary":"甲款更轻"})


def build(cards, scope="per_card", policy=POLICY, **kw):
    output = dict(cards=cards, applicability={"items":[]})
    if scope:
        output.update(greetingScope=scope)
    if scope == "global":
        output.update(greeting="全局提示")
    row = dict(run_id="r",task_id="t",output=output,input={"timestamp":"2026-12-21T08:00:00+08:00"})
    return prepare_candidate(row, {}, EX, policy, protocol_version="demo", **kw)


def group(prefix, value=4):
    fields = {"D":range(1,7),"A":[1,2,3,5]}.get(prefix, [1,2,3])
    return {prefix+str(i):dict(reason="synthetic",score=value) for i in fields}


def reply(request):
    output = request["output"]
    judge = dict(items=[],decision=group("S"),context_quality=group("X",None),
                 context_analysis={},confidence="low",summary="synthetic",
                 greeting=group("G") if output["greetingScope"]=="global" else None)
    for row in output["applicability"]["items"]:
        c = row["c"]
        quality = group("C", {"not_applicable":None,"missing":0,"scored":4}[c])
        quality.update(status=c,status_reason="synthetic")
        g = {"global":None,"exempt":None,"missing":group("G",0),"required":group("G")}[row["g"]]
        judge["items"].append(dict(rank=row["rank"],scores=group("D"),advanced=group("A"),
                                   content_quality=quality,greeting=g))
    if not judge["items"]:
        judge["decision"]["S2"]["score"]=judge["decision"]["S3"]["score"]=0
        if judge["greeting"]:
            judge["greeting"]["G2"]["score"]=0
    return dict(run_id="r",task_id="t",judge=judge,prompt_sha256=PROMPT_SHA,
                sent_sha256=digest(encode(request)))


class PlanTests(unittest.TestCase):
    def test_mixed_pages_and_untouched_source(self):
        cards = [card(n=2),card("detail"),feed()]
        before = deepcopy(cards)
        q,a = build(cards)
        self.assertEqual((a["g_items"],a["c_items"]),(3,1))
        self.assertEqual(cards,before)
        self.assertEqual([r["g"] for r in q["output"]["applicability"]["items"]],
                         ["required","required","exempt","required"])

    def test_comparison(self):
        _,a=build([card(n=2),card("detail"),feed()])
        self.assertEqual(a["comparison"]["item_counts"],
                         {"rc2":{"g":4,"c":4},"rc3":{"g":3,"c":1}})
        self.assertEqual(len(a["comparison"]["changes"]),4)
        _,a=build([feed()],"global")
        self.assertEqual(a["comparison"]["item_counts"]["rc3"],{"g":None,"c":1})

    def test_ab_evidence(self):
        row = next(read_rows(EX/"tasks.jsonl"))[1]
        for x in row["output"]["cards"]:
            x["pageType"]="home"
        policy=deepcopy(POLICY)
        policy["rules"].append(["home","DEMO","required","action"])
        a,b=[prepare_candidate(row,assets,EX,policy,protocol_version="demo") for assets in
             ({},index_assets(EX/"assets.jsonl"))]
        self.assertEqual([x[1]["feeds"][0]["prepared"] for x in (a,b)],["summary","detail"])
        del b[0]["output"]["cards"][1]["feedInfo"]["detailContent"]
        self.assertEqual(a[0],b[0])

    def test_unknowns(self):
        for cards in [[card("new")],[dict(card(),greeting="")],
                      [dict(feed(),feedInfo={"title":"无证据"})],
                      [dict(card(),chips=[dict(displayText="测试",content="unexpected")])]]:
            with self.subTest(cards=cards), self.assertRaises(ValueError):
                build(cards)
        with self.assertRaisesRegex(ValueError,"protocol_mismatch"):
            build([],policy=dict(POLICY,protocol="other"))
        with self.assertRaisesRegex(ValueError,"unknown_greeting_scope"):
            build([card()],None)

    def test_scope(self):
        row=dict(run_id="r",task_id="t",input={"timestamp":"2026-12-21T08:00:00+08:00"},
                 output={"cards":[card()]})
        def run(ref):
            return prepare_candidate(row,{},EX,POLICY,protocol_version="demo",scope="per_card",
                                     scope_evidence=ref)
        q,a=run(None)
        self.assertEqual(a["greeting_source"],"assumption")
        self.assertEqual(run("protocol-v1")[1]["greeting_source"],"verified_protocol")
        with self.assertRaisesRegex(ValueError,"unconfirmed_display_scope"):
            check_reply(q,a,reply(q),SPEC)

    def test_reply_identity(self):
        q,a=build([feed()])
        for field in ("sent_sha256","prompt_sha256","run_id","task_id"):
            with self.assertRaises(ValueError):
                check_reply(q,a,dict(reply(q),**{field:"changed"}),SPEC)


@unittest.skipUnless(SPEC,"RC3_SPEC not supplied")
class ScoringTests(unittest.TestCase):
    def result(self,q,a):
        return check_reply(q,a,reply(q),SPEC)["scores"]

    def test_all_exempt_and_empty(self):
        result=self.result(*build([card("detail")]))
        self.assertIsNone(result["greeting"]["greeting_score"])
        self.assertIsNone(result["content_score"])
        self.assertEqual(result["total_score"],100)
        self.assertEqual(self.result(*build([]))["greeting"]["greeting_score"],0)
        self.assertEqual(self.result(*build([],"global"))["greeting"]["G2"],0)

    def test_item_weight_and_reuse(self):
        q,a=build([card(n=2),card("detail"),feed()])
        r=reply(q)
        items=r["judge"]["items"]
        for i in (0,1):
            items[i]["greeting"]=group("G",2)
        result=check_reply(q,a,r,SPEC)["scores"]
        self.assertEqual(result["greeting"]["greeting_score"],0.67)
        self.assertEqual(result["content_counts"],dict(scored=1,missing=0,not_applicable=3))
        items[0]["greeting"]=group("G",3)
        with self.assertRaises(ValueError):
            check_reply(q,a,r,SPEC)

    def test_missing_and_invalid(self):
        empty=dict(feed(),feedInfo={"title":"空"},greeting="")
        q,a=build([empty,feed()],confirmed_missing=["cards[0].greeting","cards[0]"])
        res=self.result(q,a)
        self.assertEqual(res["greeting"]["greeting_score"],0.5)
        self.assertEqual(res["content_score"],50)
        for key,val in [("greeting",group("G")),("content_quality",dict(group("C"),status="scored"))]:
            r=reply(q)
            r["judge"]["items"][0][key]=val
            with self.assertRaises(ValueError):
                check_reply(q,a,r,SPEC)

    def test_wrong_exemption(self):
        q,a=build([card("detail"),feed()])
        r=reply(q)
        r["judge"]["items"][0]["greeting"]=group("G",0)
        with self.assertRaises(ValueError):
            check_reply(q,a,r,SPEC)
        q["output"]["applicability"]["items"][1]["c"]="not_applicable"
        with self.assertRaises(ValueError):
            load_scorer(SPEC)(reply(q)["judge"],q["output"])

    @unittest.skipUnless(os.getenv("RC2_SPEC"),"RC2_SPEC not supplied")
    def test_parity(self):
        for scope in ["per_card","global"]:
            q,a=build([feed(),feed()],scope)
            raw=deepcopy(q["output"])
            del raw["applicability"]
            old=frozen_scorer(Path(os.environ["RC2_SPEC"]))(reply(q)["judge"],raw)
            new=self.result(q,a)
            for name in old.keys()-{"version"}:
                self.assertEqual(old[name],new[name],name)
