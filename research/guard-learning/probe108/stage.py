"""Prepare a private engine tree and build from the N8 source contract. Never run it here."""
import hashlib, json, os, shutil, subprocess, sys
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
D = HERE.parent/'duties'
ARCHIVE = Path.home()/'Library/Application Support/Deep-Diving-Armory/ResearchArchives/n8-adjudication-20261214-V8P4Knmk.zip'
REF = '7758a1d96ab3b2c76c438a7a85108303ff2e1d855343757c4eb76036c0709825'
RECEIPT = 'e70b64448810db1368cbe14ee10253f20adb3158d45b896c0e2252b5fe95c415'
sys.path.insert(0,str(D))
from patrol import runtime_build as b, n8_copy as n

def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()

def put(p,v):
    p.write_text(json.dumps(v,sort_keys=True,separators=(',',':'))+'\n')

def need(ok,why):
    if not ok: raise RuntimeError(why)

def root():
    t=Path(sys.argv[1])
    need(t.resolve()==t and t.parent==Path('/private/tmp') and t.name.startswith('dda-p108.')
         and t.stat().st_uid==os.getuid() and t.stat().st_mode & 0o077==0,'private scratch')
    return t

def adapter(code):
    # Leave N8 ranking, route capture and executor intact. Pass only a by-value descriptor
    # and the incumbent's scores to the synchronous N evaluator. No model sees audit data.
    for old,new in [
        ('private static int calls;', 'private static int calls;\n    private static string? pendingObservation;'),
        ('Write("route_inputs",RouteCapture.Seal(context,capture.Snapshot(mapId,legal)));',
         '''if (pendingObservation != null) throw new InvalidOperationException("pending decision");
        var packet = capture.Snapshot(mapId,legal);
        pendingObservation = System.Text.Json.JsonSerializer.Serialize(packet);
        Write("route_inputs",RouteCapture.Seal(context,packet));'''),
        ('Write("ranks",new {episode, frame, seat=', '''var evaluate=(Func<string,double[],int>)AppDomain.CurrentDomain.GetData("probe.evaluate")!;
        int index=evaluate(pendingObservation ?? throw new InvalidOperationException("no decision"),scores.ToArray());
        pendingObservation=null;
        if (legal.Length==0 ? index!=-1 : (uint)index>=legal.Length)
            throw new InvalidOperationException("illegal evaluator action");
        pick=pick with { Actual=index==-1 ? 0 : legal[index] };
        Write("ranks",new {episode, frame, seat=''')]:
        need(code.count(old)==1,'adapter anchor')
        code=code.replace(old,new)
    return code

def prepare(t):
    os.chdir(D)
    out=t/'evidence'
    out.mkdir(exist_ok=True)
    need(sha(ARCHIVE)==REF,'reference archive')
    with ZipFile(ARCHIVE) as z:
        need(hashlib.sha256(z.read('receipt.json')).hexdigest()==RECEIPT,'receipt')
        ref=json.loads(z.read('stage.json'))
        jobs=[json.loads(z.read(f))['job'] for f in sorted(z.namelist()) if f.endswith('/dispatch.json')]
        gamehash=json.loads(z.read('runtime.json'))['DedicatedServer.dll']
    need([j['seed'] for j in jobs]==[27255,27262],'fixtures')
    src=t/'compile'
    if not src.exists():
        src.mkdir()
        need(b.stage(src)==ref,'107 source mismatch')
    need(b.tree(src/'source')==ref['source'],'107 source tree')
    path=src/'source'/b.AI/'ChoiceBridge.cs'
    path.write_text(adapter(path.read_text()))
    record=dict(reference=REF,receipt=RECEIPT,original=ref['common'],adapter=sha(path),
                tree=b.tree(src/'source'),base=n.baseline())
    with (src/'build.log').open('wb') as log:
        subprocess.run(b.arguments(src),cwd=src/'source',env=b.env(src),check=True,stdout=log,stderr=subprocess.STDOUT)
    dll=Path((src/'output.txt').read_text(encoding='utf-8-sig').strip()).resolve()
    need(dll.is_relative_to(src) and not (src/'forbidden').exists(),'isolated build')
    record['dda']=sha(dll)
    put(out/'source.json',record)
    base=n.BASE
    g=t/'tree'
    g.mkdir()
    n.clone([f for f in base.iterdir() if f.name in ('Content','Data','DLC','Submarines','creature_metrics.xml','hintmanager.xml')
             or f.is_file() and f.suffix in ('.dll','.dylib','.config','.json') and not f.name.startswith('Barotrauma.')],g)
    configs=ET.parse(base/'config_player.xml')
    configs.getroot().attrib.update(savepath='../home/saves',savedebugconsolelogs='false',senduserstatistics='false')
    lm=g/'LocalMods'
    lm.mkdir()
    for (p,folder,name),node in zip(n.packages(),list(configs.getroot().iter('package'))):
        if name=='BarotraumaMCP':
            configs.getroot().find('.//regularpackages').remove(node)
            continue
        dst=lm/folder
        dst.mkdir()
        n.clone([f for f in p.iterdir() if (not f.name.startswith('.') or f.name=='.Test') and f.name not in
                 ('research','Source','docs','Docs','CsProjectSource','LocalMods','logs')],dst)
        node.set('path','LocalMods/'+folder+'/filelist.xml')
    need(len(list(lm.iterdir()))==5 and all((g/e.get('path')).is_file() for e in configs.iter('package')),'package list')
    configs.write(g/'config_player.xml',encoding='utf-8')
    settings=ET.parse(base/'serversettings.xml')
    cfg=settings.getroot()
    for k in list(cfg.attrib):
        if k.lower() in ('servername','servermessagetext','ispublic','requireauthentication','enableupnp','autorestart',
                         'saveserverlogs','allowmoddownloads','allowfiletransfers','password','port','queryport'):
            del cfg.attrib[k]
    cfg.attrib.update(ServerName='Probe',ServerMessageText='',IsPublic='False',RequireAuthentication='False',
        enableupnp='false',AutoRestart='False',SaveServerLogs='False',AllowModDownloads='False',
        AllowFileTransfers='False',password='',port='0',queryport='0')
    settings.write(g/'serversettings.xml',encoding='utf-8')
    need(not any(f.is_symlink() for f in g.rglob('*')) and not (g/'DedicatedServer').exists(),'non-private')
    need(sha(g/'DedicatedServer.dll')==gamehash and sha(g/'Data/approvedassemblies.xml')==record['base']['trust'],'engine/trust')
    need(not (g/n.DDA/n.DLL).samefile(base/n.DDA/n.DLL),'private DLL')
    shutil.copyfile(dll,g/n.DDA/n.DLL)
    for j in jobs:
        need(sha(g/j['start']['sub_path'])==j['sub'],'sub hash')
        j.update(build=sha(dll),episode='p108-'+str(j['seed']))
    put(g/'jobs.json',jobs)
    put(out/'jobs.json',jobs)
    deps=json.loads((g/'DedicatedServer.deps.json').read_bytes())
    target=deps['targets'][deps['runtimeTarget']['name']]
    target['Probe/1.0.0']={'dependencies':{'DedicatedServer':'1.15.38.1'},'runtime':{'Probe.dll':{}}}
    deps['libraries']['Probe/1.0.0']={'type':'project','serviceable':False,'sha512':''}
    put(g/'Probe.deps.json',deps)
    shutil.copyfile(g/'DedicatedServer.runtimeconfig.json',g/'Probe.runtimeconfig.json')
    subprocess.run(['clang','-arch','x86_64','-O2',HERE/'host.c','-o',g/'Probe'],check=True)
    put(out/'engine.json',{str(p.relative_to(g)):sha(p) for p in sorted(g.rglob('*')) if
        p.suffix in ('.dll','.dylib','.sub') or p.name in ('Probe','jobs.json','Probe.deps.json','Probe.runtimeconfig.json','approvedassemblies.xml','config_player.xml','serversettings.xml')})
    print('private build',record['dda'],gamehash)

def build(t):
    g=t/'tree'
    refs=list((Path.home()/'.nuget/packages/microsoft.netcore.app.ref/8.0.34/ref/net8.0').glob('*.dll'))
    refs+=[g/(x+'.dll') for x in ['DedicatedServer','BarotraumaCore','Farseer.NetStandard','XNATypes','Lidgren.NetStandard']]
    subprocess.run([b.old.DOTNET,b.old.CSC,'-nologo','-noconfig','-nostdlib+','-langversion:latest',
        '-optimize+','-deterministic+','-target:exe','-out:'+str(g/'Probe.dll'),
        *['-r:'+str(p) for p in refs],HERE/'Probe.cs'],check=True,cwd=t)

if __name__=='__main__':
    t=root()
    if sys.argv[2]=='prepare': prepare(t)
    elif sys.argv[2]=='build': build(t)
    else: raise ValueError('prepare or build')
