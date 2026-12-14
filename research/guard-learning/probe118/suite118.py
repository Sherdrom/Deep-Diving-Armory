"""Prepare trusted inputs separately from the single offline fixture pass."""
import sys,traceback,os,hashlib,subprocess,shutil,copy,json
from pathlib import Path
from build118 import *
from review118 import summary

def prepare(t):
    top=t/'evidence'
    top.mkdir()
    build=get(t/'build.json')
    need(build['template']==hashes(t/'template') and build['binary']==hashes(t/'bin'),'build identity')
    for k in ['build.json','compiler.txt']:cp(t/k,top/k)
    for k in ['policy110/head.py','probe109/policy.json']:cp(t/'template'/k,top/k)
    for k in RECEIPTS:cp(t/k/'receipt.json',top/'historic'/k/'receipt.json')
    for k in ['finish.json']:cp(t/R/k,top/'historic'/R/k)
    for k in ['bindings.json']:cp(t/A/k,top/'historic'/A/k)
    for k in ['once.json','audit-lock.json','claim.json']:cp(t/V/k,top/'historic'/V/k)
    write(top/'history.json',dict(archives=ARCH,receipts=RECEIPTS,root=ROOT,step9=KNOWN,priorGameNext=212,priorGamesRun=0))
    shutil.copytree(t/'inputs',top/'inputs')
    shutil.copytree(t/'native-draft',top/'native-draft')
    for tag in TAGS:
        key='a11' if tag=='reload' else tag
        p=top/tag
        pin=l.cli(['draft',str(top/'inputs'/key),'fixture-118-'+key,str(p)]).split()[1]
        obj=l.inspect(p,pin)
        shutil.copytree(t/'template',p,dirs_exist_ok=True)
        g=t/('work-'+tag)/'game'
        exe=g/'Flow118'
        (p/'sandbox.sb').write_text(sandbox(t,g.parent))
        binaries=build['binary']
        data=get(p/'engine.json')
        data.update({'Probe':binaries['Flow118'],'Probe.dll':binaries['Flow118.dll']})
        (p/'engine.json').write_bytes(encode(data))
        prepare_tape(t,p,exe,obj['episode'])
        write(p/'freeze.json',dict(fixture=True,files=hashes(p),exe=str(exe),entry=binaries['Flow118.dll'],
              model=obj['model'],state=obj['state'],seed=27255,cursor=obj['cursor'],behaviorPlan=pin,behaviorStep=obj['step'],
              sandbox=globals()['pin'](p/'sandbox.sb'),base=get(p/'source.json')['base']))
        print(tag,obj['step'],obj['cursor'],pin)
    for f in HERE.iterdir():
        if f.is_file():cp(f,top/'source'/f.name)

def negatives(t):
    from flow118 import run
    top=t/'evidence'
    if (top/'bad-motion').exists():
        from review118 import verify_fault
        print('saved first rejection',verify_fault(top,'bad-motion'),flush=True)
    else:run(t,top,'a11',negative='bad-motion')
    run(t,top,'a11',negative='bad-policy')

def adversarial(t):
    top=t/'evidence'
    reasons={}
    native=top/'native-draft'
    cmd=[sys.executable,'-I','-B',str(HERE/'lineage.py'),'gate',str(native),'native']
    result=subprocess.run(cmd,capture_output=True,timeout=10)
    need(result.returncode!=0 and result.stderr.endswith(b'ValueError: no execution grant\n'),'CLI native gate')
    reasons['unsigned native CLI']=result.stderr.decode().splitlines()[-1]
    def deny(key,edit,why,op='inspect'):
        dst=t/'negative'/key
        dst.parent.mkdir(exist_ok=True)
        shutil.copytree(top/'a11',dst,ignore=shutil.ignore_patterns('probe*','pinned','small','source','policy*cs','fixture'))
        def change(k,v):(dst/(k+'.json')).write_bytes(encode(v))
        tree=get(dst/'lineage.json')
        edit(dst,tree,change)
        change('lineage',tree)
        args=[op,str(dst),pin(dst/'plan.json') if op=='inspect' else 'native']
        try:l.cli(args)
        except ValueError as e:
            need(why==str(e),key+' expected '+why+' got '+str(e))
            reasons[key]=str(e)
        else:raise ValueError('accepted '+key)
    def reseal(dst,tree,change):
        # A malicious writer knows every child file and can recompute the whole suffix.
        older,last=tree['links'][1:]
        older['state']['velocity'][0]=.5
        first=pack(tree['links'][0]['state'],older['state'],older['source'],older['update']['archive'],older['update']['receipt'])
        src=dict(last['source'],state=digest(first['state']))
        leaf=dict(last['state'],previous=digest(first['state']))
        second=pack(first['state'],leaf,src,last['update']['archive'],last['update']['receipt'])
        tree['links'][1:]=[first,second]
        _,plan=l.description(tree,leaf,get(dst/'authority.json'),'fixture-118-a11',True)
        change('parent',first['state']);change('state',leaf);change('plan',plan)
    deny('resealed ancestor',reseal,'unreviewed edge 1')
    deny('invented approval',lambda d,c,w:w('authority',dict(get(d/'authority.json'),native=[pin(d/'plan.json')])),'untrusted authority')
    deny('synthetic to native',lambda d,c,w:None,'scope','gate')
    deny('stolen scope',lambda d,c,w:w('plan',dict(get(d/'plan.json'),scope='native',source='native-reviewed')),'plan')
    deny('old receipt as permission',lambda d,c,w:w('plan',get(t/F/'plan.json')),'game or scope')
    deny('velocity',lambda d,c,w:c['links'][2]['update'].update(oldVelocity='1'*64),'update binding')
    deny('draw gap',lambda d,c,w:c['links'][1]['source'].update(start=205),'draw interval')
    deny('source swap',lambda d,c,w:c['links'][1]['source'].update(receipt=RECEIPTS[F]),'update binding')
    deny('missing hop',lambda d,c,w:c['links'].pop(1),'step or optimizer')
    deny('different model',lambda d,c,w:w('policy',get(top/'b10/policy.json')),'detached policy')
    deny('old optimizer',lambda d,c,w:c['links'][2]['state']['optimizer'].update(rate=.04),'checkpoint')
    deny('wrong seed',lambda d,c,w:c['links'][1]['state'].update(seed=42),'checkpoint')
    deny('raw receipt substitution',lambda d,c,w:(d/'receipts'/(RECEIPTS[V]+'.json')).write_bytes(b'{}\n'),'missing or reused receipt')
    deny('old state mislabeled',lambda d,c,w:c['links'][0]['state'].update(policy=l.OLD),'optimizer state')
    need(len(reasons)==15,'negatives')
    write(top/'rejections.json',reasons)
    print(reasons)

def seal(t):
    p=t/'evidence'
    need(not (p/'freeze.json').exists() and hashes(t/'bin')==get(p/'build.json')['binary'],'seal')
    for k,h in get(p/'build.json')['source'].items():
        for name in TAGS:need(pin(p/name/k)==h,k)
    for f in HERE.iterdir():
        need(f.is_file() and f.read_bytes().endswith(b'\n') and not f.read_bytes().endswith(b'\n\n'),f.name+' final newline')
        cp(f,p/'source'/f.name)
    for name in TAGS:
        d=p/name
        for k,h in get(d/'freeze.json')['files'].items():need(pin(d/k)==h,k)
        need(not (d/'fixture').exists() and l.gate(d,True)[0]['step'] in (10,11),'case')
    need(len(get(p/'rejections.json'))==15,'CLI')
    from review118 import verify_fault
    for name in ('bad-motion','bad-policy'):verify_fault(p,name)
    for d in (t/'negative').iterdir():
        for k in ('authority.json','lineage.json','plan.json','jobs.json','policy.json','state.json','parent.json'):
            cp(d/k,p/'negative'/d.name/k)
        shutil.copytree(d/'receipts',p/'negative'/d.name/'receipts')
    from review118 import rejection_ledger
    rejection_ledger(p)
    write(p/'freeze.json',dict(files=hashes(p),budget=dict(cases=40,syntheticBranches=2,maxHops=3,
         requests=16,controls=4,managed=6,cli=2,builds=1,engine=0,updates=0)))
    print(pin(p/'freeze.json'))

def formal(t,expected):
    p=t/'evidence'
    need(pin(p/'freeze.json')==expected and not (t/'spent').exists(),'once')
    (t/'spent').touch(exist_ok=False)
    try:
        for k,h in get(p/'freeze.json')['files'].items():need(pin(p/k)==h,k)
        for tag in TAGS:
            cmd=[sys.executable,'-I','-B',str(p/'source/flow118.py'),str(t),tag]
            res=subprocess.run(cmd,capture_output=True,timeout=48)
            if res.returncode:raise RuntimeError(tag+' '+res.stderr.decode())
            print(res.stdout.decode().strip(),flush=True)
        write(p/'receipt.json',summary(p))
        print(pin(p/'receipt.json'))
    except BaseException:
        (p/'STOP.txt').write_text(traceback.format_exc().replace(str(Path.home()),'$HOME'))
        raise

if __name__=='__main__':
    need(sys.dont_write_bytecode and __debug__,'-B')
    t=root(sys.argv[1])
    mode=sys.argv[2]
    if mode=='formal':formal(t,sys.argv[3])
    else:{'prepare':prepare,'negatives':negatives,'adversarial':adversarial,'seal':seal}[mode](t)
