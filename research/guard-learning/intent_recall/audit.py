"""Frozen paired evidence. Run after fit. Never imports an engine or a trajectory."""
from collections import Counter
from dataclasses import asdict
from pathlib import Path
import math
import sys

import torch

if __package__ in (None, ''):
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from fit import HZ, adjacency, layout, observe, recipe, setup, tensor
    from recall import D, HERE, Memory, Recall, canonical, load, pin, require, contract
else:
    from .fit import HZ, adjacency, layout, observe, recipe, setup, tensor
    from .recall import D, HERE, Memory, Recall, canonical, load, pin, require, contract
from intent_modules.module_model import ORDER, reduce_action

FROZEN = 'f0f2230c4ffe9fcbf96063cf0ffbb09a560bbe155300b692a95dd6ec87b66b9f'
RECIPE = 'bf71da57963bed52c95903e1d4abb4db340d0e8a3786df5299b205f61bbfa296'


def identical(a,b):
    return all(torch.equal(x,y) for x,y in zip(a,b))


def inf(a,b):
    return (a-b).abs().max().item()


def local_inputs(o, i):
    """Fixed local scoring probes, not assertions of physical availability."""
    x = o.x[i]
    return dict(space=[[-.25,.12,.25,.12,.47,.4,.5,.75],[.18,.05,.18,.05,.41,.6,.5,.8]],
                cooperation=[x[k] for k in (0,2,3,4,5,6)] + o.scene[13:15],
                state=o.extra[:4]+[x[13],x[6],o.scene[7],o.scene[13]],
                interaction=o.extra[:4]+[.1,.65,1.,o.scene[5]])


def probe(heads, old, new, side, goal, obs):
    result = {}
    for name, features in local_inputs(obs,goal).items():
        head = heads[name]
        local = tensor(features)
        rows = []
        for a in (old,new):
            f,g = a.fused[side],a.g[side,goal]
            score = head(f[None],g[None],local[None])[0]
            # Independently flatten [f, g, local] and check both layers, including bias.
            cat = torch.cat((f,g)).expand(*local.shape[:-1],96)
            h = torch.tanh(torch.cat((cat,local),-1) @ head.hidden.weight.T + head.hidden.bias)
            direct = (h @ head.score.weight.T + head.score.bias).squeeze(-1)
            require(inf(score,direct) < 1e-12,'G2 score')
            rows.append(dict(score=score.tolist(),suggestion=reduce_action(name,score,True)))
        result[name] = dict(parent=rows[0],recall=rows[1],
                            maxDelta=inf(tensor(rows[0]['score']),tensor(rows[1]['score'])),
                            changed=rows[0]['suggestion']!=rows[1]['suggestion'])
    return result


def verify_layers(net, obs, adj, trace, out, w, memory):
    """Independent matrix expressions for node injection, two hops, fusion and ranking."""
    x = tensor([o.x for o in obs])
    def linear(a, layer):
        return a @ layer.weight.T + layer.bias
    def node(a, layer):
        return linear(torch.cat((a,adj @ a),-1),layer)
    ctx = torch.tanh(linear(trace['encoded'],net.graphContext))
    initial = torch.cat((x,ctx[:,None,:].expand(-1,x.size(1),-1)),-1)
    u = node(initial,net.neighbor1)
    addition = memory[:,:,0:1]*w[:,0] + memory[:,:,1:2]*w[:,1]
    first = torch.tanh(u+addition)
    second = torch.tanh(node(first,net.neighbor2))
    pooled = []
    for a,g in zip(x,second):
        here = g[a[:,8].bool()].squeeze(0)
        region = g[(a[:,8]>0)|(a[:,6]>0)].mean(0)
        require(not a[:,9].any(), 'expected closed mission')
        pooled.append(torch.cat((here,region,torch.zeros_like(here))))
    f = torch.tanh(linear(torch.cat((out.hidden,torch.stack(pooled)),1),net.fusion))
    flags = torch.stack((x[:,:,9],x[:,:,10]*(1-x[:,:,9])),-1)
    q = torch.cat((f[:,None,:].expand(-1,x.size(1),-1),second,x,flags),-1)
    scores = linear(torch.tanh(linear(q,net.actor)),net.score).squeeze(-1)
    worst = max(inf(a,b) for a,b in ((u,trace['u']), (addition,trace['addition']),
                                     (first,trace['first']), (second,out.g), (f,out.fused),
                                     (scores,out.scores)))
    require(worst < 1e-12,'layer arithmetic')
    return worst


@torch.no_grad()
def pair(models, m, stride, covered):
    parent, heads, recall = models
    names = [(m.key+'/'+str(g),'h0',1,1) for g in (1,2)]
    books = [Memory(k) for k in names]
    adj = tensor([adjacency(m)]*2)
    old_h = torch.zeros(2,64,dtype=D)
    h = old_h.clone()
    prefix = []
    for tick in m.times(stride):
        obs = [observe(m,tick,stride,g,covered) for g in (1,2)]
        views = [b.preview(k,o.now,m.ids,m.ids[o.at],o.own,o.signal)
                 for b,k,o in zip(books,names,obs)]
        x = tensor([o.x for o in obs])
        memory = tensor([v.rows for v in views])
        args = (x,adj,tensor([o.scene for o in obs]),tensor([o.extra for o in obs]))
        old = parent(*args,old_h)
        trace = {}
        new = recall(parent,*args,h,memory,trace=trace)
        require(torch.equal(old.hidden,new.hidden) and torch.equal(new.hidden[0],new.hidden[1])
                and torch.equal(trace['encoded'][0],trace['encoded'][1]), 'GRU identity')
        if tick == 0:
            require(not memory.any() and identical(old,new) and not torch.equal(old.g[0],old.g[1]),
                    'entry clue visibility')
            observed_graph_gap = inf(old.g[0],old.g[1])
        else:
            require(obs[0]==obs[1], 'not a local swap')
        if tick>0:
            r = 1 - (tick/HZ+m.age)/4
            expected = torch.zeros_like(memory)
            for side in range(2):
                expected[side,side+1] = tensor([r,r if covered else 0.])
            require(inf(memory,expected)<1e-14,'time/location binding')
        p = [o.pick(scores) for o,scores in zip(obs,old.scores)]
        q = [o.pick(scores) for o,scores in zip(obs,new.scores)]
        if tick<m.length:
            require(p==q==[0,0] and all(sum(o.mask)+int(o.keep is not None)==1 for o in obs),
                    'prefix action changed')
            for b,k,v in zip(books,names,views):
                b.commit(k,v)
            prefix.append([tick,'keep' if tick>=0 else 'new',m.ids[0]])
            old_h,h = old.hidden,new.hidden
            continue
        require(obs[0].signal is None and obs[0].keep is None and sum(obs[0].mask)>=2 and
                p[0]==p[1] and identical((a[0] for a in old),(a[1] for a in old)), 'parent symmetry')
        require(identical(old,recall(parent,*args,h,torch.zeros_like(memory))) and
                identical(old,recall(parent,*args,h,memory,enabled=False)), 'neutral fallback')
        worst = verify_layers(parent,obs,adj,trace,new,recall.projection,memory)
        result = []
        for i, o in enumerate(obs):
            j = i+1
            result.append(dict(report=m.ids[j],old=m.ids[p[i]],new=m.ids[q[i]],
                       row=memory[i,j].tolist(),injection=float(trace['addition'][i,j].abs().max()),
                       firstDelta=inf(trace['first'][i,j],torch.tanh(trace['u'][i,j])),
                       secondDelta=inf(new.g[i,j],old.g[i,j]),fusionDelta=inf(new.fused[i],old.fused[i]),
                       oldScore=old.scores[i].tolist(),newScore=new.scores[i].tolist(),
                       G2=probe(heads,old,new,i,p[i],o) if p[i]==q[i] else None))
            books[i].commit(names[i],views[i])
            books[i].close(names[i])
        return dict(key=m.key,graph=pin(canonical(asdict(m))),ids=m.ids,frames=m.length,stride=stride,
                    elapsed=m.length/HZ,age=m.age,covered=covered,entryGraphDelta=observed_graph_gap,
                    forced=m.length//stride,prefix=prefix,
                    lastObservation=pin(canonical(asdict(obs[0]))),legal=[m.ids[j] for j in obs[0].legal],
                    oldSame=p[0]==p[1],changed=q[0]!=q[1],both=q==[1,2],retained=p==q,
                    error=worst,results=result)


def summary(items):
    sides = [s for t in items for s in t['results']]
    same = [s for s in sides if s['G2'] is not None]
    selectors = dict(pairs=len(items), different=sum(t['changed'] for t in items),
                     bothLocations=sum(t['both'] for t in items), bothUnchanged=sum(t['retained'] for t in items),
                     forcedPerSide=sum(t['forced'] for t in items), sameTargetSides=len(same),
                     layerMaxError=max(t['error'] for t in items))
    selectors['G2'] = {name:dict(paired=len(same),changed=sum(s['G2'][name]['changed'] for s in same),
                                 nonzero=sum(s['G2'][name]['maxDelta']>1e-9 for s in same))
                       for name in ORDER}
    selectors['firstMiss'] = next((t['key'] for t in items if not t['both']), None)
    return selectors


def run():
    setup()
    require(pin(canonical(recipe()))==RECIPE,'changed frozen recipe or environment')
    models = load((HERE/'model.json').read_bytes(),FROZEN)
    rows = [pair(models,layout('three',0),1,False)]
    report = {}
    for split,count in [('development',32),('check',128)]:
        by_density = {}
        for stride in (1,4):
            cases = [pair(models,layout(split,i),stride,i%4==3) for i in range(count)]
            rows.extend(cases)
            by_density[stride] = cases
            for covered in (False,True):
                subset = [t for t in cases if t['covered']==covered]
                report[f'{split}/stride{stride}/covered{int(covered)}'] = summary(subset)
        changed = Counter()
        for a,b in zip(by_density[1],by_density[4]):
            require(a['graph']==b['graph'] and a['elapsed']==b['elapsed']
                    and a['legal']==b['legal'] and a['lastObservation']!=b['lastObservation'],
                    'density fixture')
            # dt can legitimately differ between cadences. Only the trace must be invariant.
            require([x['row'] for x in a['results']]==[x['row'] for x in b['results']], 'wall-clock ambiguity')
            for key in ('old','new'):
                if [s[key] for s in a['results']] != [s[key] for s in b['results']]:
                    changed[key]+=1
        report[split+'/cadence'] = dict(sameMemoryPairs=count,differentOld=changed['old'],
                                       differentNew=changed['new'])
    return dict(assembly='offline_only',synthetic=True,model=FROZEN,recipe=RECIPE,
                parents=[contract()['parent'],contract()['modules']],summary=report,rows=rows)


if __name__=='__main__':
    print(canonical(run()).decode(),end='')
