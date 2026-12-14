"""Independent map mapping, exhaustive score checks and lookup after both folds have frozen."""
from collections import Counter
from itertools import product
from pathlib import Path
from xml.etree import ElementTree as ET
import gzip
import json
import re
import sys

from harness import maps, room_proxy_audit, wing_transfer as flow
from harness.wing_increment import key,need,encode,ARMS

CELLS = ('00','01','10','11')
ALL = tuple(format(j,'04b') for j in range(16))


def reconstruct(name):
    xml = ET.fromstring(gzip.decompress((maps.ROOT/(name+'.sub')).read_bytes()))
    hulls = [(int(h.attrib['ID']),list(map(int,h.attrib['rect'].split(',')))) for h in xml.findall('Hull')]
    loc = {}
    edges = set()
    for point in xml.findall('WayPoint'):
        d = point.attrib
        if d.get('spawn','path').casefold()!='path' or d.get('IsDisabled','false').casefold()=='true':
            continue
        for h,(l,top,width,height) in hulls:
            if 0<=float(d['x'])+8-l<=width and 0<=top-float(d['y'])+8<=height:
                loc[d['ID']]=h
                break
        edges.update((d['ID'],v) for k,v in d.items() if k.casefold().startswith('linkedto'))
    graph = {i:set() for i in loc.values()}
    for a,b in edges:
        if a in loc and b in loc and loc[a]!=loc[b]:
            graph[loc[a]].add(loc[b])
            graph[loc[b]].add(loc[a])
    return {h:sorted(adj) for h,adj in graph.items()},set(i for i,_ in hulls)


def records(groups,wing):
    frames,labels,meta = dict(A=[],B=[]),dict(A=[],B=[]),[]
    adj = {}
    for name in flow.MAPS:
        adj[name] = reconstruct(name)
        need(adj[name][0]==flow.graph(name),'independent graph mismatch')
    for seed in range(16832,16856):
        name = list(flow.MAPS)[seed%2]
        label = 'AB'[seed%2]
        graph,region = adj[name]
        observed,answers,kinds = set(),{},{}
        for r in groups[seed]:
            need(r['fixture']==wing.opening(seed) and r['fixture']['layout']==name,'opening')
            view = []
            for i,role in enumerate(('resident','hunter')):
                start = r['fixture'][('elite','hunter')[i]]
                ack = r['receipts'][role]
                fields = dict(re.findall(r'\b(bit|post)=(\d+)\b',ack))
                need(int(fields['post'])==start==r['trace'][0][1][str(r['ids'][i])]['hull'],'post')
                view.append((int(fields['bit']),int(len(graph[start])>1)))
            need(wing.verify(r,None)[0]==[z[0] for z in view],'private bits')
            observed.add(tuple(view))
            end,won,_,_ = room_proxy_audit.station(r,region)
            reward = wing.reward(r)
            need(reward[0]==int(won) and r['trace'][-1][0]==end,'task score')
            arm = r['arm']
            answers[arm] = list(reward)+[-sum(map(int,arm))]
            kinds[arm] = r['end']
        need(len(observed)==1 and set(answers)==set(ARMS),'common input')
        v = [list(z) for z in observed.pop()]
        frames[label].append([v,answers])
        labels[label].append([seed,kinds])
        meta.append([seed,label,v,[len(graph[r['fixture'][k]]) for k in ('elite','hunter')]])
    return frames,labels,meta


def decision(pair,inputs):
    return ''.join(tab[int(str(b)+str(d),2)] for tab,(b,d) in zip(pair,inputs))


def recount(batch):
    result = {}
    for pair in product(ALL,repeat=2):
        chosen = [arms[decision(pair,bits)] for bits,arms in batch]
        result['/'.join(pair)] = list(map(sum,zip(*chosen)))
    return result


def counts(batch):
    return [[sum(tuple(v[j])==tuple(map(int,cell)) for v,_ in batch) for cell in CELLS] for j in (0,1)]


def legacy(pair):
    return [a[0]*2+a[1]*2 for a in pair]


def check_import(dest,cp,batch):
    m = flow.read(dest/'migration.json')
    scores = recount(batch)
    need(scores==m['scores'] and m['reused']==384 and m['calculated']==5760,'score carry')
    model = m['model']
    w = cp['weights']
    need(key(model)==m['identity'] and model==dict(api='crew-wing/2:2*b+d',roles=['outpost','hunter'],
        method='native',tables=legacy(w['tables']),fallback=w['tables'],source=key(batch),parent=key(cp)),'deployed parent')
    checks = 0
    for pair in product(ARMS,repeat=2):
        tables = legacy(pair)
        name,old = '/'.join(tables),'/'.join(pair)
        need(m['links'][name]==old and scores[name]==w['scores'][old],'inherited score')
        for b,d,c,e in product((0,1),repeat=4):
            need(decision(tables,[(b,d),(c,e)])==pair[0][b]+pair[1][c],'semantic change')
            checks += 1
    need(len(m['links'])==len(set(m['links'].values()))==16,'incomplete embedding')
    x,y = w['tables']
    expected = [x[b]+y[c] for b,d,c,e in product((0,1),(0,1,None),(0,1),(0,1,None))]
    need(flow.read(dest/'fallback.json')==expected,'fallback')
    return dict(identity=m['identity'],tables=model['tables'],original=w['tables'],equivalence=checks,
                fallback_checks=16*(36-16),reload=len(expected),original_score=w['scores']['/'.join(w['tables'])],
                capacity=max(v[0] for v in scores.values()),reused=m['reused'],new=m['calculated'])


def check_fold(state,batch):
    scores = recount(batch)
    need(state['scores']==scores and state['calculated']==3072 and state['reused']==0,'fold scoring')
    single = {p:scores['/'.join(legacy(p))] for p in product(ARMS,repeat=2)}
    best = max(single.values())
    s = min(k for k,v in single.items() if v==best)
    anchor = '/'.join(legacy(s))
    covered = counts(batch)
    legal = {}
    for k,v in scores.items():
        changes = [i for i,(a,b) in enumerate(zip(k.replace('/',''),anchor.replace('/',''))) if a!=b]
        if all((covered[0]+covered[1])[j]>0 for j in changes):
            legal[k] = len(changes)
    highest = max(scores[k] for k in legal)
    dist,e = min((d,k) for k,d in legal.items() if scores[k]==highest)
    base,ext = state['models']
    for model,tbl,method,parent in [(base,anchor,'S',None),(ext,e,'E',key(base))]:
        need(model==dict(api='crew-wing/2:2*b+d',method=method,roles=['outpost','hunter'],fallback=list(s),
                   source=key(batch),tables=tbl.split('/'),parent=parent),'selection')
    need(state['allowed']==len(legal) and state['support']==covered and state['distance']==dist,'unsupported cells')
    return dict(S='/'.join(s),seed=anchor,E=e,score_S=best,score_E=highest,
                support=covered,eligible=len(legal),bit_changes=dist)


def verify(dest,lock,cp,data,meta,labels):
    need(meta==flow.read(dest/'mapping.json'),'mapping')
    both = flow.read(dest/'frozen.json')
    first = flow.read(dest/'models.json')
    need(key(both)==lock and set(first)==set(both)=={'A','B'},'blind lock')
    reports = {}
    for hold,train in [('A','B'),('B','A')]:
        state = flow.read(dest/hold/'fit.json')
        d = check_fold(state,data[train])
        choices = flow.read(dest/hold/'choices.json')
        pin = dict(fit=key(state),models=[key(x) for x in state['models']])
        need(first[hold]==pin and both[hold]==dict(pin,choices=key(choices)) and choices['ids']==pin['models']
             and choices['inputs']==key([v for v,r in data[hold]]) and len(choices['actions'])==12,'forecast seal')
        test = counts(data[hold])
        empty = [[test[j][i] if not d['support'][j][i] else 0 for i in range(4)] for j in range(2)]
        items = []
        totals = [[0]*4 for _ in range(2)]
        for (views,arms),(s,e),(index,kinds) in zip(data[hold],choices['actions'],labels[hold]):
            need(s==decision(d['seed'].split('/'),views) and e==decision(d['E'].split('/'),views),'private action')
            for j,action in enumerate((s,e)):
                totals[j] = [u+v for u,v in zip(totals[j],arms[action])]
            items.append([index,s,e,kinds[s],kinds[e],arms[s][0],arms[e][0]])
        trans = Counter((r[5],r[6]) for r in items)
        changes = [r for r in items if r[1]!=r[2]]
        wins = [sum(r[i] for r in items) for i in (5,6)]
        need(len(items)==12 and wins==[score[0] for score in totals],'holdout denominator')
        reports[hold] = dict(d,train=train,held_S=totals[0],held_E=totals[1],test_support=test,unsupported_visits=empty,items=items,wins=wins,
            net=wins[1]-wins[0],transitions=[[trans[i,j] for j in (0,1)] for i in (0,1)],
            role_changes=[sum(r[1][i]!=r[2][i] for r in items) for i in (0,1)],joint_changes=len(changes),
            both_roles_changed=sum(all(x!=y for x,y in zip(r[1],r[2])) for r in changes),
            end_changes=sum(r[3]!=r[4] for r in changes),binary_changes=trans[0,1]+trans[1,0])
    migrated = check_import(dest,cp,data['A']+data['B'])
    gain = sum(q['net'] for q in reports.values())
    safe = all(q['net']>=0 for q in reports.values())
    return dict(folds=reports,imported=migrated,preserved=True,delta=gain,denominator=24,nonnegative=safe,
                screen=gain>0 and safe,logical=12288,score_checks=12288,outcome_pairs=24)


if __name__=='__main__':
    flow.guard(True)
    cp,groups,wing = flow.inputs()
    sys.stdout.buffer.write(encode(verify(Path(sys.argv[1])/'experiment',sys.argv[2],cp,*records(groups,wing))))
