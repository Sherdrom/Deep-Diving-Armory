"""G3 verifier. No grants, optimizer, engine, imports from the behavior producer, or global cursor."""
from collections import Counter, deque
from hashlib import sha256
import math
from pathlib import Path
import sys
from types import FunctionType

HERE = Path(__file__).resolve().parent
FLAT = (HERE/"modules_reader.py").is_file()
if FLAT:
    sys.path.insert(0,str(HERE))
else:
    sys.path[:0] = [str(HERE.parent/n) for n in ("validation_graph","validation_modules")]

import modules_reader as old
import math_reader
import reference
import stream
from reference import require, finite, match
from modules_reader import eq, fields

CONTRACT = "90c14dab3f5652e36ab36c926d0fd7967cb146d2227f7dc96699383bb558a86a"
TAGS = tuple(f"{lane}{i}" for lane in "abcd" for i in range(25))
SEATS = ("h0","h1")
REASONS = ("empty","forced","open","cue","greedy")
for module,pin in (
    (old,"f74d97b4d5157be3824fa1627e2d81913b5528abedd68a2d9a94f3612a72c279"),
    (math_reader,"f3341d9dde627982faedaf3fed37e685fa0eee2b881b6eb911129c8de1eb0524"),
    (reference,"2133f5de1071246c7d3082be898d9be5442854c8db8737313f939501a86afbb5"),
    (stream,"68fac1eafb8e9518176643b4d8fa071ca6d14331d5922f8723c12f62411e1515")):
    path = Path(module.__file__).resolve()
    require((not FLAT or path.parent==HERE) and sha256(path.read_bytes()).hexdigest()==pin,"G3 reader provenance")


def uniform(tag, seat, draw):
    require(tag in TAGS and seat in SEATS and type(draw) is int and draw>=1,"draw identity")
    raw = sha256(f"dda-g3-first/1|{tag}|{seat}|{draw}".encode("ascii")).digest()
    return ((int.from_bytes(raw[:7],"big") >> 4)+0.5)/(1<<52)


def distribution(*, tag, seat, nextDraw, legal, mask, keep, keepScore, scores, signal, cueUsed):
    """Reconstruct only from the pre-decision state, in keep-then-wire order."""
    require(tag in TAGS and seat in SEATS and type(nextDraw) is int and nextDraw>0 and
            type(cueUsed) is bool, "decision stream")
    require(all(type(v) is list for v in (legal,mask,scores)) and
            len(legal)==len(mask)==len(scores)==len(set(legal))<=64 and
            all(type(n) is int and n>0 for n in legal) and all(map(finite,scores)) and
            all(type(b) is bool for b in mask), "G3 legal")
    require((keep is None and keepScore is None) or
            (type(keep) is int and keep>0 and finite(keepScore)), "keep identity")
    if signal is not None:
        require(type(signal) is dict and type(signal["goal"]) is int and signal["goal"]>0 and
                all(type(signal[k]) is bool for k in ("confirmed","covered")),"signal")
    clue = None if signal is None else signal["goal"]
    items = [] if keep is None else [(None,keep,"keep",keepScore)]
    for index,room in enumerate(legal):
        if mask[index]:
            require(keep!=room,"duplicate keep action")
            items.append((index,room,"investigate" if room==clue else "patrol",scores[index]))
    require(items or not legal,"nonempty_domain_without_choice")
    cue = (keep is not None and not cueUsed and signal is not None and signal["confirmed"] and
           not signal["covered"] and any(k=="investigate" for _,_,k,_ in items))
    if not items:
        why="empty"
    elif len(items)==1:
        why="forced"
    elif keep is None:
        why="open"
    else:
        why="cue" if cue else "greedy"

    draw=u=chosen=logp=None
    p=[0.]*len(legal)
    pk=None if keep is None else 0.
    if why=="empty":
        index,room,kind=-1,None,"empty"
    else:
        if why in ("open","cue"):
            draw=nextDraw
            u=uniform(tag,seat,draw)
            size=Counter(k for _,_,k,_ in items)
            logits=[v-math.log(size[k]) for _,_,k,v in items]
            high=max(logits)
            weights=[math.exp(v-high) for v in logits]
            total=math.fsum(weights)
            probs=[v/total for v in weights]
            pick=len(items)-1
            cdf=0.
            for j,prob in enumerate(probs):
                cdf+=prob
                if cdf>u:
                    pick=j
                    break
        else:
            pick=max(range(len(items)),key=lambda j:items[j][3])
            probs=[float(i==pick) for i in range(len(items))]
        for (i,_,_,_),prob in zip(items,probs):
            if i is None:
                pk=prob
            else:
                p[i]=prob
        index,room,kind,_=items[pick]
        chosen=probs[pick]
        require(chosen>0,"zero-probability action")
        logp=math.log(chosen)
    return dict(choice=kind,index=index,goal=room,g3=dict(schema="intent-behavior/1",contract=CONTRACT,
                tag=tag,reason=why,draw=draw,u=u,pKeep=pk,p=p,chosenProb=chosen,logProb=logp))


def check_evidence(got, expected):
    require(type(got) is dict and got.keys()==expected.keys(),"behavior fields")
    worst=0.
    for k,v in expected.items():
        x=got[k]
        if k in ("schema","contract","tag","reason","draw","u") or v is None:
            eq(x,v,"behavior "+k)
            continue
        if k=="p":
            require(type(x) is list and len(x)==len(v),"probability length")
            pairs=zip(x,v)
        else:
            pairs=[(x,v)]
        for actual,target in pairs:
            require(finite(actual),"not a number")
            if k!="logProb":
                require(0<=actual<=1 and (target!=0 or actual==0) and (target!=1 or actual==1),
                        "invalid probability")
            worst=max(worst,match(actual,target,"behavior "+k))
    return worst


class Replay:
    """Created once per game. Neither a later outcome nor the proposal supplies the policy inputs."""
    def __init__(self,tag):
        require(tag in TAGS,"tag")
        self.tag=tag
        self.used=set()
        self.counts={s:Counter() for s in SEATS}
        self.error=0.

    def decide(self, seat, obs, result, row):
        n=self.counts[seat]
        old_task=obs["task"]
        keep=obs["ids"][obs["goal"]] if obs["goal"] is not None else None
        key=None
        if keep is not None:
            require(old_task and old_task["goal"]==keep,"keep task")
            key=(seat,old_task["id"],old_task["seq"])
        wanted=distribution(tag=self.tag,seat=seat,nextDraw=n["open"]+n["cue"]+1,legal=obs["legal"],
                            mask=obs["mask"],keep=keep,keepScore=result["keepScore"],scores=result["scores"],
                            signal=obs["signal"],cueUsed=key in self.used)
        evidence=wanted.pop("g3")
        fields(row["data"],"behavior choice",**wanted)
        self.error=max(self.error,check_evidence(row["data"]["g3"],evidence))
        reason=evidence["reason"]
        n[reason]+=1
        if reason=="cue":
            self.used.add(key)
        return dict(result,**wanted)

    def stats(self):
        def summarize(n):
            return dict(decisions=sum(n.values()),draws=n["open"]+n["cue"],reasons={k:n[k] for k in REASONS})
        return dict(summarize(sum(self.counts.values(),Counter())),schema="intent-behavior-review/1",
                    contract=CONTRACT,tag=self.tag,maxError=self.error,
                    bySeat={seat:summarize(n) for seat,n in self.counts.items()})


def bind(fn,**scope):
    # Private function namespace. No process-wide changes to the G1 or G2 readers.
    return FunctionType(fn.__code__,dict(fn.__globals__,**scope),fn.__name__,fn.__defaults__,fn.__closure__)


def review_game(*,tag,game,mode,actors,graph,modules,joint,intent,point,runtime,events,records,g1,g2):
    require(mode=="active" and type(records) is list and type(game) is str and game,"G3 active game")
    replay=Replay(tag)
    selected={}
    require(tag in TAGS and game.endswith(f"-{tag[0]}-{tag[1:]}-L"),"slot/game")
    turns={}
    for r in graph:
        who,k,d=r["seat"],r["kind"],r["data"]
        require(("g3" in d)==(k=="proposal"),"behavior placement")
        if k=="observation":
            require(who not in turns,"overlapping snapshots")
            turns[who]=[r]
        elif k in ("proposal","rank_bind","commit","keep","empty"):
            require(who in turns,"unowned behavior")
            turns[who].append(r)
        elif k=="return" and who in turns:
            chain=turns.pop(who)
            require(len(chain)>=2 and chain[1]["kind"]=="proposal","missing decision")
            obs,p=chain[:2]
            choice=p["data"]["choice"]
            seq=["observation","proposal"]
            if choice!="keep":
                seq.append("rank_bind")
            seq.append("commit" if choice in ("patrol","investigate") else choice)
            eq([row["kind"] for row in chain],seq,"G3 adoption order")
            if choice!="keep":
                eq(chain[2]["data"]["choice"],choice,"ranked intention")
            last=chain[-1]["data"]
            if choice=="keep":
                match(last["deadline"],obs["data"]["deadline"],"keep extended")
            elif choice!="empty":
                eq(last["before"],obs["data"]["task"],"prior task")
                eq(last["task"]["kind"],choice,"adopted intention")
    require(not turns,"unfinished decision")

    def follow(w,key,s,actor,branch,rows,calls,seen,stats):
        proposals=deque(r for r in rows if r["kind"]=="proposal")
        def predict(brain,obs,h):
            result=reference.forward(brain,obs,h)
            require(proposals,"missing G3 proposal")
            r=proposals.popleft()
            result=replay.decide(s,obs,result,r)
            selected[s,r["event"]]={k:result[k] for k in ("goal","choice","index")}
            return result
        error=bind(stream.follow,forward=predict)(w,key,s,actor,branch,rows,calls,seen,stats)
        require(not proposals,"extra G3 proposals")
        return error

    class Reader(old.Reader):
        def check_graph(self,r):
            super().check_graph(r)
            if r["kind"]=="proposal":
                key=(r["seat"],r["event"])
                # G2 must see the sampled goal's node, even when the old argmax differs.
                self.mind[key][1].update(selected.pop(key))

    checked=bind(old.audit,follow=follow,Reader=Reader)(game=game,mode=mode,actors=actors,graph=graph,
            modules=modules,joint=joint,intent=intent,point=point,runtime=runtime,events=events,
            records=records,g1=g1,g2=g2)
    require(not selected and checked["graph"].get("proposal",0)==replay.stats()["decisions"],"unjoined G3")
    return dict(checked,behavior=replay.stats())
