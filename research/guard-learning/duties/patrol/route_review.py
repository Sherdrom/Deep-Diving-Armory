"""Read-only verifier. Rebuild route memory from seat-local visits and delivered mail."""
from collections import Counter,deque
from hashlib import sha256
from pathlib import Path
import json
import struct
import sys

from harness import route_events as ev
from harness.experience import check, encode, fields, key
from patrol import route_study as study, route_capture as cap


def f32(x):
    return struct.unpack('>f',struct.pack('>f',x))[0]


def distances(links,at):
    d={at:0}
    todo=deque([at])
    while todo:
        i=todo.popleft()
        for j in links[i]:
            if j not in d:
                d[j]=d[i]+1
                todo.append(j)
    return d


def describe(history,links,at,now,weights,salt):
    own,peer,book={},{},{}
    for kind,t,i,j in history:
        if kind=='visit':
            own[i]=t
        else:
            peer[i]=t
            if j>=0:
                book[j]=t

    def age(last,span=24):
        return 1.0 if last is None else min(1.0,max(0.0,(now-last)/span))

    d=distances(links,at)
    rows=[]
    for j,neighbors in enumerate(links):
        if not neighbors or not 1<=d.get(j,0)<=6:
            continue
        degree=len(neighbors)
        frontier=0.0
        for k in neighbors:
            frontier+=min(age(own.get(k)),age(peer.get(k)))
        x=[age(own.get(j)),age(peer.get(j)),age(book.get(j),5),1.0/d[j],frontier/degree,min(5,degree)/5.0]
        w=weights
        tie=(((j+1)*2654435761)^(salt*2246822519))%2**32
        delta=(((tie^(tie>>16))*3266489917)%65536)*1e-10
        # The code does NOT take a dot product of six rounded feature values.
        score=w[0]*x[0]+w[1]*x[1]+w[2]*x[2]+f32(w[3]/d[j])
        score+=w[4]*frontier/degree
        score+=f32(w[5]*min(5,degree))/5.0
        rows.append((j,x,score+delta))
    return rows,d


def isolate(tape,at,view):
    # Construct a prefix without the other seat. Make the current label and everything
    # afterwards unreadable. No record from a future event can be consumed.
    c=json.loads(tape[at])['context']
    seen=[]
    for i,b in enumerate(tape[:at+1]):
        r=json.loads(b)
        if i%2==0 and r['context']['seat']!=c['seat']:
            r['values']=[[99.0]*6]
        if i%2==1:
            r['target']='redacted'
        seen.append(encode(r))
    query=(c['game'],c['seat'],c['call'])
    check(ev.prefix(tape,*query)==ev.prefix(seen+[b'not-json'],*query)==view,'prefix leak')


def review(*,directory,plan,materials,fixture):
    root=Path(directory)
    check(study.materials(root)==materials,'material hash')
    protocol=json.loads((root/'plan.json').read_bytes())
    check(key(protocol)==plan and protocol==study.design(fixture),'plan')
    build=json.loads((root/'build.json').read_bytes())
    text=cap.NATIVE/'PatrolRoute.cs'
    check(build['variants']['native']['source']==cap.SOURCE[text] and
          build['variants']['observed']['source']==study.digest(cap.instrument(text.read_text()).encode()),
          'source transformation')
    lanes=[[json.loads(s) for s in (root/(k+'.jsonl')).read_bytes().splitlines()] for k in study.LANES]
    tape=(root/'events.jsonl').read_bytes().splitlines(True)
    records=list(ev.read(tape))
    models=list(map(json.loads,(root/'inputs.jsonl').read_bytes().splitlines()))
    n=protocol['logical']
    check(materials['native.jsonl']==materials['off.jsonl'],'disabled lane differs')
    check(len(tape)==2*n and len(models)==n and all(len(l)==n for l in lanes),'call count')
    w=list(map(f32,protocol['weights']))
    coverage=Counter()
    sizes=Counter()
    examples={}
    supported=[set() for _ in range(6)]
    counter=0
    initial={}
    columns=['own_age24','received_age24','reservation_age5','inverse_hops','neighbor_age24','degree5']
    for g in protocol['cases']:
        links,ids=g['links'],g['ids']
        check(g['geometry']==key(links) and len(ids)==len(links)<=24 and ids==sorted(set(ids))
              and all(v==sorted(set(v)) and i not in v and all(i in links[k] for k in v)
                      for i,v in enumerate(links)),'graph')
        local=[[],[]]
        posts={}
        delivered=set()
        seq=[1,1]
        calls=[0,0]
        last=[None,None]
        time=0
        earlier={}
        for frame,(op,s,t,*args) in enumerate(g['events'],1):
            check(s in (0,1) and t>=time,'clock')
            time=t
            if op in ('visit','follow'):
                pos=args[0] if op=='visit' else last[s]
                check(pos is not None and 0<=pos<len(ids),'visit')
                local[s].append(('visit',t,pos,None))
                coverage[op]+=1
                continue
            if op=='post':
                token,room,target=args
                check(token not in posts,'mail identity')
                posts[token]=(s,room,target)
                continue
            if op=='receive':
                token,=args
                sender,room,target=posts[token]
                check(sender!=s and token not in delivered,'mail delivery')
                delivered.add(token)
                local[s].append(('receive',t,room,target))
                coverage['delivered']+=1
                continue
            check(op=='choose','operation')
            here,salt=args
            if here==-1:
                here=last[s]
            calls[s]+=1
            rows,d=describe(local[s],links,here,t,w,salt)
            target=ids[max(rows,key=lambda x:x[2])[0]] if rows else None
            legal=[ids[r] for r,_,_ in rows]
            values=[v for _,v,_ in rows]
            sizes[len(rows)]+=1
            expected=dict(game=g['game'],opening=g['opening'],geometry=g['geometry'],frame=frame,
                          seat=f'h{s}',seq=seq[s],call=calls[s],origin=ids[here],legal=legal)
            if len(d)<len(ids):
                coverage['unreachable']+=1
            if max(d.values())>6:
                coverage['beyond_six']+=1
            if not rows:
                coverage['empty']+=1
            if rows:
                coverage['candidates']+=len(rows)
                for idx,vec,_ in rows:
                    hop=d[idx]
                    deg=min(len(links[idx]),5)
                    coverage['f32_division_matters']+=int(f32(w[3]/hop)!=w[3]/hop)
                    coverage['f32_product_matters']+=int(f32(w[5]*deg)!=w[5]*deg)
                    for j,x in enumerate(vec):
                        supported[j].add(x)
                seq[s]+=1
                last[s]=ids.index(target)
            else:
                last[s]=None
            # This is the domain of the original loop, not a guessed score order.
            for lane,entries in zip(study.LANES,lanes):
                native=entries[counter]
                fields(native,'observation','target','scores')
                evidence=native['observation']
                check(sha256(evidence['wire'].encode()).hexdigest()==evidence['binding'],'wire identity')
                before=json.loads(evidence['wire'])
                check(before['context']==expected and native['target']==target,'source/choice/order')
                packet=before['packet']
                if lane!='on':
                    check(packet is None and native['scores'] is None,'disabled output')
                else:
                    check(packet==dict(version='route-descriptor/1',rows=[dict(id=i,values=x) for i,x in zip(legal,values)]),
                          'pre-choice descriptor')
                    scores=native['scores']
                    check(len(scores)==len(rows) and all(struct.pack('>d',a)==struct.pack('>d',v)
                          for a,(_,_,v) in zip(scores,rows)),'binary score')
                    check(all(struct.pack('>6d',*r['values'])==struct.pack('>6d',*v)
                          for r,v in zip(packet['rows'],values)),'binary descriptor')
                    if len(scores)>1:
                        hi,second=sorted(scores,reverse=True)[:2]
                        margin=hi-second
                        if margin<1e-9:
                            label='exact_tie' if margin==0 else 'near_tie'
                            coverage[label]+=1
                            examples.setdefault(label,dict(index=counter,margin=margin))
            obs,view=records[2*counter]
            after,_=records[2*counter+1]
            old=dict(kind='observe',game=g['game'],seat=f'h{s}',frame=frame,seq=expected['seq'],
                     payload=dict(origin=ids[here],legal=legal))
            check(obs['context']==expected and obs['previous_contract']==(key(old) if rows else None)
                  and obs['values']==values and after==dict(kind='route_choice',ticket=key(obs),target=target,
                  index=legal.index(target) if rows else None),'pairing')
            expected_view=dict(version='route-descriptor/1',task='n8-route-options/1',columns=columns,values=values,
                               mask=[[True]*6 for _ in rows],legal=[True]*len(rows),usable=bool(rows))
            check(view==expected_view and models[counter]==dict(ticket=key(obs),tensor=expected_view),'projection')
            isolate(tape,2*counter,view)
            # Explicit paired fixtures, separate from raw score checks.
            if frame==1 and s==0:
                if g['geometry'] in initial:
                    check(view==initial[g['geometry']],'reset')
                    coverage['reset']+=1
                initial[g['geometry']]=view
            if any(e[0]=='follow' for e in g['events']):
                earlier[s,t]=values
                if (s,t)==(1,0.5):
                    check(values==earlier[1,0],'undelivered post or shared state')
                    coverage['before_delivery']+=1
                if (s,t)==(1,0.625):
                    check(values!=earlier[1,0.5],'delivered mail ignored')
                if (s,t)==(0,0.625):
                    check(values[0][0]==(t-0.25)/24,'own visit clock')
                    check(all(x[1]==x[2]==1 for x in values),'wrong recipient')
                if (s,t)==(1,5.625):
                    check(all(x[2]==1 for x in values),'reservation expiration')
                    coverage['expired5']+=1
                if (s,t)==(1,25):
                    check(values==earlier[1,0],'age expiration')
                    coverage['expired24']+=1
            counter+=1
        coverage['unreceived']+=len(posts)-len(delivered)
    check(counter==n and all(coverage[k] for k in ('before_delivery','expired5','expired24','delivered','unreceived',
          'unreachable','f32_division_matters','f32_product_matters','empty','exact_tie','near_tie','follow','reset')) and len(sizes)>2 and
          all(len(v)>1 for v in supported) and (fixture or coverage['beyond_six']),'fixture coverage')
    old=study.legacy()
    return dict(logical=n,graphs=len({g['geometry'] for g in protocol['cases']}),sequences=len(protocol['cases']),
                calls=dict.fromkeys(study.LANES,n),maximum_absolute_errors=dict(features=0,scores=0),
                sizes={str(k):v for k,v in sizes.items()},coverage=dict(coverage),examples=examples,
                distinct_values=list(map(len,supported)),prefix_checks=counter,legacy=old,evidence=materials,
                status=[counter==n,coverage['candidates']>0,len(records)==2*n,old['complete_new_rows']==0])


if __name__=='__main__':
    study.guard(auditor=True)
    request=json.load(sys.stdin)
    fields(request,'directory','plan','materials','fixture')
    sys.stdout.buffer.write(encode(review(**request)))
