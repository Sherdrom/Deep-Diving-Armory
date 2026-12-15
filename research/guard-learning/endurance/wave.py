"""Prepare and audit a single bounded endurance wave. Only the separately sealed entry launches."""
import codecs
import hashlib
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
from zipfile import ZipFile, ZIP_DEFLATED

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from projection import BASE, TAP, SCHEMA, Projection, old, delta, derive, key, need, sha, verifier
from controller import read, save, digest

PYTHON = old.PYTHON


def inputs():
    need(key(old.inputs())==BASE, 'historical drift')
    return dict(base=BASE, runtimeTap=TAP, **delta.sources(),
                **{k:sha(HERE/k) for k in ('wave.py','projection.py')})


SOURCE = inputs()
checked = derive(old.verify.checked,[("'long-wave/1'",repr(SCHEMA))])


class Case:
    """Bind capacity once, including the external grant, the private launcher and its reader."""
    def __init__(self,cap):
        self.proj = proj = Projection(cap)
        self.gate = gate = proj.gate
        self.draft = lambda tag: gate.study(tag,key(SOURCE))
        self.identity = derive(old.identity,[], draft=self.draft,SOURCE=SOURCE)
        bindings = dict(gate=gate, proj=proj, SOURCE=SOURCE, draft=self.draft, identity=self.identity,
                        inputs=inputs, verify=SimpleNamespace(checked=checked))
        finish = ("shutil.copyfile(HERE/'verify.py',s/'verify.py')", "proj.finish(s)")
        self.assemble = derive(old.assemble, [
            finish,
            ("long-wave/1",SCHEMA),
            ("    release = h.derive(project.release, [", """    proj.install(t,d,c)
    release = h.derive(project.release, [
        ("eng['Probe.dll']=flags['entry']", "eng['Probe.dll']=flags['entry']\\n    eng['Probe']=flags['host']"),
        ("core==read(d/'inventory.json')", "core==read(p/'host.json')['deployed']"),"""),
            ("privateUpdates=4,",f"privateUpdates={cap},"),
            ("gate.GROUPS,4,table",f"gate.GROUPS,{cap},table")], **bindings)
        self.prepare = derive(old.prepare,[],assemble=self.assemble,**bindings)
        self.reconstruct = derive(old.reconstruct,[finish],**bindings)
        self.inspect = derive(old.inspect,[
            ("domain=plan['domain'], entry=", """domain=plan['domain'], cap=plan['cap'], limits=plan['limits'],
                hostProof=read(t/'pending/host.json'), entry=""")],reconstruct=self.reconstruct,**bindings)


def review(t,pin,approval):
    v=checked(t,pin)
    need(v['files']['source/verify.py']==digest(verifier().encode()),'wrong portable verifier')
    return subprocess.check_output([*PYTHON,t/'pending/source/verify.py',t,pin,approval],timeout=1200)


def archive_member(z,f,k):
    """One streaming pass over the exact archived bytes, including split UTF-8 and redaction markers."""
    need(f.suffix in {'.cs','.c','.py','.registration','.sb','.json','.jsonl','.ready'}
         and f.is_file() and not f.is_symlink() and f.stat().st_nlink==1,'nonportable '+f.name)
    markers=(b'\x00',b'/Users/',b'PRIVATE KEY-----')
    carry=max(map(len,markers))-1
    check=codecs.getincrementaldecoder('utf8')()
    h=hashlib.sha256()
    tail=b''
    with f.open('rb') as src, z.open('evidence/run/'+k,'w',force_zip64=True) as out:
        for block in iter(lambda:src.read(1<<20), b''):
            check.decode(block)
            data=tail+block
            need(not any(m in data for m in markers),'unsafe evidence '+f.name)
            tail=data[-carry:]
            h.update(block)
            out.write(block)
        check.decode(b'',final=True)
    return h.hexdigest()


def pack(t,pin,approval,dest):
    # Live sign-off has already run. Audit the actual ZIP payload once, in an empty root.
    # Compare its entire file list and content with the source, before and after replay.
    v=checked(t,pin)
    lease=Projection(v['cap']).gate
    need(not os.path.lexists(dest) and not list(t.glob('unit-*')) and not (t/'failed.json').exists()
         and (t/'complete.json').is_file() and read(lease.spent(t))==read(t/'claim.json'),'not complete')

    def members():
        for k in ('claim.json','complete.json','summary.json','spent.json','window.json'):
            yield t/k
        for k in ('pending','hot','output','wave-a-b'):
            need(not (t/k).is_symlink(),'linked root')
            for f in sorted((t/k).rglob('*')):
                need(not f.is_symlink(),'link in evidence')
                if f.is_file() and f.name!='dispatcher.lock':
                    yield f

    with tempfile.TemporaryDirectory(dir=dest.parent,prefix='.endurance-') as tmp:
        path=Path(tmp)/'payload.zip'
        hashes={}
        with ZipFile(path,'x',ZIP_DEFLATED,compresslevel=5) as z:
            for f in members():
                k=f.relative_to(t).as_posix()
                hashes[k]=archive_member(z,f,k)
            z.writestr('evidence/verify.py',verifier())
            z.writestr('evidence/verify.sh',f'set -eu\npython3 -I -B -S verify.py run {pin} {approval}\n')
        with ZipFile(path) as z:
            z.extractall(tmp)
        e=Path(tmp)/'evidence'
        need(sha(e/'verify.py')==v['files']['source/verify.py'] and
             {f.relative_to(e/'run').as_posix():sha(f) for f in (e/'run').rglob('*') if f.is_file()}==hashes,
             'transport drift')
        receipt=subprocess.check_output([*PYTHON,e/'verify.py',e/'run',pin,approval],timeout=1200)
        need({f.relative_to(t).as_posix():sha(f) for f in members()}==hashes,'live evidence changed')
        with ZipFile(path,'a',ZIP_DEFLATED) as z:
            z.writestr('evidence/receipt.json',receipt)
        with ZipFile(path) as z:
            need(z.read('evidence/receipt.json')==receipt,'receipt write')
        os.link(path,dest)
    print('archive',sha(dest),'receipt',digest(receipt))


def main(args):
    os.umask(0o077)
    if args==['pin']:
        print(key(SOURCE))
    elif len(args) in (3,4) and args[0]=='draft':
        case=Case(int(args[3]) if len(args)==4 else 20)
        old.parent()
        plan=case.draft(args[1])
        save(Path(args[2]),plan)
        print(key(plan))
    elif len(args)==4 and args[0]=='prepare':
        path=Path(args[2])
        Case(read(path,args[3])['cap']).prepare(old.base.boot.root(args[1]),path,args[3])
    elif len(args)==3 and args[0]=='inspect':
        t=Path(args[1])
        Case(checked(t,args[2])['cap']).inspect(t,args[2])
    elif len(args)==4 and args[0]=='verify':
        sys.stdout.buffer.write(review(Path(args[1]),*args[2:]))
    elif len(args)==5 and args[0]=='pack':
        pack(Path(args[1]),args[2],args[3],Path(args[4]))
    else:
        raise ValueError('pin | draft TAG FILE [25|20|10|5] | prepare EMPTY_ROOT FILE STUDY | '
                         'inspect T REQUEST | verify T REQUEST APPROVAL | pack T REQUEST APPROVAL ZIP')


if __name__=='__main__':
    main(sys.argv[1:])
