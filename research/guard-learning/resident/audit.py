"""Offline verdict. No launcher, child process or approval provider."""
import sys
from pathlib import Path
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from contract import *
from journal import rows
import evidence,macos_pressure,verify115,watch


def worker(p,d):
    m=read(p/'manifest.json')
    w=read(p/'observed.json')
    z=read(p/'freeze.json')
    r=evidence.outcome(p,read(d/'build.json'),False,macos_pressure.PressureGuard())
    need(r==read(p/'result.json') and r['status']=='PASS' and not r['authorized'] and
         r['exit']==r['updates']==0 and r['deleted'] and m['pid']==w['waitPid'],'result')
    spawn,*checks,wait,gone=rows(p/'boundary.jsonl')
    pid=w['pid']
    need(spawn==dict(kind='spawn',data=dict(pid=pid,started=w['started'],exe=z['exe'])) and
         wait==dict(kind='wait',data=dict(pid=pid,exit=0,elapsed=w['elapsed'])) and
         gone==dict(kind='gone',data=dict(pid=pid,gone=True)) and len(checks)==len(w['samples']),'wait4')
    for sample,s in zip(checks,w['samples']):
        need(sample['kind']=='sample' and dict(sample['data'],kind='live')==s,'accounting')
        watch.live(s,pid,w['owner'],z['exe'],w['birth'])
    for i,decision in enumerate(r['decisions']):
        saved=read(p/f'prefix{i}.json')
        q=read(p/f'gate{i}.ready')
        need(saved['beforeAck'] and saved['offer']==decision['offer'] and saved['freeze']==key(z)
             and saved['pid']==pid and q['events']==saved['events'] and q['runtime']==saved['runtime']
             and not decision['retained'] and not decision['guard']['fault'],'prefix integrity')
    return dict(status='PASS',pid=pid,jobs=len(r['decisions']),frames=sum(s['frames'] for s in r['stages']),
                stage=r['stages'],cold=r['cold'],prepare=r['preparation'],recover=r['recovery'],
                heaps=[x['guard']['heap'] for x in r['decisions']],
                rss=[x['guard']['rss'] for x in r['decisions']],
                cpu={k:w[k] for k in ('userCPU','systemCPU','pageIns') if k in w},peak=r['resources']['peak'],wall=r['wall'],claims=key(r),
                counts=[x['stats'] for x in r['decisions']],intervals=[x['interval'] for x in r['decisions']])


if __name__=='__main__':
    from journal import guard
    sys.addaudithook(guard)
    t=HERE.parent.parent
    if len(read(t/'pending/request.json')['table'])>1:
        from wavecheck import replay
        result=replay(t)
    else:
        label,=read(t/'pending/request.json')['table']
        result=worker(t/'output'/label,t/'pending')
    sys.stdout.buffer.write(encode(result))
