"""Read-only R92 audit over the original ordered C# journals. No runtime or policy replay."""
from collections import Counter, defaultdict
from copy import deepcopy
import json
from pathlib import Path
import sys
from zipfile import ZipFile

from harness import decision_link as link, route_events as route
from harness.experience import check, encode, key, SEATS
from patrol import link_study as study
from patrol.route_review import describe, f32
from tests.test_decision_link import rejects, damaged_tape


def isolation(g,rows,index,expected):
    # No current label, future closure or terminal is even parseable at this boundary.
    early=deepcopy(rows[:index+1])
    for r in early:
        d=r['data']
        if r['channel']=='starts':
            d['initial']=None
        if r['channel']=='ranks' and d['seat']!=expected['seat']:
            d.update(scores='unreadable',prefix='unreadable',received='unreadable')
    def cut():
        yield from early
        raise ValueError('consumed suffix')
    partial={k:g[k] for k in ('game','opening','geometry')}
    replay=link.events(partial,cut())
    for current in replay:
        if current['kind']=='input' and current['ticket']==expected['ticket']:
            check(current==expected,'prefix isolation')
            return
    raise ValueError('missing prefix')


def personal(inp,c,rows,prev,last):
    # Derived only from an already persisted same-seat receipt and the last ranked option.
    local=dict(had_choice=last is not None,origin_matches_last=None if last is None else c['origin']==last,
               feedback_issued=None if not prev else prev['issued'] is not None,
               feedback_outcome=prev['outcome'] if prev else None,feedback_reason=prev['reason'] if prev else None,
               feedback_frames=prev['end']-prev['start'] if prev else None)
    values=[[None if last is None else int(last==r)]+[None]*5 for r in c['legal']]
    expected=dict(version='n8-linked-observations/1',
        personal=dict(task='n8-patrol/1',version='personal-view/1',local=local,
        known={k:v is not None for k,v in local.items()},columns=['equals_own_last_choice']+[None]*5,
        values=values,mask=[[v is not None for v in x] for x in values]),
        candidates=dict(task='n8-route-options/1',version='route-descriptor/1',
        columns=['own_age24','received_age24','reservation_age5','inverse_hops','neighbor_age24','degree5'],
        values=rows,mask=[[True]*6 for _ in rows],legal=[True]*len(rows),usable=bool(rows)))
    actual=deepcopy(inp['model'])
    # System.Text.Json writes integral doubles without a decimal suffix. No numeric tolerance.
    actual['candidates']['values']=[list(map(float,x)) for x in actual['candidates']['values']]
    check(encode(actual)==encode(expected),'model channel or mask')


def review_game(g,raw,tape):
    name=g['game']
    check(all(e['game']==name for e in tape) and tape[0]['kind']=='open' and not tape[0]['trainable']
          and tape[0]['source']=='synthetic','event opening')
    by=lambda k:[r for r in raw if r['channel']==k]
    items=lambda k:[r for r in tape if r['kind']==k]
    check([x['data']['op'] for x in by('world')]==g['ops'],'outside script')
    verdict,=items('verdict')
    close,=by('closure')
    start,=by('starts')
    end,=by('endpoint')
    ids=start['data']['ids']
    final=end['data']['at90']
    limit=end['frame']
    check(ids==[31,52] and end['data']==g['endpoint'] and limit==close['data']['end']==g['end']
          and limit==verdict['frame'] and bool(close['data']['lost'])==(final is None),'judge source')
    won=None
    if final:
        states=final['final']
        target=states[str(end['data']['entrant'])]
        won=target['lastattacker'] in ids and any(target[x] for x in ['dead','down'])
        check(won==final['win'] and final['ticks']==limit and 0<limit<=5400 and limit%30==0 and
              (limit==5400 or won or target['dead'] or all(states[str(i)]['dead'] for i in ids)),'90-second verdict')
    check(verdict['won'] is won and verdict['truncated']==(won is None) and verdict['source']==key(end['data']),
          'censor or referee')
    stats=Counter(episodes=1,verdicts=1,known=int(won is not None),wins=int(won is True),losses=int(won is False),
                  truncated=int(won is None),no_decisions=int(not items('select')))
    opened={}
    done={}
    sent=defaultdict(list)
    evidence=[]
    n=Counter()
    outer=Counter()
    calls=Counter()
    history={k:[] for k in SEATS}
    last=dict.fromkeys(SEATS)
    targets=dict.fromkeys(SEATS)
    here=dict(zip(SEATS,(0,1)))
    due=Counter()
    received=Counter()
    weights=list(map(f32,json.loads(Path('route-v6.json').read_bytes())))
    input_rows=iter(items('input'))
    action_rows=iter(items('start'))
    reqs=iter(items('request'))
    selection=iter(items('select'))
    eventframes=defaultdict(set)
    empty=set()
    for j,r in enumerate(raw):
        d,t,kind=r['data'],r['frame'],r['channel']
        now=t/60
        if kind=='world':
            _,i,op,*args=d['op']
            seat=SEATS[i]
            goal=targets[seat]
            if op in ('visit','arrive'):
                dest=args[0] if args else goal
                if dest!=here[seat] and goal is not None:
                    due[seat]=now+6
                here[seat]=dest
                history[seat].append(('visit',now,dest,None))
            elif op=='clear':
                targets[seat]=None
            elif op=='mail':
                other=SEATS[1-i]
                receiver_target=targets[other]
                history[seat].append(('receive',now,here[other],-1 if receiver_target is None else receiver_target))
                received[seat]+=1
            elif op=='choose':
                eventframes[t].add(seat)
                outer[seat]+=1
                stats['choose']+=1
                new=goal is None or now>=due[seat] or here[seat]==goal
                if goal is not None and now>=due[seat]:
                    history[seat].append(('visit',now,goal,None))
                expect_rank=new
            continue
        if kind=='enter':
            check(d==dict(seat=seat,call=outer[seat],origin=101+here[seat]),'outer seat or origin')
        if kind=='route_inputs':
            check(expect_rank and raw[j-1]['channel']=='before' and raw[j+1]['channel']=='ranks','emission order')
            rank=raw[j+1]['data']
            calls[seat]+=1
            context,packet=route.unpack(d)
            rows,_=describe(history[seat],g['links'],here[seat],now,weights,ids[i])
            legal=[101+x for x,_,_ in rows]
            target=101+max(rows,key=lambda x:x[-1])[0] if rows else 0
            wanted=dict(game=name,opening=g['opening'],geometry=g['geometry'],seat=seat,
                        frame=t,call=calls[seat],seq=n[seat]+1,origin=101+here[seat],legal=legal)
            check(context==wanted and packet==dict(version='route-descriptor/1',rows=[
                  dict(id=101+x,values=values) for x,values,_ in rows]),'independent six-column audit')
            check(rank['legal']==legal and rank['scores']==[score for _,_,score in rows]
                  and rank['original']==target==rank['pick']['actual'] and rank['received']==received[seat],
                  'rank order, score or result')
            prev=done.get((seat,n[seat]))
            check(prev==raw[j-1]['data']['previous'] and rank['previousSeq']==(prev['seq'] if prev else None),
                  'previous not available')
            entry=next(input_rows)
            check(entry['binding']==d['binding'] and entry['context']==context and entry['outer']==outer[seat]
                  and entry['delivery']==(key(prev) if prev else None),'input binding')
            personal(entry,context,[x[1] for x in rows],prev,last[seat])
            isolation(g,raw,j,entry)
            targets[seat]=target-101 if target else None
            due[seat]=now+6
            stats['rank_calls']+=1
            if not legal:
                empty.add((seat,n[seat]+1))
                stats['empty']+=1
                continue
            act=next(selection)
            check(act['ticket']==key(entry) and legal[act['index']]==act['target']==target,'chosen index')
            last[seat]=target
            stats.update(inputs=1,candidates=len(legal),delivered=int(prev is not None),
                         same_frame_delivery=int(bool(prev and prev['end']==t)),
                         reused_empty_seq=int((seat,n[seat]+1) in empty))
            if n[seat] and not prev:
                stats['unavailable_at_rank']+=1
        if kind=='return':
            check(d['target']==(None if targets[seat] is None else targets[seat]+101)
                  and (raw[j-1]['channel']=='enter')==(not expect_rank),'cached result')
            stats['cached_return']+=int(not expect_rank)
        if kind=='execution':
            a=d['seat']
            n[a]+=1
            rank=d['legal'] is not None
            idx=(a,n[a])
            start_event=next(action_rows)
            check(d['seq']==n[a] and d['origin']==101+here[a] and d['goal']==101+targets[a]
                  and start_event['ticket']==(key(entry) if rank else None),'execution binding')
            if rank:
                check(raw[j-1]['channel']=='ranks' and d['legal']==entry['context']['legal'],'ranked start')
            else:
                check(op=='seek' and d['goal']==last[a],'unknown cached destination')
            stats['executions']+=1
            stats['restores']+=int(not rank)
            opened[idx]=start_event
        if kind=='callback':
            idx=(d['seat'],d['seq'])
            check(idx in opened and idx not in done and raw[j+1]['channel']=='seek_return'
                  and d==raw[j+1]['data'] and opened[idx]['target']==d['goal'],'unmatched request')
            sent[idx].append(t)
            check(next(reqs)==dict(kind='request',game=name,frame=t,seat=idx[0],seq=idx[1],
                  target=d['goal'],attempt=len(sent[idx])),'request order')
            stats['callbacks']+=1
        if kind=='actions':
            idx=(d['actor'],d['seq'])
            x=opened[idx]
            stamps=sent[idx]
            check(idx not in done and d['end']==t and d['start']==x['frame'] and d['requests']==len(stamps)
                  and d['issued']==(stamps[0] if stamps else None) and all(d[k]==x[k]
                  for k in ('origin','target','legal','previousSeq')),'closure mismatch')
            reason=d['reason']
            expected={'native_deadline':'failed','entered':'completed','retry':'interrupted',
                      'reassigned':'interrupted','policy_change':'interrupted',
                      'episode_end':'censored','record_lost':'censored'}[reason]
            check(expected==d['outcome'] and (expected!='censored' or t==limit),'outcome class')
            if reason in ('retry','reassigned'):
                replacement=opened[idx[0],idx[1]+1]
                check(replacement['frame']==t and replacement['previousSeq'] is None,'same-frame leak')
                stats['same_frame_replacement']+=1
            stats[expected]+=1
            stats[reason]+=1
            stats['closed']+=1
            stats['issued' if stamps else 'unsent']+=1
            stats['delayed']+=int(bool(stamps) and stamps[0]>d['start'])
            stats['request_repeats']+=max(0,len(stamps)-1)
            stats['ranked_issued']+=int(d['legal'] is not None and bool(stamps))
            stats['ranked_with_endpoint']+=int(d['legal'] is not None and won is not None)
            stats['ranked_issued_with_endpoint']+=int(d['legal'] is not None and bool(stamps) and won is not None)
            valid=len(d['legal'] or [])>1 and bool(stamps) and expected!='censored'
            stats['valid']+=int(valid)
            stats['valid_with_endpoint']+=int(valid and won is not None)
            done[idx]=d
            evidence.append(dict(seat=idx[0],seq=idx[1],ticket=x['ticket'],previous=x['previousSeq'],
                                 requests=stamps,closure=key(d),result=expected,reason=reason))
    stats['shared_frames']=sum(len(a)>1 for a in eventframes.values())
    check(set(done)==set(opened) and len(items('close'))==len(done) and
          len(items('empty'))==stats['empty'] and len(items('cache'))==stats['cached_return']
          and all(next(it,None) is None for it in (input_rows,selection,action_rows,reqs)),'orphans')
    check(stats['closed']==stats['inputs']+stats['restores'] and
          stats['choose']==stats['inputs']+stats['empty']+stats['cached_return'],'denominators')
    return dict(game=name,count=dict(stats),result=won,frame=limit,per_seat=close['data']['counts'],
                links=evidence,trainable=False)


def review(root,plan):
    raw=(root/'observed.jsonl').read_bytes().splitlines(True)
    native=(root/'baseline.jsonl').read_bytes().splitlines(True)
    check([line for line in raw if json.loads(line)['channel']!='route_inputs']==native,'baseline mismatch')
    build=json.loads((root/'build.json').read_bytes())
    for lane in ('baseline','observed'):
        files=study.code(plan,lane)
        check({k:study.digest(v.encode()) for k,v in files.items()}==build[lane]['sources'],'assembly inputs')
    check(build['baseline']['assembly']!=build['observed']['assembly'],'missing variant')
    tape=(root/'events.jsonl').read_bytes().splitlines(True)
    linked=list(link.readback(tape,plan['episodes'],raw))
    reports=[]
    total=Counter()
    for g,records in link.games(raw,plan['episodes']):
        part=[row for row in linked if row['game']==g['game']]
        if not reports:
            mutations=rejects(g,records)
            damaged_tape(root,plan)
        info=review_game(g,records,part)
        reports.append(info)
        total.update(info['count'])
    with ZipFile(study.old.PREV) as z:
        with z.open('personal.jsonl') as f:
            val=json.loads(f.readline())['tensor']
        try:
            route.model_input(val)
        except ValueError:
            pass
        else:
            raise ValueError('legacy cross-task join')
    check(total['choose']==plan['calls'] and all(total[k]>0 for k in
          ('shared_frames','same_frame_delivery','same_frame_replacement','cached_return','restores',
           'reused_empty_seq','retry','delayed','unsent','request_repeats','wins','losses','truncated',
           'no_decisions','completed','failed','interrupted','censored','valid_with_endpoint')),'coverage')
    return dict(accepted=True,trainable=0,origin='synthetic',episodes=reports,metrics=total,legacy_rejected=True,
                blocked=mutations+['deleted-personal-event','changed-choice-index'],plain_lines=len(native),
                plan=key(plan),materials=study.materials(root))


if __name__=='__main__':
    study.old.guard(True)
    home=Path(sys.argv[1])
    plan=json.loads((home/'plan.json').read_bytes())
    sys.stdout.buffer.write(encode(review(home,plan)))
