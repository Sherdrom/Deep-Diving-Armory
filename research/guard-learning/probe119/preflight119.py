"""Exercise R115's actual monitor and private admission without an engine."""
import sys,os,shutil,hashlib,copy,traceback,subprocess
from pathlib import Path
from types import FunctionType,SimpleNamespace
sys.path.insert(0,str(Path(__file__).resolve().parent))
from release119 import *
import package119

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
    s=once(s,"'original.json','state.json','jobs.json'","'original.json','state.json','jobs.json','parent.json','plan.json','authority.json','lineage.json'")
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
    scratch=t/'reject'
    shutil.copytree(t/'request',scratch)
    deny('unapproved draft',lambda:plan.gate(t/'draft',False))
    deny('fixture as native',lambda:plan.gate(t/'fixture-request',False))
    deny('native as fixture',lambda:plan.gate(t/'request',True))
    state=read(p/'state.json')
    put(scratch/'state.json',dict(state,cursor=state['cursor']-1))
    deny('wrong cursor',lambda:plan.gate(scratch,False))
    put(scratch/'state.json',state)
    tree=read(p/'lineage.json')
    # Change the first child's optimizer memory, rebind every dependent hash, even the final plan.
    old=tree['root']
    for j,link in enumerate(tree['links']):
        cp,u,source=link['state'],link['update'],link['source']
        if j==0:cp['velocity'][0]+=0.125
        cp['previous']=source['state']=plan.digest(old)
        u.update(previous=plan.digest(old),oldVelocity=plan.digest(old['velocity']),source=plan.digest(source),
                 velocity=plan.digest(cp['velocity']),state=plan.digest(cp))
        plan.transition(old,cp,source,u,link['model'])
        parent,old=old,cp
    put(scratch/'lineage.json',tree)
    put(scratch/'parent.json',parent)
    put(scratch/'state.json',old)
    _,forged=plan.description(tree,old,read(p/'authority.json'),KEY,False)
    put(scratch/'plan.json',forged)
    deny('resealed ancestor',lambda:plan.gate(scratch,False))
    put(scratch/'authority.json',dict(read(p/'authority.json'),native=[plan.digest(forged)]))
    deny('self approval',lambda:plan.gate(scratch,False))
    claim(scratch,FPIN,FPIN)
    try:claim(scratch,FPIN,PIN)
    except FileExistsError:reasons['second start']='exclusive claim'
    need(len(reasons)==7 and reasons['resealed ancestor']=='first child' and
         reasons['wrong cursor']=='detached state' and reasons['fixture as native']=='scope' and
         reasons['self approval']=='untrusted authority','negative scope')
    return reasons

def run(t):
    p=t/'evidence'
    need(not any((p/k).exists() for k in ('freeze.json','27255','precheck.json')),'test phase')
    sys.path.insert(0,str(p/'source'))
    import plan116 as plan
    plan.bind(t/'fixture-request',True)
    import verify115 as v
    for k in FILES:shutil.copyfile(HERE/k,p/'source'/k)
    source=hashes(p)
    env=cases(t,p)
    negative=adversarial(t,p,plan)
    outcomes=[]
    modes=env['MODES']
    for k in modes:
        with (t/'children.jsonl').open('a') as ledger:ledger.write(json.dumps(k)+'\n')
        need(len((t/'children.jsonl').read_text().splitlines())<=12,'child cap')
        outcomes.append(env['process'](t,k))
    episode=read(t/'case-testflow/episode.json')
    need([(q['frame'],q['seat'],q['count']) for q in episode['requests']]==
         [(1,'h0',0),(3,'h1',3),(5,'h0',1),(19,'h1',2)] and
         [d['key']['tick'] for d in episode['deaths']]==[18] and
         episode['nextCursor']==plan.B.cursor+4 and not read(t/'case-testzero/episode.json')['requests'],
         'personal terminal, continued teammate and request-free tail')
    altered=env['mutate'](t/'case-testflow')
    need(len(altered)==22,'all handoff negatives')
    negative.update(altered)
    packages=[]
    for k in modes[:2]:
        f=t/('case-'+k)
        output=t/('final-'+k+'.zip')
        package119.pack(f,output,fixture=True)
        elapsed=package119.check(output,t/('detached-'+k),fixture=True)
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
    external(sys.argv[2])
    try:run(t)
    except BaseException:
        if not (t/'first-precheck.txt').exists():
            (t/'first-precheck.txt').write_text(traceback.format_exc().replace(str(Path.home()),'$HOME'))
        raise
