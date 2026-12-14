"""Post-window read-only diagnostics. Always surface the frozen rejection, never issue a pass."""
import hashlib, json, sys
from pathlib import Path

if not (sys.flags.isolated and sys.dont_write_bytecode and __debug__):
    raise SystemExit('python3 -I -B audit/inspect108.py')
p=Path.cwd()
sys.path[:0]=[str(p/'source'),str(p/'pinned/research/guard-learning/duties')]
import verify as q
sys.addaudithook(q.guard)
assert q.sha(p/'freeze.json')=='f24e2344afe5589c27d953ff9ad27641aa5261daaaa02f753902ab64d5f1a03f'
try:
    q.verify(p,'formal')
except ValueError as exc:
    assert str(exc)=='external watch'
    rejected=str(exc)
else:
    raise AssertionError('unexpected frozen disposition')

from harness import n8_intake as native
from harness.experience import key

freeze=q.read(p/'freeze.json')
engine=q.read(p/'engine.json')
source=q.read(p/'source.json')
assert source['reference']=='7758a1d96ab3b2c76c438a7a85108303ff2e1d855343757c4eb76036c0709825'
assert source['receipt']=='e70b64448810db1368cbe14ee10253f20adb3158d45b896c0e2252b5fe95c415'
f=p/'formal'
dev=sorted(p.glob('dev-*'))
assert len(dev)==8 and not (p/'repeat').exists()
observations=[]
anomalies=[]
for d in dev+[f]:
    w=q.read(d/'watch.json')
    launch=q.read(d/'intent.json')
    policy=(d/'policy.sb').read_text()
    assert launch['profile']==q.sha(d/'policy.sb') and '(deny network*)' in policy and '(allow network' not in policy
    assert '(deny process-fork)' in policy and '(deny process-exec)' in policy and '(deny file-write*)' in policy
    assert launch['cmd'][3].endswith('/'+d.name+'/game/Probe') and w['waited'] and not w['hard']
    assert w['trust']==source['base']['trust'] and w['elapsed']<=launch['limit']==(900 if d==f else 180)
    assert d==f or w['worlds']<=300
    samples=w['samples']
    assert samples and max(x['rssKiB'] for x in samples)==w['peakKiB']
    for i,s in enumerate(samples):
        assert not s['children'] and s['ip']==0 and s['t']<=w['elapsed']
        if s['exe']!=launch['cmd'][3]:
            anomalies.append(dict(at=d.name,index=i+1,last=i+1==len(samples),sample=s))
    observations.append(dict(run=d.name,pid=w['pid'],worlds=w['worlds'],elapsed=w['elapsed'],exit=w['exit'],samples=len(samples)))
assert len(anomalies)==1 and anomalies[0]['at']=='dev-7' and anomalies[0]['last']
assert anomalies[0]['sample']['exe']=='(Probe)' and anomalies[0]['sample']['rssKiB']==0
assert len({row['pid'] for row in observations})==9
assert w['success'] and w['exit']==0 and launch['binding']==freeze and launch['mode']=='formal'
log=q.lines(f/'events.jsonl')
tape=q.lines(f/'runtime.jsonl')
assert all(r['pid']==w['pid'] for r in log) and not q.data(log,'fault')
assert all(a['worlds']<=b['worlds'] and a['wall']<=b['wall'] for a,b in zip(log,log[1:]))
boot,content,ready,done=[q.one(log,k) for k in ('boot','content','ready','done')]
assert boot['version']=='1.15.38.1' and boot['sha']==engine['DedicatedServer.dll']=='75b302925372d358d38a4a52ef24df9058bbcf590e54138a8d078ff3789c3a62'
assert boot['exe']==launch['cmd'][3] and boot['entry']==freeze['entry'] and boot['runtime']=='8.0.0'
assert Path(boot['engine'])==Path(boot['exe']).with_name('DedicatedServer.dll')
assert content['packages']==['Vanilla','LuaCsForBarotrauma','Deep-Diving-Armory','GunsmithFramework','Press-R-to-Reload','Vanilla_Components_Expanded']
assert not content['errors'] and not any(ready[k] for k in ('clients','peer','steam','started','errors'))
assert any(h['data']['method']=='DDA.EnemyAI.GuardSystem.Update' for h in q.data(log,'hook'))
for m in content['mods']:
    local=Path(m['path']).relative_to(Path(boot['exe']).parent)
    assert m['sha']==engine[str(local)] and 'BarotraumaMCP' not in str(local)
assert source['dda'] in [m['sha'] for m in content['mods']]
jobs=q.read(p/'jobs.json')
refs=q.read(p/'reference.json')
assert [j['seed'] for j in jobs]==[27255,27262] and [r['counts']['valid'] for r in refs]==[6,20]
assert all(j['build']==source['dda'] and j['sub']==engine[j['start']['sub_path']] for j in jobs)
names=[j['episode'] for j in jobs]
for entries,field in [(log,'game'),(tape,'episode')]:
    scope=[r[field] for r in entries if r[field]]
    assert scope==sorted(scope) and sorted(set(scope))==names
for channel in native.CHANNELS:
    assert [r['data'] for r in tape if r['channel']==channel]==q.lines(f/(channel+'.jsonl'))
episodes=[]
worlds=0
for j,ref in zip(jobs,refs):
    rows=[r for r in log if r['game']==j['episode']]
    assert [r['kind'] for r in rows if r['kind'] in ('load','loaded','stage','endpoint','clear')]==['load','loaded','stage','endpoint','clear']
    assert q.data(rows,'loaded')[0]['worlds']==worlds
    entry=q.playback(f,log,tape,j,ref,w['pid'])
    samples=q.data(rows,'sample')
    setup=samples[0]['worlds']-worlds
    assert 183<=setup<=536
    worlds+=entry['ticks']+setup
    assert worlds==q.data(rows,'clear')[0]['worlds']
    # Separate direct-position rejudge without parser, live win, choices or closure as inputs.
    stop=[]
    short=[]
    for n,r in enumerate(samples):
        a,b,e=r['data']['positions']
        if not a or not b:short.append(n*30)
        win=e['last'] in entry['ids'][:2] and (e['dead'] or e['down'])
        votes={bool(win or e['dead'] or n==180 or all(c['dead'] if c else u for c in [a,b])) for u in [True,False]}
        assert len(votes)==1
        if votes.pop():stop.append((n*30,win))
    assert stop==[(entry['ticks'],entry['win'])]
    entry.update(setup=setup,short=len(short),firstShort=short[0] if short else None,
                 maxTimeError=max(abs(r['data']['round']-samples[0]['data']['round']-r['tick']/60) for r in samples))
    episodes.append(entry)
assert worlds==w['worlds']==done['worlds'] and not done['dev'] and log[-1]['kind']=='done'
assert len(done['old'])==12 and any(done['old'][:6]) and any(episodes[1]['previousAtLoad'])
assert episodes[0]['diagnostic'] and not episodes[1]['diagnostic']
x=[r for r in tape if r['episode']==names[1]]
assert [x[i-1]['channel'] for i in [4,5,6,9,10,11,366,368]]==[
    'route_inputs','ranks','execution','callback','callback_return','seek_return','actions','before']
a=x[365]['data']
assert a==x[367]['data']['previous'] and a['actor']=='h1' and a['outcome']=='completed' and a['target']==450
assert a['origin']==154 and a['issued']==1343 and a['end']==1430 and x[367]['frame']==1571
assert samples[1440//30]['data']['positions'][1]['hull']==450
assert samples[3930//30]['data']['positions'][2]['down'] is False
print(json.dumps(dict(status='PARTIAL',frozenRejected=rejected,externalAnomalies=anomalies,admitted=False,episodes=episodes,
    processes=observations,trainable=False,migrated=False,resourceGate=False,alive=done['old'],cold=ready['elapsed'],
    maxObservedKiB=w['peakKiB'],childHighWaterBytes=w['childrenMaxRSSBytes'],raw=key(tape)),sort_keys=True))
