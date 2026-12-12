"""Rebuild voluntary continuation decisions, selecting only on four training maps."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic

from patrol import contact_history, contact_pair, first_fork, readiness, schedule
from station import resume

FILES = {s:schedule.FILE.with_name(f"continuation-{s}.jsonl") for s in ("train","validation")}
DIGESTS = dict(train="0c5017920fd7238d8690dc17657d7c3181f38ba372bcaa3678ee6b4e396e592c",
               validation="7d7a5490207f0900528297e34773c4f6a57bc832fde380b54a60f55ecb4afc06")


def settings(cal):
    return dict(schedule.settings(resume.verified()),Delivery=cal["parameters"],
                ContactCredit=contact_history.parameters()[0])


def marginal(joint):
    return [sum(joint[i:i+4]) for i in range(0,16,4)]


def verify_table(rows,split,ids,reference,*,fresh=False):
    old = {(r["name"],r["profile"]):r for r in reference if r["split"]==split}
    pending = {(key,i) for key in old for i in ids}
    paired = {(r["name"],r["profile"],r["id"]):r for r in rows}
    if fresh:
        old = {key:paired.get((*key,0),{}) for key in old}
        if not all(old.values()):
            raise ValueError("Missing fresh control")
    for r in rows:
        key = r["name"],r["profile"]
        j,n,v = r["joint"],r["n"],r["id"]
        if (r["split"]!=split or (key,v) not in pending or n!=1638 or n!=old[key]["n"]
            or not schedule.valid_counts(j,16,n)):
            raise ValueError("Incomplete or repeated continuation comparison")
        pending.remove((key,v))
        if [sum(j[i::4]) for i in range(4)]!=[sum(old[key]["joint"][i::4]) for i in range(4)]:
            raise ValueError("Changed original outcomes")
        if v==0 and (not fresh and r["expected"]!=old[key]["exact"][:2] or r["changed"]!=[0,0]):
            raise ValueError("Changed control trajectories")
        if fresh and v==ids[-1]:
            joint = r["paired"]
            if (not schedule.valid_counts(joint,16,n) or (*key,ids[1]) not in paired
                    or [sum(joint[i::4]) for i in range(4)]!=marginal(paired[(*key,ids[1])]["joint"])
                    or marginal(joint)!=marginal(j)):
                raise ValueError("Changed head-to-head continuation outcomes")
            if v==13:
                prior = paired[(*key,12)]
                if (r["expected"][1]!=prior["expected"][1] or r["kept"][1]!=prior["kept"][1]
                        or any(n for m,n in enumerate(joint) if ((m>>1)^(m>>3))&1)
                        or not 0<=r["suffixOnly"]<=n):
                    raise ValueError("One-stop plans or suffix counts changed")
        if any(len(r[k])!=2 for k in ("expected","changed","kept")):
            raise ValueError("Missing message arm")
        for i in (0,1):
            opp,kept,revised = r["kept"][i]
            affected = sum(x for m,x in enumerate(j) if ((m>>i)^(m>>(i+2)))&1)
            if (not 0<=r["expected"][i]<=n or not affected<=r["changed"][i]<=n or
                any(type(x)!=int for x in (opp,kept,revised,r["changed"][i])) or
                not 0<=revised<=kept<=opp<=n*17 or v in (0,4,8) and revised or v%4==3 and kept!=opp):
                raise ValueError("Inconsistent arrivals or route changes")
    if pending:
        raise ValueError("Missing continuation comparison")


def summarize(rows):
    out = []
    for variant in sorted({r["id"] for r in rows}):
        groups = []
        for profile in schedule.PROFILES:
            g = [r for r in rows if (r["profile"],r["id"])==(profile,variant)]
            old = sum(r["expected"][0] for r in rows if (r["profile"],r["id"])==(profile,0))
            full,nxt = map(sum,zip(*(r["expected"] for r in g)))
            joint = list(map(sum,zip(*(r["joint"] for r in g))))
            group = dict(profile=profile,n=sum(joint),hits=[schedule.count(joint,i) for i in range(4)],
                         expected=[old,full,nxt],gain=min(full-old,full-nxt))
            if "kept" in g[0]:
                group["kept"] = [list(map(sum,zip(*(r["kept"][i] for r in g)))) for i in (0,1)]
            groups.append(group)
        out.append(dict(id=variant,groups=groups,margin=min(g["gain"] for g in groups)))
    return out


def choose(results):
    eligible = [r for r in results if r["margin"]>0]
    return max(eligible,key=lambda r:(r["margin"],-r["id"]))["id"] if eligible else None


def read(split,ids):
    raw = FILES[split].read_bytes()
    if sha256(raw).hexdigest()!=DIGESTS[split]:
        raise ValueError("Changed continuation table")
    rows = list(map(json.loads,raw.splitlines()))
    reference = list(map(json.loads,contact_pair.FILE.read_bytes().splitlines()))
    verify_table(rows,split,ids,reference)
    return summarize(rows)


def verified(rebuild=False):
    cal,_ = readiness.verified()
    training = read("train",range(12))
    winner = choose(training)
    if winner is None:
        raise ValueError("No train winner")
    validation = read("validation",[0,winner])
    if rebuild:
        with TemporaryDirectory() as tmp:
            work = Path(tmp)
            graph = first_fork.build_maps(work)
            for split,variant in (("train",None),("validation",winner)):
                params = dict(settings(cal),Choice="continue-"+split,Variant=variant)
                if schedule.run(work,graph,params)!=FILES[split].read_bytes():
                    raise ValueError("Unable to reproduce continuation trial")
    return training,winner,validation,choose(validation)==winner


if __name__=="__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--rebuild",action="store_true")
    start = monotonic()
    training,winner,validation,passed = verified(parser.parse_args().rebuild)
    for r in training:
        print(r["id"],r["margin"])
    print("Selected",winner,"passed",passed)
    print(json.dumps(validation))
    print(f"Verified in {monotonic()-start:.2f}s")
