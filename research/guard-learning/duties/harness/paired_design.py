"""Plan fixed paired cohorts under hypothetical candidate-only and baseline-only win rates."""
from argparse import ArgumentParser
from fractions import Fraction
from functools import lru_cache
import json
from math import fsum

from harness.pair_budget import paired_p


@lru_cache(maxsize=8,typed=True)
def cutoffs(limit,alpha=Fraction(1,20)):
    """Minimum gains for each number of losses, before imposing the 10-point condition."""
    if type(limit)!=int or limit<1:
        raise ValueError("Expected a positive maximum number of openings")
    if not isinstance(alpha,Fraction) or not 0<alpha<1:
        raise ValueError("Use an exact significance level between zero and one")
    gains = 1
    threshold = []
    for losses in range(limit//2+1):
        gains = max(losses+1,gains)
        while gains+losses<=limit and paired_p(gains,losses)>=alpha:
            gains += 1
        if gains+losses>limit:
            break
        threshold.append(gains)
    return tuple(threshold)


class PairedDesign:
    def __init__(self,up,down,limit=256,*,alpha=Fraction(1,20)):
        self.threshold = cutoffs(limit,alpha)
        if not (0<=up<=1 and 0<=down<=1 and up+down<=1):
            raise ValueError("Expected disjoint candidate-only and baseline-only wins")
        self.limit = limit
        self.up,self.down = float(up),float(down)
        # Among non-losses a gain occurs with probability q. Store tails of
        # this conditional binomial and the unconditional loss frequencies.
        q = float(up/(1-down)) if down<1 else 0.
        self.tails = [[1.,0.]]
        self.loss = [[1.]]
        for _ in range(limit):
            prev = self.tails[-1]
            self.tails.append([1.,*(q*a+(1-q)*b for a,b in zip(prev,prev[1:])),0.])
            prev = self.loss[-1]
            self.loss.append([(1-self.down)*a+self.down*b for a,b in zip(prev+[0.],[0.]+prev)])

    def possible(self,total,done):
        """Chance that complete pairs so far still allow passing after all remaining gains."""
        if (type(total)!=int or type(done)!=int or not 0<=done<=total<=self.limit or total<1):
            raise ValueError("Invalid size or progress")
        left = total-done
        def mass():
            for lost,threshold in enumerate(self.threshold):
                if lost>done:
                    break
                need = max(threshold,lost+(total+9)//10)-left
                if need>done-lost:
                    break
                yield self.loss[done][lost]*self.tails[done-lost][max(0,need)]
        return min(1.,fsum(mass()))

    def budget(self,n,block=4):
        if type(block)!=int or block<1:
            raise ValueError("Invalid number of paired openings per batch")
        chance = self.possible(n,n)
        # Impossibility is absorbing. A batch starts exactly when the most
        # favorable completion after all earlier batches would still qualify.
        expected = fsum(min(block,n-k)*self.possible(n,k) for k in range(0,n,block))
        return dict(pairs=n,passProbability=chance,plannedRounds=3*n,expectedRounds=3*expected)

    def first(self,target=.9,block=4):
        if type(block)!=int or block<1 or not 0<target<=1:
            raise ValueError("Invalid target or batch size")
        # Discrete effect and p-value cutoffs can cause dips at larger n.
        for n in range(block,self.limit+1,block):
            if self.possible(n,n)>=target:
                return self.budget(n,block)
        return None


def joint(a,b):
    """For independent task samples, evaluate both orders, stopping only for impossibility."""
    x,y = a["passProbability"],b["passProbability"]
    # The joint gate can rule out an impossible cohort even before the first batch.
    start = a["expectedRounds"]>0 and b["expectedRounds"]>0
    return dict(plannedRounds=a["plannedRounds"]+b["plannedRounds"],
                jointIndependent=x*y,jointLowerBound=max(0.,x+y-1),
                firstThenSecond=a["expectedRounds"]+x*b["expectedRounds"] if start else 0.,
                secondThenFirst=b["expectedRounds"]+y*a["expectedRounds"] if start else 0.)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--rates",metavar=("UP","DOWN"),type=Fraction,nargs=2,action="append",
                        help="Rates of candidate-only and baseline-only wins, one option per task")
    parser.add_argument("--limit",type=int,default=256)
    parser.add_argument("--target",type=float,default=.9)
    parser.add_argument("--block",type=int,default=4)
    parser.add_argument("--pairs",type=int,nargs="+",default=[16,32,64,128,256])
    args = parser.parse_args()
    rates = args.rates or [(Fraction(1,8),0),(Fraction(1,5),Fraction(1,20))]
    if len(rates)>2:
        parser.error("Specify one or two tasks")
    plans = []
    for up,down in rates:
        task = PairedDesign(up,down,args.limit)
        first = task.first(args.target,args.block)
        plans.append(first)
        print(json.dumps(dict(up=float(up),down=float(down),target=args.target,first=first,
                              grid=[task.budget(n,args.block) for n in args.pairs if n<=args.limit])))
    if len(plans)==2 and all(plans):
        print(json.dumps(joint(*plans)))


if __name__=="__main__":
    main()
