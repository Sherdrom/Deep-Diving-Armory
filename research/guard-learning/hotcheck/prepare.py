"""Project the finite N harness into a pinned learned-policy run."""
import hashlib
import inspect
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
import zipfile

HERE = Path(__file__).resolve().parent
SRC = HERE.parent
sys.path[:0] = [str(HERE), str(SRC/'resident')]
import build as base
from build import once, need
import learner

GROUPS = [['w1a', 'w1b'], ['w2a', 'w2b'], ['w3a', 'w3b']]
FINISHED = 'b0cbc7f205d8dcb83755b26014a5461291db3ae49bf0be4c694a50da0dcab301'
STATE = 'ff3b572cbb37f310a824475188b93d4e6582ea88360fd6a397196d3f9fd4a17f'
MODEL = 'c6ee540b5cc33e938925ce52609f83e12bb5901822fca2be7d303da13c660f0b'


def parent():
    archive = Path.home()/'Library/Application Support/Deep-Diving-Armory/ResearchArchives'
    f = archive/'finished-142V-yPgQgaF6.json'
    need(base.pin(f) == FINISHED, 'run 142')
    subprocess.run([sys.executable, '-I', '-B', '-S', SRC/'validation134/review.py', f, FINISHED],
                   check=True, timeout=90, stdout=subprocess.DEVNULL)
    upload = json.loads(f.read_bytes())['update']
    z = archive/upload['file']
    need(base.pin(z) == upload['sha256'], 'update bundle')
    with zipfile.ZipFile(z) as bundle:
        data = bundle.read(upload['paths']['state'])
        need(hashlib.sha256(data).hexdigest() == STATE, 'parent state')
        cp = learner._snapshot(json.loads(data))
        need((cp['policy'], cp['step'], cp['cursor']) == (MODEL, 23, 793), 'parent head')
        return cp


def alter(file, changes):
    a = file.read_text()
    for old, new in changes:
        a = once(a, old, new)
    if file.suffix == '.py':
        compile(a, str(file), 'exec')
    file.write_text(a)


def derive(fn, changes):
    # The native base and historical readers remain byte-identical on disk.
    code = inspect.getsource(fn)
    for old, new in changes:
        code = once(code, old, new)
    ctx = dict(fn.__globals__)
    exec(compile(code, inspect.getfile(fn), 'exec'), ctx)
    return ctx[fn.__name__]


def native(d, t, trust):
    src = base.managed(d, t, trust)
    shutil.copyfile(HERE/'HotPolicy.cs', src/'HotPolicy.cs')
    core = (SRC/'policy110/Residual.cs').read_text().split('// Use one adapter')[0]
    need('sealed class Residual' in core and 'DecisionPort' not in core, 'native scorer')
    (src/'Scorer.cs').write_text(core)
    alter(src/'Resident.cs', [
        ('readonly string game;', 'readonly string game;\n    readonly HotPolicy policy;'),
        ('App.SetData("eval120.learned",false);',
         'policy=new HotPolicy(game,index);\n        App.SetData("eval120.learned",true);'),
        ('App.GetData("eval120.learned") is false', 'App.GetData("eval120.learned") is true'),
        ('source="native-route-v6",authorized=false', 'source="hot/1",packet=policy.Packet,authorized=false'),
        ('publish("proposal",new {ticket,mask=Enumerable.Repeat(true,legal.Length).ToArray(),sample=(object)null});',
         'int pick=policy.Choose(doc.RootElement,Count,ticket,publish);'),
        ('source="native-route-v6",n=++Count,nIndex=n,original,index=n,target=original',
         'source="hot/1",n=++Count,nIndex=n,original,index=pick,target=pick<0?0:legal[pick]'),
        ('return n;', 'return pick;'),
        ('episode,requests,cursor=0', 'episode,requests,cursor=requests')])
    return src


def pair_gate(src):
    # Leave the standalone and single-pair protocols byte-identical.
    shutil.copyfile(HERE/'PairGate.cs',src/'PairGate.cs')
    pause = '        Resident.Pause(index,game,decisions,emit);'
    alter(src/'Cycle.cs', [(pause, '        if(index==0) PairGate.Join(game);\n'+pause)])


def readers(s, official=False, cap=2):
    groups = [['a', 'b']] if official else GROUPS
    schema = 'resident-training/1' if official else 'local-hotcheck/1'
    scope = 'resident-training' if official else 'disposable-validation'
    budget = ("v['privateUpdates']==0 and v['officialUpdates']==v['cap']" if official else
              "v['privateUpdates']==6 and v['officialUpdates']==0")
    if official:
        shutil.copyfile(HERE/'lease.py', s/'lease.py')
    for f in [HERE/'learner.py', HERE/'broker.py', HERE/'hot.py',
              SRC/'scheduler/controller.py', SRC/'policy110/head.py']:
        need(not (s/f.name).exists(), 'reader collision '+f.name)
        shutil.copyfile(f, s/f.name)
    alter(s/'run.py', [
        ('def schedule(mode):', "def schedule(mode):\n    if mode=='series':return "+repr(groups)+","+str(cap)),
        ("'local-engineering/1'", repr(schema)),
        ("v['model'] is None and v['cap'] in (1,2)", "v['mode']=='series' and v['model']=='hot/1' and v['cap']=="+str(cap)+" and "
         "v['fork']==v['files']['fork.json'] and "+budget),
        ('-{n}-{i}-N','-{n}-{i}-L')])
    alter(s/'control.py', [
        ("    def stage(self):", "    def stage(self):\n        if not self.broker.start_ready(self):return False"),
        ("            self.check('private.ready')", "            self.broker.deliver(self,0)\n            self.check('private.ready')"),
        ('        self.sent=now()', '        self.broker.barrier(self,i,records,sample,status)\n        self.sent=now()')])
    if official and cap == 2:
        request = "        if not request.exists():return"
        alter(s/'control.py', [(request, "        if i==0 and not self.broker.clear_ready(self,cwd):return\n"+request)])
    alter(s/'waves.py', [
        ('import threading','import threading\nimport broker'),
        ('    front=Front()', '    front=Front()\n    class Session(base):pass'),
        ('    data=[]', '    Session.broker=broker.Broker(t,v)\n    data=[]'),
        ('r=run_wave(base,t,labels,front,stop)', 'Session.broker.wait(2*len(data))\n            r=run_wave(Session,t,labels,front,stop)'),
        ('        result=wavecheck.summary(v,data)', '        Session.broker.done()\n        result=wavecheck.summary(v,data)'),
        ("        c.lock(t/'failed.json'", "        Session.broker.abort(ex)\n        Session.broker.thread.join(2)\n        c.lock(t/'failed.json'")])
    alter(s/'wavecheck.py', [
        ("('pair','duo')", "('pair','duo','series')"),
        ("v['model'] is None", "v['model']=='hot/1' and "+budget),
        ("x['draws']==0", "x['draws']==x['new']")])
    alter(s/'protocol.py', [
        ("'resident-n/1'", "'resident-l-check/1'"),
        ("'native-residency-development'", repr(scope)),
        ("training=False,model=None", "training=False,model='hot/1'")])
    alter(s/'boundary.py', [
        ('import json', 'import json\nimport hot'),
        ("o['model'] is None", "o['model']=='hot/1'"),
        ("j['arm']=='N' and j['source']=='native-route-v6'", "j['arm']=='L' and j['source']=='hot/1'"),
        ("j['model'] is None and j['stream'] is None", "j['model']=='hot/1' and j['stream']['slot'] in (0,1)"),
        ("r['stats']['draws']==0", "r['stats']['draws']==len(r['requests'])"),
        ("q['sample'] is None", "q['sample'] is not None"),
        ('out.append(dict(job=keys[i]', "out.append(dict(episodeData=hot.episode(p,o['jobs'][i],r),job=keys[i]")])
    alter(s/'audit122.py', [
        ("source='native-route-v6',authorized=False", "source='hot/1',packet=pin(p/f'packet{index}.json'),authorized=False"),
        ('requests=n,cursor=0', 'requests=n,cursor=n')])
    alter(s/'decode.py', [
        ("need(j['arm']=='N'", "need(j['arm']=='L'"),
        ('    model=None', '    import hot\n    model=hot.snapshot(p,j)')])
    alter(s/'journal.py', [
        ("        raise ValueError('N only')",
         "        import hot\n        need(j['arm']=='L' and rank['pick']['status']=='external','native routing')\n"
         "        idx,err=hot.check(model,i,values,mask,proposal['sample'])")])


def main(w, tag, config=None):
    os.umask(0o077)
    begin = time.monotonic()
    d, t = w/'pending', w/tag
    need(re.fullmatch('[a-z][a-z0-9]{1,15}', tag) and not t.exists(), 'new run id')
    sys.path.insert(0, str(d/'source'))
    import control as c
    import project
    tpl = c.read(w/'template.json')
    need(tpl['archives'] == base.boot.prior.ARCHIVES and tpl['projected'] == c.hashes(d/'projected')
         and tpl['sources'] == c.hashes(d/'source') and tpl['original'] == c.key(c.baseline()), 'template')
    if config is None:
        cap = 2
        cp = parent()
        cp['cursor'] = 2**44 + int(c.key([w.name, tag])[:8], 16)*2**16
        groups, scope, schema = GROUPS, 'disposable-validation', 'local-hotcheck/1'
        fields = "privateUpdates=6,officialUpdates=0,parent='"+STATE+"',"
    else:
        cp = learner._snapshot(config['checkpoint'])
        auth = config['authorization']
        cap = config['pairs']
        need(type(cap) is int and cap in (1,2), 'pair capacity')
        need(config['state'] == c.key(cp) and auth['wave'] >= 1, 'formal checkpoint')
        groups, scope, schema = [['a','b']], 'resident-training', 'resident-training/1'
        fields = ("privateUpdates=0,officialUpdates="+str(cap)+",parent=files['fork.json'],"
                  "authorization="+repr(auth)+",")
    p = t/'pending'
    p.mkdir(parents=True)
    c.lock(p/'fork.json', cp)
    plan = derive(base.worker_plans, [
        ("'native-residency-development'", repr(scope)),
        ('-{label}-{i}-N', '-{label}-{i}-L'),
        ('ordinal=i,scope=tag,episode=game', "ordinal=i,scope=tag,episode=game,arm='L',source='hot/1',"
         "model='hot/1',stream=dict(slot=wave.index(label))"),
        ("schema='resident-n/1'", "schema='resident-l-check/1',model='hot/1'"),
        ('training=False,model=None', "training=False,model='hot/1'")])
    trust, table = plan(d, t, groups, cap)
    subprocess.run(['/bin/cp', '-cR', w/'tree', t/'tree'], check=True, timeout=45)
    shutil.copytree(w/'bin', t/'bin')
    src = native(d, t, trust)
    if config is not None and cap == 2:
        pair_gate(src)
    base.compile_probe(t, src, c.read(d/'build.json'), c.read(d/'Probe.build'))
    release = derive(project.release, [
        ("schema='local-engineering/1'", "schema="+repr(schema)),
        ('model=None,files=files', "model='hot/1',"+fields+"fork=files['fork.json'],files=files"),
        ('    from protocol import profile', "    patch(s)\n    from protocol import profile")])
    release.__globals__['patch'] = lambda s: readers(s, config is not None, cap)
    release(t, d, 'series', groups, cap, table, begin)


if __name__ == '__main__':
    need(len(sys.argv) in (3,5), 'workspace, tag, optional pinned training input')
    config = None
    if len(sys.argv) == 5:
        raw = Path(sys.argv[3]).read_bytes()
        need(hashlib.sha256(raw).hexdigest() == sys.argv[4], 'input changed')
        config = json.loads(raw)
    main(base.boot.root(sys.argv[1]), sys.argv[2], config)
