"""Offline projection of native_eval's two-L private copy. No prepare, lock, grant or launch."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
EV = ROOT/'native_eval'
BASE = 'dad32efbf6744bee912c07e4cc9e8188be31284036460dc7ff630e30f835d405'
DDA = '0fc717482d4bf7c59f3293f77c39baf15b4a61d8d4e1e259474fab36422d108d'
API = {
    'route_context_capture/Capture.cs':'7953d4e9cf3259d2dbf268b53828eb2e8dfb113e3a68182861529037eaa94544',
    'route_context_port/RouteContextPort.cs':'01edbc10a29545cabc1ef1f98d1554d52b73cd9d421e1f8c58bd21d27a73f565',
    'route_context_capture/review.py':'490163f33a2552d8e1073f4eacf7bf72067e9447404f457abcfe9516d2d910e0',
    'validation_series/room_features.py':'8918973946a1bb6433a5558021f548ab555a8e1bc2656258e13cf4afbea74751',
}
MANAGED = {
    'Entry.cs':'2b1a786554e81d166b48d1fa620e87ecbcd84762b32afa4b3178ae72bf15c2e4',
    'Cleanup.cs':'42f989fdfbe2c0dc6aa4190de266a2834aa350db9970b4c143a559518d582762',
    'Resident.cs':'cb29206bc12aaa84ad79c31bb5fe2a8add60db64e2dbd9abbc62e9d92a3eac86',
    'HotPolicy.cs':'f62d14ea3b41c259d881e33d613db8b1851ed7c09bb5a18e19f8b940123badc9',
}


def pin(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def inventory(d):
    return {p.relative_to(d).as_posix():pin(p) for p in sorted(d.rglob('*')) if p.is_file()}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def base_pin():
    names = {p.name:pin(p) for p in EV.iterdir() if p.suffix in ('.cs','.json','.py')
             and not p.name.startswith('test_')}
    return hashlib.sha256((json.dumps(names,sort_keys=True,separators=(',',':'))+'\n').encode()).hexdigest()


require(base_pin() == BASE, '23530339 evaluation source')
sys.path.insert(0,str(EV))
import prepare_eval as prep
from prepare_eval import projection as pr, spec, base


def contract(d):
    require(prep.code_pin() == BASE and all(pin(ROOT/k) == v for k,v in API.items()), 'observation dependencies')
    ref = spec.load(d/'source.json')
    fields = ('GuardController','GuardDutyController','GuardSystem','HunterPatrol','ChoiceBridge','PatrolBridge')
    anchors = {Path(k).stem:v for k,v in ref['tree'].items()
               if '/EnemyAI/' in k and Path(k).stem in fields}
    require(set(anchors) == set(fields) and ref['dda'] == DDA and
            anchors['ChoiceBridge'] == ref['adapter'] == 'b65a62f0f67b2aabb65eef446502f6a31d9e2f8600399e7ecb715680d2a8a754'
            and anchors['HunterPatrol'] == 'b78428e628e05f06466d0b93f236c0410115b3f9a5de5988e6464802c93f10f5',
            'live route source')
    return dict(schema='route-reach6-api/1', upstream=BASE, dda=DDA, fields=anchors,
                sources=API, managed=MANAGED, slot='route.capture.reach6/1', side='route-reach6-side/1',
                observer={k:pin(HERE/k) for k in ('Reach.cs','reconcile.py','projector.py','verify.py')})


def managed(src, api):
    require(all(pin(src/k) == v for k,v in MANAGED.items()), 'managed anchors')
    for path in [ROOT/k for k in API if k.endswith('.cs')] + [HERE/'Reach.cs']:
        require(not (src/path.name).exists(), 'observer collision')
        shutil.copyfile(path,src/path.name)
    pr.alter(src/'Trust.cs', ('static class Trust {', 'static class Trust {\n    internal const string Reach="'+api+'";'))
    pr.alter(src/'Resident.cs', ('        int pick=n;', '''        Probe.ObserveRank(wire,side,origin);
        int pick=n;'''))
    pr.alter(src/'Entry.cs',
             ('int[] Stage(JsonElement job)', 'int[] Stage(JsonElement job,out object graph)'),
             ('Emit("graph",Binding.Graph(', 'Emit("graph",graph=Binding.Graph('),
             ('void Play(JsonElement job)', 'void Play(JsonElement job,TextWriter sink)'),
             ('int[] ids=Stage(job);', 'int[] ids=Stage(job,out var graph);'),
             ('        BeginLife(job,ids);', '''        BeginLife(job,ids);
        OpenReach(job,ids,graph,sink);'''),
             ('tick,ticket.GetProperty("seq").GetInt32());', '''tick,ticket.GetProperty("seq").GetInt32());
            reach.Confirm(ticket);'''))
    pr.alter(src/'Cleanup.cs',
             ('        Play(job);','        ObserveRound(index,port,sink=>Play(job,sink));'),
             ('        var counts=Counts();','        ReachEmpty();\n        var counts=Counts();'))
    for name in ('Retire.cs','ItemRoutines.cs','RoutineLease.cs'):
        require(pin(src/name) == pin(base.HERE/name), 'retirement code')


def readers(s, api):
    # Keep the original independent Layout and capture reader portable without importing a trainer.
    layout = (ROOT/'validation_series/room_features.py').read_text()
    review = (ROOT/'route_context_capture/review.py').read_text()
    join = '''import hashlib, json
from collections import deque
from evalspec import need, exact as same, raw as encode, head
require, validate = need, head.validate_input

def decode(b):
    return json.loads(b, object_pairs_hook=head.strict)

''' + layout[layout.index('def distances('):layout.index('def local_trace(')]
    join += pr.once(review[review.index('CHANNELS ='):], "d['source']=='hot/1'", "d['source']=='frozen-six/1'")
    (s/'reach_join.py').write_text(join)
    (s/'reach_id.py').write_text('API = '+repr(api)+'\n')
    shutil.copyfile(HERE/'reconcile.py',s/'reconcile.py')
    pr.alter(s/'control.py', ("['runtime','events',*judge107.CHANNELS]",
                              "['runtime','events','reach0','reach1',*judge107.CHANNELS]"),
             ('        i=len(self.admitted)\n        def live():', '''        i=len(self.admitted)
        import reconcile
        reconcile.inventory(self.w/'capture', i+int(not complete))
        def live():'''))
    pr.alter(s/'decode.py', ('    nerr=max(map(evaluate,records),default=0)', '''    nerr=max(map(evaluate,records),default=0)
    import reconcile
    reach=reconcile.audit(p,j,ev,raw,records,summary)'''),
             ("return dict(schema='native-eval-record/1',", "return dict(schema='route-context-record/1',reach=reach,"))
    pr.alter(s/'boundary.py',
             ("    records,ev=core.tapes(", """    import reconcile
    reconcile.inventory(d,count)
    records,ev=core.tapes("""),
             ('out.append(dict(evaluation=',"out.append(dict(reach=r['reach'],evaluation="))
    # Reserve a distinct future replay schema. Neither old grants nor ordinary eval releases are usable.
    pr.alter(s/'wavecheck.py', ("v['schema']=='native-eval-release/1'", "v['schema']=='route-context-release/1'"))
    (s/'evalguard.py').write_text('''def denied(*args, **kwargs):
    raise PermissionError("offline projection, no native approval")
reserve = launch = current = authority = denied
''')
    run = s/'run.py'
    text = run.read_text()
    run.write_text(text[:text.index('def main(digest,approval):')] +
                   'if __name__=="__main__": raise PermissionError("no launch entry")\n')
    for f in s.glob('*.py'):
        compile(f.read_bytes(),str(f),'exec')
    require((s/'protocol.py').read_bytes().split(b'def inspect_round(',1)[1] ==
            (base.HERE/'protocol.py').read_bytes().split(b'def inspect_round(',1)[1], 'clearance gate')


def scope(e, engine):
    spec.validate(e,engine)
    require(e['code'] == BASE and e['run'].startswith('ctx') and
            e['registry']['set'].startswith('ctxdev-') and len(e['seeds']) == 2 and
            all(x['role'] == 'L' for x in e['lanes'].values()), 'two L development only')


def project(w, e, pin_e, *, fixture_models=None):
    """Use a fresh offline scratch directory. Production drafts must resolve to published models."""
    require(w.resolve() == w and Path('/private/tmp') in w.parents and
            re.fullmatch(r'dda-resident\.[A-Za-z0-9]{8}',w.name) and
            w.stat().st_uid == os.getuid() and not w.stat().st_mode & 0o077 and not list(w.iterdir()), 'scratch')
    require(spec.key(e) == pin_e, 'draft pin')
    engine = prep.template()[1]
    scope(e,engine)
    fixture = fixture_models is not None
    require(fixture == (e['run'] == 'ctxfixture'), 'fixture scope')
    models = fixture_models if fixture else prep.resolve(e)
    d,_,_ = base.boot.prior.seed(w)
    api = contract(d)
    sys.path[:0] = [str(d/'source'),str(base.HERE)]
    import project as original
    require(Path(original.__file__).resolve() == base.HERE/'project.py', 'projection module')
    t = w/e['run']
    root = t/'pending'
    root.mkdir(parents=True,mode=0o700)
    base.write(root/'eval.json',e)
    shutil.copyfile(EV/'dependencies.json',root/'dependencies.json')
    trust,table = pr.workers(t,e,engine,models)
    src = pr.native(d,t,trust)
    s = original.project(t,d,table,True)
    pr.readers(s)
    managed(src,spec.key(api))
    readers(s,spec.key(api))
    manifest = dict(schema='route-context-source/1', fixture=fixture, api=api, evaluation=pin_e,
                    workers=table, managed=inventory(src), readers=inventory(s),
                    training=False, updates=0, authorized=False)
    base.write(root/'observation.json',manifest)
    return t
