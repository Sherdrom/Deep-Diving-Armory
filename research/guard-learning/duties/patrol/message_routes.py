"""Compare route detail with the origin and destination actually received in native trials."""
from collections import Counter, defaultdict
from statistics import mean
from time import monotonic

from patrol import duet, transit

FILE = transit.FILE.with_name("message-routes.json")
HORIZONS = (120,240,360)
LEVELS = ("destination","repeat","ready","path")


def samples(rows):
    for row in rows:
        for track in row["tracks"]:
            frames = duet.frames_of(track)
            previous = {}
            for sender,t,room,goal,path in duet.receipts(track,frames):
                prior = previous.get(sender)
                previous[sender] = t,room,goal
                actor = frames[sender]
                if not room or not goal or room==goal or t+HORIZONS[-1]>len(actor):
                    continue
                repeat = prior is not None and 0<t-prior[0]<=90 and prior[1:]==(room,goal)
                route = path.changes(room,goal)[:4]
                key = row["layoutHash"],room,goal,repeat,bool(route),route
                visits = tuple({f.room for f in actor[t:t+duration]}-{room} for duration in HORIZONS)
                if 0 in visits[-1]:
                    raise ValueError("Unobserved room in forecast window")
                yield row["seed"],key,visits


def fit(records):
    # Each group contributes one vote per opening, irrespective of report frequency.
    groups = defaultdict(lambda:defaultdict(list))
    children = defaultdict(set)
    for seed,key,visits in records:
        for depth in range(1,len(key)+1):
            groups[key[:depth]][seed].append(visits)
            children[key[:depth-1]].add(key[depth-1])
    model = {}
    for key in sorted(groups,key=len):
        parent = model.get(key[:-1])
        if parent is not None and len(children[key[:-1]])==1:
            model[key] = parent
            continue
        blocks = groups[key]
        forecasts = []
        for i in range(len(HORIZONS)):
            values = Counter(parent[i]) if parent else Counter()
            for rows in blocks.values():
                hits = Counter(k for v in rows for k in v[i])
                values.update({k:n/len(rows) for k,n in hits.items()})
            weight = len(blocks)+int(parent is not None)
            forecasts.append({k:v/weight for k,v in values.items()})
        model[key] = forecasts
    return model


def predict(model,key,depth):
    while depth and key[:depth] not in model:
        depth -= 1
    if not depth:
        raise ValueError("Map missing from training")
    return model[key[:depth]]


def loss(predicted,actual,source):
    return sum((predicted.get(k,0)-int(k in actual))**2 for k in sorted((predicted.keys()|actual)-{source}))


def paths(records):
    routes = defaultdict(set)
    for _,key,_ in records:
        routes[key[:3]].add(key[-1])
    return routes


def describe(records,reference):
    routes = paths(records)
    known = wrong = 0
    for _,key,_ in records:
        options = reference.get(key[:3],set())-{()}
        if key[-1] and len(options)==1:
            known += 1
            wrong += int(key[-1] not in options)
    return dict(messages=len(records),openings=len({r[0] for r in records}),pairs=len(routes),
                valid=sum(int(k[4]) for _,k,_ in records),
                ambiguous=sum(len(s-{()})>1 for s in routes.values()),
                both=sum(() in s and len(s)>1 for s in routes.values()),known=known,wrong=wrong)


def score(records,model):
    out = {}
    for level,name in enumerate(LEVELS,3):
        blocks = defaultdict(list)
        for seed,key,visits in records:
            prediction = predict(model,key,level)
            values = [loss(p,y,key[1]) for p,y in zip(prediction,visits)]
            blocks[seed].append(values)
        by_seed = [[mean(column) for column in zip(*rows)] for rows in blocks.values()]
        errors = list(map(mean,zip(*by_seed)))
        out[name] = dict(byHorizon=errors,overall=mean(errors))
    return out


def sensitivity(records,model):
    batches = defaultdict(list)
    for row in records:
        batches[row[0]].append(row)
    gains = []
    for batch in batches.values():
        errors = score(batch,model)
        gains.append(errors["repeat"]["overall"]-errors["ready"]["overall"])
    return dict(better=sum(g>0 for g in gains),equal=gains.count(0),worse=sum(g<0 for g in gains),
                worstDropOne=min((sum(gains)-g)/(len(gains)-1) for g in gains))


def evaluate():
    training,original,base = [list(samples(batch)) for batch in transit.cohorts(choices=True)]
    keys = [{r[0] for r in records} for records in (training,original,base)]
    if any(left & right for left,right in ((keys[0],keys[1]),(keys[0],keys[2]),(keys[1],keys[2]))):
        raise ValueError("Opening used twice")
    model = fit(training)
    reference = paths(training)
    out = dict(training=describe(training,{}))
    for name,records in (("original",original),("base",base)):
        meta = describe(records,reference)
        errors = score(records,model)
        passed = meta["openings"]>=8 and errors["ready"]["overall"]<errors["repeat"]["overall"]
        out[name] = dict(summary=meta,errors=errors,passed=passed,sensitivity=sensitivity(records,model))
    return out


def verified():
    result = evaluate()
    if FILE.read_text()!=transit.serialize(result):
        raise ValueError("Route information results changed")
    return result


if __name__=="__main__":
    start = monotonic()
    print(transit.serialize(verified()))
    print(f"Verified in {monotonic()-start:.2f}s")
