"""Exercise R115's actual monitor and private admission without an engine."""
import sys,os,shutil,hashlib,copy,traceback,subprocess
from pathlib import Path
from types import FunctionType,SimpleNamespace
sys.path.insert(0,str(Path(__file__).resolve().parent))
from release117 import *
import package117

HERE=Path(__file__).resolve().parent

def once(s,a,b):
    need(s.count(a)==1,'source anchor '+a)
    return s.replace(a,b)

def cases(t,p):
    import plan116 as plan
    import port116
    import verify115 as v,monitor115 as mon
    sys.path.insert(0,str(HERE.parent/'probe111'))
    import build as base
    # Only the old synthetic tape and the old safety tests. Supply this release's immutable scope.
    text=(t/A/'probe112/fixture.py').read_text()
    need((t/A/'probe112/fixture.py').read_bytes()==(p/'probe112/fixture.py').read_bytes(),'fixture source')
    text=text[text.index('EXE='):text.index('def simulate(')]+text[text.index('def runtime('):text.index('def make(')]
    text=once(text,'if t in range(1,20,2):','if t in (1,3,5,19):')
    text=once(text,'n=t//2','n=3 if t==19 else t//2')
    text=once(text,"==10,'fixture coverage'","==4,'fixture coverage'")
    module=SimpleNamespace(Path=Path,hashlib=hashlib,audit=v,read=read,need=need,TEST=TEST)
    exec(compile(text,'112-fixture','exec'),vars(module))
    s=(t/A/'source/tests115.py').read_text()
    need((HERE.parent/'probe115/tests115.py').read_text()==s,'monitor tests')
    s=s[s.index('MODES='):s.index('def run(t):')]
    s=once(s,'sample\',160+len(guesses)',"sample',plan.B.cursor+len(guesses)")
    s=once(s,"    job=dict(read(p/'jobs.json')[0],episode=TEST)\n    put(p/'jobs.json',[job])","""    for name in ('parent.json','plan.json'):(p/name).unlink()
    port116.stage(t/'fixture-request',p,FPIN,fixture=True)
    job,=read(p/'jobs.json')""")
    s=once(s,"'original.json','state.json','jobs.json'","'original.json','state.json','jobs.json','parent.json','plan.json'")
    s=once(s,'cursor=160,sandbox=', 'cursor=plan.B.cursor,behaviorPlan=plan.B.pin,behaviorStep=plan.B.step,sandbox=')
    s=once(s,'profile=sha(sb),','profile=sha(sb),behaviorPlan=plan.B.pin,')
    s=once(s,'(10 if mode==','(4 if mode==')
    env=dict(globals(),base=base,v=v,mon=mon,fixture=module,plan=plan,port116=port116,head=plan.head)
    exec(compile(s,'115-cases','exec'),env)
    return env

def adversarial(t,p,plan):
    reasons={}
    def deny(k,fn):
        try:fn()
        except ValueError as e:reasons[k]=str(e)
        else:raise ValueError('accepted '+k)
    deny('wrong approval',lambda:plan.inspect(p,'native',FPIN))
    scratch=t/('reject' if not (t/'reject').exists() else 'reject-recheck')
    scratch.mkdir()
    for name in pins(p,False):shutil.copyfile(p/(name+'.json'),scratch/(name+'.json'))
    cp=read(p/'state.json')
    for key,obj in [('wrong cursor',dict(cp,cursor=203)),('wrong version',dict(cp,schema='six-checkpoint/0'))]:
        put(scratch/'state.json',obj)
        deny(key,lambda:plan.inspect(scratch,'native',PIN))
    shutil.copyfile(p/'state.json',scratch/'state.json')
    shutil.copyfile(p/'parent.json',scratch/'policy.json')
    deny('swapped policy',lambda:plan.inspect(scratch,'native',PIN))
    # The real fixture release has the same cursor, but even a rewritten synthetic
    # state with a newly computed matching self-hash cannot become a native child.
    tmp=t/E/'clock'
    need(read(tmp/'state.json')['cursor']==204 and sha(tmp/'policy.json')==plan.SYNTHETIC,'synthetic reference')
    for name in ('state.json','policy.json'):shutil.copyfile(tmp/name,scratch/name)
    altered=plan.plan('native','native-reviewed',read(p/'jobs.json'),read(scratch/'state.json'))
    put(scratch/'plan.json',altered)
    deny('synthetic masquerade',lambda:plan.inspect(scratch,'native',plan.digest(altered)))
    need(reasons['synthetic masquerade']=='fixture exclusion' and len(reasons)==5,'negative scope')
    return reasons

def run(t,archive_only):
    p=t/'evidence'
    need(not any((p/k).exists() for k in ('freeze.json','27255','precheck.json')),'test phase')
    sys.path.insert(0,str(p/'source'))
    import plan116 as plan
    plan.bind(t/'fixture-request',True)
    import verify115 as v
    for k in FILES:shutil.copyfile(HERE/k,p/'source'/k)
    if archive_only:
        need((t/'first-precheck.txt').read_text().endswith('ValueError: sandbox transfer small/1/isolation.sb\n'),'known packaging error')
        shutil.copyfile(t/'first-precheck.txt',p/'first-precheck.txt')
        put(p/'development.json',dict(first='archived small/1/isolation.sb has no home substitution',
             resolution='pinned original bytes for legacy small profiles, dual digests for all profiles',
             preserved=sha(t/'testflow.scrub.zip'),fixtureFreeze={k:sha(t/('case-'+k)/'freeze.json') for k in ('testflow','testzero')}))
    source=hashes(p)
    env=cases(t,p)
    negative=adversarial(t,p,plan)
    outcomes=[]
    modes=env['MODES']
    for k in modes:
        if archive_only:
            f=t/('case-'+k)
            if k in modes[:2]:
                need(v.accept(f,True)['status']=='FIXTURE_ONLY','saved fixture')
                outcomes.append(sha(f/'receipt.json'))
            else:outcomes.append(v.failed(f/'fixture',k))
            continue
        with (t/'children.jsonl').open('a') as ledger:ledger.write(json.dumps(k)+'\n')
        need(len((t/'children.jsonl').read_text().splitlines())<=12,'child cap')
        outcomes.append(env['process'](t,k))
    altered=env['mutate'](t/'case-testflow')
    need(len(altered)==22,'all handoff negatives')
    negative.update(altered)
    packages=[]
    for k in modes[:2]:
        f=t/('case-'+k)
        output=t/('final-'+k+'.zip')
        package117.pack(f,output,fixture=True)
        elapsed=package117.check(output,t/('detached-'+k),fixture=True)
        packages.append(dict(zip=sha(output),seconds=elapsed,transfer=read(t/('detached-'+k)/output.stem/'transport.json')))
        shutil.copytree(f,p/k)
    for k in modes[2:]:shutil.copytree(t/('case-'+k)/'fixture',p/'faults'/k)
    report=dict(source=source,entry=sha(t/'tree/Probe.dll'),host=sha(t/'tree/Probe'),binaries=hashes(t/'bin'),
        fixtureAssembly=sha(t/'bin/Flow.dll'),verified=True,receipts=outcomes[:2],faults=outcomes[2:],negative=negative,
        packages=packages,groups=4+1+len(negative)+4+2,children=len((t/'children.jsonl').read_text().splitlines()),
        priorSafety='112 preserved, 115 monitor re-exercised',native=0)
    need(report['groups']<=40 and report['children']<=10,'test cap')
    put(p/'precheck.json',report)
    print('preflight',report['groups'],report['children'],outcomes,flush=True)

if __name__=='__main__':
    need(sys.flags.isolated and sys.dont_write_bytecode and __debug__,'-I -B')
    t=root(sys.argv[1])
    need(sys.argv[2:] in ([],['archive-only']),'phase')
    try:run(t,len(sys.argv)==3)
    except BaseException:
        if not (t/'first-precheck.txt').exists():
            (t/'first-precheck.txt').write_text(traceback.format_exc().replace(str(Path.home()),'$HOME'))
        raise
