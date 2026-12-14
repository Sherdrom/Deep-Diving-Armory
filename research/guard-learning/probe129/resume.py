"""Assemble from frozen 128 bytes and a separately pinned review. No training entry point."""
import os
import json
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from bridge import (BASE, FIRST, GUARD, KEYS, ROOT as PARENT, archive, authority, base,
                    canon, draft, encode, get, key, need, permit, plan, save, sha, source)
ARCH = Path.home()/'Library/Application Support/Deep-Diving-Armory/ResearchArchives'
APPROVED = ARCH/'probe129-approvals'
CORE = ['bridge.py','resume.py','runtime.py','stripe.cs']


def code():
    return {name:sha((ROOT/name).read_bytes()) for name in CORE}


def one(s,a,b):
    need(s.count(a) == 1, 'template '+a[:48])
    return s.replace(a,b)


def resident(s):
    anchor = '    static JsonElement Walk('
    s = one(s,anchor,(ROOT/'stripe.cs').read_text()+'\n'+anchor)
    s = one(s,'''N(s,"draws")>0 &&
                  checked(N(s,"start")+N(s,"draws"))==N(cp,"cursor")''','Stripe(s,u,cp,prev,used)')
    return one(s,'Check(!test && n>0','Check((!test || Trust118.Scope=="fixture") && n>0')


def trust(o,jobs,tree):
    def text(k,v):
        return '    internal const string '+k+'='+json.dumps(v)+';\n'
    s='static class Trust\n{\n'
    for k,v in dict(Plan=key(o),Permit=key(permit(o,tree)),Baseline=WEIGHTS,
                    Jobs=key(jobs),Batch=o['batch'],State=o['state'],Model=o['model']).items():
        s+=text(k,v)
    s+=f'    internal const int Step={o["step"]};\n    internal const long Start={o["cursor"]}L;\n'
    for k,values in [('Job',o['jobs']),('Deployed',jobs),('Single',[[j] for j in jobs]),('Games',jobs)]:
        s+='    internal static readonly string[] '+k+'='+json.dumps([v['episode'] if k=='Games' else key(v) for v in values])+';\n'
    s+='}\nstatic class Trust118 {\n'
    first=tree['links'][0]
    for k,v in dict(Root=key(tree['root']),Known=key(first['state']),Job=first['source']['job'],
                    Scope=o['scope'],Other='native' if o['scope']=='fixture' else 'fixture',
                    Source=o['source'],Authority=key(authority(tree,o))).items():
        s+=text(k,v)
    return s+'}\n'


WEIGHTS='ceee942113da58fc0913f2816d59931591d2ecc2f766ebc439dfb85a56a633f1'


def render(files,review,tree):
    """All executable historical inputs come only from the pinned engineering ZIP."""
    keep={k:v for k,v in files.items() if k.startswith(('source/','history/','policy110/','probe109/','chain/'))}
    for name in ('assemble.py','adapt.py','chain.py','lineage.py','permit.json','README.md','verify.sh'):
        del keep['source/'+name]
    def put(k,v):
        keep[k]=v.encode() if isinstance(v,str) else encode(v)
    def old(k):
        return files['source/'+k].decode()
    put('source/review.json', review)
    put('source/bridge.py',(ROOT/'bridge.py').read_text())
    put('source/spec128.py',one((ROOT/'runtime.py').read_text(),'__REVIEW_PIN__',key(review)))
    put('source/Resident.cs',resident(old('Resident.cs')))
    put('source/unit124.py',one(old('unit124.py'),'step=11','step=STEP'))
    put('source/export.py',one(old('export.py'),'step=11','step=STEP'))
    controller=one(old('batch.py'),'dda-p128-spent-','dda-pair-spent-')
    controller=one(controller,'    z=seal(t,test)', '''    z=seal(t,test)
    if not test:
        from __main__ import gate,APPROVED
        gate(REVIEW,APPROVED)''')
    put('source/batch.py',controller)
    cp=tree['links'][-1]['state']
    for k,v in [('lineage',tree),('parent',tree['links'][-2]['state']),('model',cp['model']),('state',cp)]:
        put('chain/'+k+'.json',v)
    template=canon(files['native/plan.json'])
    put('history/template.json',template)
    for dry,label in [(True,'Flow'),(False,'Native')]:
        if not dry and review['request']['scope']=='fixture':
            # A synthetic branch cannot even be compiled into a native entry.
            put('source/NativeTrust.cs','#error synthetic branch has no native distribution\n')
            continue
        o=plan(template,tree,review,dry)
        jobs=[dict(o['scenario'],episode=j['episode'],build=canon(files['native/jobs.json'])[0]['build']) for j in o['jobs']]
        for name,doc in [('plan',o),('jobs',jobs),('permit',permit(o,tree)),('authority',authority(tree,o))]:
            put(('dry' if dry else 'native')+'/'+name+'.json',doc)
        put('source/'+label+'Trust.cs',trust(o,jobs,tree))
    for k,v in keep.items():
        if k.endswith('.py'):
            compile(v,k,'exec')
    recipe=dict(compiler=canon(files['recipe.json'])['compiler'],review=key(review),base=BASE,guard=GUARD,
                inputs={k[7:]:sha(v) for k,v in keep.items() if k.startswith('source/')})
    put('recipe.json',recipe)
    return keep


def approval(review):
    return dict(schema='pair-approval/1',scope='native',review=key(review),plan=review['plan'],
                permit=review['permit'],code=key(review['code']),training=False,engineStarts=2,retries=0)


def gate(review, directory):
    need(review['request']['scope']=='native' and review['hops'], 'no native fixture')
    path=directory/(key(review)+'.json')
    need(not directory.is_symlink() and not path.is_symlink() and path.is_file()
         and path.read_bytes()==encode(approval(review)), 'missing independent approval')


def checked(store,review,pin):
    need(key(review)==pin, 'external review digest')
    derived, tree, o = draft(store,review['request'],code())
    need(encode(review)==encode(derived), 'review differs')
    return tree, o


def stage(t,store,review,pin,create):
    tree, o=checked(store,review,pin)
    files,_=base(store)
    bundle=render(files,review,tree)
    def material(folder,items):
        if create:
            folder.mkdir(parents=True)
        for name,data in items.items():
            p=folder/name
            if create:
                p.parent.mkdir(exist_ok=True,parents=True)
                with p.open('xb') as stream:
                    stream.write(data)
            need(not p.is_symlink() and p.read_bytes()==data,'assembly drift '+name)
        for name in ['source','policy110','probe109','history','chain']:
            need({str(p.relative_to(folder)) for p in (folder/name).rglob('*') if p.is_file()} ==
                 {k for k in items if k.startswith(name+'/')},'extra code or data')
    material(t/'evidence',bundle)
    if review['request']['scope']=='native':
        material(t/'old/evidence',files)
    return o


def reserve(directory,o):
    """Parent and key locks survive a failed attempt, including a partial lock set."""
    for domain,identifier in [('parent',o['state']),('batch',o['batch'])]+[('slot',j['episode']) for j in o['jobs']]:
        f=directory/('dda-striped-'+domain+'-'+key(identifier))
        with f.open('xb') as h:
            h.write(encode(dict(plan=key(o),batch=o['batch'],state=o['state'],jobs=list(map(key,o['jobs'])))))
            h.flush()
            os.fsync(h.fileno())


def prior(t):
    need(t==WORK,'wrong private root')
    stage(t,STORE,REVIEW,PIN,False)
    return t/'old/evidence'


def work(path):
    t=Path(path)
    need(t==t.resolve() and t.parent==Path('/private/tmp') and re.fullmatch(r'dda-probe129\.[a-zA-Z0-9]{8}',t.name)
         and t.stat().st_uid==os.getuid() and not t.stat().st_mode&0o077,'private root')
    return t


def dispatch(action,store,path,pin,tmp):
    global WORK,STORE,REVIEW,PIN
    WORK,STORE,REVIEW,PIN=work(tmp),store,get(path),pin
    t=WORK
    p=t/'evidence'
    need(action in ('prepare','build','dry','native'),'mode')
    need(not (p/'native/freeze.json').exists(),'spent')
    o=stage(t,store,REVIEW,pin,action=='prepare')
    if action=='prepare':
        print(key(o))
        return
    need(REVIEW['request']['scope']=='native','offline branch only')
    s=p/'source'
    need(sha((ROOT.parent/'probe124/build124.py').read_bytes())==get(p/'recipe.json')['compiler'],'compiler')
    pre=get(p/'offline.json')
    need(pre['passed'] and pre['guard']==GUARD and pre['cases']==23 and pre['code']==key(get(p/'recipe.json')['inputs']),'offline preflight')
    if action=='build':
        sys.path.insert(0,str(ROOT.parent/'probe124'))
        import build124 as build
        build.prior=build.managed=prior
        build.plan_for=lambda _:o
        for f,k in [(build.stage_private,'stageCost'),(build.compile_all,'buildCost')]:
            start=time.monotonic()
            f(t)
            save(p/(k+'.json'),dict(seconds=time.monotonic()-start))
        prior(t)
        return
    sys.path.insert(0,str(s))
    import batch
    need(Path(batch.__file__).resolve()==s/'batch.py','wrong controller')
    if action=='native':
        gate(REVIEW,APPROVED)
        need(get(p/'precheck.json')['passed'] and not (t.parent/('dda-pair-spent-'+REVIEW['permit'])).exists(),'no preflight or spent')
        reserve(t.parent,o)
        save(p/'native/approval.json',approval(REVIEW))
    batch.run(t,action=='dry')


def main(args):
    mode,location,*rest=args
    store=Path(location)
    if mode=='root':
        files,tree=base(store)
        incoming=source(lambda k:files['native/'+k],tree['links'][-1]['state'],tree,BASE,False)
        need(incoming['signed']==FIRST and incoming['state']==PARENT,'128 signoff')
        sys.stdout.buffer.write(encode(incoming))
    elif mode=='draft':
        req,dest=rest
        review,tree,o=draft(store,get(Path(req)),code())
        save(Path(dest),review)
        print('UNAPPROVED',key(review),key(o))
    elif mode=='inspect':
        path,pin=rest
        tree,o=checked(store,get(Path(path)),pin)
        sys.stdout.buffer.write(encode(o))
    else:
        path,pin,tmp=rest
        dispatch(mode,store,Path(path),pin,tmp)


if __name__=='__main__':
    main(sys.argv[1:])
