"""Offline BCL adapter. Fabricated events are restricted to this test driver."""
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from authority_reader import check, review_authority


def load(folder, full=False):
    def rows(name):
        path = folder/(name+".jsonl")
        return list(map(json.loads, path.read_bytes().splitlines())) if path.exists() else []

    game = "bcl_"+folder.name
    tapes = {n:rows(n) for n in ("runtime","graph","modules","joint","authority")}
    raw = rows("events")
    wires = {v["data"]["binding"]:n for n,v in enumerate(tapes["runtime"],1) if v["channel"]=="route_inputs"}
    records = []
    for n,r in enumerate(raw,1):
        if r["kind"]!="choice":
            continue
        d = r["data"]
        line = wires[d["ticket"]["binding"]]
        legal = json.loads(tapes["runtime"][line-1]["data"]["wire"])["context"]["legal"]
        records.append(dict(ticket=d["ticket"], actual=d["target"], source=d["source"],
                            counter=None, sample=None, input=line, choice=n, proposal=n-1, legal=legal))
    if full:
        root = Path(__file__).resolve().parents[1]
        sys.path[:0] = [str(root/"validation_modules"), str(root/"validation_graph")]
        from modules_reader import review_game
        review_game(game=game, mode=folder.parent.name, actors=[31,52], graph=tapes["graph"],
                    modules=tapes["modules"], joint=tapes["joint"], intent=rows("intent"),
                    point=rows("point"), runtime=tapes["runtime"], events=raw, records=records,
                    g1=(root/"intent_graph/model.json").read_bytes(),g2=(root/"intent_modules/model.json").read_bytes())
    # The pure-library fixtures lack a world. Only create test stubs for the motion join.
    position = defaultdict(dict)
    for row in tapes["authority"]:
        if row["kind"]=="next" and row["data"]["body"]:
            b = row["data"]["body"]
            point = dict(id=row["actor"], x=b["x"], y=b["y"], hull=b["hull"] or 0)
            check(point==position[row["frame"]].setdefault(row["actor"],point), "conflicting fixture position")
    events = [dict(kind="life_motion", tick=tick, game=game, data=dict(positions=list(by_id.values())))
              for tick,by_id in sorted(position.items())]
    if folder.name == "ladder_dead":
        events.append(dict(kind="life_end", game=game, tick=2, data=dict(key=dict(id=31))))
    if folder.name == "ladder_gone":
        events.append(dict(kind="life_removed", game=game, tick=2, data=dict(key=dict(id=31))))
    if folder.name == "ladder_stop":
        events.append(dict(kind="life_motion", game=game, tick=1, data=dict(positions=[])))
    return dict(game=game,mode=folder.parent.name,actors=[31,52],events=events,records=records,**tapes)


def run(root):
    total = Counter()
    reports = {}
    extra = (root/"extra").is_dir()
    for mode in ("active","shadow"):
        cases = sorted(x for x in (root/mode).iterdir() if x.is_dir())
        if extra:
            cases.extend(sorted(x for x in (root/"extra"/mode).iterdir() if x.is_dir()))
        check(len(cases)==len({p.name for p in cases})==(46 if extra else 44), "fixture coverage")
        for case in cases:
            try:
                result = review_authority(**load(case, full=True))
            except Exception:
                print(mode,case.name,file=sys.stderr)
                raise
            reports[mode+"/"+case.name] = result
            for field in ("rows","tasks","callbacks","attempts"):
                total[field] += result[field]
    check(total["callbacks"]==(296 if extra else 294), "fixture callback coverage")
    return dict(schema="authority-bcl-only/1", cases=len(reports), stubMotion=True, **total,
                digest=sha256(json.dumps(reports,sort_keys=True,allow_nan=False).encode()).hexdigest())


if __name__ == "__main__":
    print(json.dumps(run(Path(sys.argv[1])),sort_keys=True))
