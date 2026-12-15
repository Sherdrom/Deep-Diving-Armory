"""Offline drafting, private staging, inspection and readback of two isolated W107 windows."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import types

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
LOCK = {
    'route_context_trial/trial.py':'8b83e69832bbd6e79851c3a584888d93e10fd3fa47e3649a2127eb9b09b92f1d',
    'route_context_trial/diagnostic.py':'48c02bb372e090b4465ff408b8902723ede96fb555049985084aa7f0ecf8a7bd',
    'route_context_trial/openings.py':'f0bdc8b4e689b77d9e7b3314a333392ef82405d8a4748dcf645c19c1ebb0802e',
    'route_context/branch.py':'9bfeeec0d0f1a0fbce8b5a2272572c6b2a37cd0a7f53233aba2e89965f7113e8',
    'route_context_cpu/RouteContextCpu.cs':'b7ad39a0afc75b8ecdcec569c83c83c8df20cc3c389265c7fb27168475223126',
}


def sources():
    for name, pin in LOCK.items():
        p = ROOT/name
        if p.resolve()!=p or hashlib.sha256(p.read_bytes()).hexdigest()!=pin:
            raise ValueError('source drift '+name)
    return dict(inputs=LOCK, collector={name:hashlib.sha256((HERE/name).read_bytes()).hexdigest()
                for name in ('collect.py','branch_spec.py')})


IDENTITY = sources()
sys.path[:0] = [str(HERE),str(ROOT/'route_context_trial'),str(ROOT/'route_context')]
import trial as up
from trial import base, ctx, need, once, pr, prep, rebound, transform
import branch_spec as ext
import branch

need(Path(branch.__file__).resolve()==ROOT/'route_context/branch.py', 'branch module')
key = up.spec.key
CODE = key(IDENTITY)


def portable_math():
    # No sys.path injection, legacy weights file, gradients or optimizer in the portable scorer.
    a = (ROOT/'route_context/branch.py').read_text()
    text = 'import head, math\n'+a[a.index('FEATURE ='):a.index('def attach(')]
    text += a[a.index('def validate('):a.index('def restore(')]
    text += a[a.index('def evaluate('):a.index('def log_gradient(')]
    # Only the one exact, already restored publication can be replayed.
    return once(text,"    head.restore(branch['base'],branch['anchor'])",
                "    require(head.digest(branch['base'])==branch['anchor']=="+repr(ext.PUBLICATION['state'])+
                ",'archived parent')\n    head.validate(branch['base']['model'])")


def publication_reader():
    text = (up.HERE/'diagnostic.py').read_text()
    text = once(text,"    refs = []","    from branch_spec import PUBLICATION")
    text = once(text, text[text.index('        if refs:'):text.index('        path = root/pack')],
                "        exact(pub, PUBLICATION, 'frozen 348 publication')\n")
    return once(text, "evaluation=key(e),allow=e['allow']", """evaluation=key(e),study=e['study'],collector=e['collector'],allow=e['allow']""")


def managed(src, tag, check):
    policy = src/'HotPolicy.cs'
    pr.alter(policy, ('"native-eval/1/"','"'+tag+'/1/"'), ('"eval-weights/1"','"'+tag+'-weights/1"'))
    if not check:
        return
    # Current pending ticket is synchronously checked once before Choose and again at Publish.
    shutil.copyfile(ROOT/'route_context_cpu/RouteContextCpu.cs',src/'RouteContextCpu.cs')
    pr.alter(src/'Capture.cs', ('    internal void Confirm(JsonElement ticket)', '''
    internal double[] Column(string binding)
    {
        Begin();
        var p = pending ?? throw new InvalidOperationException("missing pending column");
        Need(p.Binding==binding && tick()==p.Frame && live(p.Side), "column binding");
        failed = false;
        return p.Reach.ToArray();
    }

    internal void Confirm(JsonElement ticket)'''))
    pr.alter(src/'Reach.cs', ('    static Capture reach;', '''    static Capture reach;
    internal static double[] Column(string binding) => reach.Column(binding);'''))
    pr.alter(src/'Resident.cs', ('policy.Choose(doc.RootElement,Count,ticket,publish)',
                                 'policy.Choose(doc.RootElement,Count,ticket,publish,Probe.Column(ticket.binding))'))
    pr.alter(policy,
        ('readonly Residual scorer;', 'readonly RouteContextCpu scorer;\n    readonly bool constant;'),
        ('''        scorer=new Residual(Encoding.UTF8.GetBytes(p.GetProperty("weights").GetString()),
                            p.GetProperty("model").GetString());''',
         '''        string column=p.GetProperty("column").GetString();
        constant=column=="C";
        Resident.Check(column==(game.EndsWith("-a-"+index+"-L",StringComparison.Ordinal)?"R":"C"),
                       "branch role");
        scorer=new RouteContextCpu(Encoding.UTF8.GetBytes(p.GetProperty("snapshot").GetString()),
            p.GetProperty("branch").GetString(),"'''+ext.PUBLICATION['state']+'''",p.GetProperty("model").GetString());'''),
        ('Action<string,object> emit)', 'Action<string,object> emit, double[] column)'),
        ('var e=scorer.Evaluate(rows,mask,draw);','''Resident.Check(column.Length==rows.Length && column.All(v=>v>0 && v<=1),"true reach");
        if(constant) Array.Fill(column,0.25);
        var e=scorer.Evaluate(rows,mask,column,draw);'''))


class Window:
    def __init__(self, mode):
        self.mode = mode
        self.prefix = ext.PREFIX[mode]
        self.tag = 'route-branch-'+mode
        self.claim = self.prefix+'-claim.json'
        self.spec = types.ModuleType(self.tag+'_contract')
        exec(compile(self.contract(),self.tag+'-contract','exec'),vars(self.spec))
        self.diagnostic = types.ModuleType(self.tag+'_publication')
        exec(compile(self.rename(publication_reader()),self.tag+'-publication','exec'),vars(self.diagnostic))

    def rename(self, text):
        return (text.replace('route-context-',self.tag+'-').replace('context-claim.json',self.claim)
                .replace('frozen-eval/1',self.tag+'/1'))

    def identity(self):
        return dict(window=self.mode, sources=sources())

    def contract(self):
        a = up.contract_text()
        need(a.count("native-eval/1/")==2,'draw sites')
        a = a.replace("native-eval/1/",self.tag+'/1/')
        for old,new in (
            ("SCOPE = 'route-context-development'", "import branch_spec as ext\nSCOPE = "+repr(self.tag)),
            ("'ctx[0-9a-f]{12}'",repr(self.prefix+'[0-9a-f]{12}')),
            ('registry allow seeds lanes template','registry allow seeds lanes template study extension collector'),
            ("need(models and len(set(models))==len(models), 'require L and distinct policies')",
             "ext.validate(e,"+repr(self.mode)+","+repr(CODE)+")"),
            ("b['step']-a['step'] in (1,2)", "a==b"),
            ("'eval-weights/1'", repr(self.tag+'-weights/1')),
            ('pkt = packet(game,i,pub,model)', 'pkt = ext.packet(e,lane,packet(game,i,pub,model))'),
            ('    return a\n\n\ndef worker', '    return ext.attach_side(p,j,a,load)\n\n\ndef worker'),
            ("head.forward(json.loads(a['weights']),rows,mask)",'ext.forward(a,i,rows,mask)')):
            a = once(a,old,new)
        if self.mode=='check':
            a = once(a,"'frozen-six/1'","'frozen-branch/1'")
        return self.rename(a)

    def resolve(self, e):
        need(sources()==IDENTITY, 'collector changed')
        return rebound(up.resolve,spec=self.spec,diagnostic=self.diagnostic)(e)

    def draft(self, run, evidence=()):
        s = self.spec
        pub = ext.PUBLICATION
        ref, cp, n = prep.series.load_parent(pub['file'],pub['pin'])
        need(n==348 and ref==dict(pub,cursor=12441),'publication identity')
        initial = branch.attach(cp,pub['state'],8)
        receipt, snapshots = None, {}
        if self.mode=='check':
            need(len(evidence)==6,'expected receipt SHA, R SHA, C SHA (path and digest per file)')
            receipt = s.load(Path(evidence[0]),evidence[1])
            for lane, path, digest in zip('ab',evidence[2::2],evidence[3::2]):
                f = Path(path)
                need(f.resolve()==f and f.is_file() and f.stat().st_size<=65536,'snapshot path')
                snapshots[lane] = branch.restore(f.read_bytes(),digest,pub['state'])
        else:
            need(not evidence,'no training artifacts in fit')
        extension = dict(initial=initial,snapshots=snapshots,receipt=receipt)
        study = ext.terms(self.mode,extension)
        build = transform(up.draft, [
            ("schema='route-context-draft/1'","schema='"+self.tag+"-draft/1',study=study,extension=extension,collector=CODE")],
            spec=s, diagnostic=self.diagnostic, study=study, extension=extension, CODE=CODE)
        label = 'L:'+pub['file']+':'+pub['pin']
        return build(run,label,label)

    def observe(self,d,t,trust):
        src = rebound(up.observe,spec=self.spec,source_identity=self.identity)(d,t,trust)
        managed(src,self.tag,self.mode=='check')
        return src

    def verifier(self):
        a = (up.CTX/'verify.py').read_text()
        a = once(a,'    # Verify the tree',"""    need(not fixture, 'native evidence required')
    # Verify the tree""")
        a = once(a,"evaluation=v['evaluation'], allow=e['allow']",
                 "evaluation=v['evaluation'], study=e['study'], collector=e['collector'], allow=e['allow']")
        a = once(a,"e['run'].startswith('ctx')", "e['run'].startswith("+repr(self.prefix)+")")
        a = once(a,"manifest['api']['observer']['verify.py']", "manifest['readers']['verify.py']")
        a = once(a,"status='BCL_ONLY' if fixture else 'DIAGNOSTIC_ONLY',",
                 "status="+repr('FIT_CAPTURE_ONLY' if self.mode=='fit' else 'CHECK_EXECUTION_ONLY')+
                 ",study=e['study'],collector=e['collector'],evaluation=v['evaluation'],")
        a = once(a,"    s.exact(v,s.load", """    need(v['delay']==4 and set(v['table'])=={'a','b'},'two workers')
    s.exact(v,s.load""")
        a = once(a,"    proof = None","""    s.validate(e,s.load(root/'engine.json'))
    origin = manifest['api']['trial']
    need(origin['window']==e['study']['window'] and s.key(origin['sources'])==e['collector'],'source binding')
    proof = None""")
        # Retain tape() only for independent BCL unit tests. No fixture verification mode is callable.
        a = once(a,"mode in ('fixture','native')","mode=='native'")
        return self.rename(a)

    def finalize(self, root):
        for file in ('run.py','evalguard.py','boundary.py','decode.py','wavecheck.py'):
            p = root/file
            p.write_text(self.rename(p.read_text()))
        (root/'diagnostic.py').write_text(self.rename(publication_reader()))
        (root/'branch.py').write_text(portable_math())
        shutil.copyfile(HERE/'branch_spec.py',root/'branch_spec.py')
        (root/'verify.py').write_text(self.verifier())
        if self.mode=='check':
            pr.alter(root/'reach_join.py', ("'frozen-six/1'","'frozen-branch/1'"))
        pr.alter(root/'reconcile.py', ('    joined = []',"""    same(packet['_side'],sha,'changed sidecar')
    joined = []"""))
        for f in ('run.py','diagnostic.py'):
            pr.alter(root/f, ("'eval-claim.json'", "'eval-claim.json','context-claim.json'"))

    def readers(self, root,d,table):
        patch = transform(up.readers,[
            ("    for f in root.glob('*.py'):", "    finalize(root)\n    for f in root.glob('*.py'):"),
            ("schema='route-context-source/1'", "schema='"+self.tag+"-source/1'")],
            finalize=self.finalize, spec=self.spec, contract_text=self.contract, source_identity=self.identity)
        patch(root,d,table)

    def release(self,t,d,table,cap,begin):
        method = transform(up.release, [('route-context-release/1',self.tag+'-release/1'),
                                         ('frozen-eval/1',self.tag+'/1')], readers=self.readers)
        method(t,d,table,cap,begin)

    def prepare(self,w,e):
        adapter = types.SimpleNamespace(workers=rebound(pr.workers,spec=self.spec),native=self.observe,release=self.release)
        return transform(prep.prepare,[("'native-eval-claims'",repr(self.tag+'-claims'))],
                         resolve=self.resolve,projection=adapter,spec=self.spec)(w,e)

    def inspect(self,t,pin):
        reproduce = rebound(up.reproduce,spec=self.spec,observe=self.observe,readers=self.readers)
        validate = rebound(up.validate_scope,spec=self.spec,diagnostic=self.diagnostic,reproduce=reproduce,
                           source_identity=self.identity)
        v = self.spec.load(t/'pending/request.json',pin)
        need(ctx.inventory(t/'pending')==dict(v['files'],**{'request.json':pin}), 'sealed inventory')
        method = transform(prep.inspect,[
            ('native-eval-release/1',self.tag+'-release/1'), ('frozen-eval/1',self.tag+'/1'),
            ('    print(json.dumps(', '    validate(t,v,e)\n    print(json.dumps('),
            ("run=e['run'],lanes=", "study=e['study'],collector=e['collector'],observation=v['observation'],run=e['run'],lanes=")],
            spec=self.spec, resolve=self.resolve, validate=validate)
        method(t,pin)

    def verify(self,t,pin,approval,dest=None):
        import archive_eval
        import subprocess
        root = t/'pending/source'
        v = self.spec.load(t/'pending/request.json',pin)
        need(v['schema']==self.tag+'-release/1' and
             ctx.pin(root/'verify.py')==v['files']['source/verify.py']==self.spec.sha(self.verifier().encode()),
             'private verifier mismatch')
        if dest is None:
            subprocess.run([sys.executable,'-I','-B','-S',root/'verify.py','native',t,pin,approval],
                           check=True,timeout=240)
            return
        need(dest.resolve()==dest and dest.name==self.tag+'-'+t.name+'.zip' and
             dest.parent.stat().st_uid==os.getuid() and not dest.parent.stat().st_mode&0o077,'private ZIP')
        make = transform(archive_eval.make,[
            ("'-S',script,folder","'-S',script,'native',folder"),
            ("'eval-claim.json'",repr(self.claim)),
            ('review_eval.py run ','verify.py native run '),
            ("receipt = check(HERE/'review_eval.py',t)","receipt = check(HERE/'verify.py',t)"),
            ("files['review_eval.py'] = (HERE/'review_eval.py').read_bytes()","files['verify.py'] = (HERE/'verify.py').read_bytes()"),
            ("check(root/'review_eval.py',root/'run')","check(root/'verify.py',root/'run')")],HERE=root)
        make(t,pin,approval,dest)


def main():
    os.umask(0o077)
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('mode',choices=ext.PREFIX)
    sub = cli.add_subparsers(dest='action',required=True)
    for command,args in [('draft','run out'), ('prepare','workspace draft pin'),
                         ('inspect','trial pin'), ('verify','trial pin approval'),('pack','trial pin approval dest')]:
        parser = sub.add_parser(command)
        for arg in args.split():
            parser.add_argument(arg)
        if command=='draft':
            parser.add_argument('evidence',nargs='*',metavar='FILE_OR_SHA')
    a = cli.parse_args()
    window = Window(a.mode)
    if a.action=='draft':
        f = Path(a.out)
        need(f.resolve()==f and f.parent.parent==Path('/private/tmp') and
             f.parent.stat().st_uid==os.getuid() and not f.parent.stat().st_mode&0o077,'private draft')
        e = window.draft(a.run,a.evidence)
        base.write(f,e)
        print(json.dumps(dict(draft=key(e),collector=CODE,study=e['study']),sort_keys=True))
    elif a.action=='prepare':
        w = base.boot.root(a.workspace)
        need(not any(w.iterdir()),'new private workspace required')
        window.prepare(w,window.spec.load(Path(a.draft),a.pin))
    elif a.action=='inspect':
        window.inspect(Path(a.trial),a.pin)
    else:
        window.verify(Path(a.trial),a.pin,a.approval,Path(a.dest) if a.action=='pack' else None)


if __name__=='__main__':
    main()
