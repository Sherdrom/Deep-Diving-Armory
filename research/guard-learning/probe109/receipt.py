"""Read-only receipt. Runs with -I -B, including when invoked by the scheduler."""
import hashlib, json, math, os, sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from boundary import require as check, verify_watch, classify
from decisions import actions,validate_policy

def guard(name,a):
    if name.startswith(('socket.','subprocess.','ctypes.','os.exec','os.spawn','os.posix_spawn')) or name in (
        'os.system','os.kill','os.fork','os.mkdir','os.remove','os.rename','os.rmdir','os.chmod','os.truncate'
        ) or name=='open' and a[2] & (os.O_CREAT|os.O_TRUNC|3):
        raise RuntimeError('read only')

def sha(f):return hashlib.sha256(f.read_bytes()).hexdigest()
def read(f):return json.loads(f.read_bytes())
def lines(f):return list(map(json.loads,f.read_bytes().splitlines()))
def take(rows,k):return [r for r in rows if r['kind']==k]
def one(rows,k):
    x,=take(rows,k)
    return x['data']

def clock(ev,ids,job,development):
    import verify as old
    from harness.experience import key
    stage=one(ev,'stage')
    samples=take(ev,'sample')
    zero=samples[0]['worlds']
    end=one(ev,'endpoint')
    tick=samples[-1]['tick']
    check(tick>0 and tick<=5400 and len(samples)<=181 and zero>=180,'bounds')
    motion=[]; deaths={}; gone={}; gaps=[]
    for line,r in enumerate(ev,1):
        t,d=r['tick'],r['data']
        if r['kind'] in ('death','removed','motion','sample','choice','endpoint'):
            check(r['worlds']==t+zero and t<=tick,'event clock')
        if r['kind']=='death':
            i=d['slot']
            check(0<=i<3 and i not in deaths and d['same'] and d['state']['id']==ids[i] and
                  d['state']['dead'] and not d['state']['removed'],'death identity')
            deaths[i]=dict(line=line,tick=t)
        if r['kind']=='removed':
            i=d['slot']
            check(i in deaths and i not in gone and i<2 and d['id']==d['prior']['id']==ids[i] and
                  d['removed'] and not d['listed'] and not d['registered'] and d['lastTick']==t-1 and
                  d['prior']['dead'] and not d['prior']['removed'] and len(motion)==t and
                  motion[-1][1][i]['dead'] and d['prior']['hull']==motion[-1][1][i]['hull'],'removal order')
            gone[i]=dict(line=line,tick=t)
        if r['kind']=='motion':
            check(t==len(motion) and len(d['positions'])==3,'per-step capture')
            for i,p in enumerate(d['positions']):
                check((p is None and i in gone) or (p and i not in gone and p['id']==ids[i] and
                    p['dead']==(i in deaths) and all(math.isfinite(p[k]) for k in ('x','y'))),'per-step identity')
            motion.append((line,d['positions']))
    check(len(motion)==tick+1,'motion coverage')
    dead=set(); missing=set(); polls=[]
    for i,r in enumerate(samples):
        t=i*30
        d=r['data']
        seconds=d['round']-stage['round']
        check(r['tick']==t and d['bodies']>0 and abs(seconds-t/60)<.015 and
              abs(d['global']-stage['global']-t/60)<1e-7 and abs(d['physics']-stage['physics']-t/60)<1e-5,'fixed step')
        dead.update(ids[k] for k,v in deaths.items() if v['tick']<=t)
        states=old.parse(d,ids,dead,missing)
        for slot,p in enumerate(d['positions']):
            direct=motion[t][1][slot]
            f=states[str(ids[slot])]
            if p is None:
                check(direct is None and slot in gone and gone[slot]['tick']<=t,'unsupported short row')
                gaps.append([t,slot]);continue
            check(direct and all(p[k]==direct[k] for k in direct) and
                  p['removed']==f['removed']==False and p['captured']==f['captured'] and
                  float(p['loss'])==f['entrantVitalityLoss'],'raw/direct state')
        if i==0:
            check([v['hull'] for v in states.values()]==job['rooms'] and
                all(not any(v[k] for k in ['dead','down','captured','removed','lastattacker']) for v in states.values()),'initial')
        win,stop=old.judge(states,ids,t)
        check(stop==(i==len(samples)-1 and end['terminal']),'first endpoint')
        polls.append(dict(episode=job['episode'],ticks=t,pid=r['pid'],seconds=seconds,states=states))
    check((development or stop) and end['win']==win and end['sim']>0 and end['load']<=180 and
          [q['id'] for q in end['states']]==ids and all({k:v for k,v in q.items() if k!='id'}==
          {k:v for k,v in states[str(q['id'])].items() if k!='entrantVitalityLoss'} for q in end['states']),'live endpoint')
    return dict(ticks=tick,setup=zero,win=win if stop else None,samples=len(samples),complete=len(samples)-len(set(t for t,_ in gaps)),
        rawRows=3*len(samples),missing=len(gaps),gaps=gaps,deaths=deaths,removed=gone,polls=key(polls),
        seconds=seconds,terminal=stop,quality='development' if development else 'diagnostic' if gaps else 'complete'),polls,motion

def game(p,d,job,ref,dev):
    from harness import n8_intake as native
    from harness.experience import key
    intent,w=read(d/'intent.json'),read(d/'watch.json')
    exe=intent['exe']
    check(intent['job']==job and intent['dev']==dev and intent['key']==d.name and
          intent['profile']==sha(d/'policy.sb') and (dev or intent['freeze']==sha(p/'freeze.json')),'intent')
    profile=(d/'policy.sb').read_text()
    check(all(x in profile for x in ('(deny network*)','(deny process-fork)','(deny process-exec)',
          '(deny file-write*)','(deny file-read*','/ResearchArchives','/evidence"',f'(allow process-exec (literal "{exe}"))'))
          and '(allow network' not in profile and '(allow process-fork' not in profile,'sandbox')
    verify_watch(w,exe)
    if not dev:
        journal=lines(d/'boundary.jsonl')
        expected=[dict(kind='spawn',data=dict(pid=w['pid'],exe=exe,started=w['started']))]
        expected.extend(dict(kind='sample',data={k:v for k,v in s.items() if k!='kind'}) for s in w['samples'])
        expected.append(dict(kind='wait',data=dict(pid=w['pid'],exit=w['exit'],elapsed=w['elapsed'])))
        expected.append(dict(kind='gone',data=dict(pid=w['pid'],gone=True)))
        check(journal==expected,'durable watch')
    basis=d/'basis' if dev and (d/'basis').exists() else p
    source=read(basis/'source.json')
    check(w['deleted'] and w['trust']==source['base']['trust'] and w['staged']<=180 and
          w['started']<w['reapedAt']<=w['removedAt'] and w['limit']<=(180 if dev else 900),'cleanup')
    logs=lines(d/'events.jsonl')
    pid=w['pid']
    check(logs[0]['kind']=='boot' and logs[-1]['kind']=='done' and not take(logs,'fault') and
          all(r['pid']==pid and r['game'] in ('',job['episode']) for r in logs) and
          all(a['wall']<=b['wall'] for a,b in zip(logs,logs[1:])),'owned stream')
    boot,ready,content,loaded,stage,end,clear,done=[one(logs,k) for k in ['boot','ready','content','loaded','stage','endpoint','clear','done']]
    engine=read(basis/'engine.json')
    check(boot['version']=='1.15.38.1' and boot['exe']==exe and boot['engine']==str(Path(exe).with_name('DedicatedServer.dll'))
          and boot['entry']==intent['entry'] and boot['sha']==engine['DedicatedServer.dll']==
          '75b302925372d358d38a4a52ef24df9058bbcf590e54138a8d078ff3789c3a62' and
          not any(ready[k] for k in ['clients','steam','peer','started','errors']),'engine')
    check(not content['errors'] and content['packages']==['Vanilla','LuaCsForBarotrauma','Deep-Diving-Armory','GunsmithFramework',
        'Press-R-to-Reload','Vanilla_Components_Expanded'] and source['dda']==job['build'] and
        source['dda'] in [m['sha'] for m in content['mods']] and
        all(m['sha']==engine[str(Path(m['path']).relative_to(Path(exe).parent))] for m in content['mods']) and
        any(h['data']['method']=='DDA.EnemyAI.GuardSystem.Update' for h in take(logs,'hook')),'plugins')
    check(loaded['level']==job['opening'] and loaded['sub']==job['fixture']['layout'] and
          loaded['round']==loaded['difficulty']==0 and min(loaded[k] for k in ['bodies','entities','ways'])>0,'world')
    check(dict(job,episode=ref['job']['episode'],build=ref['job']['build'])==ref['job'] and
          job['sub']==engine[job['start']['sub_path']],'107 contract')
    ids=stage['ids']
    check([int(r['id']) for r in stage['profile']]==ids and
          [{k:v for k,v in r.items() if k!='id'} for r in stage['profile']]==job['profile'],'profile')
    commands={r['data']['cmd']:' '.join(r['data']['answer']) for r in take(logs,'command')}
    for h in ids[:2]:
        status=commands[str(h)].split('|')[0]+' '+commands[f'duty {h}']+' '
        check(all(s in status for s in [f'id={h} N8 ',' station=Hunter ',' route=6 ',' executor=registered ',' barrier=None ']),'roles')
    name=job['episode']
    check('ship=Team2 offensive=True' in commands[f'spararena {ids[2]} awayactive'] and
          commands['stage actions '+name+' N']=='DDAACTIONS '+name and commands['stage actionend']=='DDAACTIONS ended','setting')
    check(not any(clear[k] for k in 'entities items characters subs level bodies coroutines events seats errors started peer clients'.split()),'residue')
    raw=lines(d/'runtime.jsonl')
    for channel in native.CHANNELS:
        f=d/(channel+'.jsonl')
        check([r['data'] for r in raw if r['channel']==channel]==(lines(f) if f.exists() else []),'sidecar '+channel)
    first=raw[0]['data']
    check(first['ids']==ids[:2] and [v[3] for v in first['initial']]==job['rooms'],'spawn')
    delta=max(abs(a[i]-b[i]) for a,b in zip(first['initial'],ref['initial']) for i in [1,2])
    check(delta<=2,'position')
    g=dict(version=native.SOURCE,source='native-development',pid=pid,game=name,opening=job['opening'],
           geometry=job['geometry'],job=key(job),hunters=ids[:2],entrant=ids[2])
    native.bound(g,job,pid)
    result,polls,motion=clock(logs,ids,job,dev)
    t=result['ticks']
    final=None
    if result['terminal']:
        judge=dict(episode=name,hunters=ids[:2],entrant=ids[2],at90=dict(ticks=t,win=result['win'],final=polls[-1]['states']))
        final=dict(registration=key(g),source=native.JUDGE,judge=judge)
        if not result['missing']:
            record=dict(final,pid=pid,profile=job['profile'],mode=job['mode'],build=job['build'],fixture=job['fixture'],
                        seed=job['seed'],verified=True,actors=ids[:2],episode=name,frames=t,polls=key(polls))
            check(native.judge(g,job,record,polls)==final,'107 independent judge')
    close,=[r['data'] for r in raw if r['channel']=='closure']
    check(close['end']==close['sampled']==t and not close['lost'] and not close['fallbacks'],'closure')
    digest=sha(p/'policy.json')
    check(done['dev']==dev and done['worlds']==w['worlds']==result['setup']+t and (not dev or w['worlds']<=300)
          and digest==done['policy']==intent['policy'] and end['decisions']==len(take(logs,'choice')),'completion')
    if not dev:check(boot['entry']==read(p/'freeze.json')['entry'],'frozen binary')
    decision=actions(raw,logs,motion,validate_policy(read(p/'policy.json')),digest,g,final)
    return dict(seed=job['seed'],pid=pid,ids=ids,states=result,choices=decision,maximumOpeningDelta=delta,
        clocks=dict(cold=ready['elapsed'],load=end['load'],setupObserved=w['staged'],advance=end['sim'],
        speed=t/60/end['sim'],clear=clear['seconds'],process=w['elapsed'],reclaim=w['removedAt']-w['started']-w['elapsed'],
        total=w['removedAt']-w['began']),maxRSSBytes=w['maxRSSBytes'],samples=len(w['samples']),isolation=True)

def review_job(p,d,jobs):
    intent=read(d/'intent.json')
    job,ref=jobs[intent['job']['seed']]
    if (d/'basis').exists():
        old,=[j for j in read(d/'basis/jobs.json') if j['seed']==job['seed']]
        check(intent['dev'] and dict(old,build=job['build'])==job and
              dict(read(d/'basis/source.json'),dda=job['build'])==read(p/'source.json'),'development build provenance')
        job=old
    return game(p,d,job,ref,intent['dev'])

def load(p):
    sys.path[:0]=[str(p/'base108'),str(p/'pinned/research/guard-learning/duties')]
    jobs,refs=read(p/'jobs.json'),read(p/'reference.json')
    check([j['seed'] for j in jobs]==[27255,27262] and len(refs)==2,'fixed inputs')
    return {j['seed']:(j,r) for j,r in zip(jobs,refs)}

def check_files(p):
    freeze=read(p/'freeze.json')
    for k,v in freeze['files'].items():check(sha(p/k)==v,'frozen '+k)
    if 'parent' in freeze:
        release=read(p/'release.json')
        check(freeze['parent']==sha(p/'release.json') and release['schema']=='probe-one/1'
              and freeze['entry']==release['entry'] and release['qualification']=='engineering-only'
              and freeze['files']==dict(release['files'],**{'policy.json':sha(p/'policy.json'),'release.json':freeze['parent']}),
              'engineering identity')
        return freeze
    fixture=read(p/'fixtures.json')
    verify_watch(fixture['normal'],'/bin/sleep')
    edge=fixture['edge']
    check(edge['waitPid']==edge['sample']['pid'] and edge['gone'] and edge['exit']==0 and
          classify(edge['sample'],'/bin/sleep',True)=='exited','real boundary')
    for k in ('timeout','fault'):
        w=fixture[k]
        check(w['waitPid']==w['pid'] and w['gone'] and w['fault'] and w['exit']==-9,'fault cleanup')
    return freeze

def verify(p):
    freeze=check_files(p)
    jobs=load(p)
    devs=sorted(p.glob('dev-*'))
    check(len(devs)==freeze['development'] and
          (len(devs)==0 if 'parent' in freeze else 0<len(devs)<=4),'development budget')
    for d in devs:
        w=read(d/'watch.json')
        check(w['worlds']<=300 and w['elapsed']<=180 and w['deleted'] and w['gone'] and w['waitPid']==w['pid'],'dev guard')
        if w['exit']==0:
            check(read(d/'receipt.json')==normalized(review_job(p,d,jobs)),'dev receipt')
    plan=read(p/'plan.json')
    check(plan['seeds'] in ([27255,27262],[27255],[27262]) and plan['freeze']==sha(p/'freeze.json'),'plan')
    if 'parent' in freeze:check(len(plan['seeds'])==1,'single game')
    results=[];prev=plan['start'];pids=set()
    for seed in plan['seeds']:
        d=p/str(seed)
        w=read(d/'watch.json')
        check(prev<=w['began']<=w['started'] and w['pid'] not in pids,'non-overlap')
        prev=w['removedAt'];pids.add(w['pid'])
        result=game(p,d,*jobs[seed],False)
        check(read(d/'receipt.json')==normalized(result),'per-game receipt')
        results.append(result)
    done=read(p/'finish.json')
    check(prev<=done['end']<=plan['start']+900 and done['baseline']==read(p/'source.json')['base'] and
          sorted(pids)==done['gone'],'end guard')
    duration=done['end']-plan['start']
    complete=sum(g['states']['quality']=='complete' for g in results)
    control=all(g['choices']['coverage'] for g in results) and any(g['choices']['counts'].get('completeChain',0) for g in results)
    return dict(status='PASS' if control and complete==len(results) else 'PARTIAL',isolated=True,external=control,
                complete=complete,elapsed=duration,fullGamesPerHour=complete*3600/duration,games=results,
                freeze=sha(p/'freeze.json'),policy=sha(p/'policy.json'),development=len(devs),training=False)

def normalized(x):return json.loads(json.dumps(x))
if __name__=='__main__':
    check(sys.flags.isolated and sys.dont_write_bytecode and __debug__,'python3 -I -B')
    sys.addaudithook(guard)
    p=Path.cwd()
    if len(sys.argv)==2:
        d=p/sys.argv[1];intent=read(d/'intent.json')
        if not intent['dev']:check_files(p)
        result=review_job(p,d,load(p))
    else:result=verify(p)
    print(json.dumps(result,sort_keys=True,allow_nan=False))
