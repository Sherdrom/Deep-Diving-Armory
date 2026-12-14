"""Independent arithmetic against the snapshot. Receives no live files or runner."""
import gzip
import itertools
import json
import sys
from collections import Counter
from pathlib import Path
from xml.dom import minidom
sys.path.insert(0,str(Path(__file__).resolve().parent))
from geometry111 import (MAPS, REF, CAND, check, inputs, source_args, sha, dump)


def parse(b, center):
    dom=minidom.parseString(gzip.decompress(b))
    root=dom.documentElement
    nodes=[e for e in root.childNodes if e.nodeType==e.ELEMENT_NODE]
    rooms=[(int(e.getAttribute('ID')), tuple(int(t) for t in e.getAttribute('rect').split(',')))
           for e in nodes if e.tagName=='Hull']
    r=dict(rooms)
    check(len(r)==len(rooms)==len(set(r.values())) and min(r)>0,'room uniqueness')
    loc={}
    links=set()
    overlap=0
    for p in nodes:
        if p.tagName!='WayPoint':
            continue
        d={k.lower():p.getAttribute(k) for k in p.attributes.keys()}
        if d.get('spawn','path' if center else '').casefold()!='path' or d.get('isdisabled','').casefold()=='true':
            continue
        x,y=float(d['x']),float(d['y'])
        if center:
            x+=8
            y-=8
        chosen=None
        hits=0
        for i,(u,v,w,h) in reversed(rooms):
            if 0<=x-u<=w and 0<=v-y<=h:
                chosen=i
                hits+=1
        overlap+=hits>1
        check(d['id'] not in loc,'point identity')
        loc[d['id']]=chosen
        links.update((d['id'],v) for k,v in d.items() if k[:8]=='linkedto')
    edge={tuple(sorted([loc[i],loc[j]])) for i,j in links if loc[i] is not None
          and loc.get(j) is not None and loc[i]!=loc[j]}
    adj={i:[] for i in r}
    for i,j in edge:
        adj[i].append(j)
        adj[j].append(i)
    distances={}
    sizes=[]
    accounted=set()
    radii=[]
    for i in r:
        layer={i}
        depth=0
        row={}
        while layer:
            row.update(dict.fromkeys(layer,depth))
            depth+=1
            layer=set().union(*(adj[u] for u in layer)).difference(row)
        distances[i]=row
        if i not in accounted:
            sizes.append(len(row))
            accounted.update(row)
        radii.append(sum(0<v<7 for v in row.values()))
    labels={i:str(len(adj[i])) for i in r if adj[i]}
    for _ in range(len(labels)):
        labels={i:sha(dump([labels[i],sorted(map(labels.__getitem__,adj[i]))]).encode()) for i in labels}
    facts={'enabled':len(loc),'outside':list(loc.values()).count(None),
           'roomsWithPath':len(set(loc.values())-{None}),'ambiguousFirstXML':overlap,
           'degree':sorted(len(v) for v in adj.values()),'components':sorted(sizes,reverse=True),
           'edges':len(edge),'pathPairs':sorted(edge),'kMax':max(radii),'kHistogram':dict(Counter(radii)),
           'wl':sha(dump(sorted(labels.values())).encode())}
    return root.getAttribute('name'),root.getAttribute('type') if root.hasAttribute('type') else None,r,distances,facts


def equivalent(rect,i,j):
    lo=min(z[0] for z in rect.values())
    hi=max(z[0]+z[2] for z in rect.values())
    key=tuple(sorted([i,j]))
    m=[]
    for q in key:
        x,y,w,h=rect[q]
        other=next((u for u,(l,t,a,b) in rect.items() if l-lo==hi-x-w and (t,a,b)==(y,w,h)),None)
        if other is None:
            return key
        m.append(other)
    return min(key,tuple(sorted(m)))


def anonymous(a,b):
    # Minimise translated rectangle pair over reflection and reversal.
    shapes=[]
    for (x,y,w,h),(u,v,s,t) in [(a,b),(b,a)]:
        shapes.extend([(w,h,s,t,v-y,u-x),(w,h,s,t,v-y,x+w-u-s)])
    return min(shapes)


def counts(rect,dist,mid,prior):
    valid={i for i,(_,_,w,h) in rect.items() if w>=300 and h>=168}
    hubs=sorted(i for i in valid if list(dist[i].values()).count(1)>=3)
    layers_raw=[]
    fallback=[0,0,0]
    for i in hubs:
        # Repeat the two frontier advances including the no-advance fallback.
        seen={i}
        front={i}
        prev={i}
        for t in range(3):
            if t:
                options={j for u in front for j,d in dist[u].items() if d==1 and j not in seen}
                if options&valid:
                    front=options
                    seen.update(front)
                    prev=front&valid
                else:
                    fallback[t]+=1
                    continue  # repeated slot, already counted
            layers_raw.append((t,i,prev))
    rows=[]
    sample={}
    groups=set()
    layers=[]
    useful=sum(list(v.values()).count(1)>=2 for v in dist.values())>=2
    over=sum(len(js) for _,_,js in layers_raw)>4096
    entries=list(itertools.islice(((t,i,j) for t,i,js in sorted(layers_raw) for j in sorted(js)),4096))
    for t,entries_t in itertools.groupby(sorted(entries),lambda e:e[0]):
        unique=set()
        reverse=set()
        veto=set()
        live=set()
        n=0
        for _,a,b in entries_t:
            check(dist[a][b]==t,'shortest path')
            key=equivalent(rect,a,b)
            unique.add(key)
            reverse.add(frozenset([a,b]))
            n+=1
            cross=anonymous(rect[a],rect[b]) in prior
            if cross:
                veto.add(key)
            steps=mid[a].get(b)
            if a!=b and steps and not cross and useful:
                live.add(key)
                sample.setdefault(key,dict(home=a,target=b,hops=t,centeredDistance=steps,key=key))
            rows.append((t,a,b,key,steps,cross))
        groups.update(unique)
        layers.append(dict(distance=t,ordered=n,unordered=len(reverse),reflected=len(unique),
                           oldPairShape=len(veto),bothGraphsFreeDistinct=len(live)))
    for t in set(range(3))-{v['distance'] for v in layers}:
        layers.append(dict(distance=t,ordered=0,unordered=0,reflected=0,oldPairShape=0,bothGraphsFreeDistinct=0))
    return dict(fit=len(valid),homes=hubs,fallbackHomes=None if over else fallback,cap=over,ordered=len(rows),
                allGroups=len(groups),layers=sorted(layers,key=lambda x:x['distance']),
                enumerationSha=sha(dump(rows).encode()),differentFree=len(sample),examples=list(sample.values())[:4])


def match(a,b):
    r,s=a['rect'],b['rect']
    inv={v:i for i,v in s.items()}
    edges={frozenset(x) for x in b['centered']['pathPairs']}
    best=(0,0)
    for (x,y,w,h) in r.values():
        for u,v,p,q in s.values():
            if (w,h)!=(p,q):
                continue
            for sign in [-1,1]:
                m={}
                for i,(l,t,k,d) in r.items():
                    newleft=u+(l-x if sign==1 else x+w-l-k)
                    hit=inv.get((newleft,v+t-y,k,d))
                    if hit is not None:
                        m[i]=hit
                count=sum(frozenset([m[i],m[j]]) in edges for i,j in a['centered']['pathPairs'] if i in m and j in m)
                best=max(best,(len(m),count))
    return best


def verify(scheme,blobs,rows,document):
    check(dump(scheme['rosterIntentOnly'])==dump(dict(barrier='None',executor='registered',
        hunter='deep_ghost_hunter_elite',hunterKit=0,hunters=2,mode='N',opponent='ddacrew',
        opponentTeam=1,route=6,seats=['h0','h1'],station='Hunter',team=0,tier=8)),'role mismatch')
    expected={}
    dist={}
    for n,b in blobs.items():
        name,kind,r,d,orig=parse(b,False)
        _,_,_,center,ctl=parse(b,True)
        expected[n]=dict(internal=name,xmlType=kind,identityMatch=name==n,rect=r,
            legacy=orig,centered=ctl,hulls=len(r),hullOnlyBound=len(r)-1,conditional64=len(r)-1<=64,
            priorSplit=scheme['priorSplit'][n],role='reference-only' if n in REF else 'screen-only',
            runnerBinding=False,historyClear=False,training=False)
        dist[n]=d,center
    shapes=set()
    keys=set()
    for row in rows:
        n=row['layout']
        r=expected[n]['rect']
        i,j=row['home'],row['target']
        a,b=equivalent(r,i,j)
        check(row['key']==f'{MAPS[n]}/{a}/{b}','prior endpoint mismatch')
        shapes.add(anonymous(r[i],r[j]))
        keys.add(row['key'])
    pairs=[]
    for a,b in itertools.combinations(MAPS,2):
        first,second=expected[a],expected[b]
        aligned,edges=match(first,second)
        small=min(first['hulls'],second['hulls'])
        tags=[]
        if first['internal']==second['internal'] or blobs[a]==blobs[b]:
            tags.append('identity')
        if first['centered']['wl']==second['centered']['wl']:
            tags.append('roomGraph')
        if aligned/small>=0.75:
            tags.append('rectangleOverlap')
        pairs.append(dict(a=a,b=b,alignedHulls=aligned,smaller=small,commonCenteredEdges=edges,flags=tags))
    room,distinct,free=[],[],[]
    for n in CAND:
        l=expected[n]
        l['capacity']=counts(l['rect'],*dist[n],shapes)
        l['similarTo']=[x['b'] if n==x['a'] else x['a'] for x in pairs if x['flags'] and n in [x['a'],x['b']]]
        if len(l['capacity']['examples'])>=2 and n==l['internal'] and not l['capacity']['cap']:
            room.append(n)
            if not l['similarTo']:
                distinct.append(n)
                if not l['priorSplit']:
                    free.append(n)
                    l['role']='prospective-evaluation-only'
    expected_report=dict(version='111-V/1',layouts=expected,pairs=pairs,prior=dict(rows=len(rows),
        oldKeys=len(keys),shapeVetoes=len(shapes)),localCapacity=room,distinctCapacity=distinct,
        unallocatedCapacity=free,staticTarget=len(free)>=2,shortfall=max(2-len(free),0),actualUse='BLOCKED',
        booked=[],seedDraws=0,authorisedTraining=False)
    check(dump(expected_report)==dump(document),'static census mismatch')
    return dict(verified=True,version='111-V/1',actualUse='BLOCKED',layouts=len(expected),
                alignments=len(pairs),directed=sum(expected[n]['capacity']['ordered'] for n in CAND),
                staticTarget=len(free)>=2,independentLayouts=free,executed=0)


if __name__=='__main__':
    a=source_args()
    check(a.command=='verify','read only')
    p=a.folder
    scheme,blobs,history=inputs(a.repo,a.archive)
    check((p/'plan.json').read_text()==dump(scheme)+'\n','design')
    h=sha((p/'plan.json').read_bytes())
    check(json.loads((p/'scan.lock').read_bytes())=={'design':h},'lock')
    raw=(p/'census.json').read_bytes()
    result=verify(scheme,blobs,history,json.loads(raw))
    print(dump(dict(result,plan=h,census=sha(raw))))
