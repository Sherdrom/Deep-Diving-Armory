"""Build the sealed offline suite from authenticated source, never a launch path for a game."""
import os,sys,json,shutil,subprocess,traceback,hashlib
from pathlib import Path
from types import SimpleNamespace
from build116 import root,sha,put,read,hashes,FILES,CASES,HERE,A,base,inputs,need,generate
from plan116 import encode,head
from review116 import summary
FILES=FILES+["port116.py"]

def script(t,p,game,exe):
    s=(t/A/'probe112/fixture.py').read_text()
    s=s[s.index('IDS='):s.index('def simulate(')]+s[s.index('def runtime('):s.index('def make(')]
    need(s.count("==10,'fixture coverage'")==1,'tape version')
    s=s.replace("==10,'fixture coverage'","==4,'fixture coverage'")
    ns=dict(Path=Path,EXE=str(exe),TEST=game,read=read,need=need,hashlib=hashlib,audit=SimpleNamespace(encode=encode))
    exec(compile(s,'112-synthetic-script','exec'),ns)
    obj=ns['script'](p,read(p/'jobs.json')[0])
    frames=[]
    answers=[]
    for f in obj['frames']:
        k,d=f['kind'],f['data']
        if k=='endpoint':continue
        if k=='content':
            for row in d['mods']:row['path']=str(exe.parent/Path(row['path']).relative_to('/fixture-only-112/game'))
        if k=='request':
            if f['tick'] not in (1,3,5,19):continue
            c=d['context']
            if f['tick']==19:c.update(seq=2,call=2)
            for i,x in enumerate(d['packet']['rows']):x['values'][0]=[.1,.3,.5][i]
            values=[r['values'] for r in d['packet']['rows']]
            _,prob,best,_=head.forward(read(p/'policy.json'),values,[True]*len(values))
            counter=read(p/'plan.json')['cursor']+len(answers)
            idx,_=head.pick(prob,best,head.unit('sample',counter))
            answers.append(dict(kind='neural',data=dict(target=c['legal'][idx] if idx>=0 else 0)))
        if k in ('motion','sample'):f['data']={}
        frames.append(f)
    obj['frames']=frames
    put(p/'script.json',obj)
    raw=ns['runtime'](p,answers)
    cache=[dict(episode=game,frame=21,channel=kind,data=dict(seat='h1',call=3,**more)) for kind,more in
           [('enter',dict(origin=71)),('return',dict(target=answers[-1]['data']['target']))]]
    raw[-3:-3]=cache
    for i,x in enumerate(raw,1):x['ordinal']=i
    dst=p/'stimulus'
    dst.mkdir()
    need(all(x['data']['wire'] in (p/'script.json').read_text() for x in raw if x['channel']=='route_inputs'),'wire bytes')
    ns['journal'](dst/'runtime.jsonl',raw)
    for k in 'starts route_inputs ranks actions switches closure senses positions'.split():
        ns['journal'](dst/(k+'.jsonl'),[x['data'] for x in raw if x['channel']==k])

def seal(t):
    integration=read(t/'integration.json')
    need(hashes(t/'evidence')==integration['template'] and hashes(t/'bin')==integration['bin'] and
         hashes(t/'bcl')==integration['bcl'],'build integrity')
    for k,h in integration['sources'].items():
        if k!='adapt116.py':need(h==sha(HERE/k),k)
    top=t/'report'
    top.mkdir()
    (top/'source').mkdir()
    for k in FILES:shutil.copyfile(HERE/k,top/'source'/k)
    shutil.copyfile(t/'integration.json',top/'integration.json')
    shutil.copyfile(t/'bcl/host.c',top/'source/fixture_host.c')
    changes={}
    cases={}
    for tag in CASES:
        p=top/tag
        shutil.copytree(t/'evidence',p)
        # Re-emit the portable readers. Prohibit any change to compiled input bytes.
        temp=t/('generate-'+tag)
        temp.mkdir()
        for name in ('probe111','probe112','probe114'):(temp/name).mkdir()
        generate(temp,t/A)
        delta=[k for k,h in hashes(temp).items() if integration['template'].get(k)!=h]
        need(set(delta)<={'probe112/audit.py','probe112/batch.py','probe114/reader114.py','source/verify115.py','source/audit.py'},'compiled input drift')
        for k in delta:
            changes[k]=dict(before=sha(p/k),after=sha(temp/k))
            shutil.copyfile(temp/k,p/k)
        # Precompute a sealed data bundle separately. The controller will stage it via port116.
        src=top/'inputs'/tag
        src.mkdir(parents=True)
        shutil.copyfile(p/'jobs.json',src/'jobs.json')
        r=inputs(t,src,tag)
        for k in src.iterdir():shutil.copyfile(k,p/k.name)
        shutil.copyfile(HERE/'port116.py',p/'source/port116.py')
        w=t/('work-'+tag)
        exe=w/'game/Flow116'
        sb=base.sandbox(w).replace(str(w/'game/Probe'),str(exe))
        (p/'sandbox.sb').write_text(sb)
        files=read(p/'engine.json')
        files.update({'Probe':sha(t/'bin/Flow116'),'Probe.dll':sha(t/'bin/Flow116.dll')})
        put(p/'engine.json',files)
        script(t,p,r['episode'],exe)
        put(p/'freeze.json',dict(fixture=True,files=hashes(p),exe=str(exe),entry=files['Probe.dll'],model=r['model'],
            state=r['state'],seed=27255,cursor=r['cursor'],behaviorPlan=sha(p/'plan.json'),behaviorStep=r['step'],
            sandbox=sha(p/'sandbox.sb'),base=read(p/'source.json')['base']))
        cases[tag]=hashes(p)
    shutil.copyfile(t/'before-reader-fix.py' if (t/'before-reader-fix.py').exists() else HERE/'adapt116.py',top/'source/adapt116_compiled.py')
    need(sha(top/'source/adapt116_compiled.py')==integration['sources']['adapt116.py'],'generator at compile')
    put(top/'development.json',dict(first='Static export initially omitted compare_file. Restored before sealing. C# and native inputs unchanged.',
                                    changed=changes,reader='Added plan and candidate identity checks. Unbound legacy scheduler disabled.',compiled=1,executionsBeforeSeal=0))
    put(top/'baseline.json',dict(archive=integration['packs'][A],freeze=sha(t/A/'freeze.json'),
        receipt=sha(t/A/'receipt.json'),bindings=sha(t/A/'bindings.json'),episode='p115-27255-01',
        reward=-1,start=160,consumed=44,valid=43,delivered=42,nextCursor=204,usedForTraining=False))
    fixed={k:h for k,h in hashes(top).items() if k.split('/')[0] not in CASES}
    put(top/'freeze.json',dict(cases=cases,fixed=fixed,observer=sha(t/'bin/observe.dylib'),bcl=hashes(t/'bcl'),
                              budget=dict(states=3,examples=40,controls=4,children=4,detachedReaders=4,fullBuilds=1,training=0)))
    print(sha(top/'freeze.json'))

def run(t,pin):
    top=t/'report'
    spec=read(top/'freeze.json')
    need(not (t/'closed').exists() and sha(top/'freeze.json')==pin,'one batch')
    for k,h in spec['fixed'].items():need(sha(top/k)==h,k)
    for k in FILES:need(sha(HERE/k)==sha(top/'source'/k),k)
    (t/'closed').touch(exist_ok=False)
    try:
        for tag in CASES:
            cmd=[sys.executable,'-I','-B',str(top/'source/flow116.py'),str(t),tag]
            proc=subprocess.run(cmd,timeout=50,capture_output=True)
            if proc.returncode:raise RuntimeError(tag+' '+proc.stderr.decode())
            print(proc.stdout.decode(),end='',flush=True)
        put(top/'receipt.json',summary(top))
        print(sha(top/'receipt.json'))
    except BaseException:
        (top/'STOP.txt').write_text(traceback.format_exc().replace(str(Path.home()),'$HOME'))
        raise

if __name__=='__main__':
    t=root(sys.argv[1])
    need(sys.dont_write_bytecode and __debug__,'python3 -B')
    if sys.argv[2:]==['seal']:seal(t)
    elif len(sys.argv)==4 and sys.argv[2]=='offline':run(t,sys.argv[3])
    else:raise ValueError('phase')
