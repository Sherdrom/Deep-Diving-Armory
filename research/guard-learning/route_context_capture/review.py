"""Additional read-only join after the normal N8/L audit. Never infer a missing row."""
import hashlib
from pathlib import Path
import runpy

ROOT = Path(__file__).resolve().parent.parent
port = runpy.run_path(str(ROOT/'route_context_port/check.py'))
Layout = port['ref']['Layout']
decode, same, need, encode = (port[k] for k in ('decode','same','require','encoded'))
validate = runpy.run_path(str(ROOT/'policy110/head.py'))['validate_input']
CHANNELS = ('graph','life_start','life_request','proposal','choice','life_end','life_endpoint')


def digest(b):
    return hashlib.sha256(b).hexdigest()


def ordered(lines, field, games):
    slots = {game:[] for game in games}
    last = 0
    for item in lines:
        name = item[field]
        need(name in slots and games.index(name)>=last,'episode order')
        slots[name].append(item)
        last = games.index(name)
    return slots


def from_host(game, events):
    ids = layout = stamp = active = endpoint = None
    dead, decisions = set(), []
    last = -1
    for e in events:
        kind, t, d = e['kind'], e['tick'], e['data']
        need(type(t) is int and last<=t<=5400 and endpoint is None,'host clock')
        last = t
        if kind=='graph':
            need(t==0 and layout is None,'graph declaration')
            layout = Layout(d)
            stamp = digest(encode(dict(ids=d['ids'],links=d['links']))[:-1])
        elif kind=='life_start':
            need(t==0 and ids is None and d['episode']==game and d['rule']=='n8-single-life/1','life start')
            ids = d['ids']
            need(len(ids)==len(set(ids))==3 and all(type(x) is int and x>0 for x in ids),'roster')
        elif kind=='life_end':
            i = d['key']['slot']
            need(active is None and i in range(3) and i not in dead and d['same'] is True and
                 d['state']['dead'] is True and d['state']['id']==ids[i],'life end')
            same(d['key'],dict(slot=i,id=ids[i],tick=t),'death identity')
            dead.add(i)
        elif kind=='life_request':
            i = d['slot']
            need(active is None and i in (0,1) and t>0 and layout and i not in dead,'live request')
            same(d,dict(slot=i,id=ids[i],seq=d['seq']),'seat binding')
            active = (t,i,d['seq'],None)
        elif kind=='proposal':
            need(active and active[0]==t and active[3] is None,'proposal order')
            active = (*active[:3],d)
        elif kind=='choice':
            need(active and active[0]==t and active[3] and d['source']=='hot/1','choice order')
            same(d['n'],len(decisions)+1,'decision count')
            decisions.append((active,d))
            active = None
        else:
            need(active is None and d['terminal'] is True and t%30==0,'endpoint')
            same(d['decisions'],len(decisions),'final count')
            endpoint = t
    need(endpoint is not None and layout and ids,'missing declaration or end')
    return ids,layout,stamp,decisions,endpoint


def review(jobs, events, runtime, columns):
    """Pass the independent jobs and complete ordered streams, preserving both episode boundaries."""
    games = [j['episode'] for j in jobs]
    need(games and len(games)==len(set(games)),'game keys')
    host = ordered((e for e in events if e['kind'] in CHANNELS),'game',games)
    wire = ordered(runtime,'episode',games)
    side = ordered(columns,'game',games)
    stats = []
    for job,game in zip(jobs,games):
        ids,layout,stamp,decisions,end = from_host(game,host[game])
        same(len(side[game]),len(decisions),'column count')
        n = cached = resumed = last = 0
        seq = dict(h0=0,h1=0)
        calls = seq.copy()
        enters = seq.copy()
        closed = False
        turn = None
        for ordinal,e in enumerate(wire[game],1):
            k,t,d = e['channel'],e['frame'],e['data']
            same(e['ordinal'],ordinal,'runtime order')
            need(type(t) is int and last<=t<=end,'runtime clock')
            last = t
            if ordinal==1:
                same([k,d['episode'],d['ids']],['starts',game,ids[:2]],'roster binding')
            elif k=='starts':
                raise ValueError('repeated start')
            if k=='closure':
                need(not closed and turn is None and d['lost'] is False,'closure')
                same([d['episode'],d['end'],d['counts']],[game,end,seq],'closure counts')
                closed = True
            elif k=='enter':
                need(not closed,'closed')
                need(turn is None and d['seat'] in seq,'enter')
                enters[d['seat']] += 1
                same(d['call'],enters[d['seat']],'enter call')
                turn = dict(frame=t,seat=d['seat'],origin=d['origin'],phase='enter')
            elif k=='before':
                need(turn and turn['phase']=='enter' and turn['seat']==d['seat'] and t==turn['frame'],'before')
                turn['phase'] = 'before'
            elif k=='route_inputs':
                need(turn and turn['phase']=='before' and t==turn['frame'] and n<len(decisions),'new request')
                seat,origin = turn['seat'],turn['origin']
                calls[seat] += 1
                binding = digest(d['wire'].encode())
                same(d['binding'],binding,'wire binding')
                w = decode(d['wire'])
                packet = w['packet']
                rows = [r['values'] for r in packet['rows']]
                legal = [r['id'] for r in packet['rows']]
                need(all(type(x) is int and x>0 for x in legal+[origin]),'room ids')
                validate(rows,[True]*len(rows))
                context = dict(game=game,frame=t,seat=seat,call=calls[seat],seq=seq[seat]+1,
                               origin=origin,legal=legal,opening=job['opening'],geometry=job['geometry'])
                same(w,dict(context=context,packet=dict(version='route-descriptor/1',
                     rows=[dict(id=i,values=v) for i,v in zip(legal,rows)])),'ordered descriptor')
                ticket = {k:context[k] for k in ('game','seat','seq','call','frame')}
                ticket['binding'] = binding
                (frame,i,s,proposal),choice = decisions[n]
                same([frame,'h'+str(i),s],[t,seat,seq[seat]+1],'life ticket')
                same(proposal['ticket'],ticket,'proposal ticket')
                same(choice['ticket'],ticket,'choice ticket')
                same(proposal['mask'],[True]*len(rows),'mask')
                same(choice['index'],proposal['sample']['index'],'sample index')
                pick = choice['index']
                need(type(pick) is int and (0<=pick<len(rows) if rows else pick==-1),'index')
                target = legal[pick] if rows else 0
                same(choice['target'],target,'target')
                expected = layout.column(origin,legal,rows)
                item = side[game][n]
                need(type(item['reach']) is list and all(type(x) in (int,float) and 0<x<=1 for x in item['reach']),
                     'missing or invalid column')
                same(dict(item,reach=list(map(float,item['reach']))),dict(ticket,schema='route-reach6-side/1',
                     ordinal=n+1,graph=stamp,reach=expected),'side row')
                turn.update(phase='input',legal=legal,target=target,actor=ids[i])
                n += 1
            elif k=='ranks':
                need(turn and turn['phase']=='input' and t==turn['frame'],'rank')
                seat = turn['seat']
                same([d['seat'],d['frame'],d['id'],d['room'],d['seq'],d['legal'],d['pick']['actual']],
                     [seat,t,turn['actor'],turn['origin'],seq[seat]+1,turn['legal'],turn['target']],'rank identity')
                turn['phase'] = 'rank' if turn['legal'] else 'selected'
            elif k=='execution':
                need(not closed,'closed')
                seat = d['seat']
                seq[seat] += 1
                same(d['seq'],seq[seat],'execution seq')
                if d['legal'] is None:
                    need(turn is None,'resume inside choice')
                    resumed += 1
                else:
                    need(turn and turn['phase']=='rank','orphan execution')
                    same([seat,t,d['origin'],d['legal'],d['goal']],
                         [turn['seat'],turn['frame'],turn['origin'],turn['legal'],turn['target']],'execution')
                    turn['phase'] = 'selected'
            elif k=='return':
                need(turn and t==turn['frame'] and d['seat']==turn['seat'],'return')
                same(d['call'],enters[d['seat']],'return call')
                if turn['phase']=='enter':
                    cached += 1
                else:
                    need(turn['phase']=='selected' and (d['target'] or 0)==turn['target'],'return target')
                turn = None
        need(closed and turn is None and n==len(decisions),'unfinished join')
        stats.append(dict(requests=n,noRankReturns=cached,resumed=resumed))
    return stats
