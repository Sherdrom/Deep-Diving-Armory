"""Reconstruct the common pressure clock, per-process ownership and game overlap. No live sampling."""
from contract import *
from journal import rows
from rules import LIMITS
import meter
import verify115


def slots(t,names):
    return [read(t/'output'/name/'jobs.json')[0] for name in names]


def guard_rows(p):
    # A prefix is sealed before the worker verdict. The partner can still append.
    t=p.parent.parent
    req=read(t/'pending/request.json')
    names,=[g for g in req['groups'] if p.name in g]
    idx=names.index(p.name)
    scope='wave-'+'-'.join(names)
    f=t/scope
    a=read(p/'resource-prefix.json')
    log=meter.audit(f,scope,slots(t,names),a)
    need(log[0]['site']=='batch.before' and log[-1]['ordinal']==idx and
         log[-1]['pid']==read(p/'manifest.json')['pid'],'foreign checkpoint')
    return log,idx


def resources(p,w,_):
    q,i=guard_rows(p)
    mine=[x for x in q if x['ordinal']==i]
    need(all(x['pid'] in (None,w['pid']) and not x['errors'] and not x['hit']
             and x['injected'] is None for x in mine),'replayed threshold')
    names=[a['site'] for a in mine]
    need(all(names.count(k)==1 for k in ('private.start','private.ready','dispatch','host.before_open',
              'batch.before','intent','sign.primary','batch.after','host.before_release')),'protected stages')
    meter.confirm(q,w,i)
    prefix=read(p/'resource-prefix.json')
    return dict(count=len(mine),pressure=sorted(set(x['raw']['pressure'] for x in mine)),
        peak=w['maxRSSBytes'],samplePeak=max(x['rss'] for x in w['samples']),digest=prefix['digest'])


def gate(p,index):
    return guard_rows(p)[0][index-1]


def cross(a,b):
    return sum(max(0.0,min(y,v)-max(x,u)) for x,y in a for u,v in b)


def review(t,names,results):
    scope='wave-'+'-'.join(names)
    f=t/scope
    js=slots(t,names)
    log=meter.audit(f,scope,js)
    need(all(not r['hit'] and not r['errors'] and r['injected'] is None and
             r['ordinal'] in range(len(js)) for r in log),'wave status')
    created=[]
    for i,(name,r) in enumerate(zip(names,results)):
        p=t/'output'/name
        w=read(p/'observed.json')
        fz=read(p/'freeze.json')
        birth=read(p/'created.json')
        need(birth['pid']==r['pid']==w['pid'] and birth['job']==js[i]['episode'] and
             birth['name']==name and birth['scope']==scope and birth['freeze']==key(fz) and
             w['started']<=birth['at']<=w['samples'][0]['at'],'birth')
        need(r['cpu']['userCPU']>0 and r['cpu']['systemCPU']>=0 and r['cpu']['pageIns']>=0 and
             len(r['heaps'])==len(r['rss'])==len(r['intervals'])==len(fz['keys']),'process accounting')
        created.append(birth)
        need(all(x['pid'] in (None,w['pid']) for x in log if x['ordinal']==i),'resource PID')
        need(all(w['started']<=a<b<=w['reapedAt'] for a,b in r['intervals']) and
             all(x[1]<y[0] for x,y in zip(r['intervals'],r['intervals'][1:])),'advance windows')
    peers=[x for x in log if x['site']=='peer.account']
    need(len(peers)==len(names)-1,'peer check count')
    delay=overlap=None
    if len(names)==2:
        left,right=created
        delay=right['at']-left['at']
        check=read(f/'peer.json')
        a,b=[read(t/'output'/name/'observed.json') for name in names]
        verify115.live(check['sample'],a,read(t/'output'/names[0]/'freeze.json')['exe'])
        s=check['sample']
        x,=peers
        dispatch,=[r for r in log if r['ordinal']==1 and r['site']=='dispatch']
        need(a['pid']!=b['pid'] and a['nonce']!=b['nonce'] and a['owner']==b['owner'] and
             check['source']==left and check['recipient']==right['job'] and
             left['at']+4<=s['at']<=x['at']<=dispatch['at']<=right['at']<a['reapedAt'] and
             s['rss']==x['one'] and s['pid']==x['pid'] and x['seq']==check['guard'],'staggered dispatch')
        overlap=cross(*[r['intervals'] for r in results])
    highs=[x['combined'] for x in log if x['site']=='wait4.peak']
    need(len(results)==len(names)==len(highs) and highs[-1]==sum(r['peak'] for r in results),'retired peaks')
    return dict(scope=scope,launchGap=delay,overlap=overlap,peakSum=highs[-1],
        samplePeak=max(x['combined'] for x in log if x['site']=='host.account'),
        diskMin=min(x['raw']['disk'] for x in log),
        warning=sum(x['decision']=='warning' for x in log),
        grace=sum(x['decision']=='critical-grace' for x in log),checks=len(log),
        ledger=pin(f/'ledger.json'),members=results)


def measured(batches):
    workers=[z for b in batches for z in b['members']]
    wall=batches[-1]['end']-batches[0]['begin']
    frames=sum(x['frames'] for x in workers)
    jobs=sum(x['jobs'] for x in workers)
    cpu=sum(z['cpu']['userCPU']+z['cpu']['systemCPU'] for z in workers)
    return dict(cpuSeconds=cpu,meanCores=cpu/wall,pageIns=sum(z['cpu']['pageIns'] for z in workers),
           maxHeap=max(max(z['heaps']) for z in workers),maxHeapStep=max((z['heaps'][1]-z['heaps'][0] for z in workers if len(z['heaps'])==2),default=None),
           workers=len(workers),jobs=jobs,frames=frames,seconds=wall,hour=3600*jobs/wall,
           fps=frames/wall,overlap=sum(x['overlap'] or 0 for x in batches),
           sampledPeak=max(x['samplePeak'] for x in batches),peakSum=max(x['peakSum'] for x in batches),
           warnings=sum(x['warning'] for x in batches),grace=sum(x['grace'] for x in batches),
           diskMin=min(x['diskMin'] for x in batches),early=sum(k['frames']<5400 for x in workers for k in x['stage']))


def summary(v,data):
    import statistics
    need(len(v['groups'])==len(data) and all(x['end']<=y['begin'] for x,y in zip(data,data[1:])) and
         all(b['scope']=='wave-'+'-'.join(g) for g,b in zip(v['groups'],data)),'frozen sequence')
    pids=[j['pid'] for b in data for j in b['members']]
    need(len(pids)==len(set(pids))==len(v['table']),'worker identity')
    result=dict(status='PASS',request=key(v),training=False,updates=0,authorized=False,
                jobs=measured(data)['jobs'],elapsed=data[-1]['end']-data[0]['begin'],workers=pids,
                hashes=[key(x) for x in data])
    if v['mode'] in ('pair','duo'):
        result.update(trial=measured(data))
        return result
    need(v['mode']=='bench' and len(data)==9,'comparison scope')
    blocks=[]
    for j in range(3):
        q=data[3*j:3*j+3]
        a,b=[measured([x for x in q if len(x['members'])==s]) for s in (1,2)]
        need(a['workers']==b['workers']==2 and a['jobs']==b['jobs']==4,'matched count')
        blocks.append(dict(serial=a,parallel=b,rateRatio=b['hour']/a['hour'],frameRatio=b['fps']/a['fps'],
                           comparable=abs(a['frames']-b['frames'])<=.05*a['frames']))
    def pool(k):
        group=[b[k] for b in blocks]
        rates=[x['hour'] for x in group]
        sec=sum(x['seconds'] for x in group)
        return dict(jobs=sum(x['jobs'] for x in group),frames=sum(x['frames'] for x in group),
              seconds=sec,hour=3600*sum(x['jobs'] for x in group)/sec,fps=sum(x['frames'] for x in group)/sec,
              cpuSeconds=sum(x['cpuSeconds'] for x in group),meanCores=sum(x['cpuSeconds'] for x in group)/sec,
              maxHeap=max(x['maxHeap'] for x in group),maxHeapStep=max(x['maxHeapStep'] for x in group),
              fastest=max(rates),slowest=min(rates),cv=statistics.stdev(rates)/statistics.mean(rates),
              peak=max(x['sampledPeak'] for x in group),peakSum=max(x['peakSum'] for x in group),
              early=sum(x['early'] for x in group))
    a,b=map(pool,('serial','parallel'))
    result.update(blocks=blocks,serial=a,parallel=b,rateRatio=b['hour']/a['hour'],frameRatio=b['fps']/a['fps'],
        comparable=abs(a['frames']-b['frames'])<=.05*a['frames'],stableRate=b['cv']<=.1,
        allOverlap=all(x['parallel']['overlap']>0 for x in blocks))
    result['gainSupported']=result['allOverlap'] and result['comparable'] and result['stableRate'] and all(
        x['comparable'] and x['rateRatio']>=1.2 and x['frameRatio']>=1.2 for x in blocks)
    return result


def replay(t):
    """Replay measured windows without a game tree or live host permissions."""
    import audit
    from run import schedule
    from protocol import check,profile
    d=t/'pending'
    v=read(d/'request.json')
    spent=read(t/'spent.json')
    need((v['groups'],v['cap'])==schedule(v['mode']) and v['cap'] in (1,2) and
         v['delay']==4 and not v['training'] and v['model'] is None and v['updates']==0 and
         spent==dict(request=key(v),at=spent['at'],keys=v['table'],training=False) and
         not (t/'failed.json').exists(),'frozen request')
    need(hashes(d)==dict(v['files'],**{'request.json':key(v)}) and
         all(pin(t/'output'/k)==value for k,value in v['expected'].items()),'sealed source')
    table=v['table']
    build=read(d/'build.json')
    clock=read(t/'window.json')
    need(clock['begin']<=spent['at']<clock['end']<=clock['begin']+LIMITS['total']
         and clock['request']==key(v),'outer clock')
    data=[]
    prior=spent['at']
    keys=set()
    pressure=meter.PressureGuard()
    for names in v['groups']:
        scope='wave-'+'-'.join(names)
        f=t/scope
        row=read(f/'signed.json')
        need(prior<=row['begin']<row['end']<=min(clock['end'],row['begin']+LIMITS['process'])
             and not (f/'first.json').exists(),'wave clock')
        log=meter.audit(f,scope,slots(t,names),monitor=pressure)
        need(row['begin']<=log[0]['begin'] and log[-1]['at']<=row['end'],'resource window')
        members=[]
        for name in names:
            p=t/'output'/name
            z=read(p/'freeze.json')
            claim=read(p/'claim.json')
            check(p,False)
            need(prior<=claim['at']<=row['begin'] and claim==dict(at=claim['at'],request=key(v),
                 freeze=key(z),label=name) and table[name]==dict(freeze=key(z),
                 **{k:z[k] for k in ('keys','plan','permit','jobs')}),'worker consumption')
            need(z['entry']==build['entry'] and z['host']==build['host'] and
                 z['observer']==v['helper']==build['observer'] and
                 z['engine']==pin(d/'engine.json') and z['image']==sha(z['exe'].encode()) and
                 z['exe']==v['root']+'/unit-'+name+'/game/Probe' and
                 profile(Path(v['root']),name,False).encode()==(p/'transport.sb').read_bytes() and
                 z['sandbox']['transport']==pin(p/'transport.sb') and
                 read(p/'intent.json')['profile']==z['sandbox']['original'],'worker image')
            need(len(z['keys'])==v['cap'] and not keys.intersection(z['keys']),'foreign episode')
            keys.update(z['keys'])
            member=audit.worker(p,d)
            w=read(p/'observed.json')
            need(row['begin']<=w['began']<=w['started'] and w['reapedAt']<=read(p/'finish.json')['at']<=row['end']
                 and 0<w['staged']<LIMITS['load'] and member['jobs']==v['cap'] and
                 all(x['draws']==0 for x in member['counts']),'worker clock')
            members.append(member)
        reconstructed=review(t,names,members)
        reconstructed.update(begin=row['begin'],end=row['end'])
        need(reconstructed==row,'signed wave')
        data.append(reconstructed)
        prior=row['end']
    result=summary(v,data)
    need(result==read(t/'summary.json') and key(result)==clock['summary'],'aggregate verdict')
    return result
