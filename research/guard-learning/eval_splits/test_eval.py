"""Handwritten contract tests only. No recorded outcomes and no native execution."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import openings as gen
import score as sc

POOL=sc.catalogue()
SEEDS=list(POOL)


def h(label):
    return sc.digest(label.encode())


def args(comparison="L/N", seeds=None, repeats=1):
    kw=dict(series="fixture",comparison=comparison,seeds=SEEDS[:2] if seeds is None else seeds,
            repeats=repeats,build=h("build"),profile=h("profile"),child=h("c")+":"+h("cs"))
    if comparison=="L/L":
        kw.update(parent=h("p")+":"+h("ps"),lineage=h("lineage"))
    return kw


def specimen(plan, seed, arm, n=1, outcome="win", ranked=False):
    tag,opening,_=POOL[seed]
    f=opening["fixture"]
    policy=plan["arms"][arm]
    game="fixture-%s-%s-%s"%(seed,n,arm)
    pid=91 if arm=="A" else 93
    actors=[10,11,12]
    rooms=[f["home"],f["home"],f["target"]]
    life=[]
    refs=[]

    def add(kind,t,**payload):
        life.append(dict(kind="life_"+kind,tick=t,game=game,pid=pid,data=payload))

    def body(i,dead=False,down=False,attacker=0):
        return dict(id=actors[i],hull=rooms[i],dead=dead,down=down,lastattacker=attacker,captured=False)

    def sample(t,down=False,attacker=0):
        pos=[dict(state=body(i,False,down and i==2,attacker if i==2 else 0),removed=False)
             for i in range(3) if i not in [x["slot"] for x in refs]]
        add("sample",t,refs=refs.copy(),positions=pos)

    def die(i,t,attacker=0):
        k=dict(slot=i,id=actors[i],tick=t)
        refs.append(k)
        add("end",t,key=k,same=True,state=body(i,True,False,attacker))

    add("start",0,rule=sc.RULE,mode="no-manager",episode=game,ids=actors)
    sample(0)
    T=30
    if outcome=="deadline":
        for t in range(30,5400,30):
            sample(t,t==30,0)
        T=5400
    if outcome=="continued":
        die(0,11)
        add("removed",20,key=refs[0])
        sample(30)
        die(2,58,11)
        T=60
    if outcome=="both":
        die(0,5)
        die(1,16)
    if outcome=="uncredited":
        die(2,30)
    sample(T,outcome=="win",10 if outcome=="win" else 0)
    won=outcome in ("win","continued")
    add("endpoint",T,terminal=True,win=won,refs=refs.copy())
    q=None if policy["mode"]=="follow" else []
    if ranked and q is not None:
        for i,(s,seq,issued,end,result) in enumerate([("h0",1,6,9,"interrupted"),
                ("h1",1,None,11,"interrupted"),("h1",3,14,T,"censored")]):
            q.append(dict(game=game,seat=s,seq=seq,start=[4,6,12][i],legal=[300,400],target=400,
                          issued=issued,end=end,outcome=result))
    receipt=dict(sha=h("receipt"+game),game=game,set=tag,raw=h(game),pid=pid,technicalPass=True,
                 clean=True,training=False,opening=sc.digest(sc.encode(opening)),policy=policy,
                 nonempty=None if q is None else len(q),valid=None if q is None else int(ranked))
    return dict(game=game,seed=seed,arm=arm,repeat=n,pid=pid,actors=actors,policy=policy.copy(),
                opening=json.loads(sc.encode(opening)),build=plan["build"],profile=plan["profile"],
                stage=sc.stage(opening,policy["mode"]),process=h(tag+str(n)+arm),receipt=receipt,raw=h(game),
                life=life,at90=dict(ticks=T,win=won),tickets=q)


def demo(plan):
    games=[specimen(plan,s,a,n,"win" if a=="A" else "both",True)
           for n in range(1,plan["repeats"]+1) for s in plan["seeds"] for a in ("A","B")]
    return dict(schema="n8-paired-evidence/1",plan=sc.digest(sc.encode(plan)),source="fixture",games=games)


class Splits(unittest.TestCase):
    def test_shape(self):
        a,b=(10,5,310,240),(400,9,500,320)
        self.assertEqual(gen.shape(a,b),gen.shape((-900,13,500,320),(-320,9,310,240)))
        self.assertNotEqual(gen.shape(a,b),gen.shape(a,(401,9,500,320)))

    def test_order_reservations_and_duplicate(self):
        for seeds in ([27255],[27262],[111463],[111783],[17152],SEEDS[:2][::-1],[SEEDS[0]]*2,[]):
            with self.subTest(seeds=seeds),self.assertRaisesRegex(ValueError,"reservation"):
                sc.prereg(**args(seeds=seeds))

    def test_all_pairings(self):
        for comparison in sc.CONTRASTS:
            p=sc.prereg(**args(comparison,SEEDS,2))
            bundle=demo(p)
            total=sc.score(p,bundle)
            self.assertEqual((total["completeGames"],total["completePairs"],total["completeGroups"]),(24,12,6))
            self.assertEqual(total["arms"]["A"]["valid"],12)
            self.assertEqual(total["arms"]["B"]["valid"],None if comparison=="L/follow" else 12)
            self.assertEqual(total["primary"]["delta"],1)
            self.assertEqual(total["primary"]["signFlipP"],2/64)
            self.assertEqual(len(total["primary"]["sharedPathSensitivity"]["clusters"]),5)
            bundle["games"].reverse()
            self.assertEqual(sc.score(p,bundle),total)

    def test_no_action_and_life_rules(self):
        p=sc.prereg(**args(seeds=SEEDS[:1]))
        for kind,t,w in [("win",30,True),("both",30,False),("uncredited",30,False),
                         ("continued",60,True),("deadline",5400,False)]:
            row=sc.check_game(p,specimen(p,SEEDS[0],"A",outcome=kind),POOL)
            self.assertEqual((row["ticks"],row["win"],row["ranked"]["h0"]["valid"]),(t,w,0))

    def test_missing_not_loss(self):
        p=sc.prereg(**args())
        d=demo(p)
        d["games"]=d["games"][::2]
        r=sc.score(p,d)
        self.assertEqual(r["status"],"MISSING")
        self.assertIsNone(r["primary"])
        self.assertIsNone(r["arms"]["B"]["wins"])
        self.assertEqual(r["completePairs"],0)

    def test_mixed_source(self):
        p=sc.prereg(**args())
        d=demo(p)
        d["source"]="reviewed-native-projection"
        with self.assertRaisesRegex(ValueError,"fixture scope"):
            sc.score(p,d)

    def test_parent_and_follow(self):
        k=args("L/L")
        k["parent"]=k["child"]
        with self.assertRaisesRegex(ValueError,"same parent"):
            sc.prereg(**k)
        p=sc.prereg(**args("L/follow"))
        d=demo(p)
        d["games"][1]["stage"]["hunters"][1]["route"]=6
        with self.assertRaisesRegex(ValueError,"stage"):
            sc.score(p,d)

    def test_rejections(self):
        p=sc.prereg(**args())
        mutations=[
            ("geometry",lambda g:g["opening"]["fixture"].update(side=1)),
            ("geometry",lambda g:g["opening"]["fixture"].update(hunterKit=False)),
            ("geometry",lambda g:g["opening"].update(sub=h("other"))),
            ("stage",lambda g:g["stage"].update(clients=1)),
            ("stage",lambda g:g["stage"]["opponent"].update(assignment="passive")),
            ("stage",lambda g:g["stage"]["hunters"][0].update(tier=9)),
            ("stage",lambda g:g["stage"]["resources"].update({"DDA.HunterTraversalWeights":h("bad")})),
            ("policy",lambda g:g["policy"].update(model=h("changed"))),
            ("deployment",lambda g:g.update(profile=h("other"))),
            ("receipt binding",lambda g:g["receipt"].update(clean=False)),
            ("receipt binding",lambda g:g["receipt"].update(training=True)),
            ("event binding",lambda g:g["life"][1].update(game="other")),
            ("not first terminal",lambda g:g["life"][-1].update(tick=60)),
            ("life evidence",lambda g:g["life"].pop()),
            ("sampling clock",lambda g:g["life"][2].update(tick=60)),
            ("sample scope",lambda g:g["life"][2]["data"]["positions"].pop()),
            ("verdict",lambda g:g.update(at90=dict(ticks=30,win=False))),
            ("receipt binding",lambda g:g["tickets"].pop()),
            ("action binding",lambda g:g["tickets"][1].update(game="other")),
            ("illegal choice",lambda g:g["tickets"][0].update(target=111)),
            ("execution",lambda g:g["tickets"][2].update(end=29)),
        ]
        for reason,mutate in mutations:
            d=demo(p)
            mutate(d["games"][0])
            with self.subTest(reason=reason), self.assertRaisesRegex(ValueError,reason):
                sc.score(p,d)

    def test_duplicates(self):
        p=sc.prereg(**args())
        for reason in ("duplicate arm","game reuse","process assignment"):
            d=demo(p)
            a,b=d["games"][::2]
            if reason=="duplicate arm":
                d["games"].append(a)
            elif reason=="game reuse":
                b["raw"]=b["receipt"]["raw"]=a["raw"]
            else:
                b["process"]=h("other")
            with self.assertRaisesRegex(ValueError,reason):
                sc.score(p,d)

    def test_first_terminal_and_removal(self):
        p=sc.prereg(**args())
        g=specimen(p,SEEDS[0],"A",outcome="continued")
        g["life"][4]["data"]["positions"][-1]["state"].update(down=True,lastattacker=11)
        with self.assertRaisesRegex(ValueError,"not first terminal"):
            sc.check_game(p,g,POOL)
        g=specimen(p,SEEDS[0],"A",outcome="continued")
        g["life"].pop(2)
        with self.assertRaisesRegex(ValueError,"unbound removal"):
            sc.check_game(p,g,POOL)

    def test_repeated_geometry(self):
        p=sc.prereg(**args(repeats=2))
        d=demo(p)
        d["games"][0]=specimen(p,SEEDS[0],"A",outcome="both")
        d["games"][1]=specimen(p,SEEDS[0],"B",outcome="win")
        out=sc.score(p,d)
        self.assertEqual(out["primary"]["delta"],0.5)
        self.assertEqual(out["pairsBtoA"],{"0->1":3,"1->0":1,"0->0":0,"1->1":0})

    def test_cli(self):
        cli=[sys.executable,"-I","-B","-S",str(HERE/"score.py")]
        opt=args()
        opt["seeds"]=",".join(map(str,opt["seeds"]))
        p=subprocess.check_output(cli+["plan"]+["--"+k+"="+str(v) for k,v in opt.items()])
        with tempfile.TemporaryDirectory(dir="/private/tmp") as tmp:
            a,b=Path(tmp)/"plan",Path(tmp)/"data"
            a.write_bytes(p)
            d=demo(json.loads(p))
            for status in (0,2,1):
                if status==2:
                    d["games"].pop()
                b.write_bytes(sc.encode(d))
                cmd=cli+["score","--plan",str(a),"--plan-sha",sc.digest(p),"--results",str(b),
                         "--results-sha",sc.digest(b.read_bytes()) if status!=1 else h("wrong")]
                result=subprocess.run(cmd,capture_output=True)
                self.assertEqual(result.returncode,status,result.stderr)
                if status==1:
                    self.assertIn(b"file digest",result.stderr)
                else:
                    self.assertEqual(json.loads(result.stdout)["source"],"fixture")


if __name__=="__main__":
    if sys.argv[1:] in (["--plan"],["--results"]):
        plan=sc.prereg(**args())
        sys.stdout.buffer.write(sc.encode(plan if sys.argv[1]=="--plan" else demo(plan)))
    else:
        unittest.main()
