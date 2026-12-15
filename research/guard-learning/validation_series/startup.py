"""Read-only first-packet audit for the paired cold-start barrier."""
import argparse
from collections import Counter
from pathlib import Path
import sys
import zipfile

HERE=Path(__file__).resolve().parent
LIB=Path.home()/'Library/Application Support/Deep-Diving-Armory/ResearchArchives'
sys.path.insert(0,str(HERE))
from summary import BASE, HASH, decode, encoded, file_hash, key, require, same, sha, subset

GUARD='4e922531499faae19953d3b31d850bfd21c10ea2de7e6105bc6ed99a82b4a95e'
STOP_SITES=set('preseal batch.before private.start private.ready intent host.before_open dispatch peer.account gate.send'.split())


def pressure(records):
    previous='0'*64
    at=0.
    since=None
    hist=Counter()
    for i,v in enumerate(records,1):
        subset(v,'guard',seq=i,previous=previous,scope='wave-a-b',hit=[],errors={},injected=None)
        require(v['at']>=at,'clock moved back')
        at=v['at']
        level=v['raw']['pressure']
        require(type(level) is int and level in (1,2,4),'pressure level')
        since=(at if since is None else since) if level==4 else None
        if since is not None:
            require(v['site'] not in STOP_SITES and at-since<5,'pressure stop')
        mode={1:'normal',2:'warning',4:'critical-grace'}[level]
        same(v['decision'],mode,'pressure decision')
        t=v['thresholds']
        subset(t,'thresholds',pressure=GUARD,cap=2,load=177,disk=12*1024**3,
               physical=12*1024**3,one=1536*1024**2,rss=2560*1024**2)
        require(v['raw']['physical']>=t['physical'] and v['raw']['disk']>=t['disk'],'host limits')
        if v['combined'] is not None:
            same(sum(a['bytes'] for a in v['basis'].values()),v['combined'],'rss')
            require(0<=v['combined']<=t['rss'] and
                    all(0<=a['bytes']<=t['one'] for a in v['basis'].values()),'rss limit')
        hist[mode]+=1
        previous=key(v)
    require(records,'empty monitor')
    return dict(decisions=dict(hist),minFree=min(v['raw']['disk'] for v in records),
                peakSampled=max(v['combined'] or 0 for v in records))


def process(observed,boundary,guard):
    pid=observed['pid']
    subset(observed,'exit',waitPid=pid,exit=0,fault='',gone=True)
    samples=observed['samples']
    require(samples and [r['kind'] for r in boundary]==
            ['spawn']+['sample']*len(samples)+['wait','gone'],'watch sequence')
    subprocess=boundary[0]['data']
    subset(subprocess,'spawn',pid=pid,started=observed['started'])
    subset(boundary[-2]['data'],'wait',pid=pid,exit=0)
    subset(boundary[-1]['data'],'gone',pid=pid,gone=True)
    for i,s in enumerate(samples,1):
        subset(s,'identity',pid=pid,kind='live',birth=observed['birth'],exe=subprocess['exe'],
               parent=observed['owner'],children=0,ip=0)
        raw=boundary[i]['data']
        require('kind' not in raw,'unexpected raw kind')
        same(dict(raw,kind='live'),s,'boundary')
        j=s['guard']
        require(type(j) is int and 1<=j<=len(guard),'sample guard')
        subset(guard[j-1],'rss evidence',pid=pid,number=i,site='host.account',
               one=s['rss'],combined=s['combined'],decision=s['decision'],at=s['rssAt'])
        subset(guard[j-1]['raw'],'machine',pressure=s['pressure'],disk=s['disk'],physical=s['physical'])


def cold(slot,raw,obs,join,packet,base):
    events=[decode(e) for e in raw]
    pid=obs['pid']
    require([e['kind'] for e in events]==['boot','hook','hook','content','ready','binding'],
            'init order')
    for e in events[:5]:
        subset(e,'engine identity',pid=pid,game='',tick=0)
    times=[e['mono'] for e in events]
    require(times==sorted(times) and obs['started']<=times[0],'engine clock')
    ready=events[-2]
    subset(ready['data'],'native isolation',peer=None,started=False,steam=False,clients=0,errors=[])
    bind=events[-1]
    model=decode(packet)
    subset(model,'packet',index=0,slot=slot,game=bind['game'],start=base['cursor'],
           model=base['model'],step=base['step'],state=base['state'])
    same(sha(model['weights'].encode()),base['model'],'model bytes')
    subset(bind,'first binding',pid=pid)
    subset(bind['data'],'bound packet',index=0,packet=sha(packet))
    same(join['packet'],sha(packet),'issued packet')
    i=join['sample']
    require(type(i) is int and 1<=i<=len(obs['samples']),'dispatch sample')
    sample=obs['samples'][i-1]
    start=obs['started']
    require(sample['at']<=sample['rssAt']<=join['at']<=bind['mono']<=obs['stageSend']
            <obs['cold'] and abs(obs['cold']-start-177)<1e-6,'issued outside window')
    proof=dict(pid=pid,ready=ready['mono'],prefix=sha(b''.join(raw[:5])))
    return proof,dict(pid=pid,samples=len(obs['samples']),start=start,
                      initSeconds=ready['mono']-start,waitSeconds=join['at']-ready['mono'],
                      loadedSeconds=obs['stageSend']-start,
                      loadHeadroom=obs['cold']-obs['stageSend'],peakRSS=obs['maxRSSBytes'])


def joint(proofs,joins):
    require(set(proofs)==set(joins)=={'a','b'} and proofs['a']['pid']!=proofs['b']['pid'],'slots')
    for j in joins.values():
        same(j['workers'],proofs,'pair binding')
        require(j['at']>=max(p['ready'] for p in proofs.values()),'missed readiness')


def wave(z,base):
    require(len(z.namelist())==len(set(z.namelist())),'duplicate path')
    def events(name):
        with z.open(BASE+name) as stream:
            return [decode(row) for row in stream]
    records=events('wave-a-b/resources.jsonl')
    require(all(r['kind']=='guard' for r in records),'guard format')
    guard=[r['data'] for r in records]
    summary=pressure(guard)
    proofs,joins,workers={},{},{}
    for index,slot in enumerate('ab'):
        p='output/'+slot+'/'
        obs=decode(z.read(BASE+p+'observed.json'))
        process(obs,events(p+'boundary.jsonl'),guard)
        joins[slot]=decode(z.read(BASE+p+'cold-join.json'))
        with z.open(BASE+p+'capture/events.jsonl') as stream:
            raw=[stream.readline() for _ in range(6)]
        proofs[slot],workers[slot]=cold(index,raw,obs,joins[slot],z.read(BASE+p+'packet0.json'),base)
    joint(proofs,joins)
    stagger=workers['b']['start']-workers['a']['start']
    require(stagger>=4,'start stagger')
    return dict(summary,workers=workers,stagger=stagger,
                spread=abs(proofs['a']['ready']-proofs['b']['ready']))


def review(plan,grant):
    require(HASH.fullmatch(plan) and HASH.fullmatch(grant),'identifiers')
    path=LIB/'scheduler'/plan
    raw=(path/'plan.json').read_bytes()
    same(sha(raw),plan,'plan')
    p=decode(raw)
    permit=(LIB/'scheduler-approvals'/(plan+'.json')).read_bytes()
    same(sha(permit),grant,'grant')
    subset(decode(permit),'scope',plan=plan,scope='collect-and-update-only')
    state=decode((path/'state.json').read_bytes())
    subset(state,'state',id=plan,grant=grant,phase='COMPLETE',pending=None)
    history=state['history']
    require(len(history)==p['batches'] and 4*len(history)==p['maxGames'],'wave count')
    base=p['parent']
    waves=[]
    counts=Counter()
    for i,h in enumerate(history):
        subset(h,'publication',status='PASS',previous=base['state'],pairs=2)
        name=h['archive']['file']
        require(name==f"resident-wave-{p['firstBatch']+2*i+1:04}-{plan[:16]}.zip",'file name')
        with (LIB/name).open('rb') as stream:
            same(file_hash(stream),h['archive']['sha256'],'archive')
            stream.seek(0)
            with zipfile.ZipFile(stream) as z:
                detail=wave(z,base)
        counts.update(detail['decisions'])
        waves.append(dict(detail,name=name,seconds=h['ended']-h['began'],reviewSeconds=h['reviewSeconds']))
        base=h['child']
    same(base,state['parent'],'last head')
    workers=[w for v in waves for w in v['workers'].values()]
    return dict(status='MATCH',plan=plan,grant=grant,waves=waves,decisions=dict(counts),
                workers=len(workers),observations=sum(w['samples'] for w in workers),
                maxPairWait=max(w['waitSeconds'] for w in workers),
                minHeadroom=min(w['loadHeadroom'] for w in workers),
                peakSampled=max(v['peakSampled'] for v in waves),
                minFree=min(v['minFree'] for v in waves))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('plan')
    parser.add_argument('grant')
    args=parser.parse_args()
    sys.stdout.buffer.write(encoded(review(args.plan,args.grant)))
