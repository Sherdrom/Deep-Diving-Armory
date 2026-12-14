"""Build a private derivative from pinned 125 sources. The old launchers are never run."""
import sys,time,json,shutil
from pathlib import Path
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT))
from spec127 import *
import adapt

def prior(t):
    a=t/'old/evidence'
    need(pin(ARCH/ARCHIVE)==HASH and pin(a/'receipt.json')==RECEIPT and
         pin(a/'native/freeze.json')==FREEZE,'125')
    need(all(pin(a/k)==h for k,h in read(a/'native/freeze.json')['files'].items()),'125 contents')
    need(pin(a/'native/resources.jsonl')==read(a/'receipt.json')['meters']['digest'],'125 rows')
    need(pin(ROOT.parent/'host_guard/macos_pressure.py')==GUARD and pin(ROOT/'permit.json')==PERMIT,'guard or grant')
    need(pin(ROOT.parent/'probe124/build124.py')==read(a/'history/freeze124.json')['files']['source/build124.py'],'compiler')
    plan_for(read(a/'native/plan.json'))
    return a

def prepare(t):
    a=prior(t)
    p=t/'evidence'
    s=p/'source'
    h=p/'history'
    s.mkdir(parents=True)
    h.mkdir()
    for name in ('engine','receipt120','jobs','reference','collection','freeze124'):
        shutil.copyfile(a/'history'/f'{name}.json',h/f'{name}.json')
    for x,y in [('receipt','receipt125'),('native/plan','plan125'),('native/freeze','freeze125')]:
        shutil.copyfile(a/(x+'.json'),h/(y+'.json'))
    write(h/'line541.json',json.loads((a/'native/resources.jsonl').read_bytes().splitlines()[540]))
    for name in SOURCES:
        b=(ROOT/name).read_bytes()
        need(b.rstrip()+b'\n'==b,'newline '+name)
        (s/name).write_bytes(b)
    shutil.copyfile(ROOT.parent/'host_guard/macos_pressure.py',s/'macos_pressure.py')
    for name in ('contract.py','route-v6.json','Binding.cs','Entry.cs','Resident.cs','Cleanup.cs','Life.cs',
                 'ChoiceBridge.cs','WorldTypes.cs','host.c','host115.c','observer.c','watch.py','life.py','journal.py',
                 'judge107.py','supervise.py','verify115.py','Flow.cs',*read(a/'build.json')['inherited']):
        shutil.copyfile(a/'source'/name,s/name)
    for src,dest,change in [('meter.py','meter.py',adapt.meter),('batch.py','batch.py',adapt.controller),
                            ('check125.py','check127.py',adapt.reader)]:
        text=change((a/'source'/src).read_text())
        if src=='batch.py':
            text=adapt.once(text,'from __main__ import prior,ROOT','from __main__ import prior,ROOT\nHERE=Path(__file__).resolve().parent')
        compile(text,dest,'exec')
        (s/dest).write_text(text.rstrip()+'\n')
    for name in ('unit124.py','decode.py'):
        text=(a/'source'/name).read_text().replace('spec125','spec127').replace('check125','check127')
        (s/name).write_text(text.replace('/125\'','/127\''))
    for test,label in [(False,'Native'),(True,'Flow')]:
        f=p/('dry' if test else 'native')
        f.mkdir()
        plan,grant,jobs=release(p,test)
        for name,v in zip(('plan','permit','jobs'),(plan,grant,jobs)):write(f/(name+'.json'),v)
        check(p,test)
        text='static class Trust\n{\n'
        for k,v in dict(Plan=key(plan),Permit=key(grant),Baseline=WEIGHTS,Jobs=key(jobs)).items():
            text+='    internal const string '+k+'="'+v+'";\n'
        for name,items in [('Job',plan['jobs']),('Deployed',jobs),('Single',[[x] for x in jobs])]:
            text+='    internal static readonly string[] '+name+'=['+','.join('"'+key(j)+'"' for j in items)+'];\n'
        text+='    internal static readonly string[] Games=['+','.join(json.dumps(x['episode']) for x in jobs)+'];\n'
        (s/(label+'Trust.cs')).write_text(text+'}\n')
    write(p/'recipe.json',dict(compiler=pin(ROOT.parent/'probe124/build124.py'),inputs=hashes(s),
          history=hashes(h),guard=GUARD,parent=HASH))
    print('source',key(hashes(s)),PLAN,PERMIT)

def check_stage(t):
    prior(t)
    p=t/'evidence'
    recipe=read(p/'recipe.json')
    need(hashes(p/'source')==recipe['inputs'] and hashes(p/'history')==recipe['history'] and
         all(pin(ROOT/k)==recipe['inputs'][k] for k in SOURCES),'source drift')
    check(p,False)
    check(p,True)
    r=read(p/'offline.json')
    need(r['passed'] and r['guard']==GUARD and r['groupCount']<=27 and r['cases']==r['groupCount']
         and r['code']==key(recipe['inputs']),'offline preflight')

def build(t):
    check_stage(t)
    sys.path.insert(0,str(ROOT.parent/'probe124'))
    import build124 as base
    # Reuse only preparation and compilation. No 124 jobs, old approvals or scheduler.
    base.prior=prior
    base.plan_for=plan_for
    base.managed=prior
    start=time.monotonic()
    base.stage_private(t)
    write(t/'evidence/stageCost.json',dict(seconds=time.monotonic()-start))
    start=time.monotonic()
    base.compile_all(t)
    write(t/'evidence/buildCost.json',dict(seconds=time.monotonic()-start))
    check_stage(t)

if __name__=='__main__':
    path,action=sys.argv[1:]
    t=root(path)
    if action=='prepare':
        prepare(t)
    elif action=='build':
        build(t)
    else:
        need(action in ('dry','native'),'action')
        check_stage(t)
        sys.path.insert(0,str(t/'evidence/source'))
        import batch
        need(Path(batch.__file__).resolve()==t/'evidence/source/batch.py','controller')
        batch.run(t,action=='dry')
