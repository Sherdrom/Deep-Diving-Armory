"""Read only. Pre-register one contrast or score an externally pinned, normalized evidence file."""
import argparse
from collections import Counter, defaultdict
from fractions import Fraction
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
MANIFEST = "3108c4cc60ed94db896d9af42c49c53aa8eec10699b17b79f6c66547b78b56ce"
SEATS = ("h0","h1")
CONTRASTS = ("L/N", "L/L", "L/follow")
RULE = "n8-single-life/1"


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def digest(b):
    return sha256(b).hexdigest()


def encode(obj):
    return (json.dumps(obj, sort_keys=True, separators=(",",":"), allow_nan=False)+"\n").encode()


def exact(left, right, reason):
    require(encode(left)==encode(right), reason)


def fields(d, names):
    require(type(d) is dict and set(d)==set(names.split()), "keys: "+names)


def pairs(p):
    require(len(dict(p))==len(p),"duplicate JSON key")
    return dict(p)


def read(path, pin):
    raw=Path(path).read_bytes()
    require(digest(raw)==pin, "file digest "+Path(path).name)
    doc=json.loads(raw,object_pairs_hook=pairs)
    encode(doc)
    return doc


def check_hash(h):
    require(type(h) is str and re.fullmatch("[a-f0-9]{64}",h) and h!="0"*64, "sha256")


def name(s):
    require(type(s) is str and re.fullmatch("[a-zA-Z0-9_-]{1,96}",s),"identifier")


def number(x, low, high):
    require(type(x) is int and low<=x<=high, "integer range")
    return x


def catalogue():
    m=read(HERE/"manifest.json",MANIFEST)
    docs={k:read(HERE/k,v) for k,v in m["openings"].items()}
    pool={}
    for k in range(1,4):
        pair=docs["openings-%02d.json"%k]
        for x in pair["openings"]:
            meta,=[r for r in m["panel"] if r["seed"]==x["seed"]]
            pool[x["seed"]]=(pair["set"],x,meta)
    require(len(pool)==len({v[2]["group"] for v in pool.values()})==6,"geometry")
    return pool


def candidate(mode, description):
    if mode!="L":
        require(description is None,"model on fixed arm")
        return dict(mode=mode)
    model,state=description.split(":")
    check_hash(model)
    check_hash(state)
    require(model!=state,"model and state")
    return dict(mode="L",model=model,state=state)


def prereg(series, comparison, seeds, repeats, build, profile, child, parent=None, lineage=None):
    name(series)
    check_hash(build)
    check_hash(profile)
    require(comparison in CONTRASTS,"contrast")
    number(repeats,1,100)
    pool=catalogue()
    require(type(seeds) is list and seeds and seeds==[s for s in pool if s in seeds],"seed order or reservation")
    arms=dict(A=candidate("L",child),B=candidate(comparison.split("/")[1],parent))
    if comparison=="L/L":
        check_hash(lineage)
        require(arms["A"]["model"]!=arms["B"]["model"] and arms["A"]["state"]!=arms["B"]["state"],
                "same parent and child")
    else:
        require(lineage is None,"unexpected lineage")
    return dict(schema="n8-paired-plan/1",panel=MANIFEST,series=series,comparison=comparison,
                seeds=seeds,repeats=repeats,build=build,profile=profile,arms=arms,lineage=lineage,
                rule=RULE,period=30,limit=5400,statistic="equal-geometry-success-A-minus-B",
                purpose="development-evaluation-only",training=False)


def recheck(plan):
    def spec(k):
        d=plan["arms"][k]
        return d["model"]+":"+d["state"] if d["mode"]=="L" else None
    expected=prereg(plan["series"],plan["comparison"],plan["seeds"],plan["repeats"],
                    plan["build"],plan["profile"],spec("A"),spec("B"),plan["lineage"])
    exact(plan,expected,"plan contract")


def stage(opening, mode):
    f=opening["fixture"]
    sources=read(HERE/"manifest.json",MANIFEST)["sources"]
    resources={"DDA."+label+"Weights":sources["research/guard-learning/duties/"+path]
               for label,path in (("HunterPatrol","route-v6.json"),("HunterTraversal","models/traversal-v7.json"))}
    common=dict(tier=8,role="hunter",team=0,prefab="deep_ghost_hunter_elite",
                executor="registered",barrier="None",breach=True)
    if mode=="follow":
        common.update(policy="follow",station=None,route=None)
    else:
        common.update(policy="station",station="Hunter",route=6)
    return dict(hunters=[common.copy(),common.copy()],opponent=dict(prefab="ddacrew",team=1,
                assignment="awayactive",ship="Team2",offensive=True),rooms=[f["home"],f["home"],f["target"]],
                offsets=[-70*f["side"],-30*f["side"],100*f["side"]],released=3,clients=0,
                singleLife=True,reset=True,resources=resources)


def state(s, actor, dead):
    fields(s,"id hull dead down captured lastattacker")
    require(number(s["id"],1,65535)==actor and s["dead"] is dead and
            type(s["down"]) is bool and type(s["captured"]) is bool, "actor state")
    for k in ("lastattacker","hull"):
        number(s[k],0,65535)


def adjudicate(g):
    """Reduce ordered life events, without using the endpoint or reward to choose a stopping time."""
    ids=g["actors"]
    require(type(ids) is list and len(ids)==3 and len(set(ids))==3 and
            all(number(x,1,65535) for x in ids) and ids[0]<ids[1],"actors")
    events=g["life"]
    require(type(events) is list and len(events)>=4,"life evidence")
    tomb,removed={},set()
    last=-1
    due=0
    result=None
    for n,ev in enumerate(events):
        fields(ev,"kind tick game pid data")
        require(ev["game"]==g["game"] and ev["pid"]==g["pid"],"event binding")
        t=number(ev["tick"],0,5400)
        k,d=ev["kind"],ev["data"]
        require(t>=last,"event order")
        last=t
        if n==0:
            require(k=="life_start" and t==0 and d["mode"] in ("no-manager","outside-crew") and
                    d["episode"]==g["game"] and d["rule"]==RULE,"life start")
            exact(d["ids"],ids,"start actors")
        elif result is not None:
            require(k=="life_endpoint" and t==result["ticks"] and d["terminal"] is True and
                    d["win"] is result["win"] and n==len(events)-1,"not first terminal")
            exact(d["refs"],result["refs"],"endpoint references")
        elif k in ("life_end","life_removed"):
            key=d["key"]
            i=number(key["slot"],0,2)
            require(due-30<t<=due and t>0,"death order")
            if k=="life_end":
                exact(key,dict(slot=i,id=ids[i],tick=t),"death identity")
                require(i not in tomb and d["same"] is True,"death evidence")
                state(d["state"],ids[i],True)
                tomb[i]=(key,d["state"])
            else:
                require(i in tomb and i not in removed,"unbound removal")
                exact(key,tomb[i][0],"removal identity")
                removed.add(i)
        else:
            require(k=="life_sample" and t==due,"sampling clock")
            due+=30
            refs=[tomb[i][0] for i in sorted(tomb)]
            exact(d["refs"],refs,"sample references")
            active=[i for i in range(3) if i not in tomb]
            require(len(d["positions"])==len(active),"sample scope")
            states={i:x[1] for i,x in tomb.items()}
            for i,item in zip(active,d["positions"]):
                s=item["state"]
                require(item["removed"] is False,"unverified disappearance")
                state(s,ids[i],False)
                states[i]=s
            if t==0:
                require(not tomb and all(not s["captured"] and not s["down"] and s["lastattacker"]==0
                        for s in states.values()),"early contact")
                exact([states[i]["hull"] for i in range(3)],g["stage"]["rooms"],"start rooms")
            e=states[2]
            win=(e["dead"] or e["down"]) and e["lastattacker"] in ids[:2]
            if win or e["dead"] or (states[0]["dead"] and states[1]["dead"]) or t==5400:
                result=dict(ticks=t,win=win,refs=refs)
    require(result is not None and events[-1]["kind"]=="life_endpoint","incomplete terminal")
    exact(g["at90"],dict(ticks=result["ticks"],win=result["win"]),"verdict")
    return {SEATS[i]:x[0]["tick"] for i,x in tomb.items() if i<2}


def counts(g,deaths):
    rows=g["tickets"]
    if g["policy"]["mode"]=="follow":
        require(rows is None,"follow route")
        return None
    require(type(rows) is list,"ranked tickets missing")
    stats={s:dict(nonempty=0,multi=0,issued=0,censored=0,valid=0) for s in SEATS}
    seen=set()
    previous={s:0 for s in SEATS}
    prev=0
    for q in rows:
        fields(q,"game seat seq start legal target issued end outcome")
        s=q["seat"]
        seq=number(q["seq"],1,2**31-1)
        require(q["game"]==g["game"] and s in SEATS and (s,seq) not in seen
                and seq>previous[s],"action binding")
        previous[s]=seq
        seen.add((s,seq))
        t=number(q["start"],prev,g["at90"]["ticks"])
        prev=t
        require(t<=deaths.get(s,5400),"postmortem action")
        k=len(q["legal"])
        require(type(q["legal"]) is list and 1<=k<=64 and len(set(q["legal"]))==k and
                all(number(i,1,65535) for i in q["legal"]) and
                number(q["target"],1,65535) in q["legal"],"illegal choice")
        end=number(q["end"],t,g["at90"]["ticks"])
        sent=q["issued"] is not None
        if sent:
            number(q["issued"],t,end)
        outcome=q["outcome"]
        require(outcome in ("interrupted","completed","failed","censored") and
                (sent or outcome not in ("completed","failed")) and
                (outcome!="censored" or end==g["at90"]["ticks"]),"execution")
        row=stats[s]
        row["nonempty"]+=1
        row["multi"]+=int(k>1)
        row["issued"]+=int(sent)
        row["censored"]+=int(outcome=="censored")
        row["valid"]+=int(k>1 and sent and outcome!="censored")
    return stats


def check_game(plan,g,pool):
    fields(g,"seed repeat arm game pid process policy opening build profile stage receipt raw actors life tickets at90")
    arm=g["arm"]
    seed=number(g["seed"],1,2**31-1)
    require(arm in ("A","B") and seed in plan["seeds"],"out of plan")
    number(g["repeat"],1,plan["repeats"])
    name(g["game"])
    number(g["pid"],1,2**31-1)
    for h in ("raw","process"):
        check_hash(g[h])
    check_hash(g["receipt"]["sha"])
    exact(g["policy"],plan["arms"][arm],"policy")
    require(g["build"]==plan["build"] and g["profile"]==plan["profile"],"deployment")
    tag,opening,_=pool[seed]
    exact(g["opening"],opening,"geometry mismatch")
    exact(g["stage"],stage(opening,g["policy"]["mode"]),"stage mismatch")
    deaths=adjudicate(g)
    diag=counts(g,deaths)
    exact(g["receipt"],dict(sha=g["receipt"]["sha"],game=g["game"],set=tag,raw=g["raw"],
          pid=g["pid"],technicalPass=True,clean=True,training=False,opening=digest(encode(opening)),
          policy=g["policy"],nonempty=None if diag is None else sum(x["nonempty"] for x in diag.values()),
          valid=None if diag is None else sum(x["valid"] for x in diag.values())), "receipt binding")
    return dict(game=g["game"],seed=seed,arm=arm,repeat=g["repeat"],**g["at90"],ranked=diag)


def flips(values):
    # A sensitivity calculation under within-group exchangeability, never a promotion test.
    observed=abs(sum(values))
    tail=sum(abs(sum(v*s for v,s in zip(values,signs)))>=observed
             for signs in product((-1,1),repeat=len(values)))
    return float(Fraction(tail,2**len(values)))


def cluster(groups,pool):
    parts=[]
    for seed in groups:
        f=pool[seed][1]["fixture"]
        footprint={f["home"],f["target"],*pool[seed][2]["via"]}
        joined={seed}
        for region,keys in parts[:]:
            if footprint & region:
                parts.remove((region,keys))
                footprint|=region
                joined|=keys
        parts.append((footprint,joined))
    return [sorted(keys) for _,keys in parts]


def score(plan, results):
    recheck(plan)
    fields(results,"schema plan source games")
    require(results["schema"]=="n8-paired-evidence/1" and results["plan"]==digest(encode(plan))
            and results["source"] in ("fixture","reviewed-native-projection"),"evidence source")
    require(type(results["games"]) is list,"game array")
    pool=catalogue()
    by_key={}
    seen=set()
    owners={}
    identities={}
    pids={}
    for g in results["games"]:
        row=check_game(plan,g,pool)
        require(g["game"].startswith("fixture-")== (results["source"]=="fixture"),"fixture scope")
        s,r,a=row["seed"],row["repeat"],row["arm"]
        key=(s,r,a)
        require(key not in by_key,"duplicate arm")
        job=(pool[s][0],r,a)
        owner=(g["process"],g["pid"])
        require(owners.setdefault(job,owner)==owner and identities.setdefault(g["process"],job)==job,
                "process assignment")
        require(pids.setdefault((job[0],r,g["pid"]),a)==a,"shared worker")
        for label,value in (("game",g["game"]),("raw",g["raw"]),("receipt",g["receipt"]["sha"])):
            x=(label,value)
            require(x not in seen,"game reuse")
            seen.add(x)
        by_key[key]=row
    missing=[]
    transitions=Counter()
    differences=defaultdict(list)
    for s in plan["seeds"]:
        for r in range(1,plan["repeats"]+1):
            both=[by_key.get((s,r,a)) for a in ("A","B")]
            if None in both:
                missing.extend([s,r,a] for row,a in zip(both,("A","B")) if row is None)
                continue
            a,b=both
            transitions[str(int(b["win"]))+"->"+str(int(a["win"]))]+=1
            differences[s].append(int(a["win"])-int(b["win"]))
    result=dict(source=results["source"],contrast=plan["comparison"],status="MISSING" if missing else "COMPLETE",
                completeGames=len(by_key),plannedGames=2*len(plan["seeds"])*plan["repeats"],missing=missing,
                completePairs=sum(transitions.values()),plannedGroups=len(plan["seeds"]),
                completeGroups=sum(len(x)==plan["repeats"] for x in differences.values()),
                pairsBtoA={k:transitions[k] for k in ("0->0","0->1","1->0","1->1")},
                arms={},games=[by_key[k] for k in sorted(by_key)],primary=None,training=False,promotion=False)
    for arm in ("A","B"):
        rows=[r for r in by_key.values() if r["arm"]==arm]
        ranked=[r["ranked"] for r in rows if r["ranked"] is not None]
        result["arms"][arm]=dict(games=len(rows),wins=sum(r["win"] for r in rows) if rows else None,
            valid=sum(v["valid"] for d in ranked for v in d.values()) if ranked else None)
    if not missing:
        delta={s:Fraction(sum(ds),len(ds)) for s,ds in differences.items()}
        parts=cluster(delta,pool)
        corr=[sum(delta[s] for s in group)/len(group) for group in parts]
        result["primary"]=dict(delta=float(sum(delta.values())/len(delta)),signFlipP=flips(list(delta.values())),
            groups=[dict(seed=s,geometry=pool[s][2]["group"],delta=float(v)) for s,v in delta.items()],
            sharedPathSensitivity=dict(clusters=parts,delta=float(sum(corr)/len(corr)),signFlipP=flips(corr)))
    return result


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    sub=cli.add_subparsers(dest="cmd",required=True)
    p=sub.add_parser("plan")
    for key in ["series","comparison","build","profile","child"]:
        p.add_argument("--"+key,required=True)
    for key in ["parent","lineage"]:
        p.add_argument("--"+key)
    p.add_argument("--seeds",type=lambda s:list(map(int,s.split(","))),required=True)
    p.add_argument("--repeats",type=int,default=1)
    q=sub.add_parser("score")
    for key in ["plan","plan-sha","results","results-sha"]:
        q.add_argument("--"+key,required=True)
    opts=vars(cli.parse_args())
    if opts.pop("cmd")=="plan":
        result=prereg(**opts)
    else:
        p=read(opts["plan"],opts["plan_sha"])
        require(digest(encode(p))==opts["plan_sha"],"canonical plan")
        result=score(p,read(opts["results"],opts["results_sha"]))
    sys.stdout.buffer.write(encode(result))
    return 2 if result.get("status")=="MISSING" else 0


if __name__=="__main__":
    try:
        sys.exit(main())
    except (ValueError,TypeError,KeyError,IndexError,AttributeError,OSError) as exc:
        sys.exit("REJECT "+str(exc))
