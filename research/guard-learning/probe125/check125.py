"""Read-only unit and group signoff. Never import the launcher from this verifier."""
import sys,math
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from spec125 import *
from journal import rows,guard
import meter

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
         all('history/'+k in z['files'] for k in ('plan124.json','receipt124.json','freeze124.json')) and
         not any(x in b['registered'] for x in ['Flow.cs','WorldTypes.cs','FlowTrust.cs']),'preseal')
    if not test:
        c=read(p/'precheck.json')
        need(c['passed'] and c['cases']<=48 and c['children']<=12 and
             c['dry']==pin(p/'dry/receipt.json') and c['fault']==pin(p/'dry/cancel.json') and z['permit']==PERMIT,'preflight')
    need(read(p/'recipe.json')['compiler']==read(p/'history/freeze124.json')['files']['source/build124.py']
        and all(pin(p/'source'/k)==v for k,v in read(p/'recipe.json')['inputs'].items()),'build identity')
    before=meter.audit(f/'before',f.name,o['jobs'])
    need(len(before)==1 and before[0]['site']=='preseal' and not before[0]['hit'],'preseal guard')
    need(len(z['slots'])==2,'slots')
    for i,slot in enumerate(z['slots']):
        x='Flow' if test else 'Probe'
        need(slot['ordinal']==i and slot['job']==key(o['jobs'][i]) and slot['deployment']==key([jobs[i]])
             and slot['entry']==(b['bcl']['Flow.dll'] if test else b['entry']) and slot['base']==z['base']
             and Path(slot['exe']).parts[-3:]==(KEYS[i],'game',x),'slot')
    need(len({s['sandbox'] for s in z['slots']})==2 and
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


def logs(f,mode,jobs):
    result=meter.audit(f,mode,jobs)
    for i,k in enumerate(KEYS):
        if (f/k/'watch.json').exists():
            w=read(f/k/'watch.json')
            meter.confirm(result,w,i)
            for row in result:
                if row['ordinal']==i and row['pid'] is not None:need(row['pid']==w['pid'],'resource pid')
    return result

def launch(f,z,trace):
    import verify115 as v
    stamps=[]
    for i,k in enumerate(KEYS):
        d=f/k
        born,attempt,w=[read(d/(a+'.json')) for a in ('created','launch','watch')]
        need(born==dict(pid=w['pid'],owner=w['owner'],at=born['at'],nonce=w['nonce'],job=read(d/'intent.json')['job']['episode'])
             and attempt['slot']==key(z['slots'][i]) and attempt['owner']==w['owner']
             and w['started']<=attempt['at']<=born['at']<w['samples'][0]['at'],'launch clock')
        stamps.append(born)
    a,b=stamps
    need(a['owner']==b['owner'] and a['pid']!=b['pid'] and a['nonce']!=b['nonce'] and
         max(read(f/k/'prepared.json')['ready'] for k in KEYS)<a['at'],'two prepared')
    proof=read(f/'P2/peer.json')
    s=proof['sample']
    first=read(f/'P1/watch.json')
    v.live(s,first,z['slots'][0]['exe'])
    at=read(f/'P2/launch.json')['at']
    need(proof['first']==a['at'] and proof['slot']==key(z['slots'][0]) and proof['freeze']==key(z)
         and a['at']+4<=s['at']<=at<=b['at']<first['reapedAt'] and at-s['at']<.25,'peer proof')
    row,=[x for x in trace if x['site']=='peer.account']
    need(row['pid']==a['pid'] and row['one']==s['rss'] and row['basis']['0']['at']==s['at']
         and s['at']<=row['begin']<=row['at']<=at and not row['hit'],'peer pressure')
    return dict(created=stamps,delta=b['at']-a['at'],skew=b['at']-a['at']-4,peer=s['at'],peerProof=key(proof))

def stats(trace):
    disk=[x['raw']['disk'] for x in trace if x['raw']['disk'] is not None]
    samples=[x for x in trace if x['site'] in meter.SAMPLE]
    peaks=[x for x in trace if x['site']==meter.PEAK]
    return dict(count=len(trace),seconds=sum(x['at']-x['begin'] for x in trace),
         sites={s:sum(x['site']==s for x in trace) for s in sorted({x['site'] for x in trace})},
         minDisk=min(disk,default=None),samplePeak=max((x['combined'] or 0 for x in samples),default=None),
         peakUpper=peaks[-1]['combined'] if peaks else None,last=key(trace[-1]))

def group(p,test):
    z=frozen(p,test)
    mode='dry' if test else 'native'
    f=p/mode
    trace=logs(f,mode,check(p,test)[0]['jobs'])
    need(not any(x['hit'] or x['errors'] or x['injected'] for x in trace) and
         not (f/'STOP.jsonl').exists() and trace[0]['site']=='batch.before' and trace[-1]['site']=='batch.after','all guards')
    units=[]
    for i,k in enumerate(KEYS):
        d=f/k
        r,record=unit(p,test,i)
        a=read(d/'accepted.json')
        w=read(d/'watch.json')
        prep=read(d/'prepared.json')
        done=read(d/'finish.json')['end']
        need(key(r)==pin(d/'receipt.json')==a['receipt'] and key(record)==pin(d/'round1.json') and
             done<=a['review']<=a['reread']<=a['end']<w['began']+600,'unit digest')
        phases=[x['site'] for x in trace if x['ordinal']==i and x['site'] not in ('host.before_sample','host.account','peer.account')]
        need(phases==['private.start','private.ready','intent','host.before_open','dispatch','gate.decode','gate.send',
             'host.before_release','wait4.peak','sign.primary','sign.reread'],'guard sites')
        r.update(receipt=key(r),review=a['reread']-a['review'],reread=a['end']-a['reread'],clean=done,
                 accepted=a['end'],prepared=prep['start'],duration=a['end']-prep['start'])
        units.append(r)
    start=min(x['prepared'] for x in units)
    end=max(x['accepted'] for x in units)
    times=read(f/'window.json')
    boot=launch(f,z,trace)
    a,b=units
    need(boot['created'][1]['at']<a['handoff']['released'] and
         times['begin']<=trace[0]['begin']<start<end<=trace[-1]['at']<=times['end']<times['begin']+900
         and times['freeze']==key(z),'window')
    frames=sum(x['episodes'][0]['tick'] for x in units)
    overlap=max(0,min(x['interval']['life_endpoint'] for x in units)-max(x['interval']['stage'] for x in units))
    need(not test or overlap>0,'fixture overlap')
    return dict(schema='staggered-check/125',status=('FIXTURE' if test else 'PASS') if overlap>0 else 'NO_OVERLAP',
          technicalPass=not test and overlap>0,freeze=key(z),plan=z['plan'],permit=z['permit'],schedule=boot,
          meters=dict(stats(trace),withJournal=read(f/'ledger.json')['service']),units=units,accepted=2,starts=0 if test else 2,boots=2,prelaunch=0,retries=0,
          training=False,authorized=False,draws=0,updates=0,reuseApproved=False,advanceOverlap=overlap,
          frames=frames,seconds=end-start,gamesHour=7200/(end-start),framesSecond=frames/(end-start),
          buildSeconds=read(p/'stageCost.json')['seconds']+read(p/'buildCost.json')['seconds'],window=times['end']-times['begin'])

def negatives(p):
    import verify115 as v
    jobs=check(p,True)[0]['jobs']
    result={}
    for mode in ('early','pre','owner'):
        f=p/'dry'/mode
        trace=logs(f,mode,jobs)
        failure=rows(f/'STOP.jsonl')[0]
        need(failure['kind']=='first','first error')
        hit=[x for x in trace if x['hit']]
        victims=[]
        for i,k in enumerate(KEYS):
            d=f/k
            if i and mode!='pre':
                need(not any((d/x).exists() for x in ('created.json','watch.json','launch.json')),'P2 must not run')
                continue
            w=read(d/'watch.json')
            end=read(d/'finish.json')
            need(w['pid']==w['waitPid']==end['pid'] and w['gone'] and w['deleted'] and w['exit']!=0 and
                 w['after']['code']==end['absent']['code']==1 and end['deleted'] and end['baseline']==read(p/'build.json')['base']
                 and not (d/'accepted.json').exists(),'negative cleanup')
            victims.append(dict(pid=w['pid'],exit=w['exit'],fault=w['fault']))
        if mode=='owner':
            w=read(f/'P1/watch.json')
            sample=read(f/'P2/peer.json')['sample']
            need(not hit and failure['data']['reason']=='last live identity' and sample['parent']!=w['owner']
                 and 'peer cancellation' in w['fault'],'owner cancellation')
        else:
            row,=hit
            w=read(f/'P1/watch.json')
            need(row['site']=='host.before_sample' and row['hit']==['pressure'] and row['injected']==dict(field='pressure',actual=1)
                 and row['number']==len(w['samples'])+1 and row['pid']==w['pid'] and
                 row['at']<=failure['data']['at'] and failure['data']['reason'] in w['fault'] and
                 'host.before_sample pressure' in w['fault'],'before-sample rejection')
            if mode=='pre':
                need('peer cancellation' in victims[1]['fault'] and
                     read(f/'P2/created.json')['at']<row['begin'],'concurrent cancel')
        result[mode]=dict(first=failure['data'],victims=victims,ledger=pin(f/'ledger.json'))
    return result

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
        if test:need(key(negatives(p))==pin(p/'dry/cancel.json'),'dry failures')
        path=p/sys.argv[1]/'signed.json'
        if path.exists():
            sign=read(path)
            need(sign['hash']==key(result) and sign['claim']==pin(path.parent/'spent.json') and
                 sign['elapsed']<900,'final seal')
    sys.stdout.buffer.write(encode(result))
