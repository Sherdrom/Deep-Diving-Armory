"""Read-only same-game reconstruction. Run from the unpacked evidence root, no engine required."""
import hashlib, json, math, os, re, sys
from pathlib import Path
from collections import Counter

def check(cond,label):
    if not cond: raise ValueError(label)

def guard(name,a):
    if name.startswith(('socket.','subprocess.','ctypes.','os.exec','os.spawn')) or name in (
        'os.system','os.kill','os.fork','os.mkdir','os.remove','os.rename') or name=='open' and a[2] & (os.O_CREAT|os.O_TRUNC|3):
        raise RuntimeError('read only')

def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def read(p):return json.loads(p.read_bytes())
def lines(p):return list(map(json.loads,p.read_bytes().splitlines()))
def data(rows,name):return [r for r in rows if r['kind']==name]
def one(rows,name):
    row,=data(rows,name)
    return row['data']

def parse(row,ids,dead,gone):
    states={}
    positions=row['positions']
    check(len(row['raw'])==len(positions)==3,'state count')
    flags=['dead','down','removed','captured']
    for i,(line,p) in enumerate(zip(row['raw'],positions)):
        z=line.split()
        check(z[0]=='DDARAID','raw marker')
        fields=dict(k.split('=',1) for k in z[1:])
        check(len(fields)==len(z)-1 and int(fields.pop('id'))==ids[i],'raw order')
        a=ids[i]
        if p is None:
            check(fields=={'removed':'True'} and a in dead and i<2,'unknown removal')
            gone.add(a)
            fields=dict(removed=True,dead=None,down=None,lastattacker=None,captured=None,hull=None)
        else:
            check(a not in gone and (a not in dead or fields['dead']=='True') and p['id']==a,'identity')
            fields.pop('demand',None)
            if 'entrantVitalityLoss' in fields:
                loss=float(fields['entrantVitalityLoss'])
                check(math.isfinite(loss),'loss')
                fields['entrantVitalityLoss']=loss
            for k in flags:
                check(fields[k] in ('True','False'),'bool')
                fields[k]=fields[k]=='True'
            for k in ['hull','lastattacker']:
                fields[k]=int(fields[k])
                check(0<=fields[k]<=65535,'id range')
            check(set(fields)-{'entrantVitalityLoss'}==set(flags+['hull','lastattacker']),'state schema')
            check([fields[k] for k in ('dead','down','lastattacker','hull')]==[p[k] for k in ('dead','down','last','hull')],'direct state')
            if fields['dead']: dead.add(a)
        states[str(a)]=fields
    return states

def judge(states,ids,tick):
    a,b,e=(states[str(i)] for i in ids)
    check(e['dead'] is not None and (a['dead'] is not None or b['dead'] is not None),'missing scope')
    win=(e['down'] or e['dead']) and e['lastattacker'] in ids[:2]
    votes={win or tick==5400 or e['dead'] or all(default if x['dead'] is None else x['dead'] for x in (a,b))
           for default in (True,False)}
    check(len(votes)==1,'ambiguous')
    return win,votes.pop()

def playback(folder,events,raw,job,ref,pid):
    from harness import n8_intake as native
    from harness.experience import key
    name=job['episode']
    check(dict(job,episode=ref['job']['episode'],build=ref['job']['build'])==ref['job'],'107 opening')
    rows=[r for r in events if r['game']==name]
    load=one(rows,'loaded')
    check(load['level']==job['opening'] and load['sub']==job['fixture']['layout'] and load['round']==load['difficulty']==0
          and min(load[k] for k in ['bodies','entities','ways'])>0,'level')
    stage=one(rows,'stage')
    ids=stage['ids']
    check(len(set(ids))==3 and [int(r['id']) for r in stage['profile']]==ids and
          [{k:v for k,v in r.items() if k!='id'} for r in stage['profile']]==job['profile'],'actor profile')
    commands={r['data']['cmd']:' '.join(r['data']['answer']) for r in data(rows,'command')}
    for h in ids[:2]:
        status=commands[str(h)].split('|')[0]+' '+commands[f'duty {h}']+' '
        check(all(s in status for s in [f'id={h} N8 ',' station=Hunter ',' route=6 ',' executor=registered ',' barrier=None ']),'duties')
    check('ship=Team2 offensive=True' in commands[f'spararena {ids[2]} awayactive'] and
          commands['stage actions '+name+' N']=='DDAACTIONS '+name and commands['stage actionend']=='DDAACTIONS ended','settings')
    tape=[r for r in raw if r['episode']==name]
    first=tape[0]['data']
    check(first['ids']==ids[:2] and [v[3] for v in first['initial']]==job['rooms'],'spawn')
    delta=max(abs(a[i]-b[i]) for a,b in zip(first['initial'],ref['initial']) for i in [1,2])
    check(delta<=2,'position')
    samples=data(rows,'sample')
    check(1<len(samples)<=181,'samples')
    dead,gone=set(),set()
    zero=samples[0]['worlds']
    positions=[]
    for i,r in enumerate(samples):
        t=i*30
        s=r['data']
        check(r['tick']==t and r['worlds']==zero+t and s['bodies']>0 and
              abs(s['round']-stage['round']-t/60)<.015 and abs(s['global']-stage['global']-t/60)<1e-7 and
              abs(s['physics']-stage['physics']-t/60)<1e-5,'simulation clock')
        f=parse(s,ids,dead,gone)
        if i==0:
            check([v['hull'] for v in f.values()]==job['rooms'] and all(not any(v[k] for k in
                ['captured','dead','down','removed','lastattacker']) for v in f.values()),'first observation')
        win,stop=judge(f,ids,t)
        check(stop==(i==len(samples)-1),'first endpoint')
        positions.append(s['positions'])
    end=one(rows,'endpoint')
    check(end['terminal'] and end['win']==win and end['load']<=180 and end['sim']>0 and
          all({k:v for k,v in a.items() if k!='id'}=={k:v for k,v in f[str(a['id'])].items() if k!='entrantVitalityLoss'}
              for a in end['states']),'live endpoint')
    g=dict(version=native.SOURCE,source='native-development',pid=pid,game=name,opening=job['opening'],
           geometry=job['geometry'],job=key(job),hunters=ids[:2],entrant=ids[2])
    native.bound(g,job,pid)
    final=dict(registration=key(g),source=native.JUDGE,judge=dict(episode=name,hunters=ids[:2],entrant=ids[2],
        at90=dict(ticks=t,win=win,final=f)))
    result,audit=native.audit(g,tape,final,native.native_receiver())
    closed=[r['data'] for r in tape if r['channel']=='closure']
    check(len(closed)==1 and closed[0]['end']==closed[0]['sampled']==t and not closed[0]['lost'] and
          not closed[0]['fallbacks'],'closure')
    decisions=data(rows,'choice')
    inputs=[r for r in tape if r['channel']=='route_inputs']
    ranks=[r['data'] for r in tape if r['channel']=='ranks']
    check(len(inputs)==len(decisions)==len(ranks)==end['decisions'],'decision count')
    for i,(r,x,b) in enumerate(zip(decisions,inputs,ranks)):
        packet=x['data']['wire'].split(',"packet":',1)[1][:-1]
        index=b['scores'].index(max(b['scores'])) if b['scores'] else -1
        check(r['tick']==x['frame']==b['frame'] and r['worlds']==zero+r['tick'] and
              r['data']==dict(n=i+1,input=hashlib.sha256(packet.encode()).hexdigest(),index=index,
                              count=len(b['legal']),target=b['pick']['actual']),'evaluation binding')
    path=sum(r['data']['openPath'] for r in tape if r['channel']=='actions')
    motion=[max(math.hypot(v[i]['x']-positions[0][i]['x'],v[i]['y']-positions[0][i]['y'])
                for v in positions if v[i]) for i in range(3)]
    valid=Counter(q['seat'] for q in audit['index'] if q['valid'])
    coverage=all(valid[k]>0 for k in ('h0','h1')) and audit['counts'].get('delivered',0)>0 and (path>0 or max(motion[:2])>1)
    clear=one(rows,'clear')
    check(not any(clear[k] for k in 'entities items characters subs level bodies coroutines events seats errors started peer clients'.split()),'active residue')
    return dict(game=name,seed=job['seed'],ids=ids,ticks=t,samples=len(samples),win=win,judgment=final['judge'],
        load=end['load'],simulation=end['sim'],reset=clear['seconds'],speed=t/60/end['sim'],maxInitialDelta=delta,
        seconds=s['round']-stage['round'],counts=audit['counts'],validBySeat=valid,coverage=coverage and not gone,
        diagnostic=bool(gone),path=path,motion=motion,rooms=[sorted({v[i]['hull'] for v in positions if v[i]}) for i in range(3)],
        previousAtLoad=load['old'],aliveAfterGC=clear['old'],managedBytes=clear['bytes'],audit=key(audit),trace=key(result))

def verify(p,mode):
    freeze=read(p/'freeze.json')
    for k,v in freeze['source'].items():check(sha(p/'source'/k)==v,'frozen '+k)
    for k,v in freeze['pinned'].items():check(sha(p/k)==v,'pinned '+k)
    for k in ('engine','jobs','reference'):check(sha(p/(k+'.json'))==freeze[k],k)
    src=read(p/'source.json')
    jobs=read(p/'jobs.json')
    ref=read(p/'reference.json')
    check([j['seed'] for j in jobs]==[27255,27262] and len(ref)==2,'fixed jobs')
    folder=p/mode
    checks=[]
    for d in sorted(p.glob('dev-*'))+[folder]:
        intent=read(d/'intent.json')
        w=read(d/'watch.json')
        policy=(d/'policy.sb').read_text()
        check(intent['profile']==sha(d/'policy.sb') and '(deny network*)' in policy and '(allow network' not in policy
              and '(deny process-fork)' in policy and w['trust']==src['base']['trust'],'containment')
        check(w['waited'] and not w['hard'] and w['elapsed']<=intent['limit'] and w['samples'] and
              all(s['ip']==0 and not s['children'] and s['exe'] in [intent['cmd'][0],intent['cmd'][3],'sandbox-exec','Probe']
                  for s in w['samples']),'external watch')
        if d!=folder:
            check(w['worlds']<=300 and intent['limit']==180,'probe budget')
            checks.append([w['worlds'],w['exit']])
    check(len(checks)<=8 and w['success'] and w['exit']==0 and intent['binding']==freeze and intent['limit']==900,'formal')
    logs=lines(folder/'events.jsonl')
    pid=w['pid']
    check(all(r['pid']==pid for r in logs) and not data(logs,'fault') and logs[-1]['kind']=='done','pid')
    boot,ready,content=[one(logs,k) for k in ['boot','ready','content']]
    check(boot['version']=='1.15.38.1' and boot['entry']==freeze['entry'] and boot['exe']==intent['cmd'][3] and
          boot['sha']==read(p/'engine.json')['DedicatedServer.dll']=='75b302925372d358d38a4a52ef24df9058bbcf590e54138a8d078ff3789c3a62'
          and not any(ready[k] for k in ['clients','steam','peer','started','errors']),'engine')
    check(not content['errors'] and content['packages']==['Vanilla','LuaCsForBarotrauma','Deep-Diving-Armory','GunsmithFramework',
        'Press-R-to-Reload','Vanilla_Components_Expanded'] and src['dda'] in [m['sha'] for m in content['mods']] and
        any(h['data']['method']=='DDA.EnemyAI.GuardSystem.Update' for h in data(logs,'hook')),'plugin')
    tape=lines(folder/'runtime.jsonl')
    names=[j['episode'] for j in jobs]
    for journal,field in [(tape,'episode'),(logs,'game')]:
        keys=[r[field] for r in journal if r[field]]
        check(keys==sorted(keys) and sorted(set(keys))==names,'cross-episode')
    from harness import n8_intake
    for channel in n8_intake.CHANNELS:
        f=folder/(channel+'.jsonl')
        check([r['data'] for r in tape if r['channel']==channel]==(lines(f) if f.exists() else []),'sidecar '+channel)
    episodes=[playback(folder,logs,tape,j,r,pid) for j,r in zip(jobs,ref)]
    done=one(logs,'done')
    check(not done['dev'] and w['worlds']==done['worlds'] and len(done['old'])==12,'complete')
    released=not any(done['old']) and not any(episodes[1]['previousAtLoad'])
    return dict(mode=mode,pid=pid,elapsed=w['elapsed'],cold=ready['elapsed'],sampledPeakKiB=w['peakKiB'],watch=len(w['samples']),
        processTreePeakBytes=w['childrenMaxRSSBytes'],episodes=episodes,development=checks,dual=True,
        coverage=all(e['coverage'] for e in episodes),weakReleased=released,finalWeak=done['old'],trainable=False,
        legacyCompatible=False,switched=False)

if __name__=='__main__':
    check(sys.flags.isolated and sys.dont_write_bytecode and __debug__,'use python3 -I -B')
    sys.addaudithook(guard)
    p=Path.cwd()
    sys.path.insert(0,str(p/'pinned/research/guard-learning/duties'))
    print(json.dumps(verify(p,sys.argv[1] if len(sys.argv)>1 else 'formal'),sort_keys=True))
