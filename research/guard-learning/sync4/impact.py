"""Fixed-input diagnostics for a verified four-worker archive. Read-only, no updates."""
import argparse
import json
import math
from pathlib import Path
import statistics
import sys
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT),str(ROOT/'quad')]
from limits import check, encode, pin, read
from validation_series.summary import anchor
from validation_sync4.ledger import forward


def cdf_distance(p, q):
    """Measure of the uniforms in [0,1) giving different indices under ordered sampling."""
    check(len(p)==len(q)>0 and all(x>=0 for x in p+q) and
          max(abs(math.fsum(a)-1) for a in (p,q))<1e-12, 'inconsistent distributions')
    edges = [[0.]+[math.fsum(a[:i]) for i in range(1,len(a))]+[1.] for a in (p,q)]
    a,b = edges
    common = math.fsum(max(0.,min(x,y)-max(l,r)) for l,x,r,y in zip(a,a[1:],b,b[1:]))
    return max(0.,1.-common)


def delta(left, right, req):
    draw, rows = req['draw'], req['rows']
    s,p,i,_ = forward(left['model'],rows,draw)
    t,q,j,_ = forward(right['model'],rows,draw)
    return dict(scoreChanged=any(abs(a-b)>2e-12 for a,b in zip(s,t)),
                drawChanged=i!=j, greedyChanged=s.index(max(s))!=t.index(max(t)),
                tv=math.fsum(abs(a-b) for a,b in zip(p,q))/2,
                expectedDrawChange=cdf_distance(p,q), maxProbability=max(abs(a-b) for a,b in zip(p,q)))


def aggregate(rows):
    check(rows,'empty comparison')
    return dict(n=len(rows),scores=sum(x['scoreChanged'] for x in rows),
                draws=sum(x['drawChanged'] for x in rows),greedy=sum(x['greedyChanged'] for x in rows),
                meanTV=statistics.mean(x['tv'] for x in rows),
                meanReselection=statistics.mean(x['expectedDrawChange'] for x in rows),
                largestProbabilityShift=max(x['maxProbability'] for x in rows))


def measure(path, review):
    a = review['trial']
    check(a['status']=='SYNC4_AUDIT_MATCH' and a['sha256']==pin(path),'require complete audit')
    with ZipFile(path) as z:
        def obj(name):
            return json.loads(z.read('evidence/run/'+name+'.json'))
        start = cp = obj('pending/fork')
        previous = None
        games, diffs, weights = [], [], []
        root = 'hot/'+obj('hot/result')['id']
        for i,batch in enumerate(a['batches']):
            base = root+'/batch-%05d/'%(i+1)
            nxt = obj(base+'child')
            check(anchor(cp)==batch['parent'] and anchor(nxt)==batch['child'],'wrong checkpoint')
            changes = [x-y for x,y in zip(nxt['model']['theta'],cp['model']['theta'])]
            weights.append(dict(step=nxt['step'],changed=sum(x!=0 for x in changes),l2=math.hypot(*changes)))
            eps = obj(base+'input')['episodes']
            for lane,ep in enumerate(eps):
                check(ep['model']==cp['policy'] and ep['slot']==lane, 'mixed inputs')
                rows = [r for r in ep['requests'] if len(r['rows'])>1]
                games.extend(rows)
                if previous is not None:
                    diffs.extend(delta(previous,cp,q) for q in rows)
            previous,cp = cp,nxt
    batches = a['batches']
    check(len(batches)==5 and len(games)==a['totals']['multi'] and
          len(diffs)==len(games)-sum(batches[0]['multi']), 'coverage')
    prior = aggregate(diffs)
    shadow = [s for b in batches for s in b['shadow']]
    check((prior['scores'],prior['draws']) == (sum(s['differentScores'] for s in shadow),
          sum(s['sameDrawChanged'] for s in shadow)), 'shadow totals')
    return dict(schema='sync4-fixed-input/1', sha256=a['sha256'],steps=weights,
                previousAgainstLoaded=prior,
                startAgainstFinal=aggregate([delta(start,cp,q) for q in games]))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive',type=Path)
    parser.add_argument('review',type=Path)
    args = parser.parse_args()
    sys.stdout.buffer.write(encode(measure(args.archive,read(args.review))))
