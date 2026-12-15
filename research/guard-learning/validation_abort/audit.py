"""Incident-specific read-only proof for resident wave 020. No dynamic imports from evidence."""
import argparse
from collections import Counter
import hashlib
import json
import math
from pathlib import Path
import sys

ROOT = Path('/private/tmp/dda-resident.bvKuVF6O/w020')
ARCH = Path.home()/'Library/Application Support/Deep-Diving-Armory/ResearchArchives'
PLAN = '2d4891e156208aaa312caf48aa60e7a3cdc843de3514b35dd30f389057af9ae2'
REQUEST = '61d21e9a79b9be2f1b230dd10ecab5b0916b6afa6012e6fc7e4932b87efba13d'
HOT = '4be9150b00ea27ef5b10bb2b223f3e6107dfbb8848d06702a3328f926362faae'
PRIOR = 'be82eeeace5258ffc72be6d2460d81c88d74c39c30c205635afb0d2e0945eca5'
STATE = 'dc36fcbd78804cbbec215bb541f6d80c80ad36056c4a6e724cd00ba39f7e2e2b'
PINS = {
    'a': ('3eeab58e169d6b86345cef97a897df9998a8067d21813dc4c25c6fdd1b607698',
          '50f55138c110ee03b5bdc2dd5e7ea3e71a1d7360a200d98fa44e54fd7e347e2b',
          'cc3ffc19f3a9f37dc107a52bf7d74d4fcb6587664a2cf70ddc5622707524b204',
          '60c2c65445d4226755c3200d484dc34a63242528cc5effc4d115c7505f6df7dc'),
    'b': ('652845ec3b893218b68beff36767a0aa655021614e35e67d20a1ae95f2e723cc',
          '6447264f7ad0443337375d08b81bf26585c92789754bf1caeac4caf0a9fa4e67',
          'e157e5a8be025468de65ab4a69a762a8977c0b2aa7d462296342d7df4178e846',
          'd319e6538225e0439b4a842ec2d60132c5d32700b555595466c2b23ba71999d3')
}


def need(ok, why):
    if not ok:
        raise ValueError(why)


def sha(b):
    return hashlib.sha256(b).hexdigest()


def encode(x):
    return (json.dumps(x, sort_keys=True, separators=(',', ':'), allow_nan=False)+'\n').encode()


def key(x):
    return sha(encode(x))


def unique(pairs):
    need(len(dict(pairs)) == len(pairs), 'duplicate field')
    return dict(pairs)


def parse(b):
    return json.loads(b, object_pairs_hook=unique)


def raw(p, pin=None):
    need(p.is_file() and not p.is_symlink(), 'missing or linked '+p.name)
    b = p.read_bytes()
    need(not pin or sha(b)==pin, 'different bytes: '+p.name)
    return b


def read(p, pin=None):
    return parse(raw(p,pin))


def lines(p, pin=None):
    b = raw(p,pin)
    need(b.endswith(b'\n'), 'partial last line: '+p.name)
    return [parse(x) for x in b.splitlines()]


def absent(*paths):
    for p in paths:
        need(not p.exists() and not p.is_symlink(), 'unexpected '+p.name)


def bound(start, lanes, interrupted):
    """Each stalled process may be between Draw and its synchronous proposal append."""
    need(len(lanes)==len(interrupted)==2 and all(type(v) is bool for v in interrupted),
         'two slots required')
    need(type(start) is int and start>=0, 'bad parent cursor')
    for i,lane in enumerate(lanes):
        need(all(type(c) is int and c==start+2*k+i for k,c in enumerate(lane)), 'striped counter')
    used = sorted(lanes[0]+lanes[1])
    edge = start+2*max(map(len,lanes))
    possible = [start+2*len(lanes[i])+i for i in (0,1) if interrupted[i]]
    safe = start+2*max(len(lanes[i])+int(interrupted[i]) for i in (0,1))
    need(safe<2**44, 'counter limit')
    return dict(start=start, confirmed=used, counts=list(map(len,lanes)), observedEndExclusive=edge,
                possibleNotConfirmed=possible, reservedOnly=sorted(set(range(start,safe))-set(used+possible)),
                safeNext=safe)


def pin_tree(root):
    req = read(root/'pending/request.json',REQUEST)
    a = req['authorization']
    need(req['root']==str(ROOT) and (a['plan'],a['wave'],a['firstBatch'])==(PLAN,20,260)
         and req['cap']==2 and req['groups']==[['a','b']] and req['mode']=='series', 'scope')
    for base,k in [('pending','files'),('output','expected')]:
        for name,pin in req[k].items():
            raw(root/base/name,pin)
    build = read(root/'pending/build.json')
    for f,h in build['registered'].items():
        need(req['files']['projected/'+f]==h,'projected source '+f)
    spent = read(root/'spent.json')
    need(spent['request']==REQUEST and spent['keys']==req['table'] and spent['training'] is False,'dispatch')
    for name in 'ab':
        p = root/'output'/name
        z = read(p/'freeze.json',req['table'][name]['freeze'])
        claim = read(p/'claim.json')
        need(z['name']==claim['label']==name and claim['request']==REQUEST and
             claim['freeze']==req['table'][name]['freeze'] and
             z['entry']==build['entry']==read(p/'engine.json',z['engine'])['Probe.dll'],'engine')
    return req


def anchor(cp):
    need(cp['policy']==key(cp['model']) and cp['step']==cp['model']['step'] and cp['seed']==110
         and len(cp['velocity'])==len(cp['model']['theta'])==64 and
         all(math.isfinite(x) for x in cp['velocity']+cp['model']['theta']), 'checkpoint identity')
    return dict(model=cp['policy'],state=key(cp),cursor=cp['cursor'],step=cp['step'])


def first_terminal(events, actors):
    """No endpoint inference from a kill, last action, or missing motion."""
    dead = {}
    result = None
    due = 0
    for n,x in events:
        k,d,t = x['kind'],x['data'],x['tick']
        if k=='life_end':
            i = d['key']['slot']
            need(i not in dead and d['same'] and d['state']['dead'] and actors[i]==d['state']['id']
                 and d['key']==dict(slot=i,id=actors[i],tick=t),'death')
            dead[i] = (d['key'],d['state'])
        if k=='life_sample':
            need(result is None and t==due and d['refs']==[dead[i][0] for i in sorted(dead)],'sample clock')
            due += 30
            live = [i for i in range(3) if i not in dead]
            need([p['state']['id'] for p in d['positions']]==[actors[i] for i in live] and
                 all(not p['removed'] and not p['state']['dead'] for p in d['positions']), 'life binding')
            entrant = dead[2][1] if 2 in dead else d['positions'][-1]['state']
            win = (entrant['dead'] or entrant['down']) and entrant['lastattacker'] in actors[:2]
            if win or 2 in dead or {0,1}<=dead.keys() or t==5400:
                result = (n,t,win)
    ends = [(n,x) for n,x in events if x['kind']=='life_endpoint']
    need(due==30*(events[-1][1]['tick']//30+1),'unobserved sample')
    if result is None:
        need(not ends,'spurious endpoint')
        return None
    n,t,win = result
    need(len(ends)==1 and ends[0][0]==n+1 and ends[0][1]['tick']==t and
         ends[0][1]['data']['terminal'] is True and ends[0][1]['data']['win'] is win,'endpoint')
    return dict(line=n+1,tick=t,win=win)


def requests(ev, rt, actors, packet):
    """Bind every life_request to the very next proposal and choice, plus its independent wire."""
    kinds = [x['kind'] for _,x in ev]
    positions = [i for i,k in enumerate(kinds) if k=='life_request']
    wires = [i for i,(_,x) in enumerate(rt) if x['channel']=='route_inputs']
    need(len(positions)==len(wires)==kinds.count('proposal')==kinds.count('choice')==
         sum(x['channel']=='ranks' for _,x in rt), 'incomplete ticket')
    calls = Counter()
    rows = []
    for k,(i,j) in enumerate(zip(positions,wires)):
        n,r = ev[i]
        need(kinds[i:i+3]==['life_request','proposal','choice'] and
             [z['channel'] for _,z in rt[j-1:j+2]]==['before','route_inputs','ranks'],'ticket order')
        p,c = (ev[i+b][1]['data'] for b in (1,2))
        wire,rank = (rt[j+b][1]['data'] for b in (0,1))
        obj = parse(wire['wire'])
        ctx = obj['context']
        slot = r['data']['slot']
        seat = 'h'+str(slot)
        calls[seat]+=1
        legal = ctx['legal']
        digest = sha(wire['wire'].encode())
        tick = r['tick']
        ticket = dict(game=packet['game'],seat=seat,seq=r['data']['seq'],call=calls[seat],
                      frame=tick,binding=digest)
        need(slot in (0,1) and actors[slot]==r['data']['id']==rank['id'] and
             p['ticket']==ticket==c['ticket'] and wire['binding']==digest and
             ctx['game']==rank['episode']==packet['game'] and ctx['call']==calls[seat] and
             ctx['seat']==rank['seat']==seat and ctx['seq']==rank['seq']==ticket['seq'] and
             tick==ctx['frame']==rank['frame']==rt[j][1]['frame']==ev[i+1][1]['tick']==ev[i+2][1]['tick'],
             'ticket binding '+str(n))
        values = obj['packet']['rows']
        need(legal==rank['legal']==[v['id'] for v in values] and p['mask']==[True]*len(legal)
             and len(legal)>1 and all(len(v['values'])==6 for v in values), 'ordered domain')
        s = p['sample']
        counter = packet['start']+2*k+packet['slot']
        u = (int(sha(f'sample/110/{counter}'.encode())[:13],16)+.5)/2**52
        need(s['counter']==counter and s['draw']==u and c['n']==k+1 and c['source']=='hot/1',
             'counter or draw '+str(n))
        probs = s['probabilities']
        need(len(probs)==len(legal)==len(s['scores']) and all(0<=q<=1 for q in probs)
             and abs(math.fsum(probs)-1)<2e-12,'probability')
        cum = 0.
        pick = len(probs)-1
        for index,prob in enumerate(probs):
            cum += prob
            if u<cum:
                pick=index
                break
        need(pick==s['index']==c['index'] and legal[pick]==c['target']==rank['pick']['actual']
             and rank['pick']['status']=='external', 'action')
        rows.append(dict(s,seat=seat,call=calls[seat],rows=[v['values'] for v in values]))
    return rows


def guard(root):
    folder = root/'wave-a-b'
    ledger = read(folder/'ledger.json','8aa330f1a01455312697650bfea52433169ba5bf3841a7a536168358931de44e')
    entries = lines(folder/'resources.jsonl',ledger['digest'])
    last = '0'*64
    peaks = {}
    for i,x in enumerate(entries,1):
        d = x['data']
        need(x['kind']=='guard' and d['seq']==i and d['previous']==last,'resource chain')
        last = key(d)
        if d['site']=='wait4.peak':
            need(d['pid'] not in peaks,'duplicate reap')
            peaks[d['pid']] = (i,d['one'])
    need(ledger['last']==last and ledger['count']==len(entries) and len(peaks)==2,'reap ledger')
    return peaks


def reap(root,name,peaks):
    base = root/'output'/name
    obs = read(base/'observed.json',PINS[name][2])
    fin = read(base/'finish.json',PINS[name][3])
    z = read(base/'freeze.json')
    mf = read(base/'manifest.json')
    first = read(base/'first.json')
    pid = mf['pid']
    need(pid==obs['pid']==obs['waitPid']==fin['pid']==first['pid'] and
         obs['nonce']==mf['nonce'] and z['exe']==mf['exe'] and z['entry']==mf['entry'] and
         obs['samples'] and all((s['pid'],s['birth'],s['parent'],s['exe'],s['children'],s['ip'])==
         (pid,mf['birth'],mf['parent'],mf['exe'],0,0) for s in obs['samples']), 'worker identity')
    errors = lines(base/'errors.jsonl')
    need(first==fin['first'] and first['admitted']==1 and first['reason']==obs['fault']==
         errors[0]['data']['detail']==('ValueError: active tables' if name=='a' else 'ValueError: cancelled')
         and errors[1]['data']['signal']=='KILL' and errors[1]['data']['pid']==pid and
         first['at']<=errors[1]['data']['time']<=obs['reapedAt'],'failure boundary')
    need(lines(base/'boundary.jsonl')[-2:]==[
        dict(kind='wait',data=dict(pid=pid,elapsed=obs['elapsed'],exit=-9)),
        dict(kind='gone',data=dict(pid=pid,gone=True))],'wait/gone')
    need(obs['exit']==-9 and obs['gone'] and fin['deleted'] and
         all(d['code']==1 and d['procErrno']==3 for d in [obs['after'],fin['absent']])
         and fin['base']==z['base'] and fin['trust']==z['base']['trust']
         and peaks[pid][1]==obs['maxRSSBytes'],'resource cleanup')
    absent(root/('unit-'+name))
    return dict(pid=pid,exit=-9,wait4Line=peaks[pid][0],gone=True,deleted=True,
                cpuUser=obs['userCPU'],cpuSystem=obs['systemCPU'],firstAt=first['at'],
                signalAt=errors[1]['data']['time'],reapedAt=obs['reapedAt'],fault=obs['fault'])


def part(rows,field,game):
    group = [(i,x) for i,x in enumerate(rows,1) if x[field]==game]
    need(group and group[-1][0]-group[0][0]+1==len(group),'noncontiguous journal')
    return group


def lane(root,req,name,cps,peaks):
    slot = 'ab'.index(name)
    out = root/'output'/name
    cap = out/'capture'
    proc = reap(root,name,peaks)
    obs = read(out/'observed.json')
    ev,rt = [lines(cap/(k+'.jsonl'),h) for k,h in zip(('events','runtime'),PINS[name][:2])]
    eb,rb = [(cap/(k+'.jsonl')).read_bytes().splitlines(keepends=True) for k in ('events','runtime')]
    stopped = read(out/'stopped-prefix.json')
    need(stopped['completeLines']==stopped['totalLines']==len(ev) and stopped['whole']==PINS[name][0]
         and all(x['pid']==proc['pid'] for x in ev)
         and ev[0]['data']['entry']==read(out/'freeze.json')['entry'],'worker prefix')
    for k in ('starts','route_inputs','ranks','actions','switches','closure','positions','senses'):
        need(encode([x['data'] for x in rt if x['channel']==k])==encode(lines(cap/(k+'.jsonl'))),'sidecar '+k)
    table = req['table'][name]
    games = table['keys']
    result = []
    pe,pr = 5,0
    for i,cp in enumerate(cps):
        game = games[i]
        es,rs = part(ev,'game',game),part(rt,'episode',game)
        need(es[0][0]==pe+1 and rs[0][0]==pr+1,'prefix splice')
        pe,pr = es[-1][0],rs[-1][0]
        need(es[0][1]['kind']=='binding' and rs[0][1]['channel']=='starts' and
             all(x['ordinal']==n for n,(_,x) in enumerate(rs,1)),'relative clocks')
        packet = read(out/f'packet{i}.json')
        expected = dict(game=game,index=i,slot=slot,start=cp['cursor'],model=cp['policy'],
                        state=key(cp),step=cp['step'],weights=encode(cp['model']).decode())
        need(encode(packet)==encode(expected),'wrong weight packet')
        job = read(out/'plan.json')['jobs'][i]
        deploy = read(out/'jobs.json')[i]
        need(game==job['episode']==deploy['episode'] and job['stream']==dict(slot=slot) and
             es[0][1]['data']==dict(episode=game,index=i,job=key(job),deployment=key(deploy),
               permit=table['permit'],plan=table['plan'],baseline=sha(raw(out/'source/route-v6.json')),
               cursor=0,source='hot/1',packet=key(packet),authorized=False),'deployment binding')
        ids, = [x['data']['ids'] for _,x in es if x['kind']=='life_start']
        timeline = es[-1][1]['tick']
        for k in ('eligibility','life_motion'):
            need([x['tick'] for _,x in es if x['kind']==k]==list(range(timeline+1)),'clock '+k)
        endpoint = first_terminal(es,ids)
        rows = requests(es,rs,ids,packet)
        actions = [x for _,x in rs if x['channel']=='actions']
        need(len(rows)==len(actions) and len(rows)==sum(x['channel']=='execution' for _,x in rs),'actions')
        checks = [(n,x['kind'],{k:v for k,v in x['data']['counts'].items() if v})
                  for n,x in es if x['kind'] in ('isolated','clear_check','between_check')]
        dirty = [entry for entry in checks if entry[2]]
        if i==0:
            need(not dirty and [k for _,k,d in checks]==['isolated','clear_check','between_check'],'prior boundary')
        if endpoint is not None:
            end, = [n for n,x in es if x['kind']=='round_end']
            need(endpoint['tick']==timeline and ev[end-1]['data']['requests']==len(rows) and
                 rs[-1][1]['channel']=='positions','round completeness')
            gate = read(out/f'gate{i}.ready')
            offer = sha(raw(out/f'gate{i}.ready'))
            need(gate==dict(index=i,episode=game,pid=proc['pid'],nonce=obs['nonce'],
                            events=sha(b''.join(eb[:end])),runtime=sha(b''.join(rb[:pr]))) and
                 read(out/f'prefix{i}.json')==dict(beforeAck=True,events=gate['events'],runtime=gate['runtime'],
                    freeze=table['freeze'],index=i,offer=offer,pid=proc['pid'],total=end),'gate proof')
        if i==0:
            decision = read(out/'decision0.json')
            ack, = [x['data'] for _,x in es if x['kind']=='ack']
            release = read(out/'release0.json')
            expected = dict(game=game,model=cp['policy'],slot=slot,start=cp['cursor'],
                            reward=1 if endpoint['win'] else -1,requests=rows)
            need(encode(decision['episodeData'])==encode(expected) and
                 release['record']==key(decision) and ack['offer']==offer==decision['offer']==release['offer'],
                 'provisional input')
        else:
            absent(out/'release1.json',out/'decision1.json',out/'result.json')
            need(not any(x['kind']=='ack' for _,x in es),'unexpected acknowledgement')
            if name=='b':
                absent(out/'gate1.ready',out/'prefix1.json')
                need(endpoint is None and es[-1][1]['kind']=='life_motion' and
                     not any(x['kind']=='round_end' for _,x in es) and rs[-1][1]['channel']=='actions'
                     and es[-1][1]['mono']<=proc['signalAt'],'cut boundary')
            else:
                need(endpoint is not None and es[-1][1]['kind']=='round_end' and
                     [x[1:] for x in dirty]==[(k,{'coroutines':1}) for k in ('isolated','clear_check')]
                     and all(not any(any(v) for v in x['data']['table'].values()) for _,x in es
                             if x['kind'] in ('isolated','clear_check')),'first difference')
        last = lambda kind: next((n for n,x in reversed(es) if x['kind']==kind),None)
        result.append(dict(game=game,counters=[q['counter'] for q in rows],end=endpoint,
                    lastChoiceLine=last('choice'),lastChoiceTick=ev[last('choice')-1]['tick'],
                    motionLine=last('life_motion'),tick=timeline,lastSample=ev[last('life_sample')-1]['tick'],
                    lastRuntimeLine=pr,lastRuntimeFrame=rs[-1][1]['frame'],dirty=dirty,
                    weakAfter=sum(ev[last('retention')-1]['data']['after']) if last('retention') else None))
    need(pe==len(ev) and pr==len(rt),'suffix')
    return result,proc


def provisional(root,req,cps,bounds):
    hot = root/'hot'/HOT
    first,second = hot/'batch-00001',hot/'batch-00002'
    plan = read(hot/'plan.json',HOT)
    state = read(hot/'state.json','5782d3c6f00ea31c369051c5866a402742e3fecc84e67419194a707ac10bc635')
    parent,child = map(anchor,cps)
    need(plan['release']==REQUEST and parent==plan['parent'] and state['phase']=='FAILED'
         and state['failurePhase']=='RUNNING' and state['parent']==child and
         len(state['history'])==1 and state['id']==HOT,'provisional state')
    reservations = []
    for i,d in enumerate((first,second)):
        cp = anchor(cps[i])
        games = [req['table'][s]['keys'][i] for s in 'ab']
        w = read(d/'window.json')
        need(w==dict(batch=f'pair-{i}',games=games,n=i,names=['a','b'],model=cp['model'],
                     state=cp['state'],step=cp['step'],start=cp['cursor']),'window')
        identity = dict(index=i+1,run=HOT,window=key(w))
        if i==0:
            need(identity==state['completed'],'completion')
        else:
            need(identity==state['pending']['identity']==read(root/'hot/in-flight.json')
                 and state['pending']['parent']==child and state['pending']['window']==w,'pending')
        r = read(d/'reservation.json')
        need(r==dict(cp,authorization=req['authorization'],batch=f'p{260+i}-27255-pair-01',
                     games=games,release=REQUEST,schema='resident-pair/1'),'reservation')
        reservations.append(r)
    m = read(first/'metrics.json')
    row, = state['history']
    inp = read(first/'input.json',row['inputs'])
    consumed = read(first/'consumption.json')
    need(consumed==dict(inputs=key(inp),reservation=key(reservations[0])) and
         row['child']==child and row['previous']==parent['state'] and key(m)==row['metrics']
         and m['parentState']==parent['state']==cps[1]['previous'] and
         m['parentModel']==parent['model']==cps[1]['model']['parent'] and m['updated'] is True
         and m['childState']==child['state'] and m['childModel']==child['model']!=parent['model']
         and m['denominator']==2 and m['updates']==1 and m['step']==child['step']==parent['step']+1
         and m['start']==parent['cursor'] and m['next']==child['cursor']==bounds[0]['safeNext']
         and m['used']==bounds[0]['confirmed'] and m['skipped']==bounds[0]['reservedOnly']
         and m['counts']==bounds[0]['counts'],'temporary checkpoint chain')
    for slot,s in enumerate('ab'):
        p = root/'output'/s
        d = read(p/'decision0.json',inp['decisions'][slot])
        need(d['episodeData']==inp['episodes'][slot] and
             sha(raw(p/'packet0.json'))==inp['packets'][slot],'provisional decision')
    absent(*(second/f for f in ('input.json','child.json','consumption.json','metrics.json')),
           root/'summary.json',root/'receipt.json',root/'wave-a-b/signed.json')
    return reservations,consumed


def lock_names(r):
    return ['dda-striped-parent-'+key(r['state']), 'dda-striped-batch-'+key(r['batch']),
            *('dda-striped-slot-'+key(g) for g in r['games']),
            'dda-pair-spent-'+key(r),'dda-pair-update-'+r['state']]


def check_locks(tmp,claims,reservations,consumed):
    result = {}
    for i,r in enumerate(reservations):
        b = encode(r)
        names = lock_names(r)
        need(len(set(names))==6 and raw(claims/(r['state']+'.json'))==b,'claim')
        for name in names[:5]:
            need(raw(tmp/name)==b,'reservation marker')
        update = tmp/names[5]
        if i==0:
            need(raw(update)==encode(consumed),'update marker')
        else:
            absent(update)
        result[r['batch']] = dict(reservation=key(r),markers=5,update=i==0)
    return result


def outer(req,cps,reservations,consumed):
    """Optional live cross-check. Never read an unrelated in-flight dispatch."""
    sched = ARCH/'scheduler'/PLAN
    folder = sched/'batch-00020'
    window = read(folder/'window.json')
    parent = anchor(cps[0])
    need(read(folder/'work.json')==dict(path=str(ROOT))
         and read(folder/'release.json')==dict(request=REQUEST)
         and key(read(folder/'input.json')['checkpoint'])==parent['state']
         and window['state']==parent['state'] and window['start']==parent['cursor']
         and window['authorization']==req['authorization'],'outer window')
    published = ARCH/'resident-finished-0259-2d4891e156208aaa.json'
    prev = read(published,PRIOR)
    need(prev['status']=='PASS' and prev['lastBatch']==259 and prev['head']==parent,'previous publication')
    locks = check_locks(Path('/private/tmp'),ARCH/'scheduler-claims',reservations,consumed)
    # The dispatcher fence can move independently after this audit. Demand the original
    # failure snapshot, never follow its path or read another plan's current dispatch.
    st = read(sched/'state.json',STATE)
    identity = dict(run=PLAN,index=20,window=key(window))
    need(st['phase']=='FAILED' and st['failurePhase']=='RUNNING' and
         len(st['history'])==st['completed']['index']==19 and st['pending']['identity']==identity
         and st['pending']['parent']==st['parent']==st['history'][-1]['child']==
             dict(parent,file=published.name,pin=PRIOR,receipt=prev['receipt']) and
         sha(raw(sched.parent/'in-flight.json'))==key(identity),'outer failure snapshot')
    for n in (260,261):
        absent(*(ARCH/f'resident-{k}-{n:04d}-{PLAN[:16]}.{ext}'
                 for k,ext in [('finished','json'),('wave','zip')]))
    return dict(publishedThrough=259,scheduler=STATE,outerInFlight=identity,locks=locks)


def audit(root,live):
    req = pin_tree(root)
    first = read(root/'wave-a-b/first.json','e9edbe2e107abd61ef002713768fd263604a1ff0ecb294d68c502ba2d930b5bb')
    fail = read(root/'failed.json','614a75a258878ec3b98dcc9842ea081e2a9318c85c38ceb0e7df7a8a9d831df6')
    need(first['reason']=='ValueError: active tables' and first['slot']==0 and
         fail['request']==REQUEST and fail['admitted']==0 and first['reason'] in fail['error'],'root fault')
    peaks = guard(root)
    cps = [read(root/'pending/fork.json',req['parent']),read(root/'hot'/HOT/'batch-00001/child.json')]
    need(req['parent']==req['fork']==key(cps[0]),'parent')
    a,pa = lane(root,req,'a',cps,peaks)
    b,pb = lane(root,req,'b',cps,peaks)
    need(first['at']<=pa['firstAt']<pb['firstAt'] and pa['pid']!=pb['pid'],'failure order')
    pairs = [bound(cp['cursor'],[a[i]['counters'],b[i]['counters']],[False,i==1])
             for i,cp in enumerate(cps)]
    reservations,consumed = provisional(root,req,cps,pairs)
    return dict(plan=PLAN,request=REQUEST,status='FAILED',fault=first,admitted=0,
                prior=anchor(cps[0]),temporaryOnly=anchor(cps[1]),lanes=dict(a=a,b=b),pairs=pairs,
                workers=dict(a=pa,b=pb),cpuSeconds=round(sum(p['cpuUser']+p['cpuSystem'] for p in [pa,pb]),6),
                external=outer(req,cps,reservations,consumed) if live else None,
                safeNextUnderAppendPrefix=pairs[-1]['safeNext'])


if __name__=='__main__':
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('folder',nargs='?',type=Path,default=ROOT)
    ap.add_argument('--check-live',action='store_true',help='Also require the original outer failure and locks.')
    args = ap.parse_args()
    try:
        sys.stdout.buffer.write(encode(audit(args.folder,args.check_live)))
    except (ValueError,OSError,KeyError,TypeError,IndexError,StopIteration) as e:
        sys.exit('UNVERIFIED '+type(e).__name__+' '+str(e)[:140])
