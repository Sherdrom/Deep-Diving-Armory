"""Matched offline score probes. No action after a first free choice is simulated."""
from collections import Counter
from dataclasses import replace
from pathlib import Path
import sys
import torch

if __package__ in (None, ''):
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from audit import FROZEN, RECIPE, identical, inf, probe
    from fit import HZ, adjacency, layout, observe, recipe, setup, tensor
    from read_policy import POLICY, bind, gate, ordered_mask
    from recall import D, Memory, Signal, canonical, pin, require
else:
    from .audit import FROZEN, RECIPE, identical, inf, probe
    from .fit import HZ, adjacency, layout, observe, recipe, setup, tensor
    from .read_policy import POLICY, bind, gate, ordered_mask
    from .recall import D, Memory, Signal, canonical, pin, require

CASES = ('old_only','new_confirmed','new_covered','old_reserved','new_unconfirmed','blocked_old',
         'ongoing','expired')


def scenario(m,prior,new,name):
    o = observe(m,m.length,8,prior,False)
    if name.startswith('new_'):
        cue = Signal(m.ids[new],0.,name!='new_unconfirmed',name=='new_covered')
        o.x[new][10] = 1.
        o.scene[10:15] = [1.,0.,.35,float(cue.confirmed),float(cue.covered)]
        return replace(o,signal=cue)
    if name=='old_reserved':
        o.x[prior][4:6] = [0.,1.]
        o.extra[5] = 1.
    elif name=='blocked_old':
        o.mask[o.legal.index(prior)] = False
    elif name=='ongoing':
        # Independent conditional query with an already valid mission. No new
        # mission is inferred from either policy's choice on another query.
        o.x[new][9] = 1.
        o.scene[:9] = [1.,5./6,1./6,o.x[new][13],1.,.12,1.,0.,0.]
        o.scene[15] = 1.
        o.mask[o.legal.index(new)] = False
        return replace(o,keep=new)
    elif name=='expired':
        # A delayed read, no intermediate observation or simulated decision.
        o.scene[9] = 1.
        for i,x in enumerate(o.x):
            if x[3]:
                x[2] = min(1.,x[2]+4/24)
            if o.own[i] is not None and i!=o.at:
                o.own[i] += 4.
                x[0] = min(1.,o.own[i]/24)
        return replace(o,now=o.now+4.)
    else:
        require(name=='old_only','condition')
    return o


def forward(models,o,h,adj,p):
    parent,_,delta = models
    x,scene,mem = tensor([o.x]),tensor([o.scene]),tensor([p.rows])
    allowed = ordered_mask(len(o.x),o.legal,o.mask,o.keep)[None]
    reduced = gate(x,scene,mem,allowed)
    args = x,adj,scene,tensor([o.extra]),h
    off = parent(*args)
    raw = delta(parent,*args,mem)
    guarded = delta(parent,*args,reduced)
    require(torch.equal(raw.hidden,off.hidden) and torch.equal(guarded.hidden,off.hidden),
            'nonspatial drift')
    if not reduced.any():
        require(identical(guarded,off),'global gate mismatch')
    if torch.equal(reduced,mem):
        require(identical(guarded,raw),'open gate mismatch')
    return off,raw,guarded,mem,reduced


def count(records):
    counts = {}
    for key in CASES:
        group = [r for r in records if r['case']==key]
        def table(arm):
            return dict(Counter(r['off']+'->'+r[arm] for r in group))
        counts[key] = dict(orientations=len(group),raw=table('raw'),guarded=table('guarded'),
                           closed=sum(not any(r['read']) for r in group),
                           sameOutput=sum(r['equal'] for r in group),
                           equalAllG2=sum(r['equalG2'] is True for r in group))
    return counts


@torch.no_grad()
def compare():
    setup()
    require(pin(canonical(recipe()))==RECIPE,'changed recipe')
    models = bind()
    records,three = [],[]
    gates = Counter()
    for index in range(65):
        m = layout('three',0) if index==0 else layout('check',index+999,size=15,
                                                     duration=(16,48,80,120)[index%4])
        adj = tensor([adjacency(m)])
        for prior,new in [(1,2),(2,1)]:
            h = torch.zeros(1,64,dtype=D)
            scope = (m.key+'/'+str(prior),'h0',17,1)
            book = Memory(scope)
            for t in m.times(8)[:-1]:
                o = observe(m,t,8,prior,False)
                p = book.preview(scope,o.now,m.ids,m.ids[o.at],o.own,o.signal)
                off,raw,guarded,mem,read = forward(models,o,h,adj,p)
                require(not read.any() and all(o.pick(y.scores[0])==0 for y in (off,raw,guarded)),
                        'prefix eligibility or choice')
                if index and t>=0:
                    gates['forced'] += 1
                    gates['closedWithOld'] += int(mem.any())
                    gates['commitAtCue'] += int(o.signal is not None)
                book.commit(scope,p)
                h = guarded.hidden
            for name in CASES:
                o = scenario(m,prior,new,name)
                p = book.preview(scope,o.now,m.ids,m.ids[o.at],o.own,o.signal)
                off,raw,guarded,mem,read = forward(models,o,h,adj,p)
                book.discard(scope,p)  # every scenario starts at the identical committed snapshot
                require(bool(mem.any())==(name!='expired') and bool(read.any())==(name=='old_only'),
                        'read boundary')
                a,b,c = [o.pick(y.scores[0]) for y in (off,raw,guarded)]
                require(name!='blocked_old' or prior not in (a,b,c), 'excluded room selected')
                def who(k):
                    return 'old' if k==prior else 'new' if k==new else 'other'
                same = None
                if a==c:
                    same = all(v['maxDelta']==0. for v in probe(models[1],off,guarded,0,a,o).values())
                if not read.any():
                    require(same is True,'G2 fallback mismatch')
                out = dict(key=m.key,case=name,oldID=m.ids[prior],otherID=m.ids[new],
                           off=who(a),raw=who(b),guarded=who(c),memory=mem[0,prior].tolist(),
                           read=read[0,prior].tolist(),equal=identical(off,guarded),equalG2=same,
                           chosen=[m.ids[t] for t in (a,b,c)],
                           scoreOldOther=[[y.scores[0,j].item() for j in (prior,new)]
                                          for y in (off,raw,guarded)],
                           rawFusionGap=inf(off.fused,raw.fused))
                (three if not index else records).append(out)
            book.close(scope)
    return dict(model=FROZEN,readPolicy=POLICY,synthetic=True,offline=True,
                order=['off','raw','guarded'],graphs=64,pairedOrientations=128,
                prefix=gates,three=three,summary=count(records),records=records)


if __name__=='__main__':
    print(canonical(compare()).decode(),end='')
