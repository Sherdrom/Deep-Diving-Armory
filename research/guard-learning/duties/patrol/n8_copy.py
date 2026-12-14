"""Create a private research tree. No launch, host call, approval edit or deployment target."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from harness.experience import check, key
from patrol import failure_timeline as timeline, runtime_build as build, runtime_study as st
from patrol.link_study import cap, digest, put

BASE=cap.ROOT.parent.parent
STORE=st.prior.STORE
PREV=STORE/'runtime-link-20261214-u3RQ53yb'
DESIGN=STORE/'n8-timeline-20261213-0jaao89.zip'
DLL='bin/Mac/Server/Deep-Diving-ArmoryServer.dll'
HOST='LocalMods/BarotraumaMCP/MCPHost/BarotraumaMCPHost.dll'
DDA='LocalMods/Deep-Diving-Armory'
MODS=('Deep-Diving-Armory','Vanilla-Components-Expanded','BarotraumaMCP')
IDENTITY=('ed9ab6cefac9cc1336d22295d7dd784b0e8f9501b133fbe87fb8feb5ff854af5',
          'a9960aa8864250b8b20af4b3e1339fb56e374a6ac6b40f2959c117727e0962b3',
          '8db2f9b6f19c7ddc28929d2b2cc027f77b2f6fd07ee6e1fc0e0224443d78fe68')
def sha(path):
    return digest(path.read_bytes())


def sources(pack):
    check(tuple(map(sha,(PREV.with_suffix('.zip'),PREV/'sealed.sha256',PREV/'receipt.json')))==IDENTITY,
          'R93 identity')
    st.old.verify_sources(PREV,IDENTITY[1])
    check((PREV/'stage.json').read_bytes()==(pack/'build/stage.json').read_bytes(),'N8 stage inputs')
    new=build.verify_build(pack/'build')
    old=build.verify_build(PREV)
    check(dict(new,dll=old['dll'])==old,'compiled chain')
    check(sha(DESIGN)=='69963737203418f4af2d4bc3660ba34b6fd982e439e8f958b73affe77d35e031','R24 source')
    with ZipFile(DESIGN) as z:
        x=json.loads(z.read('design.json'))
    check(x['jobs']==list(timeline.schedule()) and x['protocol']==timeline.DESIGN,'development roster')
    jobs=[]
    for n,job in enumerate(x['jobs'][:2],1):
        seed=job['seed']
        f=timeline.opening(seed)
        ref=x['ranked']['controls'][str(seed)]
        check(f==ref['fixture'] and f['hunters']==2 and job['mode']=='N' and job['tier']==8,'N8 fixture')
        jobs.append(dict(episode=f'n94-{pack.parent.name.split(".")[-1].lower()}-{n}-{seed}',seed=seed,
                fixture=f,profile=ref['config'],sub=sha(cap.ROOT/'sub'/(f['layout']+'.sub')),
                geometry=f"{f['layout']}:{f['home']}:{f['target']}",mode='N',tier=8,build=new['dll']))
    check([v['seed'] for v in jobs]==[27255,27262] and len({v['geometry'] for v in jobs})==2,'distinct jobs')
    return jobs


def packages():
    for e in ET.parse(BASE/'config_player.xml').getroot().iter('package'):
        src=(BASE/e.get('path')).resolve().parent
        name=ET.parse(src/'filelist.xml').getroot().get('name')
        if src.parent==cap.ROOT.parent:
            check(src.name in MODS,'unapproved local package')
            yield src,src.name,name
        else:
            check(src.name in ('2559634234','3827696145','3413495302') and
                  name in ('LuaCsForBarotrauma','GunsmithFramework','Press-R-to-Reload'),'workshop roster')
            yield src,name,name


def baseline():
    # No save data or private log contents. Keep aggregate fingerprints only.
    data=Path.home()/'Library/Application Support/Daedalic Entertainment GmbH/Barotrauma'
    def manifest(folder):
        return key([(str(f.relative_to(folder)),s.st_size,s.st_mtime_ns)
                    for f in sorted(folder.rglob('*')) if f.is_file()
                    and not {'.git','.codegraph','research'}.intersection(f.relative_to(folder).parts)
                    for s in [f.stat()]])
    return dict(config=key([sha(BASE/n) for n in ['config_player.xml','serversettings.xml']]),
                data=manifest(BASE/'Data'),saves=key([(f.stat().st_size,f.stat().st_mtime_ns)
                for f in sorted(data.rglob('*.save'))]),server=sha(BASE/'DedicatedServer'),
                plugins={name:manifest(src) for src,_,name in packages()},
                original=sha(cap.ROOT/DLL),trust=sha(BASE/'Data/approvedassemblies.xml'))


def clone(paths,dest):
    subprocess.run(['/bin/cp','-cR',*map(str,paths),str(dest)],check=True)


def prepare(d):
    check(d.resolve()==d and d.parent==Path('/private/tmp') and d.name.startswith('dda-n94.'),'scratch')
    p=d/'pack'
    jobs=sources(p)
    game=cap.scratch(d/'game')
    for f in ('home','saves','tmp','capture'):
        cap.scratch(d/f)
    clone([f for f in BASE.iterdir() if f.name in ('Content','Data','DLC','Submarines','DedicatedServer') or
           f.is_file() and not f.name.startswith('.') and f.suffix in ('.dll','.pdb','.dylib','.so','.config','.json','.xml','.ico')
           and f.name not in ('serversettings.xml','config_player.xml')],game)
    lm=game/'LocalMods'
    lm.mkdir()
    tree=ET.parse(BASE/'config_player.xml')
    tree.getroot().set('savepath',str(d/'saves'))
    tree.getroot().set('savedebugconsolelogs','false')
    roster={}
    for (src,folder,name),node in zip(packages(),tree.getroot().iter('package')):
        dest=lm/folder
        dest.mkdir()
        clone([f for f in src.iterdir() if (not f.name.startswith('.') or f.name=='.Test') and
               f.name not in ('research','Source','docs','Docs','CsProjectSource')],dest)
        node.set('path','LocalMods/'+folder+'/filelist.xml')
        roster[name]=folder
        check(not (src/'filelist.xml').samefile(dest/'filelist.xml'),'shared mod')
    check(len(roster)==6,'package count')
    tree.write(game/'config_player.xml',encoding='utf-8',xml_declaration=True)
    server=ET.parse(BASE/'serversettings.xml')
    server.getroot().attrib.update(ServerName='N8 isolated offline',ServerMessageText='',IsPublic='False',
        RequireAuthentication='False',enableupnp='false',AutoRestart='False',SaveServerLogs='False',
        AllowModDownloads='False',AllowFileTransfers='False',password='',port='0',queryport='0')
    server.write(d/'server-template.xml',encoding='utf-8',xml_declaration=True)
    check(not any(x.is_symlink() for x in game.rglob('*')),'non-local link')
    for f in ('DedicatedServer','Data/approvedassemblies.xml',DDA+'/'+DLL,HOST):
        check(not (BASE/f).samefile(game/f) and sha(BASE/f)==sha(game/f),'non-private copy')
    mod=game/DDA
    shutil.copyfile(p/'build/intermediate.pe',mod/DLL)
    check(sha(mod/DLL)==jobs[0]['build'] and sha(mod/DLL)!=sha(cap.ROOT/DLL),'scratch image')
    for job in jobs:
        check(sha(mod/'sub'/(job['fixture']['layout']+'.sub'))==job['sub'],'geometry')
    # Frozen N8 driver only. Never extract training, acceptance, models or historical play records.
    with ZipFile('archives/crew-opposition-native.zip') as z:
        for name in ('hunt.py','wing.py','matches.py','trial.py'):
            z.extract(name,d/'test/crew')
    subprocess.run([sys.executable,'-B','archives/legacy_imports.py',d/'test/imports'],check=True)
    policy='''(version 1)
(allow default)
(deny file-write*)
(allow file-write* (subpath "ROOT") (literal "/dev/null") (literal "/dev/tty") (subpath "/dev/fd"))
(deny file-read* (subpath "GAME") (subpath "REALDATA"))
'''.replace('ROOT',str(d)).replace('GAME',str(BASE)).replace('REALDATA',
          str(Path.home()/'Library/Application Support/Daedalic Entertainment GmbH/Barotrauma'))
    (d/'restrict.sb').write_text(policy)
    put(p/'origin.json',baseline())
    put(p/'plan.json',dict(version='N8-native/1',jobs=jobs,prior=IDENTITY,build=jobs[0]['build'],
        packages=roster,work=str(d),limit=dict(starts=1,rounds=2,frames=5400,wall=900,cutoff=720),
        sources=key(st.provenance()),driver={n.name:sha(n) for n in sorted((d/'test/crew').glob('*.py'))}))
    print('Staged scratch tree, no active password or server')


if __name__=='__main__':
    prepare(Path(sys.argv[1]))


def isolate_driver(d):
    # No archive, acceptance record or learned alternative enters the driver directory.
    src=Path(__file__).resolve().parents[1]
    wd=d/'game'/DDA/'research/guard-learning/duties'
    for name in ['harness','patrol','station','perception','tests','../post_contact']:
        for f in (src/name).glob('*.py'):
            out=wd/name/f.name
            out.parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(f,out)
    for n in ['route-v6.json','models/arrival-v5.b64','models/traversal-v7.json']:
        (wd/n).parent.mkdir(exist_ok=True)
        shutil.copyfile(src/n,wd/n)
    return wd
