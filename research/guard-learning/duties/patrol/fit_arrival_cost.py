"""Estimate time to the assigned compartment using native single-volunteer radio trials."""
import gzip
from collections import deque
from functools import lru_cache
import hashlib
import json
import math
from pathlib import Path
import sys
from xml.etree import ElementTree

from patrol.handoff import MOD, NEAREST, TEST, TRAIN, check_received, grouped, reply_fields, rows_at, training_groups
from harness.maps import rooms


@lru_cache(None)
def geometry(name):
    with gzip.open(MOD / "sub" / (name + ".sub")) as src:
        hulls = ElementTree.parse(src).getroot().findall("Hull")
    centers, ids = [], []
    for h in hulls:
        x,y,w,height = map(float,h.get("rect").split(","))
        centers.append((x+w/2,y-height/2))
        ids.append(int(h.get("ID")))
    return ids,centers,rooms(name)


def features(f,role):
    ids,centers,graph = geometry(f["layout"])
    start,goal = [ids.index(f[k]) for k in (role,"goal")]
    dist = {start:0}
    queue = deque([start])
    while queue and goal not in dist:
        at = queue.popleft()
        for j in graph[at]:
            if j not in dist:
                dist[j] = dist[at]+1
                queue.append(j)
    x,y = (abs(a-b)/600 for a,b in zip(centers[start],centers[goal]))
    return [1., float(dist[goal]), x, y]


def examples(rows,training):
    if training:
        training_groups(rows)
    else:
        grouped(rows,TEST,("current","nearest","learned"))
    pairs = set()
    samples = []
    for r in rows:
        if r["arm"] not in (("01","10") if training else ("nearest",)):
            continue
        if not training:
            check_received(r["fixture"],NEAREST,r["initial"])
        assignments = [reply_fields(s,"assign")["assign"] for s in r["initial"]]
        if sum(assignments) != 1 or len(r["movement"]) != 24:
            raise ValueError("Expected one designated inspector and 24 native samples")
        i = assignments.index(1)
        role = ("elite","hunter")[i]
        key = (r["seed"],role)
        if key in pairs:
            raise ValueError("Repeated inspector")
        pairs.add(key)
        elapsed = next(((t+1)*.5 for t,room in enumerate(r["movement"]) if room[i] == r["fixture"]["goal"]),12.)
        samples.append((features(r["fixture"],role),elapsed))
    if training and pairs != {(s,role) for s in TRAIN for role in ("elite","hunter")}:
        raise ValueError("Incomplete development set")
    if not training and (len(pairs) != len(TEST) or {s for s,_ in pairs} != set(TEST)):
        raise ValueError("Incomplete transfer set")
    return samples


def predict(x,w):
    return min(12., max(.5,sum(a*b for a,b in zip(x,w))))


def fit(samples):
    # A nonnegative linear neuron; targets are first sampled arrival times capped at 12 seconds.
    w = [0.] * len(samples[0][0])
    for _ in range(2000):
        previous = w.copy()
        for i in range(len(w)):
            residual = sum(x[i]*(y-sum(a*b for a,b in zip(x,w))+x[i]*w[i]) for x,y in samples)
            denominator = sum(x[i]**2 for x,_ in samples) + (.05*len(samples) if i else 0.)
            w[i] = max(0.,residual/denominator) if denominator else 0.
        if max(abs(a-b) for a,b in zip(previous,w)) < 1e-9:
            break
    return w


def main(training, transfer):
    training_rows, transfer_rows = rows_at(training),rows_at(transfer)
    train = examples(training_rows,True)
    test = examples(transfer_rows,False)
    if training_rows[0]["build"] != transfer_rows[0]["build"]:
        raise ValueError("Calibration and transfer must use the same native build")
    models = {}
    for name,project in (("mean",lambda x:x[:1]), ("hops",lambda x:x[:2]),
                         ("straight",lambda x:[1.,math.hypot(*x[2:])]), ("geometry",lambda x:x)):
        weights = fit([(project(x),y) for x,y in train])
        def metrics(data):
            errors = [predict(project(x),weights)-y for x,y in data]
            return {"mae":sum(map(abs,errors))/len(errors),"rmse":math.sqrt(sum(e*e for e in errors)/len(errors))}
        models[name] = dict(weights=weights,train=metrics(train),transfer=metrics(test))
    print(json.dumps(dict(trainingSha256=hashlib.sha256(training.read_bytes()).hexdigest(),
                          transferSha256=hashlib.sha256(transfer.read_bytes()).hexdigest(),
                          training=len(train),transfer=len(test),arrivedBefore12Seconds=[
                              sum(t < 12 for _,t in group) for group in (train,test)],models=models),indent=2))


if __name__ == "__main__":
    main(*map(Path,sys.argv[1:]))
