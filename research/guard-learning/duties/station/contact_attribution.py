"""Exploratory role check on the same openings. Never feed referee labels to NPCs."""
from collections import Counter
import json

from station import contact_estimate as estimate, contact_frames as frames


def compare(rows,team_points):
    edges = estimate.connections()
    reports = {}
    for name,roles in (("pair",(0,1)),("resident",(0,)),("hunter",(1,)),("ordinary",(3,))):
        counts = estimate.training(edges,roles)
        errors,values = estimate.evaluate(rows,edges,counts,roles)
        missing = Counter()
        for row in rows:
            seed = row["seed"]
            team = {t:y for t,_,y,_,_ in team_points[seed]}
            separate = [v["guest"] for v in frames.cases([row]) if not v["initial"]]
            if not separate and values[seed]:
                raise ValueError("Visitor changed when dropping an observer")
            for t,_,y,_,_ in values[seed]:
                true = any(a in roles and j==separate[0] and tick<=t
                           for tick,a,j,_,_ in row["frames"]["visits"])
                if y!=true or y>team[t]:
                    raise ValueError("Observation assigned to the wrong NPC")
                missing[seed] += team[t]-y
        for start,group in errors.items():
            group["teamOnly"] = sum(missing[i] for i in range(start,start+8))
        strata = [[counts[1080,i,1],counts[1080,i,1]+counts[1080,i,0]] for i in range(3)]
        reports[name] = dict(trainingAt18=strata,groups=errors)
    return reports


if __name__=="__main__":
    batches,report = frames.archive()
    for role,result in compare(batches["new"],report["bySeed"]).items():
        print(role,json.dumps(result))
