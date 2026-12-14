"""Independent, file-only receipt audit. Never use drive commands to interpret actions."""
from collections import Counter, defaultdict
from io import BytesIO
import json
from pathlib import Path
import sys
from zipfile import ZipFile

from harness import runtime_link as receiver, route_events as route
from harness.experience import check, encode, key, SEATS
from patrol import runtime_study as study
from patrol.link_review import personal
from patrol.link_study import digest, old
from tests.test_runtime_link import prefixes, corruptions


def inspect(raw,tape,record,reg):
    name=reg['game']
    check(all(r['ordinal']==n and r['episode']==name for n,r in enumerate(raw,1))
          and all(r['game']==name for r in tape) and tape[0]['trainable'] is False,'source order')
    counters=Counter(episodes=1)
    inputs=iter(e for e in tape if e['kind']=='input')
    executions=iter(e for e in tape if e['kind']=='start')
    choices=iter(e for e in tape if e['kind']=='select')
    requests=iter(e for e in tape if e['kind']=='request')
    n=Counter(); rank=Counter(); outer=Counter()
    last=dict.fromkeys(SEATS)
    closed={}; started={}; empty=set()
    frames=defaultdict(set)
    index=[]
    for j,r in enumerate(raw):
        d,t,k=r['data'],r['frame'],r['channel']
        a=d.get('seat')
        if k=='enter':
            outer[a]+=1
            frames[t].add(a)
            check(d['call']==outer[a],'outer sequence')
            counters['choose']+=1
        if k=='return' and raw[j-1]['channel']=='enter':
            counters['cached_return']+=1
        if k=='route_inputs':
            e=next(inputs)
            c,p=route.unpack(d)
            a=c['seat']
            rank[a]+=1
            prev=closed.get((a,n[a]))
            b=raw[j-1]['data']
            x=raw[j+1]['data']
            check(b==dict(seat=a,previous=prev) and x['previousSeq']==e['previousSeq']==(prev['seq'] if prev else None)
                  and e['delivery']==(key(prev) if prev else None),'delivery')
            legal=c['legal']
            check(e['binding']==d['binding'] and e['context']==c and c['call']==rank[a] and e['outer']==outer[a]
                  and x['seat']==a and x['seq']==n[a]+1==c['seq'] and x['legal']==legal
                  and x['room']==c['origin'] and legal==[o['id'] for o in p['rows']],'seat/rank binding')
            personal(e,c,[list(map(float,o['values'])) for o in p['rows']],prev,last[a])
            counters['rank_calls']+=1
            if not legal:
                empty.add((a,c['seq']))
                counters['empty']+=1
                continue
            act=next(choices)
            target=x['pick']['actual']
            check(act['ticket']==key(e) and target==legal[act['index']]==act['target']==x['original'],'chosen id')
            last[a]=target
            counters.update(inputs=1,candidates=len(legal),delivered=int(prev is not None),
                            same_frame_delivery=int(bool(prev and prev['end']==t)),
                            reused_empty_seq=int((a,c['seq']) in empty),unavailable_at_rank=int(n[a]>0 and prev is None))
        if k=='execution':
            n[a]+=1
            event=next(executions)
            ix=(a,n[a])
            cached=d['legal'] is None
            check(event['seq']==d['seq']==n[a] and event['seat']==a and d['goal']==last[a]==event['target']
                  and event['ticket']==(None if cached else key(e)) and raw[j-1]['channel']==
                  ('seek_enter' if cached else 'ranks'),'orphan execution')
            started[ix]=dict(seat=a,seq=n[a],ticket=event['ticket'],start=t,requests=[],origin=d['origin'],
                             target=d['goal'],legal=d['legal'],previousSeq=event['previousSeq'])
            counters.update(executions=1,restores=int(cached))
        if k=='callback':
            scope=raw[j-2] if raw[j-1]['channel']=='execution' else raw[j-1]
            check(scope['channel']=='seek_enter' and scope['data']['seat']==a and d['seq']==n[a]
                  and [r['channel'] for r in raw[j+1:j+3]]==['callback_return','seek_return']
                  and all(x['data']==d and x['frame']==t for x in raw[j+1:j+3]),'unreturned callback')
            req=next(requests)
            s=started[(a,n[a])]
            s['requests'].append(t)
            check(req==dict(game=name,kind='request',frame=t,seat=a,seq=n[a],target=s['target'],
                            attempt=len(s['requests'])),'request owner')
            counters.update(callbacks=1)
        if k=='actions':
            ix=(d['actor'],d['seq'])
            s=started[ix]
            times=s['requests']
            check(ix not in closed and d['end']==t and d['requests']==len(times) and
                  d['issued']==(times[0] if times else None) and all(d[z]==s[z] for z in
                  ('origin','target','start','legal','previousSeq')),'closure')
            closed[ix]=d
            reason=d['reason']
            outcome={'policy_change':'interrupted','reassigned':'interrupted','retry':'interrupted',
                     'entered':'completed','native_deadline':'failed','episode_end':'censored','record_lost':'censored'}[reason]
            check(d['outcome']==outcome,'status')
            counters[reason]+=1
            counters[outcome]+=1
            if reason in ('retry','reassigned'):
                y=started[(ix[0],ix[1]+1)]
                check(y['start']==t and y['previousSeq'] is None,'receipt before emission')
                counters['same_frame_replacement']+=1
            valid=len(s['legal'] or [])>1 and times and outcome!='censored'
            counters.update(closed=1,issued=int(bool(times)),unsent=int(not times),delayed=int(bool(times) and times[0]>s['start']),
                            request_repeats=max(0,len(times)-1),ranked_issued=int(bool(s['legal'] and times)),
                            valid=int(bool(valid)))
            index.append(dict(**s,receipt=key(d),reason=reason,valid=bool(valid)))
    check(started.keys()==closed.keys() and all(next(i,None) is None for i in
          (inputs,executions,choices,requests)),'unconsumed records')
    verdict,=[e for e in tape if e['kind']=='verdict']
    closing,=[r['data'] for r in raw if r['channel']=='closure']
    snapshot=record['at90']
    win=None
    if snapshot is not None:
        final=snapshot['final']
        who=final[str(reg['entrant'])]
        win=(who['down'] or who['dead']) and who['lastattacker'] in reg['hunters']
        check(snapshot['ticks']==closing['end'] and (closing['end']==5400 or
              win or who['dead'] or all(final[str(i)]['dead'] for i in reg['hunters'])),'independent judge')
    ref=dict(episode=name,hunters=reg['hunters'],entrant=reg['entrant'],
             at90=None if snapshot is None else dict(snapshot,win=win))
    check(win is verdict['won'] and verdict['source']==key(ref) and closing['lost']==(win is None)
          and closing['end']==verdict['frame'] and closing['counts']=={a:n[a] for a in SEATS},'referee linkage')
    counters.update(verdicts=1,known=int(win is not None),wins=int(win is True),losses=int(win is False),
                    truncated=int(win is None),no_decisions=int(not counters['inputs']),
                    shared_frames=sum(len(x)>1 for x in frames.values()),
                    valid_with_endpoint=counters['valid'] if win is not None else 0,
                    ranked_with_endpoint=counters['inputs'] if win is not None else 0,
                    ranked_issued_with_endpoint=counters['ranked_issued'] if win is not None else 0)
    return dict(game=name,counts=counters,verdict=win,execution=index)


def compare(raw,tape,totals):
    # Only after the new receiver's commit. Do not use R92 driver, op markers or the old parser.
    with ZipFile(study.ZIP) as z:
        head=json.loads(z.read('receipt.json'))
        for f,h in head['materials'].items():
            check(digest(z.read(f))==h,'R92 evidence '+f)
        oldrows=list(map(json.loads,z.read('observed.jsonl').splitlines()))
        events=list(map(json.loads,z.read('events.jsonl').splitlines()))
    ref=[r for r in oldrows if r['channel'] not in ('world','endpoint')]
    here=[{k:v for k,v in r.items() if k!='ordinal'} for r in raw if r['channel'] not in ('seek_enter','callback_return')]
    check(encode(here)==encode(ref),'native event mismatch')
    check(encode([r for r in events if r['kind']!='open'])==encode([r for r in tape if r['kind']!='open']),
          'personal decision mismatch')
    for a,b in zip([e for e in events if e['kind']=='open'],[e for e in tape if e['kind']=='open']):
        check(dict(a,round=93,link=receiver.VERSION)==b,'opening provenance')
    check(Counter(head['metrics'])==totals,'metric discrepancy')
    return dict(ordered_common=len(ref),ordered_digest=key(ref),personal_common=len(events)-totals['episodes'],
                new_boundaries=len(raw)-len(ref),omitted_driver=len(oldrows)-len(ref)-totals['episodes'],
                independent_endpoints=totals['verdicts'],prior=study.HEAD)


def review(root):
    plan=json.loads((root/'plan.json').read_bytes())
    small=json.loads((root/'small.json').read_bytes())
    check(small['sources']==dict(plan['common'],EngineFixture=plan['driver']),'program mismatch')
    stored=(root/'events.jsonl').read_bytes()
    stamp=json.loads((root/'receiver-seal.json').read_bytes())
    sink=BytesIO()
    check(receiver.receive(study.wire(root),sink.write)==stamp and sink.getvalue()==stored,'blind receiver drift')
    raw=list(map(json.loads,(root/'runtime.jsonl').read_bytes().splitlines()))
    tape=list(map(json.loads,stored.splitlines()))
    reg=json.loads((root/'registration.json').read_bytes())
    refs=json.loads((root/'judges.json').read_bytes())
    check(key(reg)==plan['inputs']['registration.json'] and key(refs)==plan['inputs']['judges.json'],'referee or identity')
    cases=[]; total=Counter()
    for g,j in zip(reg,refs):
        name=g['game']
        audit=inspect([r for r in raw if r['episode']==name],[e for e in tape if e['game']==name],j,g)
        cases.append(audit)
        total.update(audit['counts'])
    wire=list(map(json.loads,study.wire(root)))
    blocked=corruptions(wire)
    n=prefixes(wire,tape)
    check(n==total['rank_calls'] and len(cases)==plan['episodes'] and total['choose']==plan['calls']
          and all(total[k] for k in ('empty','restores','same_frame_delivery','same_frame_replacement',
                                     'request_repeats','cached_return','no_decisions','wins','losses')),'coverage')
    match=None if plan['fixture'] else compare(raw,tape,total)
    return dict(accepted=True,fixture=plan['fixture'],comparison=match,episodes=cases,metrics=total,
                prefix_checks=n,blocked=blocked,receiver=stamp,trainable=0,raw=len(raw),
                valid_episodes=sum(bool(c['counts'].get('valid_with_endpoint')) for c in cases))


if __name__=='__main__':
    old.guard(True)
    print(json.dumps(review(Path(sys.argv[1]))))
