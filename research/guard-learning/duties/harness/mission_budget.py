"""Fixed-cohort paired gates for the two missions. This module never schedules a server."""
from argparse import ArgumentParser
from fractions import Fraction
import json

from harness import pair_budget, paired_design, unseen_starts

ALPHA = {"station":Fraction(1,60),"hunt":Fraction(1,80)}


def required(task,total,lost=0):
    if task not in ALPHA or type(total)!=int or total<=0 or type(lost)!=int or not 0<=lost<=total:
        raise ValueError("Invalid mission, fixed cohort or loss count")
    threshold = paired_design.cutoffs(total,ALPHA[task])
    if lost<len(threshold):
        n = max(threshold[lost],lost+(total+9)//10)
        if n+lost<=total:
            return n


def progress(task,total,done,gained,lost):
    if task not in ALPHA:
        raise ValueError("Unknown mission")
    bound = pair_budget.ceiling(total,done,gained,lost,alpha=ALPHA[task])
    return dict(task=task,alpha=str(ALPHA[task]),requiredGains=required(task,total,lost),**bound)


def historical(task,block=4):
    """Replay the archived fixed schedule. Only already completed pairs influence the bound."""
    if type(block)!=int or block<=0:
        raise ValueError("Expected a positive batch size")
    cohort = {"station":"test","hunt":"hunt"}[task]
    total = pair_budget.COHORTS[cohort][1]
    up = down = 0
    for i,(seed,candidate,baseline) in enumerate(pair_budget.observations(cohort),1):
        up += int(candidate and not baseline)
        down += int(baseline and not candidate)
        if i%block==0 or i==total:
            state = progress(task,total,i,up,down)
            if state["status"]!="continue":
                return dict(lastSeed=seed,unstarted=3*(total-i),**state)


def grid(task,sizes,up,down,block):
    if task not in ALPHA:
        raise ValueError("Unknown mission")
    study = paired_design.PairedDesign(up,down,max(sizes),alpha=ALPHA[task])
    return [dict(gainsWithLosses0to3=[required(task,n,k) if k<=n else None for k in range(4)],
                 **study.budget(n,block)) for n in sizes]


def capacity():
    records = unseen_starts.report()
    strata = {name:records[name]["station"] for name in unseen_starts.route_native.ROOMS}
    count = min(v for values in strata.values() for v in values.values())
    return dict(strata=strata,balancedBlocks=count,total=8*count)


if __name__=="__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--progress",nargs=5,metavar=("TASK","TOTAL","DONE","GAINS","LOSSES"))
    p.add_argument("--rates",nargs=2,type=Fraction,default=(Fraction(1,8),Fraction(0)))
    p.add_argument("--sizes",nargs="+",type=int,default=[8,16,24,32,64,96,128])
    p.add_argument("--block",type=int,default=4)
    p.add_argument("--inventory",action="store_true")
    a = p.parse_args()
    if a.progress:
        print(json.dumps(progress(a.progress[0],*map(int,a.progress[1:]))))
    else:
        result = dict(rates=list(map(str,a.rates)))
        for task,alpha in ALPHA.items():
            result[task] = dict(alpha=str(alpha),history=historical(task,a.block),
                                examples=grid(task,a.sizes,*a.rates,a.block))
        if a.inventory:
            result["stationInventory"] = capacity()
        print(json.dumps(result,indent=2))
