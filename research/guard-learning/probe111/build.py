"""Offline build and preflight. No native Probe launch here."""
import json, os, re, sys, shutil, subprocess
from pathlib import Path
from zipfile import ZipFile
HERE=Path(__file__).resolve().parent
P109=HERE.parent/'probe109'
P110=HERE.parent/'policy110'
sys.path[:0]=[str(P109),str(P110)]
import prepare as prev
from stage import sha,put,need,n,b
from prepare import once
from run import policy as sandbox
from head import digest

A='probe109-stop-20261214-ZKE3111R'
B='policy110-20261214-8FdRtjJx'
ARCH=prev.ARCH108.parent
PACKS={A:'7b4b4bd9806330367f4d970a404a8afce618252b61033db7f1d9e3b169c9a012',
       B:'0db9e89df6bbcd409c725f043dbf2bb243964b6686278937e2584d7c5e7c7996'}
READ={'policy.json':'primary/model-8.json','state.json':'primary/state-8.json',
      'initial.json':'primary/model-0.json','original.json':'probe109/policy.json'}


def root(s):
    p=Path(s)
    need(p==p.resolve() and p.parent==Path('/private/tmp') and re.fullmatch(r'dda-p111\.[A-Za-z0-9]{8}',p.name)
         and p.stat().st_uid==os.getuid() and not p.stat().st_mode&0o077,'private path')
    return p


def read(f):
    return json.loads(f.read_bytes())


def hashes(d):
    return {str(f.relative_to(d)):sha(f) for f in sorted(d.rglob('*')) if f.is_file()}


def dependencies(p):
    for name,h in PACKS.items():
        need(sha(ARCH/(name+'.zip'))==h,name)
    with ZipFile(ARCH/(A+'.zip')) as a,ZipFile(ARCH/(B+'.zip')) as z:
        for f in ['Policy.cs','Single.cs','prepare.py','receipt.py','boundary.py','decisions.py']:
            need(a.read('source/'+f)==(P109/f).read_bytes(),f)
        for f in ['Residual.cs','head.py']:
            need(z.read('policy110/'+f)==(P110/f).read_bytes(),f)
        need(z.read('probe109/Policy.cs')==(P109/'Policy.cs').read_bytes(),'policy contract')
        for target,k in READ.items():(p/target).write_bytes(z.read(k))
        need(digest(read(p/'state.json')['model'])==sha(p/'policy.json'),'state')
        # Compatibility only: independent reset at each first-seat prefix. No suffix.
        prefix=[json.loads(s) for s in a.read('dev-1/route_inputs.jsonl').splitlines()[:2]]
        put(p/'prefix.json',prefix)
        put(p/'prior.json',dict(packs=PACKS,release109=json.loads(a.read('release.json'))['entry'],
            originalDda=json.loads(a.read('source.json'))['dda'],freeze110=json.loads(z.read('receipt.json'))['freeze']))
        for folder,names in [(P109,['Policy.cs','Single.cs','prepare.py','receipt.py','boundary.py','decisions.py']),
                             (P110,['Residual.cs','head.py']),(prev.OLD,['host.c','verify.py','stage.py','Probe.cs','run.py','reference.py'])]:
            dest=p/folder.name
            dest.mkdir()
            for name in names:shutil.copyfile(folder/name,dest/name)


def entry():
    code=prev.entry()
    for a,z in [
        ('static Port port;', 'static Session111 port;'),
        ('var (ticket,index)=port.Ask(wire,seat,seq,tick,origin,legal);\n            int action=port.Consume(ticket,index,tick);',
         '''var receipt=port.Choose(wire,seat,seq,tick,origin,legal);
            var ticket=receipt.ticket;
            int action=receipt.index;
            Emit("neural",receipt);'''),
        ('port=new Port(new Policy(bytes),job.GetProperty("episode").GetString());',
         '''port=new Session111(bytes,File.ReadAllBytes("state.json"),File.ReadAllBytes("original.json"),
                job.GetProperty("episode").GetString());
            Emit("binding",new {cursor=port.Cursor,policy=policyHash,state=Session111.State});'''),
        ('worlds,policy=policyHash','worlds,policy=policyHash,cursor=port.Cursor'),
        ('deadline=dev?180:895;', 'deadline=dev?180:555;'),
        ('args.Length==1 && (args[0]=="dev" || args[0]=="formal")','args.Length==1 && args[0]=="formal"'),
        ('"probe109".ToIdentifier()', '"probe111".ToIdentifier()')]:
        code=once(code,a,z)
    return code


def compile_cs(t,fixture):
    g=t/'tree'
    refs=Path('/usr/local/share/dotnet/packs/Microsoft.NETCore.App.Ref/11.0.1/ref/net11.0') if fixture else \
         Path.home()/'.nuget/packages/microsoft.netcore.app.ref/8.0.34/ref/net8.0'
    libs=sorted(refs.glob('*.dll'))
    if not fixture:libs.extend(g/(name+'.dll') for name in
        ('DedicatedServer','BarotraumaCore','Farseer.NetStandard','XNATypes','Lidgren.NetStandard'))
    output=t/'bin/Wire.dll' if fixture else g/'Probe.dll'
    inputs=[P109/'Policy.cs',P110/'Residual.cs',HERE/'Session.cs',HERE/'WireFixture.cs' if fixture else t/'evidence/entry.cs']
    subprocess.run([b.old.DOTNET,b.old.CSC,'-nologo','-noconfig','-nostdlib+','-optimize+','-deterministic+',
        '-langversion:latest','-target:exe','-out:'+str(output),*['-r:'+str(f) for f in libs],*inputs],cwd=t,check=True)
    return sha(output)


def build(t):
    (t/'bin').mkdir(exist_ok=True)
    prev.prepare(t)
    p=t/'evidence'
    dependencies(p)
    g=t/'tree'
    need(read(p/'source.json')['dda']==read(p/'prior.json')['originalDda'],'109 DDA')
    job,=[j for j in read(p/'jobs.json') if j['seed']==27255]
    job['episode']='p111-27255'
    put(p/'jobs.json',[job])
    put(p/'reference.json',[read(p/'reference.json')[0]])
    (p/'entry.cs').write_text(entry())
    subprocess.run(['clang','-O2','-arch','x86_64','-I',prev.OLD,HERE/'guard.c','-o',g/'Probe'],check=True)
    files=read(p/'engine.json')
    files['Probe']=sha(g/'Probe')
    files['Probe.dll']=compile_cs(t,False)
    put(p/'engine.json',files)
    print('entry',files['Probe.dll'],'fixture',compile_cs(t,True))
    put(t/'bin/Wire.runtimeconfig.json',dict(runtimeOptions=dict(tfm='net11.0',
        framework=dict(name='Microsoft.NETCore.App',version='11.0.0'))))


if __name__=='__main__':
    build(root(sys.argv[1]))
