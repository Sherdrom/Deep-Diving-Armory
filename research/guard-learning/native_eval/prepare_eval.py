"""Draft, stage and inspect a pair. No command in this module dispatches a worker."""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
SRC = HERE.parent
DEPENDENCIES = 'b841626aa2489888306e031464ceb5aac8980dc085e63a189967a4ef7e66c0cd'


def check_deps():
    data = (HERE/'dependencies.json').read_bytes()
    if hashlib.sha256(data).hexdigest()!=DEPENDENCIES:
        raise ValueError('dependency list')
    pins = json.loads(data)
    managed = {Path(k).name for k in pins if k.startswith('resident/') and k.endswith('.cs')}
    if {p.name for p in (SRC/'resident').glob('*.cs')}!=managed:
        raise ValueError('unsealed resident source')
    for name,pin in pins.items():
        if name=='hotcheck/HotPolicy.cs':
            # The live trainer now uses a different first-packet synchronization protocol.
            sealed = Path.home()/'Library/Application Support/Deep-Diving-Armory/ResearchArchives/resident-wave-0204-9f08b52693a45b46.zip'
            if sealed.is_symlink() or hashlib.sha256(sealed.read_bytes()).hexdigest()!='bb899d3e71bb2e89b79ee77b614dccefa3173c31f67707ecf014203633e5e434':
                raise ValueError('frozen policy bundle')
            with ZipFile(sealed) as z:
                data = z.read('evidence/run/pending/projected/HotPolicy.cs')
            if hashlib.sha256(data).hexdigest()!=pin:
                raise ValueError('frozen policy source')
            continue
        path = SRC/name
        if path.resolve()!=path or hashlib.sha256(path.read_bytes()).hexdigest()!=pin:
            raise ValueError('evaluation dependency mismatch '+name)


check_deps()
sys.path[:0] = [str(HERE),str(SRC/'scheduler')]
import projection
import series
import evalspec as spec
import evalguard
from projection import base,need


def code_pin():
    check_deps()
    need(DEPENDENCIES==spec.BASE,'dependency list mismatch')
    return spec.key({p.name:base.pin(p) for p in HERE.iterdir() if p.suffix in ('.py','.cs','.json') and not p.name.startswith('test_')})


def arm(text):
    if text in ('F','N'):
        return dict(role=text,published=None), None
    role,name,pin = text.split(':')
    need(role=='L' and spec.head.valid_sha(pin) and
         (re.fullmatch(series.FINISHED,name) or name=='finished-142V-yPgQgaF6.json'), 'not a published model')
    ref,cp,_ = series.load_parent(name,pin)
    pub = {k:ref[k] for k in ('file','pin','state','model','step','receipt')}
    return dict(role=role,published=pub),cp['model']


def template():
    with base.boot.prior.archive(0) as z:
        job, = json.loads(z.read('evidence/jobs.json'))
        engine = json.loads(z.read('evidence/engine.json'))
    return job,engine


def draft(run,path,pin,seeds,a,b):
    job,engine = template()
    e = dict(schema='native-eval/1',run=run,base=spec.BASE,code=code_pin(),
             registry=spec.load(path,pin),allow=pin,seeds=seeds,template=job,training=False,
             updates=0,engineRandomnessLocked=False,holdout=False,
             lanes={k:arm(text)[0] for k,text in zip(spec.LANES,(a,b))})
    spec.validate(e,engine)
    return e


def resolve(e):
    need(code_pin()==e['code'],'evaluation source changed')
    _,engine = template()
    spec.validate(e,engine)
    models = {}
    for k,desc in e['lanes'].items():
        pub = desc['published']
        item,model = arm('L:'+pub['file']+':'+pub['pin'] if pub else desc['role'])
        spec.exact(item,desc,'unpublished substitution')
        models[k] = model
    return models


def prepare(w,e):
    models = resolve(e)
    with evalguard.exclusive(series.ARCH/'scheduler'):
        evalguard.idle()
        need(not os.path.lexists(series.ARCH/'native-eval-claims'/(e['run']+'.json')), 'used run id')
        begin = time.monotonic()
        # Standalone template process isolates the historical import paths.
        if not (w/'template.json').is_file():
            need(not list(w.iterdir()),'new private workspace required')
            subprocess.run([sys.executable,'-I','-B','-S',SRC/'resident/bootstrap.py',w],
                           check=True,timeout=420)
        d,t = w/'pending',w/e['run']
        need(not t.exists(),'new release required')
        tpl = spec.load(w/'template.json')
        need(tpl['archives']==base.boot.prior.ARCHIVES,'template provenance')
        # Do not import staging code from an unauthenticated template.
        with base.boot.prior.archive(0) as z:
            for folder in ('source','projected'):
                prefix = 'evidence/'+folder+'/'
                expected = {k[len(prefix):]:spec.sha(z.read(k)) for k in z.namelist()
                            if k.startswith(prefix) and not k.endswith('/')}
                need({str(f.relative_to(d/folder)):base.pin(f) for f in (d/folder).rglob('*') if f.is_file()}
                     ==expected,'staged '+folder)
            for name in ('build.json','engine.json','Probe.build','jobs.json'):
                need((d/name).read_bytes()==z.read('evidence/'+name),'template input')
        sys.path[:0] = [str(d/'source'),str(base.HERE)]
        import control as c
        need(tpl['projected']==c.hashes(d/'projected') and tpl['sources']==c.hashes(d/'source')
             and tpl['original']==base.boot.prior.BASIS==c.key(c.baseline()), 'template change')
        t.mkdir(mode=0o700)
        (t/'pending').mkdir()
        base.write(t/'pending/eval.json',e)
        shutil.copyfile(HERE/'dependencies.json',t/'pending/dependencies.json')
        trust,table = projection.workers(t,e,c.read(d/'engine.json'),models)
        subprocess.run(['/bin/cp','-cR',w/'tree',t/'tree'],check=True,timeout=45)
        shutil.copytree(w/'bin',t/'bin')
        src = projection.native(d,t,trust)
        base.compile_probe(t,src,c.read(d/'build.json'),c.read(d/'Probe.build'))
        need(code_pin()==e['code'],'source drift')
        projection.release(t,d,table,len(e['seeds']),begin)
        return t


def inspect(t,pin):
    v = spec.load(t/'pending/request.json',pin)
    need(all((t/'pending'/k).resolve()==t/'pending'/k and base.pin(t/'pending'/k)==v0
             for k,v0 in v['files'].items()),'pending bytes')
    sys.path.insert(0,str(t/'pending/source'))
    import run
    run.validate(t,pin)
    need(v['schema']=='native-eval-release/1' and v['model']=='frozen-eval/1','private evaluation')
    e = spec.load(t/'pending/eval.json',v['evaluation'])
    resolve(e)
    for lane in spec.LANES:
        spec.worker(t/'output'/lane)
    import control as c
    need(c.key(c.inventory(t/'tree'))==v['tree'],'actual image')
    for lane in spec.LANES:
        p = t/'output'/lane
        z = spec.load(p/'freeze.json',v['table'][lane]['freeze'])
        need(z['base']==c.baseline() and z['entry']==base.pin(t/'tree/Probe.dll') and
             z['host']==base.pin(t/'tree/Probe') and z['observer']==v['helper'],'deploy identity')
    print(json.dumps(dict(request=pin,evaluation=v['evaluation'],run=e['run'],lanes=e['lanes'],
                    seeds=e['seeds'],allow=e['allow'],authorized=False),sort_keys=True))


def main():
    os.umask(0o077)
    cli = argparse.ArgumentParser(description=__doc__)
    sub = cli.add_subparsers(required=True,dest='command')
    d = sub.add_parser('draft')
    for k in ('registry','sha','run','a','b','out'):
        d.add_argument('--'+k,required=True)
    d.add_argument('--seeds',type=int,nargs='+',required=True)
    p = sub.add_parser('prepare')
    p.add_argument('workspace')
    p.add_argument('draft',type=Path)
    p.add_argument('pin')
    r = sub.add_parser('inspect')
    r.add_argument('trial',type=Path)
    r.add_argument('pin')
    opt = cli.parse_args()
    if opt.command=='draft':
        dest = Path(opt.out)
        need(dest.resolve()==dest and dest.parent.parent==Path('/private/tmp') and
             dest.parent.stat().st_uid==os.getuid() and not dest.parent.stat().st_mode&0o077,'private draft')
        e = draft(opt.run,Path(opt.registry),opt.sha,opt.seeds,opt.a,opt.b)
        base.write(dest,e)
        print('draft',spec.key(e))
    elif opt.command=='prepare':
        prepare(base.boot.root(opt.workspace),spec.load(opt.draft,opt.pin))
    else:
        inspect(opt.trial,opt.pin)


if __name__=='__main__':
    main()
