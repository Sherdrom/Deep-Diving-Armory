"""Offline referee only. Predict recorded first sight by a deadline on a fixed trajectory."""
from collections import Counter
from statistics import mean
from zipfile import ZipFile

from patrol import reach
from patrol.station_draws import mobile
from station.second_contact import STATION, paired_rows
from station.survey import samples


RESIDENTS = (0,1,3)
VISITORS = (2,4)


def active_rooms(ids,state):
    return [state[i]["hull"] if mobile(state[i]) else 0 for i in ids]


def connections():
    with ZipFile(STATION) as archive:
        networks = reach.networks(reach.read(archive,"network"))
    return {name:{(room,nodes[j][0]) for room,_,links in nodes.values() for j in links
                  if room!=nodes[j][0]} for name,nodes in networks.items()}


def points(row,edges,observers=RESIDENTS):
    """Only sampled occupied rooms define groups. A native cumulative sight is the label."""
    ids = list(map(str,row["ids"]))
    proximity = 2
    marks = False
    for t,state,nav,_ in samples(row):
        if t>1080:
            break
        at = active_rooms(ids,state)
        if not t:
            # Keep the same visitor even when scoring only a subset of the team.
            team = set(at[k] for k in RESIDENTS)-{0}
            separate = [j for j in VISITORS if at[j] and at[j] not in team]
            if not separate and all(at[j] for j in VISITORS):
                return  # No initially separate visitor. Preserve the opening with no score.
            if len(separate)!=1 or not all(at):
                raise ValueError("Expected an active roster and at most one separate visitor")
            j = separate[0]
        team = set(at[k] for k in observers)-{0}
        marks |= any(int(ids[j]) in nav[ids[i]].observed for i in observers if ids[i] in nav)
        if t%120 or not at[j] or not team:
            continue
        if at[j] in team:
            proximity = 0
        elif any((k,at[j]) in edges for k in team):
            proximity = min(proximity,1)
        if t:
            yield t,proximity,int(marks)


def training(edges,observers=RESIDENTS):
    groups = Counter()
    seeds = set()
    for row in paired_rows():
        if row["arm"]!="patrol":
            continue
        seeds.add(row["seed"])
        for t,d,label in points(row,edges[row["fixture"]["layout"]],observers):
            for k in ("all","shared" if d==0 else "apart",d):
                groups[t,k,label] += 1
    if seeds!=set(range(21000,21016))|set(range(21600,21616)):
        raise ValueError("Mismatched hand-written reference")
    return groups


def predictions(groups,t,d):
    def rate(key,backup=None):
        a,b = groups[t,key,0],groups[t,key,1]
        if not a+b:
            if backup is None:
                raise ValueError("Empty training time step")
            return backup,1
        return (1+b)/(2+a+b),0
    pooled,_ = rate("all")
    near,first = rate("shared" if d==0 else "apart",pooled)
    split,second = rate(d,near)
    return (int(d==0),near,split),(first,second)


def evaluate(rows,edges,groups,observers=RESIDENTS):
    seeds = {}
    for row in rows:
        seed = row["seed"]
        if seed in seeds or row["arm"]!="patrol":
            raise ValueError("Unexpected candidate or duplicate seed")
        values = []
        for t,d,label in points(row,edges[row["fixture"]["layout"]],observers):
            scores,empty = predictions(groups,t,d)
            values.append([t,d,label,list(scores),list(empty)])
        seeds[seed] = values
    summaries = {}
    for start in (22400,22408):
        batch = [seeds[i] for i in range(start,start+8) if seeds[i]]
        if not batch:
            raise ValueError("No eligible held-out openings")
        losses = [mean(mean((p[i]-y)**2 for _,_,y,p,_ in b) for b in batch) for i in range(3)]
        summaries[start] = dict(n=len(batch),samples=sum(map(len,batch)),errors=losses,
            empty=[sum(r[-1][i] for b in batch for r in b) for i in range(2)],
            passed=len(batch)>=6 and losses[2]<min(losses[:2]))
    return summaries,seeds
