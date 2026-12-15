"""Retire counters for a rejected wave without publishing or repeating provisional updates."""
import argparse
import json
import os
from collections import Counter
from pathlib import Path
import sys
import tempfile
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
from controller import digest, encode, exclusive, read, require, save, sync
import series
from series import ARCH, lease, key


def cancelled_prefix(p, log, game):
    """Only account for an interrupted peer. This cannot produce an outcome or an update."""
    stop = read(p/'stopped-prefix.json')
    raw = (p/'capture/events.jsonl').read_bytes()
    require(stop['whole']==digest(raw) and stop['completeLines']==stop['totalLines']==len(log)
            and raw.endswith(b'\n') and log[-1]['kind']=='life_motion' and log[-1]['game']==game
            and not any(e['kind'] in ('life_endpoint','round_end','ack') for e in log),
            'torn interrupted prefix')
    def stream(name):
        data=(p/'capture'/(name+'.jsonl')).read_bytes()
        require(data.endswith(b'\n'),'torn side stream')
        return [json.loads(line) for line in data.splitlines()]
    runtime=stream('runtime')
    require(all(e['ordinal']==i+1 and e['episode']==game for i,e in enumerate(runtime))
            and runtime[-1]['channel'] in ('seek_return','return')
            and abs(runtime[-1]['frame']-log[-1]['tick'])<=1, 'partial request')
    wires, ranks = stream('route_inputs'), stream('ranks')
    for k,entries in [('route_inputs',wires),('ranks',ranks)]:
        require(entries==[e['data'] for e in runtime if e['channel']==k], 'sidecar mismatch')
    choices_match(log,game,wires,ranks)
    return dict(lastTick=log[-1]['tick'],runtimeFrame=runtime[-1]['frame'],prefix=stop['whole'])


def choices_match(log, game, wires, ranks):
    proposals = [e['data'] for e in log if e['kind']=='proposal']
    choices = [e['data'] for e in log if e['kind']=='choice']
    require(len(wires)==len(ranks)==len(proposals)==len(choices)>0, 'incomplete choice')
    for i,(wire,rank,q,c) in enumerate(zip(wires,ranks,proposals,choices)):
        ctx=json.loads(wire['wire'])['context']
        require(c['n']==i+1 and c['index']==q['sample']['index'] and
                wire['binding']==digest(wire['wire'].encode()) and
                c['ticket']==q['ticket']==dict(binding=wire['binding'],
                    **{k:ctx[k] for k in ('game','seat','seq','call','frame')}) and
                ctx['game']==game==rank['episode'] and
                all(ctx[k]==rank[k] for k in ('seat','seq','frame','legal')), 'wrong request')


def second_stream(p, first, second, interrupted):
    """Check both contiguous log ranges. A stopped prefix has no score."""
    def read_lines(name):
        raw = (p/'capture'/(name+'.jsonl')).read_bytes()
        require(raw.endswith(b'\n'), 'partial second stream')
        return raw, [json.loads(line) for line in raw.splitlines()]

    raw, log = read_lines('events')
    stopped = read(p/'stopped-prefix.json')
    require(stopped['whole']==digest(raw) and stopped['completeLines']==stopped['totalLines']==len(log),
            'changed stop prefix')
    prefix=read(p/'prefix0.json')
    i=prefix['total']
    require(prefix['beforeAck'] and prefix['index']==0 and prefix['freeze']==key(read(p/'freeze.json'))
            and all(e['pid']==prefix['pid'] for e in log)
            and prefix['events']==digest(b''.join(raw.splitlines(True)[:i]))
            and [e['kind'] for e in log[i-1:i+4]]==['round_end','ack','between_check','between','binding']
            and log[i]['data']['offer']==prefix['offer'] and log[i]['game']==first,
            'unconfirmed first prefix')
    run, rows=read_lines('runtime')
    n=next((j for j,r in enumerate(rows) if r['episode']==second),len(rows))
    require(0<n<len(rows) and prefix['runtime']==digest(b''.join(run.splitlines(True)[:n]))
            and rows[n-1]['channel']=='positions', 'wrong episode cut')
    for name in ('route_inputs','ranks','actions'):
        require(read_lines(name)[1]==[r['data'] for r in rows if r['channel']==name],
                'second sidecar mismatch')
    for game,part in ((first,rows[:n]),(second,rows[n:])):
        require(part[0]['channel']=='starts' and all(r['episode']==game and r['ordinal']==j
                for j,r in enumerate(part,1)), 'second stream order')
        events=[e for e in log if e['game']==game]
        signed=[e for e in events if e['kind'] in ('life_request','proposal','choice')]
        counts=Counter(r['channel'] for r in part)
        require(counts['enter']==counts['return'] and counts['seek_enter']==counts['seek_return']
                and counts['callback']==counts['callback_return']
                and [e['kind'] for e in signed]==['life_request','proposal','choice']*counts['ranks'],
                'open request')
        for request,proposal,choice in zip(signed[::3],signed[1::3],signed[2::3]):
            ticket=proposal['data']['ticket']
            seat=request['data']['slot']
            require(seat in (0,1) and ticket['seat']=='h'+str(seat)
                    and ticket['seq']==request['data']['seq'] and
                    ticket['frame']==request['tick']==proposal['tick']==choice['tick'], 'wrong request origin')
        choices_match(events,game,*([r['data'] for r in part if r['channel']==k]
                                    for k in ('route_inputs','ranks')))
    tail=log[i+3:]
    require(tail and all(e['game']==second for e in tail) and
            all(a['tick']<=b['tick'] for a,b in zip(tail,tail[1:])) and
            [e['tick'] for e in tail if e['kind']=='life_motion']==list(range(log[-1]['tick']+1))
            and not (p/'release1.json').exists() and not (p/'decision1.json').exists(), 'second round scope')
    if interrupted:
        last=rows[-1]
        require(log[-1]['kind']=='life_motion' and 0<last['frame']<=log[-1]['tick']<5400
                and last['channel']=='actions' and last['data']['end']==last['frame']
                and counts['actions']==counts['execution']==counts['ranks']
                and not any(e['kind'] in ('life_endpoint','round_end','ack') for e in tail),
                'unproved second cancellation')
    else:
        require(tail[-1]['kind']=='round_end' and tail[-1]['data']['requests']==counts['ranks']
                and rows[-1]['channel']=='positions' and rows[-1]['frame']==log[-1]['tick']
                and [{k:v for k,v in e['data']['counts'].items() if v} for e in tail
                     if e['kind'] in ('isolated','clear_check')]==[{'coroutines':1}]*2,
                'unproved cleanup failure')
    return dict(lastTick=log[-1]['tick'],runtimeFrame=rows[-1]['frame'],prefix=stopped['whole'],
                runtime=digest(run),interrupted=interrupted)


def second_boundary(t, files, slots, fault, start):
    """Reserve the in-flight pair as well as every published draw, without replay."""
    # HotPolicy.Choose draws synchronously at start+slot+2*Count and publishes to
    # File.AppendAllText before Count can advance. One extra stripe covers a kill
    # between Draw and the final append. Pin that contract, including the caller.
    for name,pin in {
        'Entry.cs':'7dd4e8267cad7582716fe6ca4a549677e7d0a1a72cc764862c2058bc67de7940',
        'Resident.cs':'2ea2bdaf5376dea8b5d848c4de873efed8a2ae7247b1dd393d91511cbce85b7e',
        'HotPolicy.cs':'c79e9fcd0e64cd3b063d0e81d340e05a77b1e271e92087fb57cff34233d72963',
    }.items():
        path='projected/'+name
        require(files[path]==pin==digest((t/'pending'/path).read_bytes()), 'unknown draw contract')
    require(len(slots)==4 and fault['slot'] in (0,1) and fault['reason']=='ValueError: active tables'
            and slots[2+fault['slot']]['end'] is not None and slots[3-fault['slot']]['end'] is None,
            'unknown second stop')
    checks=[]
    for lane,k in enumerate(('a','b')):
        p=t/'output'/k
        record=read(p/'first.json')
        obs=read(p/'observed.json')
        s=slots[lane+2]
        require(record==read(p/'finish.json')['first'] and obs['exit']==-9 and
                s['pid']==record['pid']==slots[lane]['pid'] and record['admitted']==1
                and record['game']==slots[lane]['game'] and fault['at']<=record['at']<=obs['reapedAt']
                and s['error']==record['reason']==(fault['reason'] if lane==fault['slot'] else 'ValueError: cancelled'),
                'second fault identity')
        checks.append(second_stream(p,slots[lane]['game'],s['game'],s['end'] is None))
    return guarded_end(slots[-2:],start,checks)


def guarded_end(pair,start,checks):
    """The cancelled slot can own one more number, even after its last complete line."""
    interrupted,=[i for i,q in enumerate(checks) if q['interrupted']]
    sizes=[len(s['counter']) for s in pair]
    possible=start+2*sizes[interrupted]+interrupted
    boundary=start+2*max(sizes)
    sizes[interrupted]+=1
    end=start+2*max(sizes)
    return dict(streams=checks,possibleUnlogged=possible,unobservedGuard=list(range(boundary,end)),next=end)


def cancelled_boot(p, obs, end, freeze, game, event):
    """An interlocked peer was killed before it could bind the first episode."""
    raw = (p/'capture/events.jsonl').read_bytes()
    stop = read(p/'stopped-prefix.json')
    require(raw.endswith(b'\n') and raw.count(b'\n') == 1 and json.loads(raw) == event
            and stop == dict(whole=digest(raw), completeLines=1, totalLines=1, starts=0, diagnosis=[])
            and {f.name for f in (p/'capture').iterdir()} == {'events.jsonl'}
            and not any(p.glob('decision*')) and not any(p.glob('gate*'))
            and not any(p.glob('prefix*')), 'not a boot-only prefix')
    created, engine = read(p/'created.json'), read(p/'engine.json',freeze['engine'])
    pid = obs['pid']
    require(created['pid'] == pid and created['job'] == game and created['freeze'] == key(freeze)
            and read(p/'first.json') == end['first'] and end['first']['pid'] == pid
            and end['first']['game'] == game and end['first']['admitted'] == 0
            and obs['fault'] == end['first']['reason'] == 'ValueError: cancelled'
            and obs['exit'] == -9 and obs['staged'] is None and obs['started'] <= created['at']
            and obs['started'] <= event['mono'] <= end['first']['at'] <= obs['reapedAt'],
            'unverified cold cancellation')
    data = event['data']
    exe = Path(freeze['exe'])
    require(event['kind']=='boot' and event['pid']==pid and event['game']==''
            and event['tick']==event['worlds']==0 and data['exe']==str(exe)
            and data['engine']==str(exe.with_name('DedicatedServer.dll'))
            and data['sha']==engine['DedicatedServer.dll']
            and data['entry']==engine['Probe.dll']==freeze['entry'], 'unverified boot identity')
    return dict(pid=pid, exit=obs['exit'], samples=len(obs['samples']), game=game, counter=[],
                end=None, error=obs['fault'], bootOnly=True, prefix=stop['whole'])


def verify_slot(p, slot, game, parent, index=0, two=False):
    obs = read(p/'observed.json')
    end = read(p/'finish.json')
    f = read(p/'freeze.json')
    pid = obs['pid']
    require(pid==end['pid']==obs['waitPid'] and obs['gone'] and end['deleted']
            and end['base']==f['base'] and end['absent']['code']==1
            and end['first']['admitted']==(len(list(p.glob('release*.json'))) if two else 0)
            and obs['samples'] and all(x['pid']==pid and x['ip']==x['children']==x['code']==0
                                        and x['exe']==f['exe'] for x in obs['samples']), 'process retirement')
    require(two or (not any(p.glob('release*.json')) and not (p/'packet1.json').exists()), 'already released')
    pack = read(p/f'packet{index}.json')
    require(pack['slot']==slot and pack['game']==game and pack['state']==parent['state']
            and pack['model']==parent['model'] and pack['start']==parent['cursor'], 'wrong packet')
    log = [json.loads(line) for line in (p/'capture/events.jsonl').read_bytes().splitlines()]
    require(all(e['pid']==pid for e in log), 'actor')
    if two:
        keys = [read(p/f'packet{i}.json')['game'] for i in range(2)]
        require(pack['index']==index and pack['step']==parent['step']
                and digest(pack['weights'].encode())==parent['model']
                and len(list(p.glob('release*.json'))) in (1,2)
                and [e['game'] for e in log if e['kind']=='binding']==keys
                and all(e['game'] in keys for e in log if e['kind'] in ('proposal','life_endpoint','ack')),
                'extra or missing game')
        log = [e for e in log if e['game']==game]
        acks = [e for e in log if e['kind']=='ack']
        ack = p/f'release{index}.json'
        require(len(acks)==int(ack.exists()) and (index or acks), 'unconfirmed switch')
        if acks:
            record = read(ack)
            require(record['offer']==acks[0]['data']['offer'] and
                    record['record']==key(read(p/f'decision{index}.json')), 'changed release')
    else:
        require(not any(e['kind']=='ack' for e in log), 'unexpected ack')
        if index==0 and len(log)==1 and log[0]['kind']=='boot':
            require(pack['index']==0 and pack['step']==parent['step']
                    and digest(pack['weights'].encode())==parent['model'], 'unverified initial packet')
            return cancelled_boot(p,obs,end,f,game,log[0])
    binding, = [e for e in log if e['kind']=='binding']
    endpoints = [e for e in log if e['kind']=='life_endpoint']
    extra = {}
    if not endpoints:
        require(index==int(two) and obs['fault']==end['first']['reason']=='ValueError: cancelled'
                and not (p/f'decision{index}.json').exists(), 'no outcome or peer cancellation')
        if two:
            require(log[-1]['kind']=='life_motion' and not acks and
                    log[-1]['mono']<=obs['reapedAt'], 'unconfirmed second stop')
        else:
            extra=cancelled_prefix(p,log,game)
        last=log[-1]['mono']
        tick=None
    else:
        endpoint,=endpoints
        last,tick=endpoint['mono'],endpoint['tick']
    draws = [e['data']['sample']['counter'] for e in log if e['kind']=='proposal']
    require(binding['data']['packet']==key(pack) and binding['data']['episode']==game
            and all(e['game']==game and binding['mono']<=e['mono']<=last
                    for e in log if e['kind']=='proposal')
            and (not endpoints or (endpoint['data']['terminal'] and endpoint['data']['decisions']==len(draws)))
            and draws==[parent['cursor']+slot+2*j for j in range(len(draws))], 'partial counter range')
    return dict(pid=pid, exit=obs['exit'], samples=len(obs['samples']), game=game,
                counter=draws, end=tick, error=obs['fault'], **extra)


def provisional(job, row, parent, auth, release, slots):
    """Account for one consumed first pair. Its child is never the resumed parent."""
    w = read(job/'window.json',row['window'])
    claim = lease.reservation(auth,w,release)
    require(w['n']==0 and w['games']==[s['game'] for s in slots] and w['state']==parent['state']
            and read(job/'reservation.json')==claim and row['previous']==parent['state']
            and row['status']=='PASS', 'unbound provisional pair')
    consumption = dict(reservation=key(claim),inputs=row['inputs'])
    data = read(job/'input.json',row['inputs'])
    require(read(job/'consumption.json')==consumption and
            [[q['counter'] for q in ep['requests']] for ep in data['episodes']]==[s['counter'] for s in slots],
            'provisional inputs')
    m = read(job/'metrics.json',row['metrics'])
    child = read(job/'child.json',row['child']['state'])
    boundary = parent['cursor']+2*max(len(s['counter']) for s in slots)
    require(m['updated'] and m['updates']==1 and m['parentState']==child['previous']==parent['state']
            and m['childState']==row['child']['state'] and m['next']==child['cursor']==row['child']['cursor']==boundary
            and child['policy']==key(child['model'])==row['child']['model']
            and child['step']==parent['step']+1==row['child']['step']
            and m['used']==sorted(j for s in slots for j in s['counter'])
            and sorted(m['used']+m['skipped'])==list(range(parent['cursor'],boundary)),
            'provisional accounting')
    return dict(reservation=claim,consumption=consumption,discarded=row['child'])


def analyze(t, parent, auth, release):
    require(not list(t.glob('unit-*')) and not (t/'summary.json').exists(), 'unretired or complete')
    v = read(t/'pending/request.json',release)
    cp = read(t/'pending/fork.json',parent['state'])
    require(v['parent']==v['fork']==parent['state'] and v['authorization']==auth
            and read(t/'spent.json')['request']==release and read(t/'failed.json')['admitted']==0,
            'wrong failed request')
    inner, = (t/'hot').glob('*/state.json')
    state = read(inner)
    index = len(state['history'])
    require(index in (0,1) and index<v['cap'], 'unexpected batch count')
    job = inner.parent/('batch-%05d'%(index+1))
    w = read(job/'window.json')
    current = state['history'][0]['child'] if index else parent
    require(state['phase']=='FAILED' and state['pending']['window']==w and w['n']==index
            and state['parent']['state']==current['state']==w['state'] and w['start']==current['cursor']
            and len(list((t/'hot').rglob('consumption.json')))==len(list((t/'hot').rglob('child.json')))==index
            and not (job/'consumption.json').exists() and not (job/'child.json').exists()
            and not (job/'input.json').exists() and not (job/'metrics.json').exists()
            and len(list(inner.parent.glob('batch-*')))==index+1, 'ambiguous update')
    claim = lease.reservation(auth,w,release)
    require(read(job/'reservation.json')==claim, 'claim')
    slots = [verify_slot(t/'output'/k,i,v['table'][k]['keys'][j],anchor,j,bool(index))
             for j,anchor in enumerate([parent,current][:index+1]) for i,k in enumerate(('a','b'))]
    require(len({s['pid'] for s in slots})==2 and len({s['game'] for s in slots})==len(slots)
            and [s['game'] for s in slots[-2:]]==w['games'], 'duplicate')
    extra = {}
    if index:
        extra['provisional'] = provisional(inner.parent/'batch-00001',state['history'][0],
                                            parent,auth,release,slots[:2])
        require(current['cursor']==parent['cursor']+2*max(len(s['counter']) for s in slots[:2]),
                'untracked switch')
        require(not all((t/'output'/k/'release1.json').exists() for k in ('a','b')), 'fully released')
    if index and any(s['end'] is None for s in slots[-2:]):
        extra['cancelledSecond']=second_boundary(t,v['files'],slots,read(t/'wave-a-b/first.json'),current['cursor'])
    elif any(s['end'] is None for s in slots):
        fault=read(t/'wave-a-b/first.json')
        terminal,=[s for s in slots if s['end'] is not None]
        prefix,=[s for s in slots if s['end'] is None]
        # A closed, longer lane bounds the retirement; never infer it from a partial lane.
        require(not index and slots[fault['slot']]==terminal and terminal['error']==fault['reason']
                and len(prefix['counter'])<len(terminal['counter']), 'unbounded interrupted pair')
        if prefix.get('bootOnly'):
            require(fault['reason']=='ValueError: pair rendezvous timeout'
                    and fault['at'] <= read(t/'output'/('b' if fault['slot']==0 else 'a')/'first.json')['at'],
                    'unconfirmed boot cancellation')
    used = sorted(j for s in slots for j in s['counter'])
    next_ = (extra['cancelledSecond']['next'] if 'cancelledSecond' in extra else
             current['cursor']+2*max(len(s['counter']) for s in slots[-2:]))
    require(next_>parent['cursor'] and next_<2**44, 'counter boundary')
    retired = sorted(set(range(parent['cursor'],next_))-set(used))
    cp = dict(cp,cursor=next_)
    return dict(status='QUARANTINED',authorized=False,updates=0,accepted=0,attempted=len(slots),**extra,
                authorization=auth,release=release,reason=read(t/'wave-a-b/first.json'),reservation=claim,
                previous=parent,slots=slots,used=used,skipped=retired,next=next_,state=key(cp)), cp


def inspect(root, plan_id):
    folder=root/plan_id
    p=read(folder/'plan.json',plan_id)
    state=read(folder/'state.json')
    item=state['pending']
    require(state['id']==plan_id and state['phase']=='FAILED' and state['failurePhase']=='RUNNING'
            and read(root/'in-flight.json')==item['identity'] and item['identity']['run']==plan_id
            and item['identity']['index']==len(state['history'])+1, 'not a locked failure')
    job=folder/item['name']
    w=read(job/'window.json',item['identity']['window'])
    require(w==item['window'] and w['state']==state['parent']['state'] and
            w['authorization']['grant']==state['grant'] and p['backend']=='resident', 'mismatched dispatch')
    t=Path(read(job/'work.json')['path'])
    require(t.resolve()==t and t.parent.parent==Path('/private/tmp') and
            t.parent.name.startswith('dda-resident.'), 'private evidence')
    pin=read(job/'release.json')['request']
    parent=state['parent']
    ref,original,number=series.load_parent(parent['file'],parent['pin'])
    result,cp=analyze(t,parent,w['authorization'],pin)
    require(ref==parent and number+1==result['authorization']['firstBatch']
            and dict(original,cursor=result['next'])==cp,'weight change')
    claim=result['reservation']
    names=lease.markers(claim)
    if 'provisional' in result:
        previous = result['provisional']['reservation']
        first = lease.markers(previous)
        require(read(ARCH/'scheduler-claims'/(parent['state']+'.json'))==previous and
                all(read(lease.TMP/k)==previous for k in first[:-1]) and
                read(lease.TMP/first[-1])==result['provisional']['consumption'], 'first pair locks')
    require(read(ARCH/'scheduler-claims'/(claim['state']+'.json'))==claim and
            all(read(lease.TMP/k)==claim for k in names[:-1]) and
            not os.path.lexists(lease.TMP/names[-1]), 'ambiguous locks')
    result['remaining']=p['maxGames']-4*len(state['history'])-result['attempted']
    require(0<=result['remaining'] and result['attempted']<=2*w['pairs'], 'exceeded game budget')
    result['fence']=item['identity']
    return result,cp,t,job


def archive(result,cp,t,job):
    path=job/'rejected.zip'
    if not path.exists():
        files={'diagnostic.json':encode(result),'cursor.json':encode(cp)}
        for name in ('failed.json','spent.json','pending','output','hot','wave-a-b'):
            top=t/name
            for f in ([top] if top.is_file() else top.rglob('*')):
                if not f.is_file() or f.name=='dispatcher.lock':
                    continue
                raw=f.read_bytes()
                require(not f.is_symlink() and f.suffix in {'.cs','.c','.py','.registration','.sb','.json','.jsonl','.ready'}
                        and '\x00' not in raw.decode() and b'/Users/' not in raw and
                        b'PRIVATE KEY-----' not in raw,'not portable '+str(f))
                files['run/'+str(f.relative_to(t))]=raw
        files['SHA256SUMS']=''.join(digest(v)+'  '+k+'\n' for k,v in sorted(files.items())).encode()
        with zipfile.ZipFile(path,'x',compression=zipfile.ZIP_DEFLATED) as z:
            for k,v in files.items():
                z.writestr('evidence/'+k,v)
    with zipfile.ZipFile(path) as z:
        require(z.testzip() is None and z.read('evidence/diagnostic.json')==encode(result)
                and z.read('evidence/cursor.json')==encode(cp),'stop archive')
        for line in z.read('evidence/SHA256SUMS').decode().splitlines():
            sha,k=line.split('  ',1)
            raw=z.read('evidence/'+k)
            require(digest(raw)==sha and (not k.startswith('run/') or raw==(t/k[4:]).read_bytes()),
                    'quarantine bytes')
    return path


def commit(root, plan_id, pin):
    with exclusive(root):
        result,cp,t,job=inspect(root,plan_id)
        require(key(result)==pin, 'inspect and pin the rejection before retiring any counters')
        z=archive(result,cp,t,job)
        n=result['authorization']['firstBatch']+result['attempted']//2-1
        suffix='%04d-%s'%(n,plan_id[:16])
        pack=dict(file='resident-abort-'+suffix+'.zip',sha256=digest(z.read_bytes()))
        series.pairs.publish(z,ARCH/pack['file'],pack['sha256'])
        name='resident-retired-'+suffix+'.json'
        doc=dict(schema='resident-retired/1',archive=pack,receipt=pin,previous=result['previous'],
                 lastBatch=n,head=dict(state=key(cp),model=cp['policy'],step=cp['step'],cursor=cp['cursor']))
        for path, data in ((ARCH/name,doc),(job/'quarantined.json',result)):
            if not path.exists():
                save(path,data)
            require(read(path)==data,'collision')
        require(series.load_parent(name,key(doc))[1]==cp,'retirement readback')
        # Retain the failed state, its input claims and original fence. Never clear other runs.
        fence=root/'in-flight.json'
        require(read(fence)==result['fence'] and not (job/'rejected-fence.json').exists(), 'changed fence')
        os.rename(fence,job/'rejected-fence.json')
        sync(job)
        sync(root)
        print(name,key(doc),pack)


def readback(path, pin):
    """Rebuild the negative receipt using only the pinned, portable archive."""
    require(not path.is_symlink() and digest(path.read_bytes())==pin,'rejected archive pin')
    with tempfile.TemporaryDirectory() as tmp, zipfile.ZipFile(path) as z:
        members=z.namelist()
        require(len(members)==len(set(members)) and all(
                m.startswith('evidence/') and '..' not in Path(m).parts for m in members), 'archive paths')
        z.extractall(tmp)
        base=Path(tmp)/'evidence'
        listed={k:v for v,k in (l.split('  ',1) for l in (base/'SHA256SUMS').read_text().splitlines())}
        actual={str(p.relative_to(base)):digest(p.read_bytes()) for p in base.rglob('*')
                if p.is_file() and p!=base/'SHA256SUMS'}
        require(listed==actual,'manifest')
        r=read(base/'diagnostic.json')
        result,cp=analyze(base/'run',r['previous'],r['authorization'],r['release'])
        require(result=={k:v for k,v in r.items() if k not in ('remaining','fence')} and
                cp==read(base/'cursor.json',r['state']), 'negative readback')
        return r


if __name__=='__main__':
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('id',help='plan ID, or ZIP path with --check-archive')
    group=cli.add_mutually_exclusive_group()
    group.add_argument('--retire',help='SHA-256 of the previously inspected failure report')
    group.add_argument('--check-archive',help='review only, with the ZIP SHA-256')
    args=cli.parse_args()
    root=ARCH/'scheduler'
    if args.check_archive:
        sys.stdout.buffer.write(encode(readback(Path(args.id),args.check_archive)))
    elif args.retire:
        commit(root,args.id,args.retire)
    else:
        report=inspect(root,args.id)[0]
        print(key(report),file=sys.stderr)
        sys.stdout.buffer.write(encode(report))
