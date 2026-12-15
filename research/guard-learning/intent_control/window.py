"""Non-launching builder and verifier of two balanced development windows with step 219."""
import argparse
import base64
import json
import os
from pathlib import Path
import shutil
import sys
import types

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path[:0] = [str(HERE), str(ROOT/'route_branch_native')]
import collect
from collect import base, ctx, key, need, once, pr, prep, rebound, transform, up
import intent_spec as gate
import fieldmeta


def sources():
    files = ('intent_control/window.py', 'intent_control/intent_spec.py', 'intent_control/GateHost.cs',
             'intent_control/verify_gate.py', 'intent_control/image.py', 'intent_control/PLAN.md',
             'intent_gate/IntentGate.cs', 'intent_gate/gate_project.py', 'intent_port/Intent.cs',
             'intent/model.py', 'intent/perception.py', 'intent_control/examples.py',
             'intent_control/learn.py', 'intent_control/evaluate.py', 'intent_control/RELEASE.md',
             'probe131/Index.cs', 'intent_control/preflight.py', 'intent_control/Fields.cs',
             'intent_control/fieldmeta.py', 'intent_control/INTEGRATION.md', 'intent_port/build.py')
    pins = {}
    for file in files:
        p = ROOT/file
        need(p.is_file() and p.resolve()==p, 'controller source')
        pins[file] = base.pin(p)
    need(pins['intent_control/PLAN.md'] == gate.PROTOCOL, 'protocol mismatch')
    need(pins['intent_control/RELEASE.md'] == gate.RELEASE, 'release mismatch')
    need(pins['intent_control/INTEGRATION.md'] == gate.INTEGRATION and
         fieldmeta.BOUND == gate.ROOTS, 'integration mismatch')
    return dict(base=collect.sources(), control=pins, model=gate.POLICY, image=gate.IMAGE)


def check_files(run):
    need(run.resolve()==run and run.parent==Path('/private/tmp') and run.stat().st_uid==os.getuid()
         and run.stat().st_mode & 0o077==0, 'private input')
    for name,expected in [('live-image/image.json',gate.IMAGE),('live-image/module.dll',gate.LIVE),
                          ('pe-measured.json',fieldmeta.MEASURED),
                          ('fit/fit.json',gate.FIT),('fit/model.json',gate.POLICY)]:
        f=run/name
        need(f.resolve()==f and f.stat().st_nlink==1 and base.pin(f)==expected, 'release input '+name)


def install(t, run):
    check_files(run)
    module = t/'tree'/gate.DDA
    need(module.resolve()==module and module.stat().st_nlink==1 and
         base.pin(module)==gate.BASELINE, 'base image')
    shutil.copyfile(run/'live-image/module.dll', module)
    need(base.pin(module)==gate.LIVE, 'deployed image')


def compile_both(t, src, template_build, flags):
    # The upstream build only replaces Probe.dll. Extract metadata from *both* deployed
    # PEs with its pinned PEReader before writing the first and only build.json.
    gate.check_image(template_build, original=True)
    read_probe = "meta=json.loads(subprocess.check_output([dotnet,idx,g/'Probe.dll'],env=env,cwd=t,timeout=12))"
    read_both = """measured=subprocess.check_output([dotnet,idx,g/'Probe.dll',g/dda],env=env,cwd=t,timeout=12)
    meta,mod=map(json.loads,measured.splitlines())
    b['metadata'][dda]=dict(mod,sha=pin(g/dda))
    check_image(b)"""
    compiler = transform(base.compile_probe, [(read_probe, read_both)],
                         dda=gate.DDA, check_image=gate.check_image)
    compiler(t, src, template_build, flags)


def verify_tree(t, original, core):
    # Fold back exactly two substitutions to recheck the complete 4391-member historical inventory.
    import control
    files=control.inventory(t/'tree')
    need(files[gate.DDA]==gate.LIVE and files['Probe.dll']==base.pin(t/'tree/Probe.dll'), 'real module')
    files['Probe.dll']='7f8584d9f816a880dd8d8201d115e32560ceb6307a91951b381251292c5ee335'
    need(core==dict(files=len(files),digest=key(files)), 'deployed tree digest')
    files[gate.DDA]=gate.BASELINE
    need(original==dict(files=len(files),digest=key(files)), 'changes outside probe and gate')


def template():
    job, engine=prep.template()
    return job, gate.image(engine)


class Window(collect.Window):
    def __init__(self, run):
        self.run = run
        self.prefix, self.tag, self.mode = gate.PREFIX, gate.TAG, 'fit'
        self.claim = self.prefix+'-claim.json'
        self.inputs = sources()
        self.spec = types.ModuleType('intent_live_contract')
        exec(compile(self.contract(),self.tag+'-contract','exec'),vars(self.spec))
        self.diagnostic = types.ModuleType('intent_live_publication')
        text = self.rename(collect.publication_reader())
        exec(compile(text,self.tag+'-publication','exec'),vars(self.diagnostic))

    def identity(self):
        need(self.inputs == sources(), 'controller drift')
        return dict(window='intent', sources=self.inputs)

    def contract(self):
        text=super().contract()
        text=once(text, 'import branch_spec as ext', 'import intent_spec as ext')
        text=once(text, 'from openings import registered, exact_job', 'from intent_spec import registered, exact_job')
        return once(text, "ext.validate(e,'fit',"+repr(collect.CODE)+")",
                    'ext.validate(e,'+repr(key(self.inputs))+')')

    def draft(self, name, active):
        pub = collect.ext.PUBLICATION
        ref, cp, n = prep.series.load_parent(pub['file'],pub['pin'])
        need(n==348 and ref==dict(pub,cursor=12441),'frozen parent')
        ext = dict(initial=collect.branch.attach(cp,pub['state'],8),snapshots={},receipt=None)
        e = dict(schema=self.tag+'-draft/1',run=name,base=self.spec.BASE,code=prep.code_pin(),
                 registry=up.historical(),seeds=list(up.openings.W),lanes={k:dict(role='L',published=pub)
                 for k in 'ab'},template=template()[0],training=False,holdout=False,updates=0,
                 engineRandomnessLocked=False,study=gate.terms(active,ext),extension=ext,collector=key(self.inputs))
        e['allow'] = key(e['registry'])
        self.resolve(e)
        return e

    def resolve(self, e):
        self.identity()
        check_files(self.run)
        self.spec.exact(e['registry'],up.historical(),'historical layouts')
        models=rebound(prep.resolve,spec=self.spec,template=template)(e)
        self.diagnostic.chain(e,prep.series.ARCH)
        return models

    def observe(self, d, t, trust):
        src = super().observe(d,t,trust)
        out = t/'pending'
        e = self.spec.load(out/'eval.json')
        active = e['study']['active']
        gate.validate(e,key(self.inputs))
        for path, name, pin in [('fit/model.json','intent.json',gate.POLICY),
                                ('fit/fit.json','fit.json',gate.FIT),
                                ('live-image/image.json','image.json',gate.IMAGE)]:
            shutil.copyfile(self.run/path,out/name)
            need(base.pin(out/name)==pin,'source binding')
        encoded=base64.b64encode((out/'intent.json').read_bytes()).decode('ascii')
        shutil.copyfile(HERE/'GateHost.cs', src/'GateHost.cs')
        pr.alter(src/'Trust.cs', ('static class Trust {', 'static class Trust {\n'
                 f'    internal const string ActiveLane="{active}", IntentDigest="{gate.POLICY}";\n'
                 f'    internal const string IntentWeights="{encoded}";'))
        pr.alter(src/'Cleanup.cs', ('ObserveRound(index,port,sink=>Play(job,sink));',
                                    'IntentGame(index,port,sink=>Play(job,sink));'),
                 ('        Command("stage actionend","DDAACTIONS ended");',
                  '        Command("stage actionend","DDAACTIONS ended");\n        VerifyIntentDetached();'))
        return src

    def verifier(self):
        a = super().verifier()
        a = once(a, "'FIT_CAPTURE_ONLY'", "'INTENT_DEVELOPMENT_ONLY'")
        return once(a, "    proof = None", """    import intent_spec, verify_gate
    verify_gate.binding(root, manifest, e)
    proof = None""")

    def finalize(self, root):
        super().finalize(root)
        catalog = root/'coverage.json'
        catalog.write_bytes(fieldmeta.project(catalog.read_bytes(),(self.run/'pe-measured.json').read_bytes()))
        pr.alter(root/'protocol.py', (fieldmeta.OLD,gate.ROOTS))
        for name in ('intent_spec.py','verify_gate.py'):
            shutil.copyfile(HERE/name,root/name)
        shutil.copyfile(ROOT/'intent/model.py',root/'gate_model.py')
        a=(ROOT/'intent/perception.py').read_text()
        (root/'gate_history.py').write_text(once(a, 'from .model import', 'from gate_model import'))
        pr.alter(root/'control.py', ("'reach0','reach1',", "'reach0','reach1','intent0','intent1',"))
        # Read the same tickets after the original motion pass has attached successor evidence.
        call='    reach=reconcile.audit(p,j,ev,raw,records,summary)'
        pr.alter(root/'decode.py',(call+'\n',''),('    def counts(seat):',call+'\n    def counts(seat):'))
        pr.alter(root/'reconcile.py',
                 ('    return dict(schema=', '''    import verify_gate
    high = verify_gate.reconstruct(p, j, ev, raw, records, summary)
    return dict(intent=high, schema='''),
                 ("'sidecar count')", """'sidecar count')
    need({x.name for x in Path(folder).glob('intent*')} ==
         {'intent%d.jsonl'%i for i in range(count)}, 'gate sidecar count')"""))
        pr.alter(root/'diagnostic.py', ("    for prefix, field in", """    import verify_gate
    verify_gate.binding(d, manifest, e)
    for prefix, field in"""))

    def release(self, t, d, table, cap, begin):
        import project
        need(cap==2 and Path(project.__file__).resolve()==base.HERE/'project.py','release origin')
        func=transform(project.release,[
            ("schema='local-engineering/1'", "schema='"+self.tag+"-release/1'"),
            ("model=None,files=files", "model='"+self.tag+"/1',evaluation=files['eval.json'],"
             "observation=files['observation.json'],files=files"),
            ("eng=read(d/'engine.json')", "eng=image(read(d/'engine.json'))"),
            ("need(core==read(d/'inventory.json') and len(eng)==587,'release tree')",
             "verify_tree(t,read(d/'inventory.json'),core)\n    need(len(eng)==587,'engine size')"),
            ('    from protocol import profile','    patch(s,d,table)\n    from protocol import profile')],
            patch=self.readers, image=gate.image, verify_tree=verify_tree)
        func(t,d,'pair',[['a','b']],2,table,begin)

    def prepare(self, w, e):
        adapter = types.SimpleNamespace(workers=rebound(pr.workers,spec=self.spec),native=self.observe,
                                        release=self.release)
        return transform(prep.prepare,[
            ("'native-eval-claims'", repr(self.tag+'-claims')),
            ('base.compile_probe(t,src,','compile_both(t,src,'),
            ("projection.workers(t,e,c.read(d/'engine.json'),models)",
             "projection.workers(t,e,image(c.read(d/'engine.json')),models)"),
            ('        src = projection.native(d,t,trust)',
             '        install(t,run)\n        src = projection.native(d,t,trust)')],
            run=self.run, resolve=self.resolve,projection=adapter,spec=self.spec,compile_both=compile_both,
            image=gate.image,install=install)(w,e)

    def inspect(self, t, pin):
        reproduce=rebound(up.reproduce,spec=self.spec,observe=self.observe,readers=self.readers,
                          prep=types.SimpleNamespace(template=template))
        validate=rebound(up.validate_scope,spec=self.spec,diagnostic=self.diagnostic,
                         reproduce=reproduce,source_identity=self.identity)
        v=self.spec.load(t/'pending/request.json',pin)
        need(ctx.inventory(t/'pending')==dict(v['files'],**{'request.json':pin}), 'sealed inventory')
        method=transform(prep.inspect,[
            ('native-eval-release/1',self.tag+'-release/1'),('frozen-eval/1',self.tag+'/1'),
            ('    print(json.dumps(', '    validate(t,v,e)\n    print(json.dumps('),
            ('run=e[\'run\'],lanes=',"study=e['study'],collector=e['collector'],observation=v['observation'],"
             "run=e['run'],lanes=")],spec=self.spec,resolve=self.resolve,validate=validate)
        method(t,pin)
        import control
        gate.check_image(self.spec.load(t/'pending/build.json'))
        need(base.pin(t/'tree'/gate.DDA)==gate.LIVE, 'gate changed')
        with base.boot.prior.archive(1) as z:
            original=json.loads(z.read('evidence/pending/inventory.json'))
        for k in 'ab':
            verify_tree(t,original,control.read(t/'output'/k/'freeze.json')['inventory'])


def main():
    os.umask(0o077)
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('work',type=Path)
    sub=p.add_subparsers(dest='cmd',required=True)
    for cmd,fields in [('draft','run active out'), ('prepare','workspace draft pin'), ('inspect','t pin'),
                       ('verify','t pin approval'), ('pack','t pin approval dest')]:
        parser=sub.add_parser(cmd)
        for k in fields.split():
            parser.add_argument(k)
    a=p.parse_args()
    w=Window(a.work)
    if a.cmd=='draft':
        dest=Path(a.out)
        need(dest.parent==a.work and dest.resolve()==dest,'draft path')
        base.write(dest,w.draft(a.run,a.active))
        print('draft',base.pin(dest))
    elif a.cmd=='prepare':
        root=base.boot.root(a.workspace)
        plan=w.spec.load(Path(a.draft),a.pin)
        w.prepare(root,plan)
    elif a.cmd=='inspect':
        w.inspect(Path(a.t),a.pin)
    else:
        w.verify(Path(a.t),a.pin,a.approval,Path(a.dest) if a.cmd=='pack' else None)


if __name__=='__main__':
    main()
