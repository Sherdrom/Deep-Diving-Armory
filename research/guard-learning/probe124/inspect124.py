"""Read-only unit and group signoff. Never import the launcher from this verifier."""
import sys,math
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from spec124 import *
from journal import rows,guard

def resources(s):
    need(s['physical']>=LIMITS['physical'] and s['pressure']==1 and s['disk']>=LIMITS['disk'],'host pressure or disk')

def frozen(p,test):
    f=p/('dry' if test else 'native')
    o,g,jobs=check(p,test)
    z=read(f/'freeze.json')
    b=read(p/'build.json')
    need(z['fixture'] is test and z['limits']==LIMITS and z['plan']==key(o) and z['permit']==key(g) and
         z['deployment']==key(jobs) and z['build']==key(b) and z['base']==b['base']==read(p/'source.json')['base']
         and b['engine']==pin(p/'engine.json') and b['dda']==read(p/'engine.json')[DDAFILE]==DDA and
         b['host']==read(p/'history/engine.json')['Probe']==read(p/'engine.json')['Probe'] and
         b['entry']==read(p/'engine.json')['Probe.dll'] and
         all(pin(p/'source'/k)==v for k,v in b['inherited'].items()),'freeze')
    need(all(pin(p/k)==v for k,v in z['files'].items()) and
         all('source/'+k in z['files'] for k in FILES) and
         all('history/'+k in z['files'] for k in ('plan122.json','receipt122.json','freeze122.json')) and
         not any(x in b['registered'] for x in ['Flow.cs','WorldTypes.cs','FlowTrust.cs']),'preseal')
    if not test:
        c=read(p/'precheck.json')
        need(c['passed'] and c['cases']<=48 and c['children']<=12 and
             c['dry']==pin(p/'dry/receipt.json') and c['fault']==pin(p/'dry/cancel.json') and z['permit']==PERMIT,'preflight')
    need(len(z['slots'])==4,'slots')
    for i,slot in enumerate(z['slots']):
        x='Flow' if test else 'Probe'
        need(slot['ordinal']==i and slot['job']==key(o['jobs'][i]) and slot['deployment']==key([jobs[i]])
             and slot['entry']==(b['bcl']['Flow.dll'] if test else b['entry']) and slot['base']==z['base']
             and Path(slot['exe']).parts[-3:]==(KEYS[i],'game',x),'slot')
    need(len({s['sandbox'] for s in z['slots']})==4 and
         len({str(Path(s['exe']).parents[2]) for s in z['slots']})==1,'private domains')
    return z

def verify_profile(sb,slots,i):
    own=Path(slots[i]['exe']).parents[1]
    lines=[x for x in sb.splitlines() if x.startswith('(allow file-write')]
    need(lines==[f'(allow file-write* (subpath "{own}") (literal "/dev/null") (literal "/dev/tty") (subpath "/dev/fd"))']
         and all(any(line.startswith('(deny file-read*') and f'(subpath "{Path(z["exe"]).parents[1]}")' in line
                     for line in sb.splitlines()) for k,z in enumerate(slots) if k!=i),'cross tree')

def unit(p,test,i):
    import unit124
    rec,games=unit124.evidence(p,test,i)
    f=p/('dry' if test else 'native')
    d=f/KEYS[i]
    z=read(f/'freeze.json')
    verify_profile((d/'policy.sb').read_text(),z['slots'],i)
    rec0,offer=games[0]
    w=read(d/'watch.json')
    need(read(d/'observed.json')=={k:v for k,v in w.items() if k not in ('removedAt','deleted')},'independent watch')
    prep=read(d/'prepared.json')
    need(prep['start']<prep['ready']<=w['began'] and prep['slot']==rec['freeze'] and
         rec['ordinal']==i and rec0['binding']['ordinal']==i and rec0['episode']==offer['episode'] and
         rec0['stats']['draws']==0 and rec0['checks']==rec0['frames'] and
         rec0['frames']==rec0['verdict']['ticks']+1 and rec0['samples']==rec0['verdict']['ticks']//30+1 and
         rec0['frames']<=5401 and rec['nError']<=2e-12,'round')
    for sample in w['samples']:
        resources(sample)
        need(0<sample['rss']<=LIMITS['one'] and sample['rss']<=sample['combined']<=LIMITS['rss'],'memory bound')
    need(0<rec['peakRSS']<=LIMITS['one'] and w['started']<w['stageSend']<w['started']+177,'safety')
    rec.update(prepare=prep['ready']-prep['start'],staged=w['staged'],bootStart=w['started'],
               launchToReady=float(w['ready'][1])-w['started'],checked=key(rec0))
    return rec,rec0

def distinct(units):
    need(len(units)==4 and [r['ordinal'] for r in units]==list(range(4)) and
         len({r['pid'] for r in units})==len({r['handoff']['challenge'] for r in units})==
         len({r['checked'] for r in units})==len({r['episodes'][0]['game'] for r in units})==4,'reused identity')

def measure(items,begin,end):
    wall=end-begin
    frames=sum(x['episodes'][0]['tick'] for x in items)
    need(wall>0 and len(items)==2,'denominator')
    def overlap(start,stop):
        return max(0,min(stop(x) for x in items)-max(start(x) for x in items))
    return dict(start=begin,end=end,seconds=wall,accepted=len(items),frames=frames,
         gamesHour=3600*len(items)/wall,framesSecond=frames/wall,
         processOverlap=overlap(lambda r:r['bootStart'],lambda r:r['handoff']['wait']),
         engineOverlap=overlap(lambda r:r['interval']['binding'],lambda r:r['interval']['life_endpoint']),
         advanceOverlap=overlap(lambda r:r['interval']['stage'],lambda r:r['interval']['life_endpoint']))

def group(p,test):
    z=frozen(p,test)
    f=p/('dry' if test else 'native')
    window=read(f/'window.json')
    resources(window['before'])
    resources(window['after'])
    need(0<window['end']-window['begin']<900 and window['freeze']==key(z) and
         not (f/'STOP.jsonl').exists() and len(window['waves'])==3,'batch')
    units=[]
    timeline=[]
    for i,k in enumerate(KEYS):
        d=f/k
        r,record=unit(p,test,i)
        need(key(r)==pin(d/'receipt.json') and key(record)==pin(d/'round1.json'),'unit digest')
        a=read(d/'accepted.json')
        w=read(d/'watch.json')
        launched=read(d/'launch.json')
        need(launched['owner']==w['owner'] and launched['slot']==key(z['slots'][i]) and
             w['started']<=launched['at']<w['samples'][0]['at'] and
             w['reapedAt']<=w['dropped']<=w['removedAt'],'launch identity')
        for s in w['samples']:
            need(s['at']<=s['rssAt']<w['dropped'],'memory observation')
            timeline.append((s['rssAt'],i,s['rss'],s['combined']))
        timeline.append((w['dropped'],i,0,None))
        done=read(d/'finish.json')['end']
        need(a['receipt']==key(r) and done<=a['review']<=a['reread']<=a['end']<w['began']+600,'review')
        r.update(receipt=key(r),review=a['reread']-a['review'],reread=a['end']-a['reread'],
                 clean=done,accepted=a['end'],prepared=read(d/'prepared.json')['start'],
                 rssSample=max(s['combined'] for s in w['samples']),diskMin=min(s['disk'] for s in w['samples']))
        units.append(r)
    distinct(units)
    active={}
    for stamp,i,rss,expected in sorted(timeline):
        if rss:
            active[i]=rss
            need(sum(active.values())==expected and (len(active)==1 or set(active)=={2,3}),'aggregate RSS replay')
        else:del active[i]
    need(not active,'unreaped meter')
    last=window['begin']
    for wave,expected in zip(window['waves'],WAVES):
        need(wave['jobs']==expected and last<=wave['start']<wave['end']<=window['end'] and
             all(wave['start']<=units[i]['prepared']<units[i]['bootStart']<units[i]['handoff']['wait']<
                 units[i]['clean']<units[i]['accepted']<=wave['end'] for i in expected),'wave chronology')
        last=wave['end']
    a,b,c=window['waves']
    serial=measure(units[:2],a['start'],b['end'])
    parallel=measure(units[2:],c['start'],c['end'])
    need(serial['processOverlap']==0 and parallel['engineOverlap']>0,'engine overlap')
    for m,items in [(serial,units[:2]),(parallel,units[2:])]:
        m.update(peakSampleCombined=max(x['rssSample'] for x in items),
                 peakWaitUpper=(sum if m is parallel else max)(x['peakRSS'] for x in items))
        need(m['peakWaitUpper']<=LIMITS['rss'],'aggregate high water')
    cmpFrames=abs(parallel['frames']-serial['frames'])*20<=serial['frames']
    ratios={k:parallel[k]/serial[k] for k in ('gamesHour','framesSecond')}
    comparable=cmpFrames and parallel['advanceOverlap']>0
    build=read(p/'stageCost.json')['seconds']+read(p/'buildCost.json')['seconds']
    return dict(schema='throughput/124',status='FIXTURE' if test else 'PASS',freeze=key(z),permit=z['permit'],plan=z['plan'],
                serial=serial,parallel=parallel,comparable=comparable,ratios=ratios if comparable else None,
                recommendFurtherTest=not test and comparable and min(ratios.values())>=1.20,
                processes=units,buildSeconds=build,window=window['end']-window['begin'],
                coldWithBuild=window['end']-window['begin']+build,starts=0 if test else 4,boots=4,
                retries=0,prelaunch=0,reuseApproved=False,trainable=False,authorized=False,updates=0,draws=0)

def cancellation(p):
    f=p/'dry/negative'
    victims=[]
    for name in KEYS[2:]:
        d=f/name
        w=read(d/'watch.json')
        finish=read(d/'finish.json')
        need(w['pid']==w['waitPid']==finish['pid'] and w['gone'] and w['after']['code']==finish['absent']['code']==1 and
             w['deleted'] and finish['deleted'] and w['exit']!=0 and w['fault'] and
             finish['baseline']==read(p/'build.json')['base'] and not (d/'accepted.json').exists(),'failed peer recovery')
        victims.append(dict(pid=w['pid'],fault=w['fault'],exit=w['exit'],start=w['started'],end=w['started']+w['elapsed']))
    need('unknown process' in victims[0]['fault'] and 'peer cancellation' in victims[1]['fault'] and
         victims[0]['pid']!=victims[1]['pid'] and max(x['start'] for x in victims)<min(x['end'] for x in victims),'cancel')
    return dict(fixture=True,inject='wrong parent P1',cancelled=True,reaped=victims)

if __name__=='__main__':
    sys.addaudithook(guard)
    p=HERE.parent
    need(sys.argv[1] in ('dry','native'),'mode')
    test=sys.argv[1]=='dry'
    if len(sys.argv)==3:
        i=KEYS.index(sys.argv[2])
        result,record=unit(p,test,i)
        need(pin(p/sys.argv[1]/KEYS[i]/'round1.json')==key(record),'sealed unit')
    else:
        need(len(sys.argv)==2,'arguments')
        result=group(p,test)
        if test:need(key(cancellation(p))==pin(p/'dry/cancel.json'),'negative')
        if (p/sys.argv[1]/'signed.json').is_file():
            signed=read(p/sys.argv[1]/'signed.json')
            window=read(p/sys.argv[1]/'window.json')
            need(signed['hash']==key(result) and signed['claim']==pin(p/sys.argv[1]/'spent.json')
                 and window['end']<=signed['end']<=window['begin']+signed['elapsed']<window['begin']+900,'sealed end')
    sys.stdout.buffer.write(encode(result))
