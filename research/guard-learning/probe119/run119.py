"""Isolated, fail-closed adapter for the sealed 116 batch functions and R115 monitor."""
import sys,os,subprocess,traceback,shutil,hashlib
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from release119 import *
import package119
HERE=Path(__file__).resolve().parent

def gate(t):
    p=t/'evidence'
    import plan116,verify115 as v
    identity(p,False)
    for k,d in PACKS.items():
        need(sha(Path.home()/'Library/Application Support/Deep-Diving-Armory/ResearchArchives'/(k+'.zip'))==d,'archive '+k)
    pre=read(p/'precheck.json')
    need(pre['verified'] and pre['entry']==sha(t/'tree/Probe.dll') and pre['fixtureAssembly']==sha(t/'bin/Flow.dll')
         and pre['groups']==40 and pre['children']==6 and len(pre['negative'])==29 and pre['native']==0 and
         pre['binaries']==hashes(t/'bin') and pre['host']==sha(t/'tree/Probe'),'preflight')
    for k,h in pre['source'].items():need(sha(p/k)==h,k)
    for k in FILES:need(sha(HERE/k)==sha(p/'source'/k),k)
    need(sha(p/'source/audit.py')==sha(p/'source/verify115.py') and
         sha(p/'source/monitor115.py')==sha(HERE.parent/'probe115/monitor115.py'),'reader identity')
    for k,h in zip(('testflow','testzero'),pre['receipts']):
        f=p/k
        need(sha(f/'receipt.json')==h and read(f/'receipt.json')['status']=='FIXTURE_ONLY','fixture receipt')
        raw=subprocess.check_output([sys.executable,'-I','-B','source/reload119.py','fixture','local'],cwd=f,timeout=20)
        need(raw==(f/'receipt.json').read_bytes(),'fresh fixture reload')
    need(pre['faults']==[v.failed(p/'faults'/k,k) for k in ('early','pipe','withhold','hang')],'recovery')
    need(not any((p/name).exists() for name in ('27255','STOP','script.json','receipt.json','episode.json','bindings.json')),'not fresh')
    return p

def runner(t):
    p=t/'evidence'
    sys.path.insert(0,str(p/'source'))
    import plan116
    plan116.bind(p,False)
    import verify115 as v,monitor115 as mon
    sys.path.insert(0,str(HERE.parent/'probe111'))
    import build as base,launch
    env=dict(__name__='batch119')
    batch=p/'probe112/batch.py'
    need(sha(batch)==read(p/'build119.json')['inputs']['probe112/batch.py'],'scheduler')
    exec(compile(batch.read_text(),'probe112/batch.py','exec'),env)
    env.update(base=base,check=launch.check,mirror=launch.mirror,read=read,sha=sha,put=put,hashes=hashes,need=need,
        inspector=mon.inspector,supervise=mon.supervise,append=mon.append,now=mon.now,audit=v,gate=gate,package=package119)
    return env

def execute(t,args):
    p=t/'evidence'
    env=runner(t)
    lock=t/'one'
    if args==['check']:
        gate(t)
        print('checked only',PIN)
        return
    if args==['seal']:
        need(not (t.parent/('dda-p119-spent-'+PIN)).exists(),'spent plan')
        lock.mkdir()
        env['seal'](t)
        return
    need(len(args)==2 and args[0]=='formal' and sha(p/'freeze.json')==args[1] and not (lock/'spent').exists(),'sealed once')
    need(lock.is_dir() and not lock.is_symlink(),'missing seal')
    marker=claim(t.parent,PIN,args[1])
    shutil.copyfile(marker,lock/'spent')
    put(p/'spent.json',dict(plan=PIN,freeze=args[1],marker=sha(marker),attempts=1,retries=0))
    try:
        env['formal'](t,args[1])
    except BaseException:
        if not (p/'STOP').exists():env['save_error'](p,'before capture')
        raise

if __name__=='__main__':
    need(sys.flags.isolated and sys.dont_write_bytecode and __debug__,'-I -B')
    external(sys.argv[2])
    execute(root(sys.argv[1]),sys.argv[3:])
