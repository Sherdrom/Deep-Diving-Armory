"""Independent binary64 forward pass for G1. Imports only the standard library."""
from collections import deque
from hashlib import sha256
import json
import math


NODES = ("ownAge ownKnown peerAge peerKnown claimAge claimKnown inverseHops degree "
         "here goal clue width height distance water fire breach combatHeat").split()
SCENE = ("ongoing timeLeft elapsed gap progressKnown progress pathKnown blocked final interval "
         "clueKnown clueAge duration confirmed covered issued").split()
EXTRA = "vitality vitalityKnown oxygen oxygenKnown legalCount anyFreshClaim ammoRatio isSniper isHeavy isGrenadier isMedic isAssault waterSafe".split()
# Kept separate from the producer's architecture loader and tensor declarations.
SHAPES = {
    "encoder1": [83,128,"tanh"], "encoder2": [128,64,"tanh"], "graphContext": [64,16,"tanh"],
    "neighbor1": [68,32,"tanh"], "neighbor2": [64,32,"tanh"],
    "update": [128,64,"sigmoid"], "reset": [128,64,"sigmoid"], "proposal": [128,64,"tanh"],
    "fusion": [160,64,"tanh"], "actor": [116,32,"tanh"], "score": [32,1,"linear"],
    "critic": [64,32,"tanh"], "value": [32,1,"linear"],
}
SIZE = 65298
ZERO = [0.0]*64


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def finite(a):
    return type(a) in (int, float) and math.isfinite(a)


def strict(text):
    def obj(pairs):
        out = dict(pairs)
        require(len(pairs) == len(out), "duplicate key")
        return out

    def real(s):
        number = float(s)
        require(finite(number), "nonfinite")
        return number
    return json.loads(text, object_pairs_hook=obj, parse_constant=real, parse_float=real)


def same(a, b):
    # In particular, IDs/indices in the stream must never be accepted as booleans.
    return json.dumps(a, sort_keys=True, allow_nan=False) == json.dumps(b, sort_keys=True, allow_nan=False)


def match(actual, expected, label, tol=2e-11):
    if type(expected) is list:
        require(type(actual) is list and len(actual) == len(expected), label)
        return max((match(a, b, label, tol) for a,b in zip(actual, expected)), default=0.)
    require(finite(actual) and finite(expected) and abs(actual-expected) <= tol, label)
    return abs(actual-expected)


def check_spec(spec):
    expected = dict(schema="dda.intent-architecture/1", modelSchema="patrol-graph/4",
                    origin="synthetic-navigation/4", nodes=NODES, scene=SCENE, extra=EXTRA,
                    slot="dda.patrol.intent_graph/1", eventSchema="intent-graph/1",
                    inputs=["scene","hereX","regionMeanX","goalX","extra"], layers=SHAPES,
                    region="here_or_inverseHops_positive", aggregate="self_then_mean_neighbors_or_zero",
                    hidden="old_plus_update_times_proposal_minus_old", matrix="rows_output_columns_input_then_bias",
                    fusion=["hidden","hereG","regionMeanG","goalG"],
                    actor=["fused","nodeG","nodeX","isCurrentGoal","isNewClueGoal"],
                    parameters=SIZE, selection=dict(maxLegal=64,candidateOrder="keep_then_original_legal",
                        sameGoal="mask_new_when_keep_is_valid", tie="first_max",
                        empty=dict(index=-1,target=0,goal=None), critic="read_only"))
    for key, value in expected.items():
        require(same(spec[key], value), "architecture "+key)


def model(raw, pin):
    require(sha256(raw).hexdigest() == pin, "model digest")
    m = strict(raw)
    require(set(m) == {"schema","origin","nodes","scene","extra","layers"} and
            m["schema"] == "patrol-graph/4" and m["origin"] == "synthetic-navigation/4", "model ABI")
    require((m["nodes"],m["scene"],m["extra"]) == (NODES,SCENE,EXTRA), "model columns")
    w = m["layers"]
    require(set(w) == set(SHAPES), "layers")
    count = 0
    for key, (ins,outs,_) in SHAPES.items():
        rows = w[key]
        require(type(rows) is list and len(rows) == outs, key+" rows")
        for row in rows:
            require(type(row) is list and len(row) == ins+1 and all(map(finite,row)), key+" columns")
            count += len(row)
    require(count == SIZE, "parameters")
    return w


def fraction(a,b):
    if a is None or b is None:
        return [0.,0.]
    require(finite(a) and finite(b), "sensor")
    if b<=0:
        return [0.,0.]
    return [max(0.,min(a/b,1.)),1.]


def domain(ids, links, here):
    n = len(ids)
    require(n>0 and all(type(v) is int and v>0 for v in ids) and len(set(ids)) == n, "room IDs")
    require(len(links) == n and type(here) is int and 0 <= here < n, "topology")
    for i,near in enumerate(links):
        require(type(near) is list and all(type(j) is int and 0<=j<n and i!=j for j in near)
                and len(set(near)) == len(near), "adjacency")
    require(all(i in links[j] for i,row in enumerate(links) for j in row), "asymmetric graph")
    # The original PatrolRoute distance table stops expanding at six. Keep the full adjacency for GNN.
    dist = {here:0}
    q = deque([here])
    while q:
        i = q.popleft()
        if dist[i]==6:
            continue
        for j in links[i]:
            if j not in dist:
                dist[j] = dist[i]+1
                q.append(j)
    legal = [i for i in range(n) if 1 <= dist.get(i,-1) <= 6 and links[i]]
    require(len(legal) <= 64, "legal size")
    return dist, legal


def mean(rows, width):
    return ([math.fsum(col)/len(rows) for col in zip(*rows)] if rows else [0.]*width)


def forward(w, o, old):
    """o is a pre-decision view. It has no access to a later return, execution, or terminal."""
    ids, links, at, goal = (o[k] for k in ("ids","links","at","goal"))
    dist, legal = domain(ids,links,at)
    x, scene, mask = o["x"], o["scene"], o["mask"]
    require(len(old)==64 and len(scene)==16 and len(x)==len(ids) and
            all(len(row)==18 and all(map(finite,row)) for row in x) and
            all(map(finite,old+scene)) and all(abs(a)<=1 for a in old+scene) and
            all(0<=v<=1 for row in x for v in row), "view dimensions")
    require(goal is None or (type(goal) is int and (goal in legal or goal==at)), "current goal")
    require(scene[0] == int(goal is not None) and scene[8] in (0,1) and
            (not scene[8] or goal==at), "ongoing")
    require(same([ids[i] for i in legal],o["legal"]), "legal order")
    require(type(mask) is list and len(mask)==len(legal) and all(type(v) is bool for v in mask), "mask")
    for i,allowed in zip(legal,mask):
        require(not allowed or (i!=goal and not scene[8]), "masked target")
    for i,row in enumerate(x):
        hops = dist.get(i,0)
        match(row[6:10], [1/hops if hops else 0,min(1,len(links[i])/5),int(i==at),int(i==goal)], "graph features")
        require(row[10] in (0,1) and row[5] in (0,1) and 0<=row[4]<=1, "flag")
    require(sum(r[10] for r in x)<=1, "clue")
    reg = sorted(dist)
    vit = fraction(o["vitality"], o["maximum"])
    oxy = fraction(o["oxygen"],100.)
    fresh = any(x[j][5] and x[j][4]<1 for j in reg)
    extra = vit + oxy + [len(legal)/64., float(fresh),
                         max(0., min(1., float(o.get("ammoRatio", 1.)))),
                         max(0., min(1., float(o.get("isSniper", 0.)))),
                         max(0., min(1., float(o.get("isHeavy", 0.)))),
                         max(0., min(1., float(o.get("isGrenadier", 0.)))),
                         max(0., min(1., float(o.get("isMedic", 0.)))),
                         max(0., min(1., float(o.get("isAssault", 1. if not o.get("isSniper", 0.) and not o.get("isHeavy", 0.) and not o.get("isGrenadier", 0.) and not o.get("isMedic", 0.) else 0.)))),
                         max(0., min(1., float(o.get("waterSafe", 0.))))]
    def block(rows, width):
        return rows[at]+mean([rows[i] for i in reg],width)+(rows[goal] if goal is not None else [0.]*width)
    raw = scene + block(x,18) + extra

    def apply(key, features):
        n,_,fn = SHAPES[key]
        require(len(features)==n, "assembly "+key)
        args = features+[1.]
        out = [math.fsum(a*b for a,b in zip(weights,args)) for weights in w[key]]
        if fn=="linear":
            return out
        if fn=="sigmoid":
            return [.5+.5*math.tanh(.5*t) for t in out]
        return list(map(math.tanh,out))

    e = apply("encoder2", apply("encoder1",raw))
    # Finish the recurrent branch before computing any GNN state.
    z = apply("update", e+old)
    reset = apply("reset", e+old)
    new = apply("proposal", e+[a*b for a,b in zip(old,reset)])
    h = [a+b*(c-a) for a,b,c in zip(old,z,new)]
    ctx = apply("graphContext",e)
    g = [row+ctx for row in x]
    for key in ("neighbor1","neighbor2"):
        g = [apply(key,row+mean([g[j] for j in links[i]],len(row))) for i,row in enumerate(g)]
    fused = apply("fusion", h+block(g,32))
    value = apply("value", apply("critic",fused))[0]

    def score(i):
        keep = float(i==goal)
        v = fused+g[i]+x[i]+[keep,x[i][10]*(1-keep)]
        return apply("score",apply("actor",v))[0]

    all_scores = list(map(score,range(len(ids))))
    scores = [all_scores[i] for i in legal]
    keep_score = None if goal is None else all_scores[goal]
    options = [] if goal is None else [(keep_score,None)]
    options.extend((scores[j],j) for j,allowed in enumerate(mask) if allowed)
    # A quiet guard or a fully cooled-down domain has no selectable task.
    index = max(options,key=lambda pair:pair[0])[1] if options else -1
    if index is None:
        choice, target = "keep",ids[goal]
    elif index < 0:
        choice, target = "empty",None
    else:
        i = legal[index]
        choice, target = ("investigate" if x[i][10] else "patrol"),ids[i]
    return dict(extra=extra, inputs=raw, encoder=e, after=h, nodes=g, fused=fused, scores=scores, allScores=all_scores,
                keepScore=keep_score, value=value, index=index, goal=target, choice=choice)
