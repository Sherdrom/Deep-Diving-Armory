"""Independent post-capture diagnostic. No policy, gradient or execution entry."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import sys
from zipfile import ZipFile

ARCHIVE = "9079013326a8b944b1df7d264597e7052a546f85fb91bdc3ab8769d91a608180"


def check(test, what):
    if not test:
        raise ValueError(what)


def rows(z, name):
    with z.open(name) as stream:
        for line, raw in enumerate(stream, 1):
            yield line, json.loads(raw)


def insert(index, key, item):
    check(key not in index, "duplicate identity")
    index[key] = item


def task(r):
    return r["game"], r["seat"], r["actor"], r["taskId"], r["seq"]


def analyze(z, root, tag, issued, unsent):
    # Index every seek and end first, including unsampled calls and later frames.
    proposals, choices, returns, ends, sent = {}, {}, {}, {}, set()
    for line, r in rows(z, root + "graph" + tag[1:] + ".jsonl"):
        kind, d = r["kind"], r["data"]
        who = task(r)[:3]
        if kind == "proposal" and d["g3"]["draw"] is not None:
            check(d["g3"]["tag"] == tag and d["g3"]["reason"] in ("open", "cue"), "draw")
            insert(proposals, who + (r["event"],), (line, r))
        elif kind in ("keep", "commit", "return"):
            insert(returns if kind == "return" else choices, who + (d["proposal"],), (line, r))
        elif kind == "end":
            insert(ends, task(r), (line, r))
        elif kind == "seek" and d["sent"] is True:
            sent.add(task(r))
    for key, (pl, p) in proposals.items():
        cl, c = choices[key]
        rl, ret = returns[key]
        start, goal = p["frame"], p["data"]["goal"]
        check(pl < cl < rl and c["frame"] == ret["frame"] == start and
              p["call"] == c["call"] == ret["call"] and task(c) == task(ret) and
              c["data"]["task"]["goal"] == ret["data"]["goal"] == goal, "adoption")
        if c["kind"] == "keep":
            check(p["data"]["choice"] == "keep" and task(c) == task(p), "keep")
            yield "kept", None
            continue
        check(p["data"]["viaRank"] and ret["data"]["ranked"], "new task")
        el, end = ends[task(c)]
        al, action = issued[c["game"], c["seat"], c["seq"]]
        check(rl < el and action["target"] == goal and action["start"] == start, "execution")
        check((task(c) in sent) == (action["issued"] is not None) == (action["requests"] > 0),
              "send evidence")
        if task(c) not in sent:
            unsent[end["data"]["reason"], action["reason"], end["frame"] == start] += 1
        if end["frame"] == start and end["data"]["reason"] == "safety" and task(c) not in sent:
            check(action["issued"] is None and action["requests"] == 0 and
                  action["end"] == start and action["reason"] == "safety" and
                  action["outcome"] == "interrupted", "runtime closure")
            yield "immediateSafety", dict(tag=tag, seat=c["seat"], actor=c["actor"],
                  frame=start, goal=goal, task=c["taskId"], seq=c["seq"], proposal=pl,
                  commit=cl, returned=rl, end=el, runtime=al)
        else:
            yield "sent" if task(c) in sent else "otherUnsent", None


def report(path):
    h = sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    check(h.hexdigest() == ARCHIVE, "unexpected capture")
    counts, cases, unsent = Counter(), [], Counter()
    with ZipFile(path) as z:
        for lane in "abcd":
            root = f"evidence/run/output/{lane}/capture/"
            actions = {}
            for line, r in rows(z, root + "runtime.jsonl"):
                if r["channel"] == "actions":
                    d = r["data"]
                    check(r["episode"] == d["episode"], "episode")
                    insert(actions, (r["episode"], d["actor"], d["seq"]), (line, d))
            for i in range(25):
                for kind, case in analyze(z, root, lane + str(i), actions, unsent):
                    counts[kind] += 1
                    if case:
                        cases.append(case)
    subset = [r for r in cases if r["tag"] == "c12" and r["seat"] == "h1"]
    run = [r for r in subset if 1611 <= r["frame"] <= 1719]
    check([r["frame"] for r in run] == list(range(1611, 1720)) and
          [r["seq"] for r in run] == list(range(83, 192)) and
          all(r["goal"] == 40 and r["actor"] == 6946 for r in run), "c12 sequence")
    return dict(archive=ARCHIVE, samples=sum(counts.values()), classes=counts,
                newTasks=sum(counts.values())-counts["kept"],
                unsent=[dict(end=k[0], closure=k[1], sameFrame=k[2], count=n)
                        for k, n in unsent.items()],
                affected=Counter(r["tag"] for r in cases), c12h1=len(subset),
                sequence=dict(count=len(run), first=run[0], last=run[-1]))


if __name__ == "__main__":
    print(json.dumps(report(Path(sys.argv[1])), sort_keys=True, separators=(",", ":")))
