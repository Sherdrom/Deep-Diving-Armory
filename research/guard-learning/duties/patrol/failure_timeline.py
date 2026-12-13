"""Round 24. No learning and no intervention. Default command is offline."""
from base64 import b64decode
from collections import Counter, defaultdict
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from struct import Struct
import sys
from zipfile import ZipFile

from harness.action_rollout import assemble
from patrol import action_smoke as smoke, patrol_choice as choice, choice_review as audit, route_native

DESIGN="16332ba754f89713509d8b7d5016251e54edae43eb4928874da81b2e8b8a8fc7"
ARCHIVE=Path.home()/"Library/Application Support/Deep-Diving-Armory/ResearchArchives/guard-learning-20261213-e51f4795-b1dfd0c4fa.zip"
SEEDS=(27255,27262,27258,28526,27914,27251)
BASE=("ready-profiles","hunt-split","hunt-natural")
NPC="deep_ghost_hunter_elite"
original=route_native.opening


def protocol():
    text=(choice.D.parents[1]/"HANDOFF.md").read_text()
    return (text.split("## 第 24 轮预登记\n\n")[1].split("\n\n")[0]+"\n").encode()


def schedule():
    for n in (1,2):
        for seed in SEEDS:
            yield dict(seed=seed,tag=f"run-{n}-{seed}",tier=8,mode="N")


def opening(seed):
    assert seed in SEEDS and (seed^(seed>>1)^(seed>>3))&1==0
    return dict(original(seed),hunterKit=0)


def configure(hunt):
    route_native.opening=hunt.opening=opening
    route_native.HUNTER=NPC
    assert hunt.episode.__globals__["opening"] is opening and hunt.episode.__globals__["HUNTER"]==NPC


def instrument(code,patch):
    choice.instrument(code,patch)
    # Only the private fixture's hunter slot changes prefab. Keep the exact original rank winner.
    patch("GuardSystem",'"hunter" => NPCSet.Get("deep_grizzlies_elite".ToIdentifier(),"deep_grizzlies_hunter_elite".ToIdentifier()),',
          '"hunter" when GameMain.GameSession?.GameMode?.Preset == GameModePreset.Sandbox => '
          'NPCSet.Get("deep_ghost_elite".ToIdentifier(),"deep_ghost_hunter_elite".ToIdentifier()),')
    patch("ChoiceBridge","selector=new(arm);",'if (arm!="N") throw new InvalidOperationException(); selector=new(arm);')
    patch("HunterPatrol","destination=Array.FindIndex(map.Rooms,h=>h.ID==selected);",
          'throw new InvalidOperationException("Observation changed native decision");')
    patch("GuardController","GuardAction next = Policy.Decide(observation);",
          "PatrolBridge.Sense(guard,observation); GuardAction next = Policy.Decide(observation);")
    patch("ChoiceBridge","private static void EndTrace()\n    {",'''private static readonly List<object[]> observations=new();
    internal static void Sense(Character c,GuardObservation obs)
    {
        if (seats.ContainsKey(c)) observations.Add([frame,c.ID,obs.Cue.ToString(),obs.Contact!=0]);
    }

    private static void EndTrace()
    {
        Write("senses",new {episode,observations});
        observations.Clear();''')


def profile(r):
    assert r["fixture"]==opening(r["seed"]) and len(r["hunters"])==len(r["actors"])==2
    assert r["hunters"]==sorted(set(r["hunters"]))
    for i,a,p in zip(r["hunters"],r["actors"],r["prepared"]):
        assert f"id={i} N8 " in a and " station=Hunter " in a and " route=6 " in a
        assert int(p["id"])==i and p["npc"]==NPC
    return [{k:v for k,v in p.items() if k!="id"} for p in r["prepared"]]


def inventory(hunt=None):
    assert sha256(ARCHIVE.read_bytes()).hexdigest()=="28bd290c720725aaf86fee9b013e90ca60b9eb7d88a0bddf4a3190e0a2729c34"
    allowed={r["seed"]:r["fixture"] for r in smoke.lines(choice.D/"archives/archived-openings.jsonl")
             if r["tier"]==8 and r["fixture"].get("hunters")==2}
    assert set(allowed)==set(SEEDS)
    counts=Counter()
    controls={}
    options={}
    with ZipFile(ARCHIVE) as outer:
        for study in (*BASE,"hearing-duty","hunt-gradient","intent-contract","intent-ledger",
                      "skill-value","route-intent","route-confirm"):
            path=f"research/guard-learning/duties/archives/{study}-native.zip"
            with ZipFile(BytesIO(outer.read(path))) as f:
                for name in f.namelist():
                    if not name.endswith(".jsonl"): continue
                    for line,raw in enumerate(f.read(name).splitlines(),1):
                        r=json.loads(raw)
                        if r.get("tier")!=8 or len(r.get("hunters",[]))!=2: continue
                        seed=r["seed"]
                        assert seed in allowed and all(r["fixture"][k]==v for k,v in allowed[seed].items())
                        assert b'"previousSeq"' not in raw
                        counts[study]+=1
                        if study in BASE and r["arm"]=="station":
                            assert r["build"]=="97017ffc90694fd8a7ddcfaa39f4cc3323f62edd36a5d1af4671b4adaef274b9"
                            assert seed not in controls
                            if hunt:
                                hunt.wing.BUILD=r["build"]
                                hunt.verify(r,{},seeds=SEEDS)
                            controls[seed]=dict(source=[study,name,line],fixture=r["fixture"],
                                outcome=r["at90"]["win"],end=r["at90"]["ticks"],config=profile(r))
                        if study=="route-confirm" and r["arm"]=="A1":
                            opts={}
                            for packet in r["ranks"]:
                                for msg in packet.split(";"):
                                    if not msg.startswith("D,"): continue
                                    fields=msg.split(",")
                                    who=int(fields[1])
                                    if who in opts: continue
                                    ids=[v[1] for v in Struct("<iiiidddd").iter_unpack(b64decode(fields[-1],validate=True))]
                                    assert ids==sorted(set(ids)) and int(fields[5]) not in ids and int(fields[12]) in ids
                                    opts[who]=len(ids)
                            options[seed]=[opts.get(i) for i in r["hunters"]]
    assert set(controls)==set(SEEDS) and len({(f["layout"],f["home"],f["target"]) for f in allowed.values()})==6
    assert sum(v["outcome"] for v in controls.values())==2 and options[27262]==[None,None]
    assert all(min(options[s])>=2 for s in (27255,27258,27914))
    return dict(records=sum(counts.values()),archives=dict(counts),controls=controls,firstOptions=options)


def preflight(home):
    assert sha256(protocol()).hexdigest()==DESIGN
    hunt=smoke.load_hunt(home)
    configure(hunt)
    data=inventory(hunt)
    print("N8 station",[(s,v["end"],v["outcome"]) for s,v in data["controls"].items()],
          "Archived legal counts",data["firstOptions"],flush=True)
    assert json.loads((choice.D/"models/traversal-v7.json").read_bytes())==[0]*4
    empty=dict(episode="early",layout="probe",actors=["h0","h1"],end=210,won=True,
               truncated=False,counts={"h0":0,"h1":0})
    episode,=assemble([empty],[])
    assert episode.complete and not episode.steps
    try: assemble([dict(empty,counts={"h0":1,"h1":0})],[])
    except ValueError: pass
    else: raise AssertionError("missing receipt was accepted")
    return data


def timeline(actor,actor_id,end,rows,ranks,switches,observations):
    """Evidence only. Cues are what this controller read before selecting, not referee truth."""
    snapshots=[(n,cue,seen) for n,who,cue,seen in observations if who==actor_id]
    states={n:(cue,seen) for n,cue,seen in snapshots}
    assert list(states)==sorted(states) and len(states)==len(snapshots) and all(0<=n<=end for n in states)
    cue=next(([n,c] for n,c,_ in snapshots if c!="None"),None)
    sight=next((n for n,_,seen in snapshots if seen),None)
    changes=[[n,c,seen] for i,(n,c,seen) in enumerate(snapshots) if not i or snapshots[i-1][1:]!=(c,seen)]
    gaps=[[i+1,j-1] for i,j in zip(states,list(states)[1:]+[end+1]) if j>i+1]
    ranked={r["seq"]:r for r in ranks if r["seat"]==actor and r["legal"]}
    successors={(s["seq"],s["frame"]):s["next"] for s in switches if s["actor"]==actor}
    events=[]
    for r in rows:
        if r["actor"]!=actor: continue
        seq=r["seq"]
        t=r["start"]
        legal=r["legal"]
        assert (seq in ranked)==(legal is not None)
        if legal is not None:
            assert t in states and ranked[seq]["original"]==r["target"]
        real=bool(legal and len(legal)>=2 and r["issued"] is not None and r["outcome"]!="censored")
        events.append(dict(seq=seq,start=t,issued=r["issued"],end=r["end"],origin=r["origin"],
            target=r["target"],candidates=len(legal) if legal is not None else None,
            previousSeq=r["previousSeq"],atDecision=states.get(t) if legal else None,
            received=ranked[seq]["received"] if legal else None,requests=r["requests"],
            outcome=r["outcome"],reason=r["reason"],successor=successors.get((seq,r["end"])),
            remainingToLimit=5400-t,remainingToEnd=end-t,valid=real))
    good=[e for e in events if e["valid"]]
    return dict(actor=actor,id=actor_id,firstCue=cue,firstContact=sight,
                coverage=[min(states),max(states),len(states)] if states else None,
                observations=changes,gaps=gaps,actions=events,ranked=len(ranked),
                emptyRanking=sum(not j["legal"] for j in ranks if j["seat"]==actor),
                valid=len(good),feedbackPair=any(e["previousSeq"] is not None for e in good[1:]),
                beforeContact=sum(e["start"]<sight for e in good) if sight is not None else None,
                issuedBeforeContact=sum(e["issued"]<sight for e in good) if sight is not None else None,
                closedBeforeContact=sum(e["end"]<sight for e in good) if sight is not None else None,
                beforeCue=sum(e["start"]<cue[0] for e in good) if cue else None,
                cache=sum(e["candidates"] is None for e in events),
                unissued=sum(e["issued"] is None for e in events),
                censored=sum(e["outcome"]=="censored" for e in events))


def decide(games):
    panels=[]
    for seed in SEEDS:
        rows=[g for g in games if g["seed"]==seed and g.get("complete")]
        paired=len(rows)==2 and all(g["comparable"] for g in rows)
        wins=sum(g["won"] for g in rows)
        both=lambda g:all(x["valid"] for x in g["seats"])
        failure=paired and all(both(g) for g in rows) and any(not g["won"] and
            all(x["feedbackPair"] for x in g["seats"]) for g in rows)
        reference=paired and any(g["won"] and both(g) for g in rows)
        panels.append(dict(seed=seed,complete=len(rows),paired=paired,
             outcome=("LL","flip","WW")[wins] if paired else "incomplete_or_mismatch",
             both=sum(both(g) for g in rows),failure=failure,reference=reference))
    failed=[p["seed"] for p in panels if p["failure"]]
    won=[p["seed"] for p in panels if p["reference"]]
    return dict(panels=panels,failures=failed,references=won,
                passed=any(len(set(failed)-{ref})>=2 for ref in won))


def review(out):
    design=json.loads((out/"design.json").read_bytes())
    assert sha256((out/"protocol.md").read_bytes()).hexdigest()==design["protocol"]==DESIGN
    assert design["jobs"]==list(schedule())
    def read(name):
        path=out/(name+".jsonl")
        return smoke.lines(path) if path.exists() else []
    teams,refs=read("episodes"),read("referee")
    grouped=defaultdict(lambda:defaultdict(list))
    for k in ("starts","actions","ranks","switches","senses","closure"):
        for r in read(k): grouped[r["episode"]][k].append(r)
    games=[]
    assert len(teams)<=12 and len(refs)<=12
    for i,job in enumerate(schedule()):
        seed=job["seed"]
        g=dict(seed=seed,tag=job["tag"],complete=False)
        games.append(g)
        if i>=len(teams) or i>=len(refs):
            g["reason"]="no_endpoint"
            continue
        t,ref=teams[i],refs[i]
        name=t["episode"]
        data=grouped[name]
        g["episode"]=name
        if t["truncated"] or not data["closure"] or not data["senses"]:
            g["reason"]="truncated"
            continue
        start,=data["starts"]
        close,=data["closure"]
        sense,=data["senses"]
        ids=start["ids"]
        assert name.endswith("-"+job["tag"]) and ids==ref["hunters"] and ref["seed"]==seed
        assert ref["build"]==design["build"] and ref["arm"]=="station" and not ref["gates"]
        f=ref["fixture"]
        assert t["layout"]==f"{f['layout']}:{f['home']}:{f['target']}"
        assert ref["movement"][0]==[0,f["home"],f["home"],f["target"]]
        assert t["actors"]==["h0","h1"] and t["counts"]==close["counts"]
        assert not close["lost"] and not close["fallbacks"]
        terminal=ref["at90"]
        end=t["end"]
        assert 0<end<=5400 and end%30==0 and terminal["ticks"]==close["end"]==close["sampled"]==end
        final=terminal["final"]
        foe=final[str(ref["entrant"])]
        won=(foe["dead"] or foe["down"]) and foe["lastattacker"] in ids
        assert won==t["won"]==terminal["win"]
        assert end==5400 or won or foe["dead"] or all(final[str(i)]["dead"] for i in ids)
        assert assemble([t],data["actions"])[0].complete
        audit.order_check(data["ranks"],data["actions"],ids)
        assert all(j["original"]==j["pick"]["actual"] for j in data["ranks"])
        expected=design["ranked"]["controls"][str(seed)]
        comparable=profile(ref)==expected["config"] and f==expected["fixture"]
        seats=[timeline(actor,who,end,data["actions"],data["ranks"],data["switches"],sense["observations"])
               for actor,who in zip(t["actors"],ids)]
        g.update(complete=True,layout=t["layout"],won=won,end=end,comparable=comparable,seats=seats,
                 initial=start["initial"],terminal="won" if won else "timeout" if end==5400 else "early_loss")
    return dict(**decide(games),games=games,wall=read("wall"))


def render(report):
    """Portable, per-seat evidence. Keep all event lines outside the source tree."""
    print("# 第 24 轮 · N8 双人追猎逐席时间线\n")
    print("按预定发局顺序。时间为放行后全局帧，每秒 60 帧。目视指本人本次感知输入存在可见接触，同帧选择不计在目视前。"
          "可见回执栏是本席在决定前已经收到的序号。余量分别为选择到 90 秒上限、到实测终局的帧数，后一项只用于离线复核。"
          "有效须真实排序至少两项、实发且非截断闭合。缓存续行没有新排序。观察空段表示未读取该席控制器输入，原因未知，"
          "不推断其间的感知或责任。entered 为入舱，native_deadline 为原生期限届满，episode_end 为局末截止。\n")
    for g in report["games"]:
        if not g["complete"]:
            print(f"## {g['tag']} · {g['reason']}\n")
            continue
        label={"won":"胜","timeout":"超时负","early_loss":"提前负"}[g["terminal"]]
        print(f"## {g['tag']} · {label} · 第 {g['end']} 帧\n")
        print(f"几何 `{g['layout']}`，与冻结配置{'一致' if g['comparable'] else '不一致'}。\n")
        for s in g["seats"]:
            cue=s["firstCue"]
            print(f"### {s['actor']} · {s['id']}\n")
            print(f"首条线索 {str(cue[0])+' '+cue[1] if cue else '未记录'}，首次目视 {s['firstContact'] or '未核实'}。"
                  f"有效 {s['valid']} 次，目视前决定、实发、闭合分别为 "
                  f"{[s['beforeContact'],s['issuedBeforeContact'],s['closedBeforeContact']] if s['firstContact'] else '未知'}。"
                  f"观测首帧、末帧及总数 {s['coverage']}。\n")
            if s["gaps"]: print(f"观察空段（含两端） {s['gaps']}。\n")
            if not s["actions"]:
                print("无巡查行动。\n")
                continue
            print("|序号|起舱→目标|候选数|决定|实发|闭合|决定前回执|结算与继任|余量|有效|\n"
                  "|---|---|---|---|---|---|---|---|---|---|")
            for a in s["actions"]:
                result=a["reason"]+(" → "+a["successor"] if a["successor"] else "")
                print(f"|{a['seq']}|{a['origin']}→{a['target']}|{a['candidates'] or '缓存'}|{a['start']}|"
                      f"{a['issued'] or '—'}|{a['end']}|{a['previousSeq'] or '—'}|{result}|"
                      f"{a['remainingToLimit']} / {a['remainingToEnd']}|{'是' if a['valid'] else '否'}|")
            print()


if __name__=="__main__":
    if not __debug__: raise ValueError("Checks must be enabled")
    if sys.argv[1:2]==["--worker"]:
        smoke.collect(*map(Path,sys.argv[2:]),trial=list(schedule()),limits=(350,385),configure=configure)
    elif sys.argv[1:] in ([],["--live"]):
        choice.run(bool(sys.argv[1:]),sys.modules[__name__],"dda-n8.")
    elif sys.argv[1:]==["--history"]:
        print(json.dumps(inventory(),indent=2,sort_keys=True))
    elif sys.argv[1:2]==["--markdown"]:
        render(review(Path(sys.argv[2])))
    elif len(sys.argv)==2 and Path(sys.argv[1]).is_dir():
        print(json.dumps(review(Path(sys.argv[1])),sort_keys=True,indent=2,allow_nan=False))
    else: raise ValueError("Expected --live, --history, evidence directory or no argument")
