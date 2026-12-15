"""Project only a complete, independently replayed observation archive. Never execute a job."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import sys
import zipfile

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent/"validation_modules")]
import inspect_window as frozen
import native_report as base


def signature(row):
    return row["seat"], row["actor"], row["taskId"], row["seq"]


def summarize(z, arm, tag, game):
    index = int(tag[1])
    root = "evidence/run/output/"+tag[0]+"/capture/"
    def rows(key):
        k = key+".jsonl"
        return [base.strict(line) for line in base.pinned(z.read(root+k),arm["raw"][k]).splitlines()]
    data = arm["rounds"][index]["intent"]["authority"]
    result = data["review"]
    auth, graph = rows("authority"+tag[1]), rows("graph"+tag[1])
    base.fields(result,"lane",game=game["game"],mode=game["mode"],rows=len(auth))
    base.eq(rows("authseal"+tag[1]),[data["seal"]],"sidecar seal")
    base.eq(data["seal"]["sha"],arm["raw"]["authority"+tag[1]+".jsonl"],"stream")
    # Count unique commits in the raw G1 stream, even if a lease has no callback.
    tasks = {signature(r): (line,r["data"]["task"]["goal"]) for line,r in base.number(graph) if r["kind"]=="commit"}
    gates = [r for r in auth if r["kind"]=="gate"]
    calls = Counter(signature(r) for r in gates)
    base.eq(len(tasks),game["counts"]["g1.commit"],"unique commits")
    base.eq(len(gates),result["callbacks"],"gates")
    base.eq(len(tasks),result["tasks"],"tasks")
    base.eq(len(result["leases"]),len(tasks),"leases")
    reasons = Counter(r["data"]["reason"] or "eligible" for r in gates)
    base.eq(dict(reasons),result["first"],"first reason")
    base.eq(sum(r["kind"]=="attempt" for r in auth),result["attempts"],"calls")
    matched = Counter()
    for t in result["leases"]:
        k = signature(t)
        base.eq(tasks.pop(k),(t["commit"],t["goal"]),"task identity")
        base.eq(calls.pop(k,0),t["calls"],"gates by task")
        base.require(len(t["tags"])==len(set(t["tags"])),"duplicated task attribute")
        matched.update(t["tags"])
    base.eq(dict(matched),result["byTask"],"task totals")
    base.eq(sum(calls.values()),result["counts"].get("unbound",0),"outside task")
    # Runtime and positions are in two continuous streams. Re-index the reader's
    # game-local line numbers by identity rather than by assuming a fixed preamble.
    for name,idkey,where in (("runtime","episode","callback"),("events","game","motion")):
        numbered = [(i,r) for i,r in base.number(rows(name)) if r[idkey]==game["game"]]
        for item in result["examples"].values():
            if where=="callback":
                a,b = (numbered[i-1] for i in item[where])
                base.eq((a[1]["channel"],b[1]["channel"]),("callback","callback_return"),"response")
                base.eq((a[1]["frame"],a[1]["data"]["seat"]),(item["frame"],item["seat"]),"call")
                item["runtimeLines"]=[a[0],b[0]]
            elif item[where] is not None:
                line, r = numbered[item[where]-1]
                base.fields(r,"motion",tick=item["frame"]+1,kind="life_motion")
                item["eventsLine"]=line
    return result


def report(path,pin):
    full = base.report(path,pin)
    with zipfile.ZipFile(path) as z:
        r = base.strict(z.read("evidence/receipt.json"))
        base.fields(r,"authority review",schema="patrol-authority-audit/1",
                    status="AUTHORITY_DEVELOPMENT_ONLY", evaluation=frozen.DRAFT, trainingEligible=False)
        base.eq(r["study"]["authorityPlan"],sha256((HERE/"PLAN.md").read_bytes()).hexdigest(),"plan")
        base.eq(r["study"]["observer"],sha256((HERE/"authority_reader.py").read_bytes()).hexdigest(),"reader")
        games = full["games"]
        for tag, game in games.items():
            game["auditSeconds"]=r["arms"][tag[0]]["timings"][int(tag[1])]["parentAudit"]
            game["execution"]=summarize(z,r["arms"][tag[0]],tag,game)
        for mode in ("all","active","shadow"):
            subset = [g["execution"] for g in games.values() if mode in ("all",g["mode"])]
            combined = {key:sum(g[key] for g in subset) for key in ("tasks","callbacks","attempts","rows")}
            for key in ("byTask","counts","first","unknownFlags"):
                c = Counter()
                for g in subset:
                    c.update(g[key])
                combined[key]=dict(c)
            full[mode]=combined
    return full


if __name__=="__main__":
    print(json.dumps(report(Path(sys.argv[1]),sys.argv[2]),sort_keys=True,allow_nan=False,indent=2))
