"""One isolated wave. This CLI has no approval writer, runtime or training command."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
from zipfile import ZipFile, ZIP_DEFLATED

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
UPSTREAM = '82c5cc52c9bab02673115777c486dfebeec9e3339dfe819ed1343c26237e4018'


def sha(f):
    return hashlib.sha256(f.read_bytes()).hexdigest()


def inputs():
    f = HERE/'upstream.json'
    if sha(f)!=UPSTREAM:
        raise ValueError('upstream list')
    files = json.loads(f.read_bytes())
    if {x.name for x in (ROOT/'resident').glob('*.cs')} != {
            Path(k).name for k in files if k.startswith('resident/') and k.endswith('.cs')}:
        raise ValueError('resident source set')
    for k,v in files.items():
        if (ROOT/k).is_symlink() or sha(ROOT/k)!=v:
            raise ValueError('upstream drift '+k)
    return {k:sha(HERE/k) for k in
            ('upstream.json','wave.py','gate.py','measure.py','verify.py','project_long.py')}


SOURCE = inputs()
import verify
import project_long as proj
from project_long import h, base, gate, need
from controller import read, save, digest, encode
key = gate.key
PYTHON = [sys.executable,'-I','-B','-S']


def parent():
    lib = base.boot.prior.LIB
    f = read(lib/'resident-finished-0348-bacca8d8af84b586.json',gate.PUBLISHED)
    archive = lib/f['archive']['file']
    need(f['schema']=='resident-finished/1' and f['status']=='PASS' and f['lastBatch']==348 and
         f['head']==dict(model=gate.MODEL,state=gate.STATE,step=219,cursor=12441) and
         sha(archive)==f['archive']['sha256']==gate.ARCHIVE, 'unpublished head')
    with ZipFile(archive) as z:
        r, state = z.read('evidence/receipt.json'), z.read(f['member'])
        need(digest(r)==f['receipt']==gate.RECEIPT and digest(state)==gate.STATE, 'archive members')
        a = json.loads(r)
        need(a['status']=='PASS_RESIDENT_TRAINING' and a['officialUpdates']==2 and
             a['authorization']==f['authorization'] and a['request']==f['request'] and
             a['training']['parent']==f['head'] and a['privateHead']==gate.STATE, 'unsigned parent')
        cp = h.learner._snapshot(json.loads(state))
        need(key(cp)==gate.STATE, 'checkpoint encoding')
        return cp


def draft(tag):
    return gate.study(tag, key(SOURCE))


def identity(w, plan):
    t = w/plan['run']
    need(plan == draft(t.name) and not os.path.lexists(t), 'source, plan or workspace')
    (t/'pending').mkdir(mode=0o700,parents=True)
    save(t/'pending/study.json', plan)
    save(t/'pending/sources.json', SOURCE)
    return t


def assemble(w,plan,begin):
    d = w/'pending'
    sys.path.insert(0,str(d/'source'))
    import control as c
    import project
    tpl = read(w/'template.json')
    need(tpl['archives']==base.boot.prior.ARCHIVES and tpl['projected']==c.hashes(d/'projected')
         and tpl['sources']==c.hashes(d/'source') and tpl['original']==c.key(c.baseline())
         and tpl['count']==4390, 'template')
    t = identity(w,plan)
    save(t/'pending/fork.json',dict(parent(),cursor=plan['cursor']))
    trust,table = proj.plans(d,t,plan['domain'])
    subprocess.run(['/bin/cp','-cR',w/'tree',t/'tree'],check=True,timeout=45)
    shutil.copytree(w/'bin', t/'bin')
    src = proj.native(d,t,trust,plan['domain'])
    base.compile_probe(t,src,c.read(d/'build.json'),c.read(d/'Probe.build'))
    def patch(s):
        proj.reader(s,plan['domain'])
        shutil.copyfile(HERE/'verify.py',s/'verify.py')
        sys.path.insert(0,str(s))
        need('protocol' not in sys.modules, 'loaded protocol')
    release = h.derive(project.release, [
        ("schema='local-engineering/1'", "schema='long-wave/1'"),
        ('model=None,files=files', "model='hot/1',privateUpdates=4,officialUpdates=0,parent="+repr(gate.STATE)+
         ",fork=files['fork.json'],study=files['study.json'],files=files"),
        ('    from protocol import profile', '    patch(s)\n    from protocol import profile')])
    release.__globals__['patch'] = patch
    release(t,d,'series',gate.GROUPS,4,table,begin)
    need(inputs()==SOURCE, 'changed during preparation')
    return t


def prepare(w, file, pin):
    begin = time.monotonic()
    plan = read(file,pin)
    need(encode(plan)==encode(draft(plan['run'])) and not any(w.iterdir()), 'fresh root and exact study')
    parent()
    subprocess.run([*PYTHON,base.HERE/'bootstrap.py',w],check=True,timeout=300)
    return assemble(w,plan,begin)


def reconstruct(t,v,plan):
    # Recreate source projections and jobs from the sealed archives, without a build or a game tree.
    with tempfile.TemporaryDirectory(prefix='lw-source-') as tmp:
        w = Path(tmp).resolve()/t.parent.name
        w.mkdir()
        d,_,_ = base.boot.prior.seed(w)
        sys.path.insert(0,str(d/'source'))
        import project
        import contract
        out = identity(w,plan)
        trust,table = proj.plans(d,out,plan['domain'])
        src = proj.native(d,out,trust,plan['domain'])
        s = project.project(out,d,table,True)
        proj.reader(s,plan['domain'])
        shutil.copyfile(HERE/'verify.py',s/'verify.py')
        for folder in (s,src):
            need(contract.hashes(folder)==contract.hashes(t/'pending'/folder.name), 'source projection '+folder.name)
        for name,item in table.items():
            actual = t/'output'/name
            need(v['table'][name]==dict(item,freeze=sha(actual/'freeze.json')) and
                 all(f.read_bytes()==(actual/f.name).read_bytes() for f in (out/'output'/name).iterdir()),
                 'projected slot '+name)


def inspect(t,pin):
    base.boot.root(str(t.parent))
    v = verify.checked(t,pin)
    plan = gate.validate(t,v,pin)
    need(plan==draft(t.name) and read(t/'pending/sources.json')==SOURCE and
         key(parent())==v['parent'] and not os.path.lexists(gate.spent(t)), 'stale study')
    reconstruct(t,v,plan)
    subprocess.run([*PYTHON,t/'pending/source/run.py','inspect',pin],check=True,timeout=160)
    print(encode(dict(request=pin,study=v['study'],root=str(t),fork=v['fork'],code=plan['code'],
                domain=plan['domain'], entry=read(t/'pending/build.json')['entry'],
                table=v['table'],runner=v['files']['source/run.py'],authorized=False)).decode().strip())


def pack(t,pin,approval,out):
    need(not os.path.lexists(out) and not list(t.glob('unit-*')) and not (t/'failed.json').exists()
         and read(gate.spent(t))==read(t/'claim.json'), 'failed, unclaimed or unfinished')
    def replay(script,root):
        return subprocess.check_output([*PYTHON,script,root,pin,approval],timeout=360)
    receipt = replay(HERE/'verify.py',t)
    with tempfile.TemporaryDirectory(dir=out.parent,prefix='.lw-') as tmp:
        zpath = Path(tmp)/'checked.zip'
        with ZipFile(zpath,'x',ZIP_DEFLATED,compresslevel=5) as z:
            files = [t/n for n in ['claim.json','complete.json','summary.json','spent.json','window.json']]
            for n in ('pending','hot','output','wave-a-b'):
                files.extend(f for f in sorted((t/n).rglob('*')) if f.is_file() and f.name!='dispatcher.lock')
            for f in files:
                need(not f.is_symlink() and f.suffix in
                     {'.cs','.c','.py','.registration','.sb','.json','.jsonl','.ready'}, 'file type '+f.name)
                data = f.read_bytes()
                need('\0' not in data.decode() and b'/Users/' not in data and b'PRIVATE KEY-----' not in data,
                     'nonportable evidence '+f.name)
                z.writestr('evidence/run/'+str(f.relative_to(t)),data)
            z.writestr('evidence/verify.py',(HERE/'verify.py').read_bytes())
            z.writestr('evidence/receipt.json',receipt)
            z.writestr('evidence/verify.sh',f'set -eu\npython3 -I -B -S verify.py run {pin} {approval}\n')
        with ZipFile(zpath) as z:
            z.extractall(tmp)
        e = Path(tmp)/'evidence'
        need(receipt==replay(e/'verify.py',e/'run'), 'relocated receipt')
        os.link(zpath,out)
    print('archive',sha(out),'receipt',digest(receipt))


def main(args):
    os.umask(0o077)
    if args==['pin']:
        print(key(SOURCE))
    elif len(args)==3 and args[0]=='draft':
        parent()
        plan = draft(args[1])
        save(Path(args[2]),plan)
        print(key(plan))
    elif len(args)==4 and args[0]=='prepare':
        prepare(base.boot.root(args[1]),Path(args[2]),args[3])
    elif len(args)==3 and args[0]=='inspect':
        inspect(Path(args[1]),args[2])
    elif len(args)==5 and args[0]=='pack':
        pack(Path(args[1]),args[2],args[3],Path(args[4]))
    else:
        raise ValueError('pin | draft TAG FILE | prepare EMPTY_ROOT FILE PLAN | inspect T REQUEST | pack T REQUEST APPROVAL ZIP')


if __name__=='__main__':
    main(sys.argv[1:])
