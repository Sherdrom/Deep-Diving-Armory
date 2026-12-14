"""Read-only recount. Sidecar-first join and pair enumeration, independent of the event reducer."""
from collections import Counter, defaultdict
from decimal import Decimal
from itertools import combinations, product
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import validate109 as v

def must(ok, why):
    if not ok:
        raise ValueError(why)


def one(items):
    row, = items
    return row


def recount_judge(rnd, z, game, ids, terminal, events):
    if rnd == "107":
        stream = [(r["tick"], [{x["name"]:x["raw"] for x in row["tokens"] if "raw" in x}
                   for item in r["entries"] for row in item["rows"]])
                  for r in v.rows(z, game+"/slices") if r["phase"] == "play"]
    else:
        stream = []
        for r in events:
            if r["game"] == game and r["kind"] == "sample":
                fields = []
                for raw in r["data"]["raw"]:
                    marker, *tokens = raw.split()
                    must(marker == "DDARAID", "marker")
                    fields.append(v.unique([t.split("=",1) for t in tokens]))
                stream.append((r["tick"],fields))
    unknown = 0
    seen_dead = set()
    removed = set()
    must(stream and len(stream)<=181, "sample count")
    for j,(tick,states) in enumerate(stream):
        must(tick == j*30 and [int(s["id"]) for s in states] == ids, "sample clock or roster")
        for i,s in enumerate(states):
            if s["removed"] == "True":
                must(rnd == "108" and i < 2 and i in seen_dead and set(s)=={"id","removed"},
                     "unexplained short reading")
                removed.add(i)
            else:
                must(i not in removed and s["removed"]=="False" and s["dead"] in ("True","False")
                     and s["down"] in ("True","False"),"readback")
                if s["dead"]=="True":
                    seen_dead.add(i)
        e = states[-1]
        win = (e["dead"]=="True" or e["down"]=="True") and int(e["lastattacker"]) in ids[:2]
        dead = [[False,True] if "dead" not in s else [s["dead"]=="True"] for s in states[:2]]
        if any(len(values)>1 for values in dead):
            unknown += 1
        stops = {win or e["dead"]=="True" or tick==5400 or all(values) for values in product(*dead)}
        must(stops == {j==len(stream)-1}, "ambiguous or wrong first terminal")
    must((terminal["ticks"], terminal["win"], terminal["missingHunterTicks"]) == (tick,win,unknown)
         and terminal["trainable"] is False, "terminal mismatch")
    return len(stream)


def prefix(tape, bound, member, reg):
    """Replay only the route packet; all other data is treated as opaque."""
    for i, row in enumerate(tape, 1):
        if i == bound:
            must(row["channel"] == "route_inputs", "wrong observation line")
            c, values = v.project(row["data"], reg)
            must(c["seat"] == member, "seat")
            return v.pad(values,64)
    raise ValueError("prefix absent")


def readback(out):
    receipt = v.decode((out/"receipt.json").read_bytes())
    must(receipt["trainable"] is False and receipt["version"]==v.VERSION and
         receipt["code"]==v.code_pin() and v.encode(receipt["sources"])==v.encode(v.PINS), "provenance")
    names = {"report.json","terminals.json","tensor.jsonl","index.jsonl","choice.jsonl",
             "execution.jsonl","delivery.jsonl"}
    must(set(receipt["outputs"]) == names and {p.name for p in out.iterdir()} == names|{"receipt.json"},
         "artifact set")
    for name in names:
        must(v.digest((out/name).read_bytes())==receipt["outputs"][name], "artifact digest "+name)
    def read(name):
        return [v.decode(line) for line in (out/(name+".jsonl")).read_bytes().splitlines()]
    report = v.decode((out/"report.json").read_bytes())
    terminals = v.decode((out/"terminals.json").read_bytes())
    idx, tensors, labels, execs, prevs = map(read, ("index","tensor","choice","execution","delivery"))
    must(len(terminals)==4 and len(idx)==len(tensors)==len(labels)==len(prevs)==report["rankedRows"] and
         len(execs)==report["executionCount"] and report["trainable"]==0 and report["width"]==64 and
         report["columns"]==list(v.COLUMNS), "counts")
    groups, unions, same = defaultdict(Counter),defaultdict(set),defaultdict(list)
    closures = defaultdict(Counter)
    trace = {}
    count = samples = restored = requests = 0
    seen_groups = defaultdict(set)
    for rnd,(z,old) in v.sources().items():
        events = v.rows(z,"formal/events") if rnd=="108" else []
        for game in v.EPISODES[rnd]:
            d = "formal/" if rnd=="108" else game+"/"
            if rnd=="108":
                cfg = one(j for j in v.decode(z.read("jobs.json")) if j["episode"]==game)
                ids = one(e for e in events if e["kind"]=="stage" and e["game"]==game)["data"]["ids"]
            else:
                cfg = v.decode(z.read(d+"registration.json"))
                ids = cfg["hunters"]+[cfg["entrant"]]
            reg = dict(game=game, opening=cfg["opening"], geometry=cfg["geometry"])
            seen_groups[cfg["opening"],cfg["geometry"]].add(rnd)
            terminal = one(t for t in terminals if t["game"]==game)
            must(terminal["geometry"]==cfg["geometry"] and
                 terminal["scope"]==("PARTIAL-formal-diagnostic" if rnd=="108" else "accepted-development"),
                 "task or outcome scope")
            samples += recount_judge(rnd,z,game,ids,terminal,events)
            tape = v.rows(z,d+"runtime")
            match = [(line,r) for line,r in enumerate(tape,1) if r["episode"]==game]
            by_channel = defaultdict(list)
            for t,r in match:
                by_channel[r["channel"]].append((t,r["data"]))
            rank_rows = v.rows(z,d+"ranks")
            raw_wires = v.rows(z,d+"route_inputs")
            raw_act = v.rows(z,d+"actions")
            actions = {(r["seat"],r["seq"]):r for r in execs if r["game"]==game}
            must(len(actions)==len(by_channel["execution"])==len(by_channel["actions"])==
                 sum(r["episode"]==game for r in raw_act),"actions")
            cb = defaultdict(list)
            for n,q in by_channel["callback"]:
                r, s, t = tape[n-1:n+2]
                must((s["channel"],t["channel"])==("callback_return","seek_return") and
                     s["data"]==t["data"]==q and r["frame"]==s["frame"]==t["frame"] and
                     s["episode"]==t["episode"]==game, "callback return")
                cb[q["seat"],q["seq"]].append([r["frame"],n,n+1,n+2])
                requests+=1
            for (seat,seq),a in actions.items():
                raw = raw_act[a["actionLine"]-1]
                must(tape[a["closeLine"]-1]["data"]==raw and raw["actor"]==seat and raw["episode"]==game
                     and all(a[k]==raw[k] for k in ("seq","origin","target","start","end","issued","outcome",
                                                  "reason","previousSeq","legal")), "receipt identity")
                taps = cb[seat,seq]
                must(taps==a["callbacks"] and len(taps)==raw["requests"] and
                     (taps[0][0] if taps else None)==raw["issued"], "emission")
                if a["legal"] is None:
                    restored+=1
                    must(a["rankRow"] is None and not a["localValid"], "restore became choice")
            must(len(by_channel["route_inputs"])==len(by_channel["ranks"])==
                 sum(r["episode"]==game for r in rank_rows),"rank coverage")
            # A second view strips all labels, all history from both seats, and the entire suffix.
            opaque = [r if r["channel"]=="route_inputs" else None for r in tape]
            for line, envelope in by_channel["route_inputs"]:
                meta, tensor, pick, before = idx[count], tensors[count], labels[count], prevs[count]
                count+=1
                wire = json.loads(envelope["wire"],parse_float=Decimal)
                c = wire["context"]
                seat, seq = c["seat"], c["seq"]
                legal = c["legal"]
                rank = rank_rows[meta["rankRow"]-1]
                act = actions[seat,seq]
                must(meta["round"]==rnd and meta["game"]==game and c["game"]==game and
                     all(meta[k]==val for k,val in c.items()) and meta["routeLine"]==line and
                     meta["rankLine"]==line+1 and raw_wires[meta["routeRow"]-1]==envelope and
                     envelope["binding"]==meta["binding"]==v.digest(envelope["wire"].encode()) and
                     tape[line]["data"]==rank and rank["id"]==ids[int(seat[1])] and
                     rank["legal"]==legal==act["legal"] and type(pick) is int and 0<=pick<len(legal)
                     and legal[pick]==rank["pick"]["actual"]==rank["original"]==act["target"]
                     and act["rankRow"]==meta["rankRow"], "rank and chosen index")
                cur = tape[line-2]["data"]["previous"]
                must(before["game"]==game and before["seat"]==seat and before["call"]==c["call"]
                     and before["beforeLine"]==line-1 and before["frame"]==c["frame"] and
                     before["previousSeq"]==act["previousSeq"]==rank["previousSeq"]==
                     (cur["seq"] if cur else None), "prior receipt")
                if cur is not None:
                    prev=actions[seat,seq-1]
                    must(cur["seq"]==seq-1 and cur==raw_act[prev["actionLine"]-1] and
                         before["closeLine"]==prev["closeLine"]<line-1 and cur["end"]<=c["frame"], "delivery time")
                else:
                    must(before["closeLine"] is None, "made up delivery")
                check_tape = (r if n==line else None for n,r in enumerate(opaque[:line],1))
                must(prefix(check_tape,line,seat,reg) == tensor, "prefix, label or peer dependence")
                forced_suffix = (r if n==line else {"channel":"changed","data":{"pick":-999,"win":None}}
                                 for n,r in enumerate(tape,1))
                must(prefix(forced_suffix,line,seat,reg)==tensor, "modified history")
                values = [tuple(r["values"]) for r in wire["packet"]["rows"]]
                size = len(values)
                must([r["id"] for r in wire["packet"]["rows"]]==legal and
                     tensor["legal"]==[True]*size+[False]*(64-size) and
                     [tuple(map(Decimal,map(str,r))) for r in v.unpad(tensor)]==values,
                     "nonreversible six columns")
                pairs = [(i,j) for i,j in combinations(range(size),2) if values[i]==values[j]]
                diff = [(i,j) for i,j in pairs if rank["scores"][i]!=rank["scores"][j]]
                others = [i for i in range(size) if i!=pick and values[i]==values[pick]]
                duplicate_sets = [[j for j in range(size) if values[i]==values[j]]
                                  for i in range(size) if values[i] not in values[:i] and values.count(values[i])>1]
                early = any(j<pick for j in others)
                must(meta["collision"]==dict(duplicateGroups=duplicate_sets, identicalPairs=len(pairs),
                     differentScorePairs=len(diff), distinct=len(set(values)), others=others, earlier=early),
                     "collision counts")
                sent = bool(cb[seat,seq])
                effective = sent and act["outcome"]!="censored" and size>=2
                must(act["localValid"]==effective,"old local flag")
                for group in (rnd,game,game+"/"+seat):
                    k=groups[group]
                    for name,amount in dict(ranked=1, candidates=size, unselected=size-1, multi=size>1,
                            distinctWithin=len(set(values)), duplicateCalls=bool(pairs), duplicateGroups=len(duplicate_sets),
                            duplicateItems=sum(len(g) for g in duplicate_sets), identicalPairs=len(pairs),
                            differentScorePairs=len(diff), delivered=cur is not None, unsent=not sent,
                            sent=sent,valid=effective,chosenTwin=bool(others),twinSent=sent and bool(others),
                            twinValid=effective and bool(others),earlier=early,earlierSent=early and sent,
                            earlierValid=early and effective).items():
                        k[name]+=int(amount)
                    unions[group].update(values)
                    closures[group][act["outcome"]]+=1
                same[tuple(values)].append([count,pick])
                trace[count]=(rank["scores"],values,pick)
    must(len(seen_groups)==2 and all(s=={"107","108"} for s in seen_groups.values()), "shared geometry")
    must(count==len(idx) and restored==report["restored"], "incomplete")
    must(report["groups"]=={g:dict(c,distinctUnion=len(unions[g]),closures=dict(closures[g]))
                              for g,c in groups.items()}, "group statistics")
    repeat=[l for l in same.values() if len(l)>1]
    must(repeat==report["repeatedOrderedInputs"] and [l for l in repeat if len({p for _,p in l})>1]
         ==report["differentPickForSameOrderedInputs"],"order dependence")
    for key,e in report["examples"].items():
        scores,V,p=trace[e["row"]]
        i,j=e["indices"]
        must(V[i]==V[j]==tuple(map(Decimal,map(str,e["values"]))) and p==e["choice"] and
             scores[i]!=scores[j] and [scores[i],scores[j]]==e["scores"] and
             key==idx[e["row"]-1]["round"]+"/"+("selectedLater" if j==p else
                                               "selectedEarlier" if i==p else "nonwinner"),"example")
    return dict(verified=True,version=v.VERSION,episodes=4,geometryGroups=len(seen_groups),
                receipt=v.digest((out/"receipt.json").read_bytes()),prefixes=count,callbackReturns=requests,
                restored=restored, judgeSamples=samples, trainingEligible=0)


if __name__=="__main__":
    v.lock()
    print(v.encode(readback(Path(sys.argv[1]))).decode(), end="")
