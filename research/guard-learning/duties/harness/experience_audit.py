"""Independent N8 checks from raw ranks, closure and 90-second referee, in a read-only process."""
from collections import Counter,defaultdict
from dataclasses import asdict
from pathlib import Path
import json
import re
import sys

from harness import experience as events,experience_study as run
from harness.experience import check,fields,key,encode


def indexed(rows,names):
    result={tuple(r[k] for k in names):r for r in rows}
    check(len(result)==len(rows),'duplicate raw source')
    return result


def projection(action,previous):
    # Only a referenced, preceding closure is evidence of delivery.
    available=action['previousSeq'] is not None
    prev=previous if available else None
    last=previous['target'] if previous else None
    loc=dict(had_choice=bool(previous),origin_matches_last=action['origin']==last if previous else None,
             feedback_issued=prev['issued'] is not None if available else None,
             feedback_outcome=prev['outcome'] if available else None,
             feedback_reason=prev['reason'] if available else None,
             feedback_frames=prev['end']-prev['start'] if available else None)
    legal=action['legal']
    values=[[None]*6 for _ in legal]
    if previous:
        for pos,target in enumerate(legal):
            values[pos][0]=int(target==last)
    return dict(task='n8-patrol/1',version='personal-view/1',local=loc,
                known={k:(v is not None) for k,v in loc.items()},
                columns=['equals_own_last_choice']+[None]*5,values=values,
                mask=[[previous is not None,False,False,False,False,False] for _ in legal])


def isolate(lines,position,view):
    row=json.loads(lines[position])
    seat,seq=row['seat'],row['seq']
    query=lambda seq_lines:events.personal_prefix(seq_lines,seat,seq)
    partial=lines[:position+1]
    check(query(partial)==view,'suffix dependence')
    # No access to another seat's payload, even if an impossible sentinel replaces it.
    redacted=[]
    for raw in partial:
        packet=json.loads(raw)
        if packet.get('seat') not in (seat,None):
            packet['payload']={'unavailable':True}
        redacted.append(encode(packet))
    check(query(redacted)==view,'cross-seat leak')
    if seq>1:
        # Withhold the delivery proof, then replace the preceding closure with
        # another possible undisclosed outcome. Neither may enter the input.
        hidden=[json.loads(b) for b in partial]
        hidden=[r for r in hidden if not (r['kind']=='deliver' and r['seat']==seat and r['seq']==seq)]
        masked=query(map(encode,hidden))
        for r in hidden:
            if r['kind']=='close' and r['seat']==seat and r['seq']==seq-1:
                p=r['payload']
                p.update(outcome='interrupted',reason='contact' if p['reason']!='contact' else 'policy_change')
        check(masked==query(map(encode,hidden)) and masked['view'].obs.previous is None and
              masked['view'].last_target==view['view'].last_target,'feedback without proof')
    # Replace the actual answer, future issues, feedback and verdict. An unreadable suffix
    # after the observation must also remain unread.
    suffix=[]
    for raw in lines[position+1:]:
        later=json.loads(raw)
        if later['kind']=='verdict':
            later['won']=not later['won']
        else:
            later['payload']={'undelivered':'mutated'}
        suffix.append(encode(later))
    check(query(partial+suffix)==view and query(partial+[b'inaccessible'])==view,'post-selection leak')
    # No released frame/label for the first disagreement, even with two simultaneous seats.
    visits=0
    def choose(v):
        nonlocal visits
        visits+=1
        if visits==seq:
            check(v==view['view'],'replay view')
            return next(k for k in v.obs.legal if k!=answer)
        return answers[visits-1]
    answers=[raw['payload']['target'] for raw in map(json.loads,lines)
             if raw.get('seat')==seat and raw['kind']=='choose']
    answer=answers[seq-1]
    gen=events.replay(lines,{seat:choose})
    try:
        for frame in gen:
            check(all(r.get('frame',0)<row['frame'] and r['kind']!='verdict' for r,_ in frame),'released divergent frame')
    except events.NoCounterfactual as exc:
        check(exc.args==(row['frame'],seat,seq) and next(gen,None) is None,'divergence guard')
    else:
        raise ValueError('counterfactual continued')


def inspect_game(tape,team,job,ref,start,close,sense,actions,ranks,build,fixture):
    game=team['episode']
    seat_names=['h0','h1']
    geometry=ref['fixture']
    layout='{}:{}:{}'.format(geometry['layout'],geometry['home'],geometry['target'])
    hunters=ref['hunters']
    check(all(k['episode']==game for k in (start,close,sense)) and start['ids']==hunters and
          len(set(hunters))==2 and team['actors']==seat_names and team['layout']==layout
          and ref['seed']==job['seed'] and game.endswith('-'+job['tag']) and job['tier']==8 and job['mode']=='N'
          and ref['build']==build and ref['arm']=='station' and not ref['gates'],'seat and task')
    final=ref['at90']
    end=final['ticks']
    victim=final['final'][str(ref['entrant'])]
    won=victim['lastattacker'] in hunters and (victim['dead'] or victim['down'])
    check(0<end<=5400 and end%30==0 and (end==5400 or won or victim['dead'] or
          all(final['final'][str(i)]['dead'] for i in hunters)),'terminal time')
    check(final['win']==team['won']==won and end==team['end']==close['sampled']==close['end']
          and not close['lost'] and not close['fallbacks'] and not team['truncated']
          and team['counts']==close['counts'],'terminal mismatch')
    expected=dict(game=game,opening=str(job['seed']),geometry=layout,task='n8-patrol/1',
                  source='fixture' if fixture else run.RAW,round=24,clock='native-relative-frame/60Hz',
                  seats=seat_names,schema='personal-events/1',kind='open')
    check(json.loads(tape[0])==expected and json.loads(tape[-1])==dict(kind='verdict',game=game,frame=end,
          won=won,truncated=False,counts=team['counts']),'single referee')
    times={(v[0],v[1]) for v in sense['observations']}
    check(len(times)==len(sense['observations']) and all(i in hunters and 0<=n<=end for n,i in times),'sense alignment')
    local=defaultdict(list)
    total=Counter(games=1,won=int(won),verdict=1)
    inputs=[]
    for pos,(row,seen) in enumerate(events.read_events(tape)):
        if row['kind'] in ('open','verdict'):
            check(pos in (0,len(tape)-1) and row['game']==game,'terminal count')
            continue
        a=row['seat']
        seq=row['seq']
        if row['kind']=='observe':
            isolate(tape,pos,seen)
            inputs.append(dict(ticket=seen['ticket'],tensor=seen['tensor']))
        local[a,seq].append((row,seen))
    check(len(list(events.replay(tape,{})))==len({json.loads(line).get('frame',0) for line in tape}),'full replay')
    for actor,who in zip(seat_names,hunters):
        prior=None
        for k in range(1,team['counts'][actor]+1):
            act=actions.pop((game,actor,k))
            rank=ranks.pop((game,actor,k))
            start_at,issued,ended=act['start'],act['issued'],act['end']
            legal,target=act['legal'],act['target']
            check((start_at,who) in times and rank['id']==who and rank['frame']==start_at and
                  rank['room']==act['origin'] and legal==rank['legal']==sorted(set(legal))
                  and len(legal)==len(rank['scores']) and target==rank['pick']['actual']==rank['original']
                  and legal.index(target)==rank['scores'].index(max(rank['scores'])),'raw ranking')
            check(act['previousSeq']==rank['previousSeq'] and (issued is not None)==(act['requests']>0)
                  and 0<=start_at<=ended<=end and (issued is None or start_at<=issued<=ended)
                  and (not prior or prior['end']<=start_at),'execution')
            pending=local.pop((actor,k))
            def take(kind,at):
                packet,info=pending.pop(0)
                check(packet['kind']==kind and packet['frame']==at,'phase')
                return packet,info
            delivered=None
            if act['previousSeq'] is not None:
                check(prior and act['previousSeq']==k-1 and prior['outcome']!='censored'
                      and prior['reason'] not in ('retry','reassigned'),'unproved prior')
                delivered=dict(target=prior['target'],issued=prior['issued'] is not None,
                    frames=prior['end']-prior['start'],outcome=prior['outcome'],reason=prior['reason'])
                ev,_=take('deliver',start_at)
                check(ev['payload']==dict(previous_seq=k-1,feedback=delivered),'delivery')
                total.update(delivered=1,same_frame=int(prior['end']==start_at))
            obs,seen=take('observe',start_at)
            view=seen['view']
            check(view.obs.origin==act['origin'] and list(view.obs.legal)==legal and
                  view.last_target==(prior['target'] if prior else None) and
                  (asdict(view.obs.previous) if view.obs.previous else None)==delivered and
                  encode(projection(act,prior))==encode(seen['tensor']),'private projection')
            choice,_=take('choose',start_at)
            check(choice['payload']==dict(index=legal.index(target),target=target,ticket=key(obs)),'actual choice')
            if issued is not None:
                issue,_=take('issue',issued)
                check(issue['payload']==dict(target=target),'sent')
            closed,result=take('close',ended)
            valid=len(legal)>1 and issued is not None and act['outcome']!='censored'
            check(not pending and closed['payload']==dict(target=target,outcome=act['outcome'],reason=act['reason'])
                  and result['valid']==valid and (act['reason']!='episode_end' or ended==end),'closure')
            check((act['outcome']=='completed')==(act['reason']=='entered') and
                  (act['outcome']!='completed' or act['lastRoom']==target),'completion')
            total.update(decisions=1,candidates=len(legal),close=1,issued=int(issued is not None),
                         delayed=int(issued is not None and issued>start_at),not_sent=int(issued is None),
                         prior_choices=int(prior is not None),known_relation=len(legal) if prior else 0,valid=int(valid))
            total[act['outcome']]+=1
            prior=act
    check(not local,'unmatched action')
    total['no_decision']=int(not total['decisions'])
    joined=list(events.decisions(tape))
    check(len(joined)==total['decisions'] and sum(row['valid'] for _,row in joined)==total['valid'],'offline join')
    return dict(episode=game,geometry=layout,opening=job['seed'],end=end,won=won,counts=dict(total)),inputs


def positive(rows,model,outputs):
    old=run.core.v1.Memory(model.state['weights'])
    new=run.core.Session(model)
    check(model.state['enabled']==run.core.DEFAULT and len(outputs)==2*len(rows),'head registry')
    count=0
    for record in rows:
        old.start()
        new.start()
        check(not old.slots and not new.memory,'episode reset')
        trace=record['trace']
        check(trace[0][0]==0 and trace[-1][0]>300 and
              all(a[0]<b[0] and a[0]%30==0 for a,b in zip(trace,trace[1:])),'trace clock')
        for slot,(seat,role) in enumerate([('resident','outpost'),('hunter','hunter')]):
            receipt=record['receipts'][seat].split('DDAWING ',1)[1].split()[:6]
            proof=dict(term.split('=',1) for term in receipt)
            check(proof['id']==str(record['ids'][slot]) and proof['role']==role and proof['weight']=='0'
                  and proof['bias']==proof['patrol']==record['arm'][slot],'assignment')
            last=None
            personal=[]
            for t in (0,60,120,180,240,300):
                state=next(s for at,s in reversed(trace) if at<=t)[proof['id']]
                room=state['hull']
                check(room and not state['removed'],'missing own room')
                x=[slot,int(proof['bit']),int(proof['patrol']),int(t>0 and room!=last)]
                last=room
                obs=dict(zip(('role','own_bit','executed_duty','changed_room'),x))
                personal.append(obs)
                h=old.advance(slot,x+[0]*20)
                check(h==new.advance(slot,obs)[0],'role history')
            value=run.core.v1.heads(old.w,h)['value']
            check(encode(outputs[count])==encode(dict(input=key(personal),value=value)),'v1/v2 output')
            count+=1
    return dict(task=run.STATION,games=len(rows),sequences=count,steps=count*6,
                max_value_error=0,max_memory_error=0,model=key(model.state),parent=model.state['parent'])


def audit(*,directory,fixture,index):
    root=Path(directory)
    check(index==run.manifest(root),'materials')
    data=run.timeline(fixture)
    design=data['design']
    groups=[]
    for line in (root/'events.jsonl').read_bytes().splitlines(keepends=True):
        if json.loads(line)['kind']=='open':
            groups.append([])
        groups[-1].append(line)
    sources=[data['episodes'],design['jobs'],data['referee'],data['starts'],data['closure'],data['senses']]
    check(groups and all(len(g)==len(groups) for g in sources),'source coverage')
    check(len(indexed(data['episodes'],['episode']))==len(groups),'episode identity')
    actions=indexed(data['actions'],('episode','actor','seq'))
    ranks=indexed(data['ranks'],('episode','seat','seq'))
    games,inputs=[],[]
    total=Counter()
    for records in zip(groups,*sources):
        info,views=inspect_game(*records,actions,ranks,design['build'],fixture)
        games.append(info)
        inputs.extend(views)
        total.update(info['counts'])
    check(not actions and not ranks and len({v['ticket'] for v in inputs})==len(inputs)==total['decisions']
          and b''.join(encode(v) for v in inputs)==(root/'personal.jsonl').read_bytes(),'unmatched views')
    geoms=Counter(g['geometry'] for g in games)
    check(set(geoms.values())=={2} and len({(g['opening'],g['geometry']) for g in games})==len(geoms),
          'geometry blocks')
    check(total['candidates']==sum(len(v['tensor']['values']) for v in inputs),'legal denominator')
    known=[sum(mask[j] for v in inputs for mask in v['tensor']['mask']) for j in range(6)]
    check(known==[total['known_relation'],0,0,0,0,0],'unsupported candidate columns')
    seats={key(r):r['seat'] for tape in groups for r in map(json.loads,tape) if r['kind']=='observe'}
    for sample in inputs:
        t=sample['tensor']
        try:
            run.station_input(t['task'],seats[sample['ticket']],[t])
        except ValueError as e:
            check(str(e)=='incompatible task or role','wrong reason')
        else:
            raise ValueError('accepted incompatible task')
    control=positive(run.station_rows(fixture),run.network(fixture),run.load(root/'station.json'))
    if fixture is None:
        required=dict(games=12,won=8,no_decision=2,verdict=12,decisions=83,candidates=1360,
                      issued=82,delayed=8,not_sent=1,close=83,censored=7,delivered=63,valid=75)
        check(all(total[k]==n for k,n in required.items()) and control['sequences']==128,'real coverage')
    heads=dict(n8=dict(decision_positions=len(inputs),choice_labels=len(inputs),enabled_compatible=[],
                       role_compatible=0,own_bit_proven=0,executed_duty_proven=0,changed_room_fixed_interval_inputs=0,
                       outcomes_observed=total['close']-total['censored'],feedback_missing=len(inputs)-total['delivered'],
                       candidate_positions=total['candidates'],known_per_column=known,complete_candidates=0,
                       unchosen_no_outcomes=total['candidates']-len(inputs),value_input=0,coordination_labels=0,
                       duty_labels=0,team_endpoints=len(groups),games_with_choices=len(groups)-total['no_decision']),
               wing=dict(value_input=control['sequences'],value_supervision_read=0,enabled=['value'],
                         duty_correction_labels=0,candidate_lists=0,coordination_labels=0))
    isolation=dict(individual_prefixes=len(inputs),other_seat_redactions=len(inputs),
                   unreadable_suffixes=len(inputs),withheld_feedback=total['prior_choices'],divergences_stopped=len(inputs),
                   incompatible_views_rejected=len(inputs),geometry_blocks=len(geoms))
    passed=[total['games']==total['verdict'] and total['close']==total['decisions']==len(inputs),
            isolation['divergences_stopped']==len(inputs) and total['issued']+total['not_sent']==len(inputs),
            control['sequences']>0 and control['max_value_error']==0 and control['max_memory_error']==0
            and isolation['incompatible_views_rejected']==len(inputs)]
    return dict(status=passed,coverage=dict(total),episodes=games,heads=heads,
                positive=control,isolation=isolation,index=index)


if __name__=='__main__':
    run.guard(True)
    request=json.load(sys.stdin)
    fields(request,'directory','fixture','index')
    sys.stdout.buffer.write(encode(audit(**request)))
