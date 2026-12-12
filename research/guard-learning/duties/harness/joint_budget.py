"""Plan complete batches for a decision requiring both mission endpoints to pass."""
from argparse import ArgumentParser
from fractions import Fraction
import json
from math import comb

from harness.pair_budget import COHORTS, audit, ceiling, paired_p


def needed(total):
    """Minimum baseline losses even with a perfect candidate, for the specified final sample."""
    if type(total) is not int or total<=0:
        raise ValueError("Invalid cohort size")
    # With zero losses for the candidate, the exact p-value is 2/2**gains.
    return max(6,(total+9)//10)


def optimistic(total,base):
    if not 0<=base<=1:
        raise ValueError("Invalid reference probability")
    k = needed(total)
    return sum(comb(total,j)*(1-base)**j*base**(total-j) for j in range(k,total+1))


def decision(first,second,block):
    """Input counts are (planned, done, gains, losses) after complete paired batches."""
    if type(block) is not int or block<1:
        raise ValueError("Invalid batch size")
    bounds = [ceiling(*r) for r in (first,second)]
    if (first[1]!=first[0] and second[1] or
            any(b["left"] and b["completed"]%block for b in bounds)):
        raise ValueError("Expected consecutive complete batches")
    if any(b["status"]=="ruled-out" for b in bounds):
        return dict(action="stop",unstartedRounds=sum(b["left"] for b in bounds)*3,bounds=bounds)
    for i,b in enumerate(bounds):
        if b["left"]:
            return dict(action="run",endpoint=i,nextOpenings=min(block,b["left"]),bounds=bounds)
    return dict(action="review",bounds=bounds)


def historical(order,block):
    """Report only what would be known at the first impossible complete batch."""
    first,second = order
    n,m = COHORTS[first][1],COHORTS[second][1]
    stop = audit(first,block)["first"]
    if stop is None:
        raise ValueError("Historical primary endpoint no longer fails")
    done = stop["completed"]
    check = decision((n,done,stop["gained"],stop["lost"]),(m,0,0,0),block)
    return dict(order=order,plannedRounds=3*(n+m),completedRounds=3*done,**check)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--block",type=int,default=4)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--counts",nargs=8,metavar=("N1","DONE1","UP1","DOWN1","N2","DONE2","UP2","DOWN2"),
                       type=int,help="Pass both endpoints in predeclared order, completed pairs only")
    group.add_argument("--plan",nargs=2,metavar=("N","BASE_RATE"),help="Baseline win rate as decimal or fraction")
    args = parser.parse_args()
    if args.counts:
        print(json.dumps(decision(args.counts[:4],args.counts[4:],args.block)))
    elif args.plan:
        n,p = int(args.plan[0]),Fraction(args.plan[1])
        print(json.dumps(dict(pairs=n,baseline=float(p),necessaryLosses=needed(n),
                              upperProbability=float(optimistic(n,p)))))
    else:
        for order in (("hunt","test"),("test","hunt")):
            print(json.dumps(historical(order,args.block)))
        for label in COHORTS:
            batch = audit(label,args.block)
            n = batch["total"]
            losses = n-batch["actualBaseline"]
            print(json.dumps(dict(name=label,pairs=n,necessaryLosses=needed(n),baselineLosses=losses,
                                  bestP=float(paired_p(losses,0)),hypotheticalUpperProbability=float(
                                      optimistic(n,Fraction(batch["actualBaseline"],n))))))


if __name__=="__main__":
    main()
