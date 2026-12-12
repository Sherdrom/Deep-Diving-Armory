"""Calibrate arrival by visible first hop at 2, 4 and 6 seconds. Future motion is a label only."""
import json

GROUPS = ("Fresh", "Repeat")


def observations(log):
    positions = {(t,i):room for t,i,room,*_ in log}
    last = [None, None]
    for t,i,room,deciding,delivered,*path in log:
        if not delivered or t+360>1080:
            continue
        group = GROUPS[last[i]==(t-120,room,path[0])]
        last[i] = t,room,path[0]
        changes = []
        previous = room
        for k in range(1,4):
            at = positions[t+120*k,i]
            if at!=previous:
                changes.append(at)
                previous = at
            yield group,k,not deciding,changes[:1]==path[:1],changes[:2]==path[:2]


def counts(raw):
    groups = {k:dict(n=0,pending=0,hits=[[0]*3 for _ in range(2)]) for k in GROUPS}
    for line in raw.splitlines():
        row = json.loads(line)
        if not row["radio"]:
            continue
        for label,k,pending,head,both in observations(row["log"]):
            r = groups[label]
            if k==1:
                r["n"] += 1
                r["pending"] += pending
            r["hits"][0][k-1] += head
            r["hits"][1][k-1] += both
    return groups


def estimate(groups):
    table = {}
    for label in GROUPS:
        r = groups[label]
        first,second = r["hits"]
        if (not 0<=r["pending"]<=r["n"] or r["n"]<=0 or
                any(len(a)!=3 or sorted(a)!=a for a in (first,second)) or
                not all(0<=b<=a<=r["n"] for a,b in zip(first,second))):
            raise ValueError("Invalid report counts")
        table[label] = [[n/r["n"] for n in a] for a in (first,second)]
    return table


def brier(train, validation):
    """By-message mean squared errors, pooled and conditional in that order."""
    fitted = estimate(train)
    estimate(validation)
    total = sum(r["n"] for r in train.values())
    size = sum(r["n"] for r in validation.values())
    def score(stop,k):
        pooled = sum(r["hits"][stop][k] for r in train.values())/total
        losses = [0.,0.]
        for label in GROUPS:
            r = validation[label]
            hit = r["hits"][stop][k]
            for j,p in enumerate((pooled,fitted[label][stop][k])):
                losses[j] += hit*(1-p)**2+(r["n"]-hit)*p**2
        return [round(loss/size,8) for loss in losses]
    return [[score(stop,k) for k in range(3)] for stop in range(2)]
