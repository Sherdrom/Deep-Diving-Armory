"""Can a recipient tell that a previously announced destination may still need a visit?"""
from collections import Counter
import json
from time import monotonic

from patrol import duet, transit
from station import contact_estimate, junction_delays


def changes(frames,receipts,edges):
    previous = {}
    heard = [set(),set()]
    for sender,t,source,goal,_ in receipts:
        old = previous.get(sender)
        previous[sender] = t,source,goal
        reported = heard[sender]
        reported.add(source)
        if not old:
            continue
        when,origin,target = old
        if not origin or not target or origin==target or goal==target:
            continue
        receiver = frames[1-sender]
        now = receiver[t-1]
        if not 0<t-when<=90:
            reason = "gap"
        elif source==target:
            reason = "reported"
        elif not source or not goal or source==goal:
            reason = "empty"
        elif target in reported:
            reason = "heard"
        elif any(f.room==target for f in receiver[:t]):
            reason = "visited"
        elif now.patrol and now.goal==target:
            reason = "assigned"
        elif (now.room,target) not in edges:
            reason = "far"
        else:
            reason = "adjacent"
        # Outcome-only checks start here. No private path or future observation
        # from the sender is allowed to select the receiver's opportunity.
        short = t+300>len(receiver)
        passed = any(f.room==target for f in frames[sender][when:t-1])
        later = [next((i for i,f in enumerate(track[t:t+300],1) if f.room==target),None) for track in frames]
        yield dict(tick=t,sender=sender,old=target,new=goal,reason=reason,
                   short=short,passed=passed,later=later)


def evaluate(rows,networks):
    records = []
    for r in rows:
        graph = networks[r["layoutHash"]]
        for track in r["tracks"]:
            frames = duet.frames_of(track)
            receipts = duet.receipts(track,frames)
            records.extend((r["seed"],event) for event in changes(frames,receipts,graph))
    adjacent = [(s,e) for s,e in records if e["reason"]=="adjacent"]
    # An observed visit rules out omission even if the rest of the window is censored.
    unseen = [(s,e) for s,e in adjacent if not e["passed"] and not any(e["later"])]
    pending = [(s,e) for s,e in unseen if not e["short"]]
    return dict(tracks=sum(len(r["tracks"]) for r in rows),openings=len({r["seed"] for r in rows}),
                reasons=dict(Counter(e["reason"] for _,e in records)),
                adjacent=len(adjacent),seeds=sorted({s for s,_ in adjacent}),
                passed=sum(e["passed"] for _,e in adjacent),short=sum(e["short"] for _,e in adjacent),
                sourceVisits=sum(bool(e["later"][e["sender"]]) for _,e in adjacent),
                receiverVisits=sum(bool(e["later"][1-e["sender"]]) for _,e in adjacent),
                visited=len(adjacent)-len(unseen),uncertain=len(unseen)-len(pending),
                routes=dict(Counter(e["old"] for _,e in adjacent)),
                pending=len(pending),pendingSeeds=sorted({s for s,_ in pending}))


def verified():
    networks = {junction_delays.MAPS[name]:edges for name,edges in contact_estimate.connections().items()}
    reports = [evaluate(rows,networks) for rows in transit.cohorts(choices=True)]
    if [r["tracks"] for r in reports]!=[64,16,16] or any(r["openings"]!=16 for r in reports):
        raise ValueError("Incomplete receipt cohorts")
    return reports,all(len(r["pendingSeeds"])>=2 for r in reports[1:])


if __name__=="__main__":
    start = monotonic()
    reports,eligible = verified()
    for r in reports:
        print(json.dumps(r))
    print("Sufficient open destinations",eligible)
    print(f"Verified in {monotonic()-start:.2f}s")
