"""R101 materialisation. Keep archived receipts and launchers unchanged."""
import os, sys, json, shutil, subprocess
from pathlib import Path
from zipfile import ZipFile
from patrol import n8_copy as prior
from patrol.runtime_precheck import sha,read,need,save
from tests.check_n8_window100 import inspect_stop,manifest

ROOT=Path('/private/tmp/dda-n101.0EdEWHff')
OPS=ROOT/'ops'
OLD=ROOT/'old'
OUT=ROOT/'pack'
MCP='LocalMods/BarotraumaMCP/bin/Mac/Server/BarotraumaMCPServer.dll'
PLUGIN='90d7ff271d7bce8f56469167e69c1fb5f3124648723fe8ee91822714fea0b737'
ORIGIN='00f2354d3540ad0972a00474cd29dc9a370ba153f8ee770c4efbc9e701d53ed7'
ARCHIVE='8bd6614444770f8bedee56b73369ab7878557dd74cc1b9574a3506e777a15209'
COMMIT='b817d3f198d75e1c013827f222b500473894c012'
FILES=['patrol/n8_audited.py','patrol/n8_listeners.py','tests/test_n8_listeners.py',
       'tests/check_n8_window100.py','tests/check_n8_channels.py']

def provenance():
    archive=prior.STORE/'n8-window-20261214-YPOK5e2P.zip'
    need(sha(archive)==ARCHIVE and sha(OLD/'receipt.json')==
         '050ccfc83481c9ae533ff909e003ad4fe5ef64a7666cd777befd3507043bcd6f','R100')
    with ZipFile(archive) as z:
        need(len(z.namelist())==55 and all(z.read(n)==(OLD/n).read_bytes() for n in z.namelist()),'members')
    need(len(manifest(OLD,'SHA256SUMS'))==54 and inspect_stop(OLD)==read(OLD/'receipt.json'),'previous STOP')
    m=prior.BASE/'LocalMods/BarotraumaMCP'
    def git(*args):return subprocess.check_output(['git','-C',m,*args])
    def blob(ref,path):return prior.digest(git('show',ref+':'+path))
    need(git('rev-parse','HEAD').decode().strip()==COMMIT,'authorised plugin revision')
    paths=['bin/Mac/Server/BarotraumaMCPServer.dll','Source/ServerProject/ServerSource/ServerRound.cs',
           *['Source/SharedProject/SharedSource/Plugin/'+n+'.cs' for n in ('Plugin','HttpBridge','ModTools','LocalHttp')]]
    src={f:blob('HEAD',f) for f in paths}
    need(all(sha(m/n)==h for n,h in src.items()) and all(blob('HEAD^',n)==src[n] for n in paths[3:]),'plugin seam')
    need(src[paths[0]]==PLUGIN and blob('HEAD^',paths[0])==read(OLD/'source.json')['runtime'][MCP],'binary lineage')
    expected=read(OLD/'origin.json')
    expected['plugins']['BarotraumaMCP']=ORIGIN
    need(prior.baseline()==expected,'current fingerprints')
    return dict(archive=ARCHIVE,seal=sha(OLD/'window/sealed.sha256'),receipt=sha(OLD/'receipt.json'),
                commit=COMMIT,before=blob('HEAD^',paths[0]),current=src,origin=expected,profile=sha(OLD/'server.sb'))

def source(path):
    p=Path(path)
    need(sha(p)==sha(OLD/p.name),'template '+path)
    return p.read_text()

def cut(s,a,b,v):
    need(s.count(a)==1,'anchor '+a)
    i=s.index(a)
    return s[:i]+v+s[s.index(b,i):]

def prepare_code():
    origin=provenance()
    OPS.mkdir()
    OUT.mkdir()
    (ROOT/'meta').mkdir()
    save(OUT/'provenance.json',origin)
    for name in FILES:shutil.copyfile(name,OUT/Path(name).name)
    # Identical framework program, only the new scratch-prefix guard differs.
    (OPS/'N8Channels.cs.in').write_text(source('tests/N8Channels.cs.in').replace('dda-n100.','dda-n101.'))
    audit=source('tests/check_n8_channels.py')
    audit=audit.replace("assert J(p/'origin.json')==j('origin')",f"""prior=j('origin')
                prior['plugins']['BarotraumaMCP']='{ORIGIN}'
                assert J(p/'origin.json')==prior==J(p/'provenance.json')['origin']""")
    audit=audit.replace("assert j('sources')['files']==s['runtime']",f"""pins=j('sources')['files']
                assert pins['{MCP}']==J(p/'provenance.json')['before']
                pins['{MCP}']='{PLUGIN}'
                assert pins==s['runtime']""")
    audit=audit.replace("    return J(p/'decision.json')","""    if J(p/'decision.json')['passed']:
        from patrol import n8_listeners
        r=J(p/'observations.json')
        def identity(pid,path):
            return dict(pid=pid,path=path,session=r['parent'],group=r['parent'])
        for stage in ('bound','control'):
            ex=dict(server=identity(r['child'],plan['root']+'/game/dotnet'),host=identity(r['parent'],'/usr/local/share/dotnet/dotnet'),
                    peer=None if stage=='bound' else r['proof']['connection'].split()[0])
            result=n8_listeners.audit(p,stage,ex)
            assert all(v['ok'] for v in result.values())
            if stage=='control':
                assert [[v['pid'],v['n']] for v in result['tcp']['rows']]==r['tcp_endpoints']
    return J(p/'decision.json')""")
    (OPS/'audit101.py').write_text(audit)
    s=source('patrol/n8_channels.py').replace('/private/tmp/dda-n100.YPOK5e2P',str(ROOT))
    s=s.replace('from tests.check_n8_channels import','from patrol import n8_listeners as listener\nfrom audit101 import')
    s=s.replace("    for name,h in pins['files'].items():",f"""    pins['files']['{MCP}']='{PLUGIN}'
    for name,h in pins['files'].items():""").replace("prior.baseline()==read(old/'origin.json')","prior.baseline()==read(OUT/'provenance.json')['origin']")
    s=s.replace("key='n100-'","key='n101-'")
    s=cut(s,'FILES=[','POLICY=',"FILES=[str(f) for f in (ROOT/'ops').iterdir()]+"+repr(FILES)+"\n")
    s=cut(s,'        for channel in PORTS:', '        result.update(held=',"""        proof=listener.check(p,'bound',child,GAME/'dotnet',parent,HOST,parent)
        need(all(free()[v] for v in ('UDP:39905','UDP:39907')),'unrelated owner')
""")
    s=s.replace("            links=owners('TCP:39906')","""            http=listener.check(p,'control',child,GAME/'dotnet',parent,HOST,parent,remote)
            links=[[row['pid'],row['n']] for row in http['tcp']['rows']]""")
    (OPS/'gate101.py').write_text(s)
    (OPS/'release101.py').write_text(source('tests/check_n8_release.py').replace('patrol.n8_channels','gate101').replace('tests.check_n8_channels','audit101'))
    s=source('patrol/n8_window100.py').replace('patrol.n8_channels','gate101').replace('tests.check_n8_channels','audit101')
    s=s.replace('100','101')
    s=cut(s,'SEAL=', 'LIVE=',"SEAL=sha(OUT/'design.json') if (OUT/'design.json').exists() else None\n")
    s=cut(s,'    # On first authenticated health','    files[\'review101\']=',"""    from patrol.n8_audited import attach
    files['live101']=attach(s)
""")
    s=s.replace('str(LIVE),str(Path.cwd())','str(LIVE),str(ROOT/"ops"),str(Path.cwd())')
    (OPS/'window101.py').write_text(s)
    for f in OPS.glob('*.py'):compile(f.read_text(),str(f),'exec')

def attach(s):
    s='from patrol import n8_listeners as listener\n'+s
    s=cut(s,'    dirs={k:', '    check(sha(MOD/DLL)',"""    record=listener.mod_snapshot(mods,GAME,plan['packages'])
    log(PACK/'modules.jsonl',record)
    names=listener.verify_mods(record)
""")
    s=s.replace("        put(PACK/'lobby.json'", """        listener.check(PACK,'native',self.pid,EXE,self.proc.pid,Path(SDK+'/dotnet'),os.getpgrp())
        put(PACK/'lobby.json'""")
    s=s.replace('    def call(self,name,**args):',"""    def call(self,name,**args):
        # Names and timing only. Never store console text, command arguments or credentials.
        where=dict(op=name,frame=getattr(self,'frames',None),episode=self.job and self.job['episode'])
        if name=='run_console_command':
            parts=str(args.get('command','')).split()
            where['verb']=' '.join(parts[:2]) if parts and parts[0]=='ddaai' else 'setup'
        try:
            result=self.checked(name,**args)
        except Exception as ex:
            log(PACK/'steps.jsonl',dict(where,ok=False,error=type(ex).__name__))
            raise
        log(PACK/'steps.jsonl',dict(where,ok=True))
        return result

    def checked(self,name,**args):""")
    s=s.replace('        if h:\n            check(s[',"""        if h:
            log(PACK/'status.jsonl',dict(pid=h.get('pid'),clients=h.get('clientCount'),playing=h.get('inRound')))
            check(s[""")
    s=s.replace("        self.started=self.settled=False","""        put(self.folder/'bound.json',dict(job=job,round=101,clock='60Hz',limit=5400,origin='release',pid=self.pid))
        self.started=self.settled=False""")
    s=s.replace("        check(sha(MOD/DLL)==job['build']", """        check(self.pid and self.pid==self.witness and servers()==owned()=={self.pid},'lobby owner')
        check(sha(MOD/DLL)==job['build']""")
    s=s.replace("        check(not self.pid or h,'lost server witness')","""        check(not self.pid or h,'lost server witness')
        if h and not self.witness:
            check(path(h['pid'])==EXE and os.getpgid(h['pid'])==os.getpgrp(),'fast launch owner')
            self.witness=h['pid']
            put(PACK/'observed.json',dict(pid=h['pid'],path=str(EXE),group=os.getpgrp()))""")
    return s

def main(args):
    os.umask(0o077)
    need(__debug__ and ROOT.resolve()==ROOT and not ROOT.stat().st_mode&0o077,'private')
    if args==['generate']:prepare_code();return
    sys.path.insert(0,str(OPS))
    if args==['fixture']:
        import window101
        from tests.test_n8_listeners import test
        test()
        files=window101.modules()
        for f,t in files.items():compile(t,f,'exec')
        save(OUT/'inputs.json',{f:prior.digest(t.encode()) for f,t in files.items()})
        return
    if args==['prepare']:
        import gate101
        gate101.prepare();return
    need(len(args)==(3 if args[0]=='run' else 2) and sha(OUT/'design.json')==args[1] and
         all(sha(OUT/n)==h for n,h in read(OUT/'design.json').items()),'fixed gate')
    for f in [*OPS.iterdir(),*map(Path,FILES)]:need(sha(f)==sha(OUT/f.name),'source seal')
    if args[0]=='probe':
        import gate101
        gate101.prove(args[1]);return
    if args[0] in ('pre','post'):
        import release101
        release101.attest(args[0]);return
    import window101
    need(read(OUT/'inputs.json')=={n:prior.digest(t.encode()) for n,t in window101.modules().items()},'derived sources')
    if args[0]=='stage':
        window101.build()
        sys.argv[1:]=['stage']
    elif args[0]=='seal':sys.argv[1:]=['seal']
    elif args[0]=='run':
        need(not (WORK/'pack/locked.json').exists(),'consumed')
        need(sha(WORK/'pack/sealed.sha256')==args[2],'window stamp')
        sys.argv[1:]=['run',args[2]]
    else:raise ValueError('mode')
    window101.main()

WORK=ROOT/'window'
if __name__=='__main__':main(sys.argv[1:])
