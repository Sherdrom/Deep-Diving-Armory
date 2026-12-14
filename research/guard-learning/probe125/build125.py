"""Use the immutable R124 compiler and source inputs, never its launcher or grants."""
import sys,time,shutil,json
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from spec125 import *
sys.path.insert(0,str(HERE.parent/'probe124'))
import build124 as base

def prior(t):
    a=t/'old/evidence'
    need(pin(ARCH/ARCHIVE)==HASH and pin(a/'receipt.json')==RECEIPT and pin(a/'native/freeze.json')==FREEZE,'124')
    need(all(pin(a/k)==v for k,v in read(a/'native/freeze.json')['files'].items()),'prior contents')
    for k in ('spec124.py','build124.py','derive.py'):
        need(pin(a/'source'/k)==pin(HERE.parent/'probe124'/k),'compiler source')
    plan=plan_for(read(a/'native/plan.json'))
    need(pin(HERE/'permit.json')==PERMIT and list(map(key,plan['jobs']))==read(HERE/'permit.json')['jobDigests'],'permit')
    return a

def stage_private(t):
    prior(t)
    base.stage_private(t)


def managed(t):
    a=prior(t)
    p=t/'evidence'
    s=p/'source'
    s.mkdir(exist_ok=True)
    h=p/'history'
    h.mkdir(exist_ok=True)
    for k in ('receipt120','collection','jobs','reference'):
        shutil.copyfile(a/'history'/f'{k}.json',h/f'{k}.json')
    for old,new in [('receipt','receipt124'),('native/plan','plan124'),('native/freeze','freeze124'),('engine','engine')]:
        shutil.copyfile(a/(old+'.json'),h/(new+'.json'))
    shutil.copyfile(HERE/'permit.json',s/'permit.json')
    for k in ('contract.py','route-v6.json','Binding.cs','Entry.cs','Resident.cs','Cleanup.cs','Life.cs',
              'ChoiceBridge.cs','WorldTypes.cs','host.c','host115.c','observer.c','watch.py','life.py','journal.py',
              'judge107.py',*read(a/'build.json')['inherited']):
        shutil.copyfile(a/'source'/k,s/k)
    def src(k):return (a/'source'/k).read_text()
    def put(k,v):(s/k).write_text(v.rstrip()+'\n')
    once=base.once
    put('decode.py',once(src('decode.py'),'from spec124','from spec125').replace('process-diagnostic/124','process-diagnostic/125'))
    put('unit124.py',src('unit124.py').replace('from spec124','from spec125').replace('from inspect124','from check125')
         .replace('process-receipt/124','process-receipt/125'))
    put('verify115.py',src('verify115.py'))
    put('Flow.cs',once(src('Flow.cs'),'Thread.Sleep(650)','Thread.Sleep(6800)'))
    monitor=src('supervise.py')
    monitor=once(monitor,'    control.check()\n    with','    control.check("host.before_open")\n    with')
    monitor=once(monitor,'        control.launch()\n        child=subprocess.Popen(cmd,','        child=control.create(cmd,')
    monitor=once(monitor,'        control.spawned(child.pid)','        control.spawned(child.pid,w)')
    monitor=once(monitor,"            control.check()\n            require(now()<hard","            control.check('host.before_sample')\n            require(now()<hard")
    monitor=once(monitor,"            control.check()\n            release=now()","            control.closing()\n            release=now()")
    monitor=once(monitor,'        control.measure(s)','        control.measure(s,w)')
    monitor=once(monitor,"        control.account(s)","        control.account(s,w)")
    monitor=once(monitor,"        record('wait',dict(pid=pid,exit=child.returncode,elapsed=w['elapsed']))",
                 """        record('wait',dict(pid=pid,exit=child.returncode,elapsed=w['elapsed']))
        control.peak(usage.ru_maxrss)""")
    put('supervise.py',monitor)
    for test,label in [(False,'Native'),(True,'Flow')]:
        f=p/('dry' if test else 'native')
        f.mkdir(exist_ok=True)
        plan,r,jobs=release(p,test)
        for name,v in zip(('plan','permit','jobs'),(plan,r,jobs)):(f/(name+'.json')).write_bytes(encode(v))
        check(p,test)
        constants=dict(Plan=key(plan),Permit=key(r),Baseline=WEIGHTS,Jobs=key(jobs))
        text='static class Trust\n{\n'
        for k,v in constants.items():text+='    internal const string '+k+'="'+v+'";\n'
        for name,items in [('Job',plan['jobs']),('Deployed',jobs),('Single',[[x] for x in jobs])]:
            text+='    internal static readonly string[] '+name+'=['+','.join('"'+key(j)+'"' for j in items)+'];\n'
        text+='    internal static readonly string[] Games=['+','.join(json.dumps(x['episode']) for x in jobs)+'];\n'
        put(label+'Trust.cs',text+'}\n')
    return a

def sources(t):
    p=t/'evidence'
    for k in FILES:
        b=(HERE/k).read_bytes()
        need(b.rstrip()+b'\n'==b,'newline '+k)
        (p/'source'/k).write_bytes(b)
    need(all(pin(p/'source'/k)==v for k,v in read(p/'build.json')['inherited'].items()),'inherited')

if __name__=='__main__':
    t=root(sys.argv[1])
    m,=sys.argv[2:]
    start=time.monotonic()
    if m=='stage':
        stage_private(t)
        write(t/'evidence/stageCost.json',dict(seconds=time.monotonic()-start))
    elif m=='build':
        base.managed=managed
        base.compile_all(t)
        (t/'evidence/buildCost.json').write_bytes(encode(dict(seconds=time.monotonic()-start)))
        write(t/'evidence/recipe.json',dict(compiler=pin(base.HERE/'build124.py'),
            inputs={k:pin(HERE/k) for k in ('build125.py','spec125.py','permit.json')}))
    elif m=='sources':sources(t)
    else:raise ValueError('mode')
