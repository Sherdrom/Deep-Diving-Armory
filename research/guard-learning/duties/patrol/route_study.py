"""Offline R89 controller. Only the two tiny scratch assemblies and a read-only auditor run."""
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from harness import experience as old, route_events as ev
from harness.experience import check, encode, key, fields
from patrol import route_capture as cap

PREV=Path.home()/'Library/Application Support/Deep-Diving-Armory/ResearchArchives/personal-events-20261214-NwQezVjN.zip'
ZIP='cea9ade9e9ca78e9a6f0f83b001963e4033ed5d2300960dcb37cffbe36004373'
SEAL='c75c07aa788b68d106f94811d737d221c5482801b1fa0345ca5f1ebd4eabbb65'
RECEIPT='b9791dc319874da83348d9434661d058fc76a4d1154feb6f89e05b82e2aca4fe'
SDK=Path('/usr/local/share/dotnet')
DOTNET=str(SDK/'dotnet')
CSC=str(SDK/'sdk/11.0.101/Roslyn/bincore/csc.dll')
REF=SDK/'packs/Microsoft.NETCore.App.Ref/11.0.1/ref/net11.0'
LANES=('native','off','on')
MATERIALS=tuple(x+'.jsonl' for x in LANES)+('events.jsonl','inputs.jsonl','build.json')


def digest(b):
    return sha256(b).hexdigest()


def put(path,v):
    with path.open('xb') as f:
        f.write(encode(v))
    return key(v)


def legacy():
    from zipfile import ZipFile
    check(digest(PREV.read_bytes())==ZIP,'R88 zip')
    with ZipFile(PREV) as z:
        check(digest(z.read('sealed.sha256'))==SEAL and digest(z.read('receipt.json'))==RECEIPT,'R88 identity')
        for name in ('sealed.sha256','SHA256SUMS'):
            for spec in z.read(name).decode().splitlines():
                h,file=spec.split(maxsplit=1)
                check(digest(z.read(file))==h,'R88 '+file)
        receipt=json.loads(z.read('receipt.json'))
        check(receipt['accepted'] and not receipt['fixture'] and receipt['seal']==SEAL
              and receipt['audit']==digest(z.read('audit.json'))
              and z.read('experience.py')==Path(old.__file__).read_bytes(),'legacy binding')
        for name,h in receipt['index'].items():
            check(digest(z.read(name))==h,'legacy evidence')
        views=[dict(ticket=info['ticket'],tensor=info['tensor'])
               for r,info in old.read_events(z.read('events.jsonl').splitlines(True)) if r['kind']=='observe']
        check(b''.join(map(encode,views))==z.read('personal.jsonl'),'legacy read')
        check(len(views)==83 and all(v['tensor']['columns']==['equals_own_last_choice']+[None]*5
              and v['tensor']['task']==old.TASK for v in views),'old task')
        masks=[m for v in views for m in v['tensor']['mask']]
        check(len(masks)==1360 and not any(any(m[1:]) for m in masks) and sum(m[0] for m in masks)==964,
              'no legacy descriptors')
        return dict(archive=ZIP,seal=SEAL,receipt=RECEIPT,decisions=len(views),positions=len(masks),
                    old_relation=964,complete_new_rows=0)


def graph(n,edges):
    adj=[set() for _ in range(n)]
    for i,j in edges:
        adj[i].add(j)
        adj[j].add(i)
    return [sorted(s) for s in adj]


def design(fixture):
    weights=json.loads((cap.DUTIES/'route-v6.json').read_bytes())
    cases=[]
    def case(title,g,steps):
        name=('fixture-' if fixture else 'formal-')+title
        cases.append(dict(game=name,opening='open-'+name,geometry=key(g),links=g,
                          ids=[113+7*j for j in range(len(g))],events=steps))
    # Equal final scores with the real weights, then a nonzero sub-nanounit margin.
    a=3.430662549543713e-05
    case('ties',graph(3,[(0,1),(0,2)]),[
        ['choose',0,0,0,0],['visit',0,a,2],['choose',0,24,0,0],
        ['visit',0,24+a+1e-10,2],['choose',0,48,0,0],['choose',1,48,0,0]])
    def sequence(n):
        return [['choose',0,0,0,39],['choose',1,0,0,39],['visit',0,0.25,1],
                ['post',0,0.375,1,1,2],['choose',1,0.5,0,39],['choose',0,0.5,0,39],
                ['receive',1,0.625,1],['choose',1,0.625,0,39],['choose',0,0.625,0,39],
                ['follow',1,1],['choose',1,1,-1,39],['choose',1,3,0,39],
                ['post',1,4,2,2,-1],['receive',0,4.75,2],['choose',0,4.75,0,39],
                ['choose',1,5.625,0,39],['post',1,6,3,3,2],['choose',0,7,0,39],
                ['choose',1,24.625,0,39],['choose',1,25,0,39],['choose',0,29,0,39],
                ['choose',0,30,n-1,39]]
    topologies=[graph(10,[(j,j+1) for j in range(7)]+[(2,5)])] if fixture else [
        graph(12,[(j,j+1) for j in range(9)]),
        graph(14,[(0,j) for j in range(1,10)]+[(3,6),(2,9),(10,11)]),
        graph(17,[(i,(i+1)%16) for i in range(16)]+[(1,5),(6,13),(2,9),(7,15)]),
        graph(9,[(0,1),(1,2),(2,3),(3,4),(4,5),(5,6),(4,7),(6,7)]),
        graph(20,[(i//2,i) for i in range(1,19)]+[(3,7),(8,12),(6,16),(9,11)])]
    for i,g in enumerate(topologies):
        case('graph'+str(i),g,sequence(len(g)))
    case('reset',topologies[0],[['choose',0,0,0,39],['choose',1,0,0,39],
        ['visit',1,0.75,2],['post',1,1,1,3,1],['receive',0,1,1],['choose',0,1,0,39],
        ['choose',1,1,0,39],['choose',0,2,1,39]])
    case('empty',graph(4,[]),[['choose',0,0,0,19],['choose',0,1,2,19],['choose',1,2,3,2]])
    n=sum(e[0]=='choose' for game in cases for e in game['events'])
    check(n<=512 and len(cases)<=16 and max(len(g['links']) for g in cases)<=24,'budget')
    return dict(protocol='route-study/1',fixture=fixture,sources=cap.sources(),legacy=ZIP,
                weights=weights,cases=cases,logical=n)


def build_run(root,plan):
    with tempfile.TemporaryDirectory(prefix='route89-',dir='/private/tmp') as folder:
        base=Path(folder)
        env=dict(os.environ,DOTNET_CLI_TELEMETRY_OPTOUT='1',DOTNET_SKIP_FIRST_TIME_EXPERIENCE='1',
                 DOTNET_CLI_HOME=folder,DOTNET_NOLOGO='1',DOTNET_EnableDiagnostics='0',DOTNET_MULTILEVEL_LOOKUP='0')
        tools={}
        refs=['-reference:'+str(p) for p in sorted(REF.glob('*.dll'))]
        check(refs and Path(CSC).is_file(),'local .NET reference pack')
        for variant in ('native','observed'):
            tmp=cap.scratch(base/variant)
            target=tmp/'PatrolRoute.cs'
            src=cap.NATIVE/'PatrolRoute.cs'
            if variant=='native':
                shutil.copyfile(src,target)
            else:
                target.write_text(cap.instrument(src.read_text()))
            for name in ('RouteProbe','RouteCapture'):
                shutil.copyfile(cap.DUTIES/f'training/{name}.cs.in',tmp/f'{name}.cs')
            args=[DOTNET,CSC,'-noconfig','-nologo','-nostdlib+','-nullable:enable','-optimize+',
                  '-deterministic+','-warnaserror+','-target:exe','-out:Probe.dll','-pathmap:'+str(tmp)+'=/scratch']
            if variant=='observed':
                args.append('-define:OBS')
            result=subprocess.run(args+refs+['PatrolRoute.cs','RouteProbe.cs','RouteCapture.cs'],
                                  cwd=tmp,env=env,capture_output=True)
            check(result.returncode==0,(result.stdout+result.stderr).decode()[:2000])
            put(tmp/'Probe.runtimeconfig.json',dict(runtimeOptions=dict(tfm='net11.0',
                framework=dict(name='Microsoft.NETCore.App',version='11.0.1'))))
            tools[variant]=dict(source=digest(target.read_bytes()),dll=digest((tmp/'Probe.dll').read_bytes()))
        put(root/'build.json',dict(sdk='11.0.101',target='net11.0',variants=tools))
        for lane in LANES:
            tmp=base/('native' if lane=='native' else 'observed')
            with (root/(lane+'.jsonl')).open('xb') as f:
                subprocess.run([DOTNET,'Probe.dll',lane],cwd=tmp,env=env,input=encode(plan),stdout=f,check=True)


def translate(source,events,inputs):
    writer=ev.Recorder(events)
    for line in source:
        record=json.loads(line)
        fields(record,'observation','scores','target')
        context,packet=ev.unpack(record['observation'])
        ticket,view=writer.observe(context,packet)
        inputs.write(encode(dict(ticket=ticket,tensor=view)))
        writer.choice(ticket,record['target'])
    writer.finish()


def verify_sources(root,seal):
    check(digest((root/'sealed.sha256').read_bytes())==seal,'seal')
    for file,base in (('sealed.sha256',root),('source.sha256',Path.cwd())):
        for spec in (root/file).read_text().splitlines():
            h,name=spec.split(maxsplit=1)
            check(digest((base/name).read_bytes())==h,'source '+name)


def materials(root):
    return {name:digest((root/name).read_bytes()) for name in MATERIALS}


def audit(root,seal,plan):
    request=dict(directory=str(root),plan=key(plan),materials=materials(root),fixture=plan['fixture'])
    result=subprocess.run([sys.executable,'-B','-m','patrol.route_review'],input=encode(request),capture_output=True)
    check(result.returncode==0,result.stderr.decode()[-2000:])
    report=json.loads(result.stdout)
    check(report['status']==[True]*4 and report['evidence']==request['materials'] and
          report['logical']==plan['logical'],'independent acceptance')
    receipt=dict(accepted=True,fixture=plan['fixture'],seal=seal,plan=key(plan),audit=key(report),
                 logical=plan['logical'],materials=request['materials'],legacy=RECEIPT)
    return report,receipt


def controller(root,mode,seal):
    fixture=mode.startswith('fixture')
    if mode.endswith('verify'):
        if not fixture:
            verify_sources(root,seal)
        plan=design(fixture)
        check((root/'plan.json').read_bytes()==encode(plan),'changed plan')
        report,receipt=audit(root,seal,plan)
        check(not (root/'STOP.json').exists() and (root/'receipt.json').read_bytes()==encode(receipt)
              and (root/'audit.json').read_bytes()==encode(report),'signature')
        return key(receipt)
    put(root/'started.json',dict(fixture=fixture,seal=seal))
    try:
        if not fixture:
            verify_sources(root,seal)
        legacy()
        plan=design(fixture)
        if fixture:
            put(root/'plan.json',plan)
        check((root/'plan.json').read_bytes()==encode(plan),'protocol')
        build_run(root,plan)
        with (root/'on.jsonl').open('rb') as raw,(root/'events.jsonl').open('xb') as events, (root/'inputs.jsonl').open('xb') as inputs:
            translate(raw,events,inputs)
        report,receipt=audit(root,seal,plan)
        put(root/'audit.json',report)
        return put(root/'receipt.json',receipt)
    except Exception as e:
        put(root/'STOP.json',dict(reason=str(e),seal=seal))
        raise


def guard(auditor=False):
    def restrict(name,args):
        if name=='open' and not isinstance(args[0],int) and args[2]&(os.O_CREAT|os.O_TRUNC|os.O_WRONLY|os.O_RDWR):
            raise RuntimeError('read only')
        if name=='subprocess.Popen':
            check(not auditor and args[1]==[sys.executable,'-B','-m','patrol.route_review'],'review only')
        if name.startswith(('socket.','os.exec','os.spawn')) or name=='os.system':
            raise RuntimeError('offline only')
        if name=='import' and args[0] in ('harness.native','harness.crew_train','harness.crew_gru'):
            raise RuntimeError('offline only')
    sys.addaudithook(restrict)


if __name__=='__main__':
    directory,mode,seal=sys.argv[1:]
    check(mode in ('fixture','fixture-verify','run','verify'),'mode')
    if mode.endswith('verify'):
        guard()
    print(controller(Path(directory),mode,seal))
