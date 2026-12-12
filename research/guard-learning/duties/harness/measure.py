"""Verify the native decisions and compare complete role/seed groups."""
import argparse
import base64
from collections import Counter, defaultdict
import hashlib
import json
import math
from pathlib import Path
import statistics
import struct


def predict(weights, key):
    width = (len(weights) - 21) // 6
    hidden = [math.tanh(weights[j*width] + sum(weights[j*width+i+1] for i in range(width-1)
                                               if key & (1 << i))) for j in range(6)]
    scores = [weights[6*width+7*a] + sum(v * weights[6*width+7*a+j+1] for j, v in enumerate(hidden))
              for a in range(3)]
    return ("Follow", "Anchor", "Patrol")[max(range(3), key=scores.__getitem__)]


def measure(paths, model_path, seeds, compare_follow=False, roles=("hunter","outpost")):
    raw = model_path.read_bytes()
    packed = base64.b64decode(raw.strip(), validate=True)
    if len(packed) not in (252, 276, 300):
        raise ValueError("Unsupported mission model")
    w = struct.unpack("<%df" % (len(packed)//4), packed)
    groups = defaultdict(dict)
    decisions = set()
    native_transitions = Counter()
    for line in (line for path in paths for line in path.read_text().splitlines()):
        r = json.loads(line)
        match = r["seed"], r["role"]
        if r["model"] != hashlib.sha256(raw).hexdigest() or r["arm"] in groups[match]:
            raise ValueError("Mixed weights or duplicate trial")
        if not (r["joined"] == len(r["players"]) > 0 and 0 <= r["creditedDown"] <= r["down"] <= r["joined"]
                and r["required"] and set(r["required"]) <= set(r["defenders"])):
            raise ValueError(f"Invalid roster or down count in {match}")
        final = r["final"]
        all_cleared = all(any(final[str(p)].get(k) for k in ("removed","dead","captured")) for p in r["required"])
        mobile = [final[str(p)] for p in r["players"] if not any(final[str(p)].get(k) for k in ("removed","dead","down"))]
        if ((r["end"] == "cleared") != all_cleared or (r["end"] == "wipe" and mobile)
                or (r["end"] == "withdraw" and not mobile)):
            raise ValueError(f"Terminal state contradicts the native roster in {match}")
        if r.get("search"):
            moves = r["movement"]
            if not moves or moves[0][0] != 0 or moves[-1][0] > r["ticks"] or r["rooms"] != len({h for _,h,_ in moves if h}):
                raise ValueError(f"Incomplete compartment trace in {match}")
        groups[match][r["arm"]] = r
        if r["arm"] == "net":
            for sample in r["trace"]:
                if len(sample) == 7 and int(sample[-2]) >= 0:
                    key = int(sample[-2])
                    if predict(w,key) != sample[-1]:
                        raise ValueError(f"Native inference mismatch in {match}: {sample}")
                    decisions.add((r["role"], key))
                    native_transitions[r["role"], sample[1]] += 1
    expected = {(s,role) for s in seeds for role in roles}
    if set(groups) != expected:
        raise ValueError("Missing or unexpected evaluation seeds")
    for (s,role),g in groups.items():
        fixed = "anchor" if role == "outpost" else "follow"
        arms = {"net", "rule", fixed}
        if role == "outpost" and compare_follow:
            arms.add("follow")
        if set(g) != arms or len({(r["layout"], r["scenario"], len(r["players"]),
                                   len(r["required"]), r.get("search",False), r.get("pressure",False)) for r in g.values()}) != 1:
            raise ValueError(f"Incomplete matched group {s}/{role}")
    print("Verified native decisions in",len(decisions),"distinct role/observation combinations.")
    def score(r):
        if r["role"] == "hunter": return float(r["creditedDown"] > 0)
        return {"wipe":1, "withdraw":0.85, "draw":0, "cleared":-1}[r["end"]]
    for role in roles:
        fixed = "anchor" if role == "outpost" else "follow"
        samples = [groups[s,role] for s in seeds]
        arms = ["net","rule",fixed]
        if role == "outpost" and compare_follow:
            arms.append("follow")
        for arm in arms:
            rows = [g[arm] for g in samples]
            print(role, arm, len(rows), dict(Counter(r["end"] for r in rows)),
                  "attributed down",sum(r["creditedDown"] > 0 for r in rows),
                  "score",round(statistics.mean(score(r) for r in rows),4))
            if all(r.get("search") for r in rows):
                crossed = sum(len({h for _,h,_ in r["movement"] if h}) > 1 for r in rows)
                sight = [min((t[0] for t in r["trace"] if len(t) >= 5 and int(t[2]) > 0), default=None) for r in rows]
                observed = [t for t in sight if t is not None]
                print("  crossed rooms", crossed, "sampled visual contact", len(observed),
                      "median first observed contact in frames", statistics.median(observed) if observed else None)
                if role == "outpost":
                    hit = sum(any(r["final"][str(n)].get("lastattacker") in r["players"] for n in r["defenders"]) for r in rows)
                    disabled = sum(any(any(r["final"][str(n)].get(k) for k in ("dead","down","removed","captured"))
                                       for n in r["required"]) for r in rows)
                    print("  entrant recorded as last attacker on a defender", hit, "required defender disabled at end", disabled)
        for baseline in arms[1:]:
            paired = [score(g["net"])-score(g[baseline]) for g in samples]
            print("vs",baseline,"better / tied / worse:",sum(x>0 for x in paired),sum(x==0 for x in paired),sum(x<0 for x in paired))
    print("Native action transitions", sorted(native_transitions.items()))


if __name__ == "__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("episodes",type=Path)
    p.add_argument("model",type=Path)
    p.add_argument("--outpost-follow", type=Path, help="Require and verify a matched fixed-follow garrison trial for every seed.")
    p.add_argument("--all-baselines", action="store_true", help="The main file includes a fixed-follow garrison trial for every seed.")
    p.add_argument("--roles", nargs="+", choices=["hunter","outpost"], default=["hunter","outpost"])
    p.add_argument("--start",type=int,required=True)
    p.add_argument("--count",type=int,required=True)
    args=p.parse_args()
    paths = [args.episodes] + ([args.outpost_follow] if args.outpost_follow else [])
    measure(paths,args.model,range(args.start,args.start+args.count),bool(args.outpost_follow or args.all_baselines),args.roles)
