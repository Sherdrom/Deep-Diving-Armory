"""Project one W107 observation pair. Only the externally pinned private run.py can dispatch it."""
import argparse
import gzip
import hashlib
import inspect
import json
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile
import types
import xml.etree.ElementTree as ET
import zipfile

HERE = Path(__file__).resolve().parent
CTX = HERE.parent/'route_context_native'
LOCK = {
    'projector.py':'4cf858b43eea46a4e428022168b936a785c4348dee05acf375c49d646287e232',
    'verify.py':'435b9fff29d747c553fb368f4715e349e8022b7692040eb8ccbfd898f5eb697e',
    'Reach.cs':'f9068509a2ec1dd32deddb419bdd1a31aaca97702955c216124cf3cee00f7dfe',
    'reconcile.py':'f3ee215884c262dbfc64790b3445ff7845077d59ac8aecaa75d826a51686b23a',
}
if any(hashlib.sha256((CTX/k).read_bytes()).hexdigest()!=v for k,v in LOCK.items()):
    raise ValueError('context projection drift')
sys.path[:0] = [str(HERE),str(CTX)]
import projector as ctx
from projector import base, prep, pr, require as need
from projection import once
import diagnostic
import openings


def source_identity():
    return {p:ctx.pin(HERE/p) for p in ('trial.py','openings.py','diagnostic.py')}


def contract_text():
    a = (ctx.EV/'evalspec.py').read_text()
    a = once(a,a[a.index('def registered('):a.index('def validate(')],
             'from openings import registered, exact_job\n\n\n')
    for old,new in (
        ("SCOPE = 'native-evaluation'", "SCOPE = 'route-context-development'"),
        ("e['schema']=='native-eval/1'", "e['schema']=='route-context-draft/1'"),
        ("'[a-z][a-z0-9]{1,15}',e['run']", "'ctx[0-9a-f]{12}',e['run']"),
        ("a['role'] in SOURCE", "a['role']=='L'"),
        (r"(resident-finished-[0-9]+-[0-9a-f]{16}|finished-142V-yPgQgaF6)",r"resident-finished-[0-9]{4,}-[0-9a-f]{16}"),
        ("    return registered(e['registry']", """    a,b = [e['lanes'][k]['published'] for k in LANES]
    need(b['step']-a['step'] in (1,2) and key([e['template']])==TEMPLATE and
         e['code']=='"""+ctx.BASE+"""', 'published order or template')
    return registered(e['registry']"""),
        ("'native-eval-job/1'", "'route-context-job/1'"),
        ("'eval-worker/1'", "'route-context-worker/1'"),
        ("'eval-scope/1'", "'route-context-limit/1'"),
        ("'fixture crewkit 1 %d %d'%(f['target'],", "'fixture crewkit %d %d %d'%(f['entrantKit'],f['target'],")):
        a = once(a,old,new)
    return a


spec = types.ModuleType('ctx_contract')
exec(compile(contract_text(),'ctx-contract','exec'),vars(spec))


def historical():
    path = base.boot.prior.LIB/openings.ARCHIVE
    need(path.resolve()==path and ctx.pin(path)==openings.ORIGIN,'107 source')
    with zipfile.ZipFile(path) as archive:
        jobs = []
        for i,n in enumerate(openings.W,1):
            member = f'n107-v8p4knmk-{i}-{n}/dispatch.json'
            need(archive.namelist().count(member)==1,'ambiguous opening')
            jobs.append(json.loads(archive.read(member),object_pairs_hook=spec.head.strict)['job'])
    reg = dict(schema='ctx-w107/1',set='ctxdev-w107',archive=openings.ORIGIN,openings=jobs)
    tpl,engine = prep.template()
    for j,kind in zip(spec.registered(reg,list(openings.W),engine,tpl), ('Wreck','BeaconStation')):
        f = j['fixture']
        sub = HERE.parents[2]/'sub'/(f['layout']+'.sub')
        need(sub.resolve()==sub and ctx.pin(sub)==j['sub'],'installed layout')
        root = ET.fromstring(gzip.decompress(sub.read_bytes()))
        need(root.get('type')==kind and j['rooms']==[f['home'],f['home'],f['target']], 'layout kind')
        # WayPoint.Load defaults omitted IsDisabled to false on the older BeaconStation.
        # This proves a static link only. The live Graph and per-call Links must still agree.
        paths = {}
        for room in set(j['rooms']):
            h, = [x for x in root.findall('Hull') if int(x.get('ID'))==room]
            x,y,w,height = map(float,h.get('rect').split(','))
            paths[room] = {p.get('ID'):p for p in root.findall('WayPoint')
                           if p.get('spawn')=='Path' and p.get('IsDisabled','false')=='false'
                           and x<float(p.get('x'))<x+w and y-height<float(p.get('y'))<y}
        need(f['hops']==1 and any(target in paths[f['target']] for p in paths[f['home']].values()
             for k,target in p.attrib.items() if k.startswith('linkedto')), 'static link at W107 opening')
    return reg


def resolve(e):
    spec.exact(e['registry'], historical(),'opening drift')
    # Use the same published checkpoint loader, optimizer-state validation and pinned ZIP receipts.
    models = rebound(prep.resolve,spec=spec)(e)
    diagnostic.chain(e,prep.series.ARCH)
    return models


def draft(run,parent,child):
    reg = historical()
    tpl,engine = prep.template()
    lanes = {}
    for lane,description in zip(spec.LANES,(parent,child)):
        need(re.fullmatch(r'L:resident-finished-[0-9]{4,}-[0-9a-f]{16}\.json:[a-f0-9]{64}',description),
             'published resident L only')
        lanes[lane] = prep.arm(description)[0]
    e = dict(schema='route-context-draft/1',run=run,base=spec.BASE,code=prep.code_pin(),registry=reg,
             allow=spec.key(reg),seeds=list(openings.W),lanes=lanes,template=tpl,training=False,
             holdout=False,updates=0,engineRandomnessLocked=False)
    spec.validate(e,engine)
    diagnostic.chain(e,prep.series.ARCH)
    return e


def rebound(fn,**bindings):
    # Avoid mutating eval or scheduler module globals in the calling interpreter.
    return types.FunctionType(fn.__code__,dict(fn.__globals__,**bindings),fn.__name__,fn.__defaults__)


def transform(fn,changes,**bindings):
    text = inspect.getsource(fn)
    for old,new in changes:
        text = once(text,old,new)
    ns = dict(fn.__globals__,**bindings)
    exec(compile(text,'ctx-'+fn.__name__,'exec'),ns)
    return ns[fn.__name__]


def observe(d,t,trust):
    src = pr.native(d,t,trust)
    api = dict(ctx.contract(d),trial=source_identity())
    ctx.managed(src,spec.key(api))
    return src


def readers(root,d,table):
    pr.readers(root)
    host = (root/'run.py').read_text()
    gate = (root/'evalguard.py').read_text()
    api = dict(ctx.contract(d),trial=source_identity())
    ctx.readers(root,spec.key(api))
    for name in ('openings.py','diagnostic.py'):
        need(not (root/name).exists(),'portable reader collision')
        shutil.copyfile(HERE/name,root/name)
    (root/'evalspec.py').write_text(contract_text())
    pr.alter(root/'boundary.py',("'eval-worker/1'","'route-context-worker/1'"))
    pr.alter(root/'decode.py',("all(job[k]==ref['job'][k] for k in ('tier','profile','mode'))",
             "all(job[k]==ref['job'][k] for k in ('tier','mode')) and evalspec.exact_job(job)"))
    # A new gate for the separately staged release. The upstream offline projection stays non-runnable.
    gate = once(gate,gate[gate.index('def authority('):gate.index('def current(')],'import diagnostic\n\n\n')
    gate = gate.replace('native-eval-approvals','route-context-approvals').replace('native-eval-claims','route-context-claims')
    gate = gate.replace('eval-claim.json','context-claim.json')
    gate = once(gate,'''    for lane in LANES:
        worker(t/'output'/lane)''','''    diagnostic.check(t,v,e)
    need(not os.path.lexists(ARCH/'route-context-claims'/(e['run']+'.json')), 'already consumed')''')
    gate = once(gate,'    authority(e,rpin,grant,at)', '''    diagnostic.authority(e,rpin,v['observation'],grant,at)
    diagnostic.deployment(t,v)
    diagnostic.chain(e,ARCH)
    at = time.time()
    diagnostic.authority(e,rpin,v['observation'],load(path,apin),at)''')
    gate = once(gate,"claim = dict(run=t.name,request=rpin,evaluation=key(e),",
                "claim = dict(schema='route-context-consumption/1',run=t.name,request=rpin,")
    gate = once(gate,"    need(time.time()<claim['expires']", """    exact(load(ARCH/'route-context-claims'/(t.name+'.json')),claim,'external consumption')
    need(claim['run']==t.name and time.time()<claim['expires']""")
    (root/'evalguard.py').write_text(gate)
    host = once(host,"'native-eval-release/1'","'route-context-release/1'")
    host = once(host,"v['cap'] in (1,2)","v['mode']=='pair' and v['cap']==2 and v['observation']==v['files']['observation.json']")
    host = once(host,"'failed.json','summary.json'","'failed.json','summary.json','context-claim.json','eval-claim.json','pending/offline.json','bcl'")
    (root/'run.py').write_text(host)
    for f in root.glob('*.py'):
        compile(f.read_bytes(),str(f),'exec')
    p = root.parent
    manifest = dict(schema='route-context-source/1',fixture=False,api=api,evaluation=ctx.pin(p/'eval.json'),
                    workers=table,managed=ctx.inventory(p/'projected'),readers=ctx.inventory(root),
                    training=False,updates=0,authorized=False)
    base.write(p/'observation.json',manifest)


def release(t,d,table,cap,begin):
    import project
    need(cap==2 and Path(project.__file__).resolve()==base.HERE/'project.py','release origin')
    # The resident release freezes the actual tree, helper, both worker inventories and transport.
    func = transform(project.release,[
        ("schema='local-engineering/1'","schema='route-context-release/1'"),
        ("model=None,files=files","model='frozen-eval/1',evaluation=files['eval.json'],observation=files['observation.json'],files=files"),
        ('    from protocol import profile','    patch(s,d,table)\n    from protocol import profile')],patch=readers)
    func(t,d,'pair',[['a','b']],2,table,begin)


def prepare(w,e):
    adapter = types.SimpleNamespace(workers=rebound(pr.workers,spec=spec),native=observe,release=release)
    method = transform(prep.prepare,[("'native-eval-claims'","'route-context-claims'")],
                       resolve=resolve,projection=adapter,spec=spec)
    method(w,e)


def inspect_trial(t,pin):
    # Prepare imports the template's resident modules. Always inspect in a fresh interpreter.
    v = spec.load(t/'pending/request.json',pin)
    need(ctx.inventory(t/'pending')==dict(v['files'],**{'request.json':pin}), 'sealed inventory')
    method = transform(prep.inspect,[("'native-eval-release/1'","'route-context-release/1'"),
            ("    print(json.dumps(", """    validate_scope(t,v,e)
    print(json.dumps(""")],resolve=resolve,spec=spec,validate_scope=validate_scope)
    method(t,pin)


def reproduce(t,v,e):
    # Rebuild only source and data from the frozen roots. Never copy the host or create a dispatch lock.
    with tempfile.TemporaryDirectory(dir='/private/tmp',prefix='ctx-source-') as scratch:
        w = Path(scratch)/t.parent.name
        w.mkdir(mode=0o700)
        d,_,_ = base.boot.prior.seed(w)
        sys.path[:0] = [str(d/'source'),str(base.HERE)]
        import project
        need(Path(project.__file__).resolve()==base.HERE/'project.py','project source')
        copy = w/e['run']
        p = copy/'pending'
        p.mkdir(parents=True)
        base.write(p/'eval.json',e)
        models = {k:json.loads(spec.load(t/'output'/k/'packet0.json')['weights'],
                               object_pairs_hook=spec.head.strict) for k in spec.LANES}
        trust,table = rebound(pr.workers,spec=spec)(copy,e,prep.template()[1],models)
        observe(d,copy,trust)
        readers(project.project(copy,d,table,True),d,table)
        need(ctx.pin(p/'observation.json')==v['observation'],'independent source reconstruction')


def validate_scope(t,v,e):
    from reach_id import API
    manifest = spec.load(t/'pending/observation.json',v['observation'])
    need(manifest['api']['trial']==source_identity() and manifest['api']['observer']==LOCK and
         API==spec.key(manifest['api']), 'trial sources changed')
    diagnostic.check(t,v,e,spec)
    diagnostic.deployment(t,v)
    reproduce(t,v,e)


def package(t,pin,approval,dest):
    import archive_eval
    need(dest.resolve()==dest and dest.name.startswith('ctx-') and dest.suffix=='.zip'
         and dest.parent.stat().st_uid==os.getuid() and not dest.parent.stat().st_mode&0o077,'new private ctx ZIP')
    make = transform(archive_eval.make,[
        ("'-S',script,folder","'-S',script,'native',folder"),
        ("'eval-claim.json'","'context-claim.json'"),
        ("review_eval.py run ","verify.py native run "),
        ("receipt = check(HERE/'review_eval.py',t)","receipt = check(HERE/'verify.py',t)"),
        ("files['review_eval.py'] = (HERE/'review_eval.py').read_bytes()","files['verify.py'] = (HERE/'verify.py').read_bytes()"),
        ("check(root/'review_eval.py',root/'run')","check(root/'verify.py',root/'run')")],HERE=CTX)
    make(t,pin,approval,dest)


def main():
    os.umask(0o077)
    cli = argparse.ArgumentParser(description=__doc__)
    sub = cli.add_subparsers(dest='action',required=True)
    for command,args in [('draft','run parent child out'),('prepare','workspace draft pin'),
                         ('inspect','trial pin'),('pack','trial pin approval dest')]:
        parser = sub.add_parser(command)
        for name in args.split():
            parser.add_argument(name)
    a = cli.parse_args()
    if a.action=='draft':
        out = Path(a.out)
        need(out.resolve()==out and out.parent.parent==Path('/private/tmp') and
             out.parent.stat().st_uid==os.getuid() and not out.parent.stat().st_mode&0o077,'private draft')
        e = draft(a.run,a.parent,a.child)
        base.write(out,e)
        print('draft',spec.key(e))
    elif a.action=='prepare':
        w = base.boot.root(a.workspace)
        need(not any(w.iterdir()),'use a new, empty diagnostic workspace')
        prepare(w,spec.load(Path(a.draft),a.pin))
    elif a.action=='inspect':
        inspect_trial(Path(a.trial),a.pin)
    else:
        package(Path(a.trial),a.pin,a.approval,Path(a.dest))


if __name__=='__main__':
    main()
