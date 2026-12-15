"""Recount throughput, not strength, after the long-wave verifier has accepted the raw run."""
from hashlib import sha256
import json
from pathlib import Path
import sys
from zipfile import ZipFile

TAG = "lw133b9a545cfa"
CHECKPOINT = "d16036959e45b8dff9cd570c904ad2f9548f252bb48d28e99abd2f2ed1f4efe0"
BASELINE = "a45847fbc1e10a6de217fb5d6545f1483cc941a517f0025b765c3ababa849bdc"
STAGES = ("draft", "prepare", "inspect", "execute", "pack", "verify")
COUNTER = 2**52 + (int(TAG[2:], 16) % 2**28)*2**23


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def clock(read):
    intervals = {}
    start = last = 0
    errors = {}
    for stage in STAGES:
        times = []
        system = []
        for action in ("begin", "end"):
            row = read(stage + "." + action + ".json")
            require(row["stage"] == stage and row["action"] == action and
                    (action == "begin" or row["exit"] == 0), "incomplete command")
            # macOS Python 3.9's monotonic_ns() here is process-local. Each stamp
            # is a new process. Only UTC is common to all six external commands.
            value = row["utcNs"]
            if stage in ("execute","pack","verify"):
                system.append(row["systemMonoNs"])
            require(type(value) is int and value > last, "stage clock")
            times.append(value)
            start = start or value
            last = value
        intervals[stage] = (times[-1]-times[0])/1e9
        if system:
            errors[stage] = abs((system[-1]-system[0])/1e9-intervals[stage])
            require(errors[stage]<.01, "clock change")
    elapsed = (last-start)/1e9
    work = sum(intervals.values())
    return dict(stage_s=intervals, elapsed_s=elapsed, work_s=work, gaps_s=elapsed-work,
                clock_difference_s=errors)


def frame_seconds(ranges):
    """Both-lane overlap and elapsed advance. Exclude setup, gates and idle gaps."""
    points = []
    for slots in ranges:
        last = 0
        for a,b in slots:
            require(last <= a < b, "overlapping games in one process")
            points.extend(((a,1),(b,-1)))
            last = b
    last = occupied = 0
    dt = [0.,0.,0.]
    for tick,change in sorted(points):
        dt[occupied] += tick-last
        occupied += change
        last = tick
    return dt[1]+dt[2], dt[2]


def compare(t, baseline, frames, signals, valid):
    require(t > 0 and frames > 0, "empty sample")
    limit = (8*3600)/(baseline["games_h"]*1.10)
    return dict(games_h=28800/t, private_updates_h=14400/t, frames_s=frames/t,
                multi_h=signals*3600/t, valid_h=valid*3600/t,
                games_ratio=28800/t/baseline["games_h"], frames_ratio=frames/t/baseline["frames_s"],
                multi_ratio=signals*3600/t/baseline["multi_h"], limit_s=limit, fast_enough=t<=limit)


def facts(read, receipt):
    """Read each signed decision again. Check all 6 cross-round transitions."""
    slots = []
    pids = []
    for name in ("a","b"):
        prefix = "output/"+name+"/"
        result = read(prefix+"result.json")
        pids.append(result["pid"])
        require(result["deleted"] and result["exit"]==0 and len(result["decisions"])==4, "exit")
        games = []
        for i in range(4):
            d = read(prefix+f"decision{i}.json")
            require(d == result["decisions"][i] and d["index"] == i, "decision mismatch")
            require(not d["guard"]["fault"] and d["guard"]["liveCount"] == 0
                    and d["deferred"]["after"] == 0 and len(d["cohorts"]) == (i+1)*11
                    and not any(x["alive"] for x in d["cohorts"]), "dirty boundary")
            require(0 < d["firstEndpoint"] <= 5400, "endpoint")
            games.append(d)
        slots.append(games)
    require(len(set(pids))==2 and pids==receipt["engine"]["workers"], "process reuse")
    require(len({g["job"] for slot in slots for g in slot})==8, "duplicate game")
    return slots


def pairs(read, receipt, slots, plan, fork):
    """Reconstruct every consumed and retired draw, without importing the model."""
    train = receipt["training"]
    require((train["phase"],train["accepted"],train["updates"])==("COMPLETE",8,4), "incomplete wave")
    cursor, state, model = COUNTER, fork, plan["model"]
    totals = dict(draws=0, multi=0, valid=0, retired=0)
    updates = []
    for i in range(4):
        folder = f"hot/{train['id']}/batch-{i+1:05d}/"
        m = read(folder+"metrics.json")
        require(m["status"]=="PASS" and m["updated"] and m["updates"]==1 and m["denominator"]==2
                and m["step"]==220+i and m["start"]==cursor
                and m["parentState"]==state and m["parentModel"]==model, "training parent")
        cohort = [s[i] for s in slots]
        counts = [d["stats"]["new"] for d in cohort]
        require(m["counts"]==counts and sum(counts)==m["draws"], "draw count")
        used = sorted(cursor+slot+2*k for slot,n in enumerate(counts) for k in range(n))
        end = cursor+2*max(counts)
        require(m["used"]==used and m["next"]==end and
                sorted(used+m["skipped"])==list(range(cursor,end)), "draw retirement")
        for s,name in enumerate("ab"):
            packet = read(f"output/{name}/packet{i}.json")
            require(packet["domain"]==plan["domain"] and packet["slot"]==s and packet["index"]==i
                    and packet["step"]==219+i and packet["game"]==cohort[s]["job"]
                    and packet["state"]==state and packet["start"]==cursor and packet["model"]==model,
                    "packet chain")
        counts = dict(draws=sum(counts),multi=sum(m["multi"]),retired=len(m["skipped"]),
                      valid=sum(d["stats"]["valid"] for d in cohort))
        for k,v in counts.items():
            totals[k]+=v
        updates.append(dict(counts, frames=[d["firstEndpoint"] for d in cohort], step=220+i))
        state, model, cursor = m["childState"],m["childModel"],end
    require(train["parent"]==dict(cursor=cursor,state=state,step=223,model=model) and
            all(train[k]==v for k,v in totals.items()), "final state")
    return totals,updates


def phases(rows, clock, measured, decisions):
    """Use host monotonic stamps for elapsed time. Worker ranges can overlap."""
    intervals = []
    stamps = []
    for index,slot in enumerate(("a","b")):
        track = measured["workers"][index]
        require(track["slot"]==slot and len(track["games"])==4, "worker slot")
        intervals.append([])
        stamps.append([])
        events = rows(slot)
        for g,decision in zip(track["games"],decisions[index]):
            recorded = {}
            for name,n in g["lines"].items():
                ev = events[n-1]
                require(ev["kind"]==name and ev["game"]==g["game"]==decision["job"]
                        and ev["mono"]==g["mono"][name] and ev["pid"]==track["pid"], "event index")
                recorded[name]=ev["mono"]
            a,b = recorded["stage"],recorded["life_endpoint"]
            require(decision["interval"]==[a,b] and recorded["binding"]<=a<b<=recorded["clear"]
                    <=recorded["retention"]<=recorded["round_end"]<=recorded["ack"], "timing")
            intervals[index].append((a,b))
            stamps[index].append(recorded)
    union,overlap = frame_seconds(intervals)
    require(abs(overlap-measured["overlap"])<1e-6, "overlap")
    last = clock["begin"]
    rounds = []
    for i in range(4):
        bind = min(s[i]["binding"] for s in stamps)
        start = min(s[i]["stage"] for s in stamps)
        end = max(s[i]["life_endpoint"] for s in stamps)
        require(last <= bind < start < end <= clock["end"], "pair timing")
        rounds.append(dict(toBind_s=bind-last, setup_s=start-bind, advanceWindow_s=end-start))
        last = end
    return dict(cycles=rounds, tail_s=clock["end"]-last, advanceUnion_s=union, both_s=overlap,
                overlap_s=measured["overlap"])


def prefix_cost(member,read,decisions):
    """Count the rows presented before ACK. Do not infer CPU time from row counts."""
    volume=[]
    for slot, games in zip("ab",decisions):
        base="output/"+slot+"/"
        checked=[]
        for i,d in enumerate(games):
            prefix=read(base+f"prefix{i}.json")
            gate=base+f"gate{i}.ready"
            offer=read(gate)
            release=read(base+f"release{i}.json")
            require(offer["episode"]==d["job"] and prefix["beforeAck"] is True and
                    prefix["index"]==offer["index"]==i and
                    sha256(member(gate)).hexdigest()==prefix["offer"]==release["offer"],
                    "prefix ownership")
            checked.append(dict(check_s=release["sent"]-release["begin"]))
        for name,key,stop in (("events","kind","round_end"),("runtime","channel","positions")):
            digest=sha256()
            i=0
            for n,line in enumerate(member(base+"capture/"+name+".jsonl").splitlines(True),1):
                digest.update(line)
                if json.loads(line)[key]==stop:
                    require(i<4 and digest.hexdigest()==read(base+f"gate{i}.ready")[name]
                            ==read(base+f"prefix{i}.json")[name], "prefix hash")
                    checked[i][name]=n
                    i+=1
            require(i==4,"missing prefix")
        volume.append(checked)
    counts=[sum(l[i]["events"]+l[i]["runtime"] for l in volume) for i in range(4)]
    return dict(inputs=volume,pair_rows=counts,unique=counts[-1],cumulative=sum(counts),
                repeated=sum(counts[:-1]))


def analyze(path, pin, root):
    require(sha256(path.read_bytes()).hexdigest()==pin, "archive")
    base = (root/"capacity.json").read_bytes()
    require(sha256(base).hexdigest()==BASELINE, "reference")
    baseline = json.loads(base)["measured"]
    def meta(name):
        return json.loads((root/name).read_bytes())
    official = meta("official-before.json")
    require(official == meta("official-after.json") and official["head"] == CHECKPOINT
            and not official["inflight"], "publication changed")
    timer = clock(meta)
    with ZipFile(path) as z:
        require(len(set(z.namelist()))==len(z.namelist()),"ambiguous member")
        def member(name):
            return z.read("evidence/run/"+name)
        def read(name):
            return json.loads(member(name))
        def rows(s):
            return [json.loads(x) for x in member("output/"+s+"/capture/events.jsonl").splitlines()]
        receipt = json.loads(z.read("evidence/receipt.json"))
        v = read("pending/request.json")
        study = read("pending/study.json")
        require(receipt["status"]=="PASS_PRIVATE_LONG_WAVE" and receipt["privateUpdates"]==4
                and receipt["officialUpdates"]==0 and not receipt["approvedForTraining"]
                and receipt["distinctGames"]==8 and receipt["slotsSwitched"]==6
                and receipt["request"]==sha256(member("pending/request.json")).hexdigest()
                and receipt["study"]==v["study"]==sha256(member("pending/study.json")).hexdigest()
                and study==meta("plan.json") and study["run"]==TAG and study["opening"]==27255
                and study["domain"]=="long-wave/1/"+TAG and study["cursor"]==COUNTER
                and study["publication"]==CHECKPOINT and study["parent"]==receipt["parent"],
                "receipt or scope")
        slots = facts(read,receipt)
        measurements = receipt["measurements"]
        decisions = [d for slot in slots for d in slot]
        totals,updates = pairs(read,receipt,slots,study,v["fork"])
        times = phases(rows,read("window.json"),measurements,slots)
        frames = sum(d["firstEndpoint"] for d in decisions)
        require(frames==measurements["frames"] and measurements["launchGap"]>=4 and
                0<receipt["runtime"]<=measurements["runSeconds"]<=timer["stage_s"]["execute"] and
                0<receipt["buildSeconds"]<=timer["stage_s"]["prepare"], "stage boundary")
        totals.update(issued=sum(d["stats"]["freshIssued"] for d in decisions),
                      feedback=sum(d["stats"]["freshFeedback"] for d in decisions),
                      early=sum(d["firstEndpoint"]<5400 for d in decisions),
                      frames=frames, games=len(decisions), steps=len(updates))
        stages = {}
        for name,slot in zip(("a","b"),slots):
            stages[name]=[dict(heap=d["guard"]["heap"],rss=d["guard"]["rss"],
                               frames=d["firstEndpoint"],retired=d["deferred"]["stopped"],
                               issued=d["stats"]["freshIssued"]) for d in slot]
        return dict(schema="long-wave-recount/1",source=pin,reference=BASELINE,plan=receipt["study"],
                    receipt=sha256(z.read("evidence/receipt.json")).hexdigest(),
                    times=timer, window_s=receipt["runtime"], privateSteps=updates, totals=totals,
                    comparisons=compare(timer["work_s"],baseline,frames,totals["multi"],totals["valid"]),
                    elapsed=times, lanes=stages, peak=measurements["sampledCombinedPeak"],
                    warnings=measurements["pressureWarnings"], official=official,
                    prefixes=prefix_cost(member,read,slots))


if __name__ == "__main__":
    _,source,expected,timing = sys.argv
    print(json.dumps(analyze(Path(source),expected,Path(timing)),sort_keys=True,separators=(",",":")))
