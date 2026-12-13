"""Round 23. Offline by default. Pass a directory to recompute a captured block."""
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from patrol import action_smoke as smoke, patrol_choice as choice, choice_review as audit

PLAN=choice.D/"studies/patrol-resume-protocol.md"
DESIGN="16378e30cffe2fdb254e64f17d6fa36619aaf32acaefa80cd8f9c0cc9f8e50b8"
ARCHIVE=Path.home()/"Library/Application Support/Deep-Diving-Armory/ResearchArchives/patrol-choice-20261213-gwli8nid.zip"
BLOCKS={17162:"ABBA",17163:"BAAB",0:"BABA"}
SEEDS=(17162,17163)


def schedule():
    for i in range(4):
        for group,labels in BLOCKS.items():
            seed=group or 17162
            yield dict(group=group,seed=seed,tag=f"{'real' if group else 'sham'}-{i+1}-{seed}",
                       label=labels[i],mode=labels[i] if group else "A",version="resume-once-v1",
                       mechanism="fixed_interleaved",first="left")


def history():
    assert sha256(ARCHIVE.read_bytes()).hexdigest()=="cd95e2fe793998385233e38af73289394e6771c5919b93335b5dccc12e82674b"
    with TemporaryDirectory() as tmp, ZipFile(ARCHIVE) as z:
        p=Path(tmp)
        z.extractall(p)
        old=audit.review(p)
        assert json.dumps(old,sort_keys=True,indent=2)+"\n"==(p/"review.json").read_text()
        rows=smoke.lines(p/"actions.jsonl")
        switches=smoke.lines(p/"switches.jsonl")
        traces={r["episode"]:r["positions"] for r in smoke.lines(p/"positions.jsonl")}
    games={r["episode"]:r for r in old["games"]}
    source=choice.geography()
    idx={(r["episode"],r["actor"],r["seq"]):r for r in rows}
    assert len(idx)==len(rows)==223
    counts=Counter()
    chances=[]
    for s in switches:
        if s["next"]!="Listen": continue
        k=(s["episode"],s["actor"],s["seq"])
        a=idx[k]
        assert a["end"]==s["frame"] and not s["safety"] and a["reason"]=="policy_change"
        b=idx.get((*k[:2],k[2]+1))
        if not b or not b["legal"]:
            counts["no_next"]+=1
            continue
        assert b["previousSeq"]==a["seq"] and a["target"] in b["legal"]
        dt=b["start"]-a["end"]
        short=0<dt<=60 and b["start"]-a["issued"]<360
        same=b["target"]==a["target"]
        counts[("short_" if short else "outside_")+("same" if same else "changed")]+=1
        g=games[k[0]]
        if (not short or same or k[1:]!=("h0",1) or g["group"] not in SEEDS or
            g["label"]!="A" or not g["valid"] or b["issued"] is None): continue
        rect=source[g["group"]]["rects"][a["target"]]
        assert not audit.witness(dict(issued=a["issued"],end=b["start"]),traces[k[0]],rect)
        chances.append(dict(tag=g["tag"],seed=g["group"],end=a["end"],release=b["start"],
                            original=a["target"],native=b["target"],issued=b["issued"]))
    assert Counter(x["seed"] for x in chances)=={s:2 for s in SEEDS}
    return dict(actions=len(rows),listen=sum(counts.values()),counts=dict(counts),left=chances)


def preflight(home):
    assert sha256(PLAN.read_bytes()).hexdigest()==DESIGN
    print("Archive",history(),flush=True)
    smoke.lifecycle("PatrolResume")
    assert len(set(j["tag"] for j in schedule()))==12
    return choice.preflight(home,SEEDS)


def instrument(code,patch):
    choice.instrument(code,patch)
    for name in ("PatrolResume.cs","ResumeBridge.cs.in"):
        shutil.copyfile(choice.D/"training"/name,code/name.removesuffix(".in"))
    patch("ChoiceBridge","selector=new(arm);",'selector=new("A"); BeginResume(arm);')
    patch("ChoiceBridge","if (recipient!=null) positions.Add(Position(recipient));",
          "if (recipient!=null) { positions.Add(Position(recipient)); CheckLocation(); }")
    patch("ChoiceBridge",'Write("ranks",', '''if (first && pick.Status=="assigned") resume!.Assign(pick.Actual);
        Write("ranks",''')
    patch("ChoiceBridge","recipient=null;","recipient=null; resume=null; owner=null; proposal=null;")
    patch("HunterPatrol","internal sealed class HunterPatrol","internal sealed partial class HunterPatrol")
    patch("GuardDutyController","internal sealed class GuardDutyController","internal sealed partial class GuardDutyController")
    patch("HunterPatrol","PatrolBridge.Decide(actor,", "PatrolBridge.Ranked(actor,")
    # The native planner renews its deadline both at ranking and when crossing a room.
    patch("HunterPatrol","if (here != room && destination >= 0)",
          "if (resumeEnd==0 && here != room && destination >= 0)")
    patch("HunterPatrol","if (!patrolling) destination = -1;",
          "if (!patrolling) { destination = -1; resumeEnd=0; }")
    patch("HunterPatrol","if (room < 0) return null;",
          "if (room < 0) return null; if (ResumeDue) deadline=now;")
    patch("HunterPatrol","deadline = now+6;", "resumeEnd=0; deadline = now+6;")
    patch("GuardDutyController","if (o.Time < nextCheck", "if (Route?.ResumeDue!=true && o.Time < nextCheck")
    patch("GuardController","var movementDuty = Duty;", "var ruleBeforeDuty=next; var movementDuty = Duty;")
    patch("GuardController","bool registerCombat = GuardSystem.RegisterCombat(this);",
          "var afterDuty=next; bool ordered=false; bool registerCombat = GuardSystem.RegisterCombat(this);")
    patch("GuardController","if (order.HasValue) next = order.Value;",
          "if (order.HasValue) { ordered=true; next = order.Value; }")
    patch("GuardController","patrolGoal = next == GuardAction.Patrol ?",
          '''PatrolBridge.Resolve(guard,Duty,observation,ruleBeforeDuty,afterDuty,next,urgent,
            ordered || DutyDisabled || Trial!=null || movementDuty!=Duty || Duty?.Relay?.Inspecting==true ||
            Station?.Busy==true || Station?.Destination!=null);
        patrolGoal = next == GuardAction.Patrol ?''')


def arrival(first,second,release,trace,rect,terminal):
    """One common physical endpoint. A receipt is an additional, stricter check."""
    if not first or first["issued"] is None:
        return None,None
    until=min(terminal,first["issued"]+360)
    physical=audit.witness(dict(issued=first["issued"],end=until),trace,rect)
    bound=None
    if (second and release and release["result"]=="resume" and release["parent"]==first["seq"]
        and second["seq"]==2 and second["previousSeq"]==1 and second["target"]==first["target"]
        and second["outcome"]=="completed" and second["reason"]=="entered"
        and second["lastRoom"]==first["target"] and second["end"]<=until):
        bound=audit.witness(second,trace,rect)
    return physical,bound


def summarize(games):
    groups=[]
    for group in BLOCKS:
        rows=[r for r in games if r["group"]==group]
        assert sorted(r["label"] for r in rows)==list("AABB")
        base=audit.panel(rows)
        hits={l:sum(bool(r.get("physical")) for r in rows if r["label"]==l) for l in "AB"}
        delta=hits["B"]-hits["A"]
        released=sum(bool(r.get("released")) for r in rows)
        bound=sum(bool(r.get("bound")) for r in rows if r["label"]=="B")
        groups.append(dict(group=group,aligned=base["valid"],range=base["positionRanges"],
                           released=released,physical=hits,delta=delta,completedB=bound,
                           wins=sum(r.get("won")==True for r in rows),
                           qualified=bool(group and base["valid"] and released==4 and bound==2 and delta>0)))
    sham=groups[-1]
    passed=(all(g["qualified"] for g in groups[:-1]) and sham["aligned"]
            and sham["delta"]<min(g["delta"] for g in groups[:-1]))
    return dict(groups=groups,passed=passed)


def assess(job,geo,offline,team,ref,raw):
    starts,positions,rows,ranks,switches,branches,releases=[r[team["episode"]] for r in raw]
    (start,),(trace,)=starts,positions
    samples=trace["positions"]
    assert len(releases)<=1
    release=next(iter(releases),None)
    own=sorted((r for r in rows if r["actor"]=="h0"),key=lambda r:r["seq"])
    first=own[0] if own else None
    second=own[1] if len(own)>1 else None
    changed=release and release["result"]=="resume"
    if release:
        rank,=[r for r in ranks if r["seat"]=="h0" and r["seq"]==2]
        assert release["seq"]==2 and release["suggestion"]==rank["original"]
        assert (release["frame"],release["actual"],release["previousSeq"])==(
            second["start"],second["target"],second["previousSeq"])
        assert (release["actual"]!=release["suggestion"])==changed
        assert release["parent"]==(1 if changed else None)
    # All blocks, including sham, use the same deterministic left assignment.
    common=dict(job,group=job["seed"],mode="A",conditional=1)
    r=audit.assess(common,geo,offline,ref,team,start,samples,rows,ranks,switches,
                   first["target"] if changed else None)
    r.update(job)
    rect=geo["rects"][choice.TARGETS[job["seed"]][0]]
    phys,bound=arrival(first,second,release,samples,rect,team["end"])
    by={x["frame"]:x for x in branches}
    assert len(by)==len(branches)
    begin=first and first["end"]
    stop=release and release["frame"]
    # An observed transition into Listen followed by uninterrupted native listening,
    # a real re-ranking and a dispatch. No inference from a time gap alone.
    released=bool(r["valid"] and release and r["successor"]=="Listen" and r["reason"]=="policy_change"
        and 0<stop-begin<=60 and stop-first["issued"]<360 and release["valid"] and release["patrol"]
        and release["target"]==first["target"] and first["target"] in second["legal"]
        and release["previousSeq"]==1 and second["issued"] is not None and second["issued"]==stop
        and all(by.get(n,{}).get("listening") and by[n]["pending"] for n in range(begin,stop))
        and by[stop]["prior"]=="Listen" and by[stop]["rank"] and by[stop]["patrol"]
        and (not phys or phys[0]>=stop))
    if changed:
        assert job["mode"]=="B" and first["target"]==second["target"]!=release["suggestion"]
        assert release["until"]==first["issued"]+360 and second["end"]<=release["until"]
    if released:
        expected="natural" if release["suggestion"]==first["target"] else (
            "resume" if job["mode"]=="B" else "control")
        assert release["result"]==expected
    cutoff=stop or min(team["end"],(r.get("issued") or 0)+360)
    before=[[v["actor"],v["seq"],v["issued"],v["target"]] for v in rows
            if v["issued"] is not None and v["issued"]<cutoff]
    r.update(release=release,released=released,physical=phys,bound=bound,second=second,
             switchedAt=by.get(begin),releasedAt=by.get(stop),preRequests=sorted(before,key=lambda v:v[2]),
             secondSwitch=next((s for s in switches if s["actor"]=="h0" and s["seq"]==2),None))
    return r


def review(out):
    design=json.loads((out/"design.json").read_bytes())
    assert design["protocol"]==DESIGN==sha256((out/"protocol.md").read_bytes()).hexdigest()
    jobs=list(schedule())
    assert jobs==design["jobs"]
    def read(name):
        file=out/(name+".jsonl")
        return smoke.lines(file) if file.exists() else []
    teams,refs=read("episodes"),read("referee")
    if teams: smoke.check(out)
    assert len(refs)==len(teams)<=len(jobs)
    def grouped(kind):
        by=defaultdict(list)
        for x in read(kind):
            by[x["episode"]].append(x)
        return by
    raw=[grouped(k) for k in ("starts","positions","actions","ranks","switches","branches","release")]
    geo=choice.geography()
    offline={x["Seed"]:x for x in design["ranked"]}
    games=[]
    for i,job in enumerate(jobs):
        if i>=len(teams):
            games.append(dict(**job,hit=False,valid=False,stop="no_endpoint"))
            continue
        t,ref=teams[i],refs[i]
        assert ref["seed"]==job["seed"] and ref["build"]==design["build"]
        assert ref["at90"]["ticks"]==t["end"] and (t["truncated"] or t["won"]==ref["at90"]["win"])
        games.append(assess(job,geo[job["seed"]],offline[job["seed"]],t,ref,raw))
    return dict(**summarize(games),endpoints=len(teams),games=games,wall=read("wall"))


if __name__=="__main__":
    if not __debug__: raise ValueError("Checks must be enabled")
    if sys.argv[1:2]==["--worker"]:
        smoke.collect(*map(Path,sys.argv[2:]),trial=list(schedule()),limits=(270,320))
    elif sys.argv[1:] in ([],["--live"]):
        choice.run(bool(sys.argv[1:]),sys.modules[__name__],"dda-resume.")
    elif sys.argv[1:]==["--history"]:
        print(json.dumps(history(),indent=2))
    elif len(sys.argv)==2 and Path(sys.argv[1]).is_dir():
        print(json.dumps(review(Path(sys.argv[1])),sort_keys=True,indent=2,allow_nan=False))
    else: raise ValueError("Expected --live, --history, archive directory or no argument")
