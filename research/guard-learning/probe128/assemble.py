"""One private derivative of 127. No prior permit is executed."""
import sys,time,json,shutil
from pathlib import Path
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT))
from spec128 import *
import adapt

def prior(t):
    a=t/'old/evidence'
    need(pin(ARCH/ARCHIVE)==HASH and pin(a/'receipt.json')==RECEIPT and pin(a/'native/freeze.json')==FREEZE,'127 archive')
    need(all(pin(a/k)==h for k,h in read(a/'native/freeze.json')['files'].items()),'127 files')
    need(pin(ROOT.parent/'host_guard/macos_pressure.py')==GUARD==pin(a/'source/macos_pressure.py') and
         pin(ROOT/'permit.json')==PERMIT and key(plan_for(read(a/'native/plan.json')))==PLAN,'127 rules')
    need(pin(ROOT.parent/'probe124/build124.py')==read(a/'history/freeze124.json')['files']['source/build124.py'],'compiler')
    return a

def prepare(t):
    a=prior(t)
    p=t/'evidence'
    s,h,c=p/'source',p/'history',p/'chain'
    b,q=t/'from119'/chain.BASE,t/'parent'/chain.UPDATE
    tree,receipts=chain.provenance(ARCH,b,q)
    need(key(tree)==TREE and pin(ARCH/'policy126-synthetic-20261214-VeyOzkH7.zip')==chain.ALGO,'ancestry')
    for folder in [s,h,c/'receipts',p/'policy110',p/'probe109']:folder.mkdir(parents=True)
    def copy(src,dst):
        shutil.copyfile(src,dst)
    def put(name,text):
        if name.endswith('.py'):compile(text,name,'exec')
        (s/name).write_text(text.rstrip()+'\n')
    write(c/'lineage.json',tree)
    for k,v in receipts.items():write(c/'receipts'/(k+'.json'),v)
    copy(q/'model-11.json',c/'model.json')
    copy(q/'state-11.json',c/'state.json')
    copy(b/'state.json',c/'parent.json')
    copy(b/'probe109/policy.json',c/'original.json')
    for k in ['policy110/head.py','probe109/policy.json']:
        need(pin(b/k)==pin(ROOT.parent/k),'110 core')
        copy(b/k,p/k)
    copy(ROOT.parent/'probe118/lineage.py',s/'lineage.py')
    for k in ['engine','reference','jobs','line541','freeze124']:
        copy(a/'history'/(k+'.json'),h/(k+'.json'))
    for old,new in [('receipt','receipt127'),('native/plan','plan127'),('native/freeze','freeze127')]:
        copy(a/(old+'.json'),h/(new+'.json'))
    for k in SOURCES:
        need((ROOT/k).read_bytes().rstrip()+b'\n'==(ROOT/k).read_bytes(),'newline '+k)
        copy(ROOT/k,s/k)
    for name in ('contract.py','route-v6.json','Binding.cs','Cleanup.cs','Life.cs','ChoiceBridge.cs','WorldTypes.cs',
                 'host.c','host115.c','observer.c','watch.py','judge107.py','supervise.py','verify115.py',
                 'macos_pressure.py',*read(a/'build.json')['inherited']):
        copy(a/'source'/name,s/name)
    def src(name):return (a/'source'/name).read_text()
    components={'Session116.cs':b/'source/Session116.cs','Policy.cs':b/'probe109/Policy.cs','Residual.cs':b/'policy110/Residual.cs'}
    for k,fp in components.items():
        need(pin(fp)==read(b/'freeze.json')['files'][str(fp.relative_to(b))] if str(fp.relative_to(b)) in read(b/'freeze.json').get('files',{})
             else pin(fp) in (b/'SHA256SUMS').read_text(),'component '+k)
    put('Resident.cs',adapt.resident(src('Resident.cs'),lambda k:components[k].read_text()))
    for name in ['Entry.cs','Flow.cs']:
        put(name,adapt.once(src(name),'if(kind=="proposal")','if(kind=="reservation")'))
    for name,dest,edit in [('meter','meter',None),('offline','offline',None),('batch','batch',adapt.controller),
           ('life','life',adapt.life),('decode','decode',adapt.decode),('journal','journal',adapt.journal),
           ('check127','check128',adapt.reviewer),('unit124','unit124',adapt.unit)]:
        text=src(name+'.py').replace('spec127','spec128').replace('check127','check128')
        put(dest+'.py',edit(text) if edit else text)
    sys.path.insert(0,str(s))
    parent(p)
    for test,label in [(False,'Native'),(True,'Flow')]:
        f=p/('dry' if test else 'native')
        f.mkdir()
        plan,r,jobs=release(p,test)
        for name,v in zip(('plan','permit','jobs','authority'),(plan,r,jobs,authority(plan))):write(f/(name+'.json'),v)
        check(p,test)
        text='static class Trust\n{\n'
        for k,v in dict(Plan=key(plan),Permit=key(r),Baseline=WEIGHTS,Jobs=key(jobs),Batch=plan['batch'],State=PARENT,Model=MODEL).items():
            text+='    internal const string '+k+'="'+v+'";\n'
        text+=f'    internal const int Step={plan["step"]}, Start={plan["cursor"]};\n'
        for name,items in [('Job',plan['jobs']),('Deployed',jobs),('Single',[[x] for x in jobs])]:
            text+='    internal static readonly string[] '+name+'=['+','.join('"'+key(j)+'"' for j in items)+'];\n'
        text+='    internal static readonly string[] Games=['+','.join(json.dumps(x['episode']) for x in jobs)+'];\n}\n'
        text+='static class Trust118 {\n'
        for k,v in dict(Root=authority(plan)['root'],Known=key(tree['links'][0]['state']),
             Job=tree['links'][0]['source']['job'],Scope=plan['scope'],Other='native' if test else 'fixture',
             Source=plan['source'],Authority=key(authority(plan))).items():
            text+='    internal const string '+k+'="'+v+'";\n'
        put(label+'Trust.cs',text+'}\n')
    write(p/'recipe.json',dict(compiler=pin(ROOT.parent/'probe124/build124.py'),inputs=hashes(s),history=hashes(h),
          chain=hashes(c),cores={k:pin(fp) for k,fp in components.items()},guard=GUARD,parent=HASH,
          ancestor=chain.GAME,update=chain.TRAIN,striped=chain.ALGO))
    print('plan',PLAN,'release',PERMIT,'sources',key(hashes(s)),flush=True)

def check_stage(t):
    prior(t)
    p=t/'evidence'
    recipe=read(p/'recipe.json')
    need(hashes(p/'source')==recipe['inputs'] and hashes(p/'history')==recipe['history'] and
         hashes(p/'chain')==recipe['chain'] and all(pin(ROOT/k)==recipe['inputs'][k] for k in SOURCES),'source drift')
    check(p,False)
    check(p,True)
    sys.path.insert(0,str(p/'source'))
    parent(p)
    r=read(p/'offline.json')
    need(r['passed'] and r['guard']==GUARD and r['cases']==23 and r['code']==key(recipe['inputs']),'offline preflight')

def build(t):
    check_stage(t)
    sys.path.insert(0,str(ROOT.parent/'probe124'))
    import build124 as base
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
    if action=='prepare':prepare(t)
    elif action=='build':build(t)
    else:
        need(action in ('dry','native'),'action')
        check_stage(t)
        import batch
        need(Path(batch.__file__).resolve()==t/'evidence/source/batch.py','controller')
        batch.run(t,action=='dry')
