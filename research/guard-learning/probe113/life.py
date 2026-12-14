"""Strict forward reader for the new single-life dialect only. Never expand a corpse row."""
import math


def need(ok,reason):
    if not ok:raise ValueError(reason)


def raw_check(raw,sample,motion):
    fields=raw.split()
    need(fields[0]=='DDARAID' and sample['removed'] is False and sample['position']==motion,'active sample')
    d=dict(x.split('=',1) for x in fields[1:])
    need(len(d)==len(fields)-1 and d.pop('removed')=='False','short or duplicate')
    d.pop('demand',None)
    value=float(d.pop('entrantVitalityLoss'))
    need(math.isfinite(value) and value==float(sample['loss']),'loss')
    s=sample['state']
    need(set(s)==set('id hull dead down captured lastattacker'.split()) and
         all(type(s[k]) is bool for k in ('dead','down','captured')) and
         d=={k:str(x) for k,x in s.items()} and s['dead'] is False and
         motion['id']==s['id'] and motion['hull']==s['hull'],'raidstate')
    return s


def inspect(events,game,pid,actors,rule):
    need(rule=='n8-single-life/1' and len(actors)==len(set(actors))==3,'scope')
    active=set(range(3))
    closed={}
    removed=set()
    actions=[]
    samples=[]
    stage=start=finish=None
    tick=-1
    pending=None
    due=False
    for line,ev in enumerate(events,1):
        k,t,d=ev['kind'],ev['tick'],ev['data']
        need(ev['pid']==pid and ev['game'] in ('',game),'foreign event')
        if k=='stage':
            need(not stage and d['ids']==actors and ev['game']==game,'stage')
            stage=ev
            continue
        if k=='life_start':
            need(stage and not start and t==0 and d['episode']==ev['game']==game and d['rule']==rule
                 and d['ids']==actors and d['mode'] in ('no-manager','outside-crew'),'life start')
            start=line
            continue
        need(k not in ('death','removed','sample','motion','endpoint','fault'),'mixed evidence')
        if not k.startswith('life_') and k not in ('neural','choice'):continue
        need(start and not finish and ev['game']==game and ev['worlds']==stage['worlds']+t and t<=5400,'event scope')
        if pending:
            need(k=='life_endpoint' and t==tick and d['terminal'] is True and d['win'] is pending['win']
                 and d['decisions']==len(actions) and d['refs']==pending['refs'] and d['states']==pending['states'],'endpoint')
            finish=dict(pending,line=line)
            continue
        if k=='life_sample':
            need(due and t==tick and t==30*len(samples) and d['bodies']>0 and
                 all(abs(d[key]-stage['data'][key]-t/60)<tol for key,tol in
                     [('round',.015),('global',1e-7),('physics',1e-5)]),'sampling clock')
            due=False
            refs=[closed[i]['key'] for i in sorted(closed)]
            need(d['refs']==refs and len(d['raw'])==len(d['positions'])==len(active),'sample scope')
            live=[raw_check(raw,s,m) for raw,s,m in zip(d['raw'],d['positions'],positions)]
            states=dict(zip(sorted(active),live))
            if t==0:need(len(live)==3 and not any(x['down'] or x['captured'] or x['lastattacker'] for x in live),'start')
            e=states[2] if 2 in active else closed[2]['state']
            win=(e['dead'] or e['down']) and e['lastattacker'] in actors[:2]
            samples.append(line)
            if win or 2 in closed or (0 in closed and 1 in closed) or t==5400:
                pending=dict(source='107/at90-single-life/1',ticks=t,win=win,states=live,refs=refs,
                             samples=samples,complete=True)
            continue
        need(not due and t==tick+1,'out of step')
        if k=='life_motion':
            tick=t
            positions=d['positions']
            need([v['id'] for v in positions]==[actors[i] for i in sorted(active)] and
                 all(math.isfinite(v['x']) and math.isfinite(v['y']) for v in positions) and
                 d['refs']==[closed[i]['key'] for i in sorted(closed)],'postmortem position or missing actor')
            due=t%30==0
        elif k=='life_end':
            key=d['key']
            i=key['slot']
            s=d['state']
            need(t>0 and i in active and key==dict(slot=i,id=actors[i],tick=t) and d['same'] is True and
                 s['id']==actors[i] and s['dead'] is True and set(s)==set('id dead down captured lastattacker hull'.split())
                 and all(type(s[x]) is bool for x in ('down','captured')) and
                 all(type(s[x]) is int for x in ('hull','lastattacker')) and
                 (d['cause'] is None or type(d['cause']) is str) and
                 (d['killer'] is None or type(d['killer']) is int),'unconfirmed death')
            closed[i]=dict(d,line=line)
            active.remove(i)
        elif k=='life_removed':
            i=d['key']['slot']
            need(i in closed and i not in removed and closed[i]['key']==d['key'],'removal')
            removed.add(i)
        elif k=='life_request':
            i=d['slot']
            need(i in (0,1) and i in active and actors[i]==d['id'] and t>0,'dead or foreign request')
            a,b=events[line:line+2]
            ticket=a['data']['ticket']
            need(a['kind']=='neural' and b['kind']=='choice' and b['data']['ticket']==ticket and
                 a['tick']==b['tick']==t and ticket['game']==game and ticket['seat']=='h'+str(i)
                 and ticket['frame']==t and ticket['seq']==d['seq'],'request binding')
            actions.append(dict(seat=ticket['seat'],seq=d['seq'],frame=t,neural=line+1,choice=line+2))
        elif k in ('neural','choice'):
            need(actions and actions[-1][k]==line,'unlinked consumption')
        else:raise ValueError('unknown life event')
    need(finish and not due,'missing endpoint')
    return dict(verdict=finish,requests=actions,deaths=list(closed.values()),removals=sorted(removed))


def settle(record,events,rule):
    proof=inspect(events,record['episode'],record['pid'],record['actors'],rule)
    need(record['verdict']==proof['verdict'] and record['deaths']==proof['deaths'] and
         [{k:q[k] for k in ('seat','seq','frame','neural','choice')} for q in record['requests']]==proof['requests'],
         'unaligned personal trajectory')
    return 1 if proof['verdict']['win'] else -1


def assemble(events,*,game,pid,actors,rule,requests,model,checkpoint,cursor,columns,evidence,source):
    """Build the v2 training-boundary record from a separately decoded action journal.
    The recorder cannot authorize training or sign its own receipt.
    """
    proof=inspect(events,game,pid,actors,rule)
    need([q['counter'] for q in requests]==list(range(cursor,cursor+len(requests))),'global cursor')
    record=dict(schema='ordered-six-episode/2',episode=game,pid=pid,actors=actors,seed=110,
                columns=columns,model=model,checkpoint=checkpoint,initialCursor=cursor,
                nextCursor=cursor+len(requests),requests=requests,source=source,trainable=False,
                evidence=evidence,verdict=proof['verdict'],deaths=proof['deaths'])
    need([{k:q[k] for k in ('seat','seq','frame','neural','choice')} for q in requests]==proof['requests'],
         'consumption coverage')
    return record
