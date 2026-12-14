"""Offline receipt. Must run with -I -B from the standalone evidence root."""
from pathlib import Path
import json,os,sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from proof import fixtures,load,replay,need,sha,read,lines,MODEL,STATE


def guard(name,args):
    if name.startswith(('socket.','subprocess.','ctypes.','os.exec','os.spawn','os.posix_spawn')) or name in (
         'os.system','os.kill','os.fork','os.mkdir','os.remove','os.rename','os.rmdir','os.chmod','os.truncate'
         ) or name=='open' and args[2] & (os.O_CREAT|os.O_TRUNC|os.O_APPEND|3):
        raise RuntimeError('offline only')


def preflight(p):
    report=read(p/'fixture-report.json')
    need(fixtures(p)==report['rows'] and len(report['negative'])==16 and 0.03<=report['syntheticReapDeadline']<0.05,
         'adapter coverage')
    small=p/'small'
    results=[]
    count=len(list(small.iterdir()))
    need(4<=count<=6,'fixture budget')
    for n in range(1,count+1):
        d=small/str(n)
        w=read(d/'watch.json')
        need(w['deleted'] and w['pid']==w['waitPid'] and w['gone'] and w['after']['code']==1 and
             w['reapedAt']<w['started']+w['limit'] and w['maxRSSBytes']>0,'process recovery')
        results.append([w['mode'],w['exit'],w['fault']])
    need(results[-4:]==[['zombie',0,''],
        ['denied',125,'RuntimeError: fixture first error'],['cutoff',124,''],['normal',0,'']],'bounded fixtures')
    edge=lines(small/str(count-3)/'edge.jsonl')[0]['data']
    need(edge['code']==2 and edge['state']==5 and edge['pid']==read(small/str(count-3)/'watch.json')['waitPid'],'zombie')
    need([x['data']['detail'] for x in lines(small/str(count-2)/'errors.jsonl')]==
         ['RuntimeError: fixture first error','PermissionError: injected denial'],'first fault')
    return results


def watch(w,exe):
    need(w['gone'] and w['after']['code']==1 and w['pid']==w['waitPid'] and w['exit']==0 and
         not w['fault'] and not w.get('storageFault') and w['elapsed']<=w['limit'] and
         w['maxRSSBytes']>0 and w['started']+w['elapsed']<=w['reapedAt']+1e-6,'release')
    fields=w['ready']
    need(int(fields[0])==w['pid'] and w['started']<=float(fields[1])<w['cold'] and
         abs(float(fields[2])-w['cold'])<1e-6 and abs(float(fields[3])-w['hard'])<1e-6 and
         0<w['staged']<180 and w['started']+w['staged']<w['cold']<=w['started']+180 and
         w['hard']<w['began']+600,'deadlines')
    last=w['started']
    active=False
    for i,s in enumerate(w['samples']):
        need(s['pid']==w['pid'] and s['parent']==w['owner'] and s['birth']==w['birth']>0 and
             last<s['at']<=w['reapedAt'] and not s['ip'] and not s['children'],'owned sample')
        last=s['at']
        if s['kind']=='reaped':
            need(i+1==len(w['samples']) and s['code']==2 and s['state']==5,'exit boundary')
        else:
            need(s['kind']=='live' and s['code']==0 and s['state'] in (2,3) and
                 s['exe'] in (exe,'/usr/bin/sandbox-exec') and s['fds']>0,'live process')
            active |= s['exe']==exe
    need(active,'no owned Probe')


def verify(p):
    frozen=read(p/'freeze.json')
    for name,h in frozen['files'].items():
        need(sha(p/name)==h,name)
    preflight(p)
    need(frozen['entry']==read(p/'engine.json')['Probe.dll'] and frozen['model']==MODEL and
         frozen['state']==STATE and frozen['cursor']==160 and frozen['seed']==27255,'freeze')
    d=p/'27255'
    need(not (p/'STOP').exists() and not (d/'errors.jsonl').exists(),'prior failure')
    intent=read(d/'intent.json')
    w=read(d/'watch.json')
    finish=read(p/'finish.json')
    need(sha(d/'policy.sb')==frozen['sandbox'] and intent['exe']==frozen['exe'] and
         intent['entry']==frozen['entry'] and intent['freeze']==sha(p/'freeze.json') and
         finish['pid']==w['pid'] and finish['absent']['code']==1 and finish['deleted'] and
         w['removedAt']<=finish['end']<=w['began']+600 and
         finish['baseline']==read(p/'source.json')['base']==frozen['base'],'cleanup')
    guardlog=lines(d/'guard.jsonl')
    need(guardlog==[dict(kind='ready',data=w['ready']),dict(kind='staged',data=w['staged']),
         dict(kind='tail',data=dict(pid=w['pid'],wait=w['pid'],gone=True,fault=''))],'guard receipt')
    result=replay(p,d,watch)
    complete=result['states']['quality']=='complete' and result['states']['terminal']
    return dict(status='PASS' if complete and result['controlled'] else 'PARTIAL',isolation=True,
                control=result['controlled'],completeJudge=complete,game=result,elapsed=finish['end']-w['began'],
                maxRSS=w['maxRSSBytes'],model=MODEL,freeze=sha(p/'freeze.json'),updates=0,trainingEligible=False)


if __name__=='__main__':
    need(sys.flags.isolated and sys.dont_write_bytecode and __debug__,'python3 -I -B')
    sys.addaudithook(guard)
    p=Path.cwd()
    obj=preflight(p) if sys.argv[1:]==['fixtures'] else verify(p)
    print(json.dumps(obj,sort_keys=True,allow_nan=False))
