"""R92: build and drive only two standalone .NET assemblies, outside the repository."""
import ast
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from zipfile import ZipFile

from harness.experience import check, encode, key
from patrol import route_study as old, route_capture as cap
from patrol.route_study import digest, put

STORE=old.PREV.parent
PARENTS=[
    (old.PREV.name,old.ZIP,old.SEAL,old.RECEIPT),
    ('route-input-20261214-ONsr0J4F.zip','e97b0aed0fbe029973e085543478a33493321284e4f416538ae6237178ccf233',
     '69208bb1ed76e60756e7e8dbfcf50aea28eb893fb3a5a6b3c9c108d1cb574390',
     '4b12da065f395c1b7caa3cd7b221873b4f4c40ec8f507ea2a7c9ab6ba4e15f95')]
HEAD='e617867a58770ab50755bdc95a4c9d3b91da4880f2310c2bbb2348b96f9c1cfe'
EXCLUDED='de1c48898b85c1c9a8305f4c8e493a1366b6c92d3a0e78b01366e7154c3d0f0c'
EXTRA={'training/ActionExecutor.cs':'e2e3b255ec74bac1e199b6d05b6952a938192c9c574e5c771ca613dc9f458095',
       'training/PatrolChoice.cs':'cc616b9de3c31811f4b2f0ab9c5084c4a0f66d9c1a20afdf7eb2067f7ab473e9',
       'harness/room_proxy.py':'4bab7d8a31b6360d4967c6bcf57c8739d1695123c66a682b1cb1843c40a8b71d'}


def sources():
    for name,identity,seal,head in PARENTS:
        path=STORE/name
        check(digest(path.read_bytes())==identity,'parent zip')
        with ZipFile(path) as z:
            receipt=json.loads(z.read('receipt.json'))
            check(digest(z.read('sealed.sha256'))==seal==receipt['seal'] and key(receipt)==head
                  and receipt['accepted'] and not receipt['fixture'] and
                  receipt['audit']==digest(z.read('audit.json')),'parent identity')
            for line in z.read('sealed.sha256').decode().splitlines():
                h,f=line.split()
                check(digest(z.read(f))==h,'seal '+f)
            for line in z.read('source.sha256').decode().splitlines():
                h,f=line.split()
                if f.startswith(('patrol/route','harness/action','harness/experience','harness/route','training/Route')):
                    check(digest(Path(f).read_bytes())==h,'source '+f)
    with ZipFile(STORE/'frozen-execution-20261214-dmCZShMJ.zip') as z:
        r=json.loads(z.read('receipt.json'))
        tabs=[json.loads(z.read(k+'.json')) for k in ('retired','reserved','unused')]
        combined={k:v for t in tabs for k,v in t.items()}
        check(key(r)==HEAD and list(map(len,tabs))==[1728,32,96] and
              len(combined)==len(set(combined.values()))==1856 and key(combined)==r['excluded']==EXCLUDED
              and all(key(t)==r['tables'][k] for k,t in zip(('retired','reserved','unused'),tabs)),'R91 accounting')
    for f,h in EXTRA.items():
        check(digest(Path(f).read_bytes())==h,'pinned '+f)
    return dict(prior=PARENTS,head91=HEAD,excluded=EXCLUDED,source=cap.sources(),extra=EXTRA)


def design(fixture):
    cases=[]
    def case(name,ops,outcome):
        end=5400 if outcome=='timeout' else 600
        game=('dev-' if fixture else 'formal-')+name
        links=old.graph(7,[(0,1),(1,2),(1,3),(2,4),(3,4),(4,5)])
        hunters=[31,52]
        final={str(i):dict(dead=False,down=False,lastattacker=0) for i in hunters+[88]}
        victim=final['88']
        if outcome=='credited':
            victim.update(down=True,lastattacker=52)
        if outcome=='uncredited':
            victim.update(dead=True,lastattacker=0)
        lost=outcome=='lost'
        endpoint=dict(episode=game,hunters=hunters,entrant=88,at90=None if lost else
                      dict(ticks=end,final=final,win=outcome=='credited'))
        cases.append(dict(game=game,geometry=key(links),opening='open-'+game,links=links,ops=ops,
                          end=end,lost=lost,endpoint=endpoint))
    # Includes same-frame closure before ranking AND closure caused by a replacement.
    case('split',[[1,0,'visit',6],[1,1,'visit',1],[1,0,'choose'],[1,1,'choose'],[1,1,'seek'],
                  [2,0,'visit',0],[2,0,'mail'],[2,0,'choose'],[2,1,'arrive'],[2,1,'choose'],
                  [3,0,'seek'],[3,1,'seek'],[4,1,'yield'],[4,1,'choose'],[4,1,'seek'],
                  [5,0,'clear'],[5,0,'choose'],[5,0,'seek'],[6,1,'arrive'],[6,1,'choose'],
                  [7,1,'yield'],[8,0,'seek'],[370,0,'choose'],[371,0,'seek']],'credited')
    case('silent',[],'timeout')
    if fixture:
        case('short',[[1,1,'visit',3],[2,1,'choose'],[3,1,'seek']],'lost')
    else:
        case('retry',[[1,0,'visit',0],[1,0,'choose'],[1,0,'seek'],[2,0,'clear'],[2,0,'choose'],
                      [2,0,'seek'],[3,0,'yield'],[6,0,'choose'],[6,0,'seek'],[7,0,'seek'],
                      [8,0,'arrive'],[8,0,'choose'],[9,0,'seek']],'timeout')
        case('absent',[[1,1,'visit',6],[1,1,'choose'],[2,1,'choose'],[3,1,'visit',2],[3,1,'choose'],
                       [4,1,'yield'],[5,1,'clear'],[5,1,'choose'],[6,1,'seek'],[7,1,'arrive']],'uncredited')
        case('both',[[1,0,'visit',2],[1,1,'visit',3],[2,1,'choose'],[2,0,'choose'],[2,0,'seek'],
                     [2,1,'seek'],[3,1,'yield'],[4,0,'arrive'],[4,1,'mail'],[4,0,'choose'],
                     [4,1,'choose'],[5,1,'seek'],[5,0,'seek'],[6,0,'yield'],[7,1,'yield']],'credited')
        case('deadline',[[1,0,'visit',0],[1,0,'choose'],[2,0,'seek'],[361,0,'choose'],
                         [361,0,'seek'],[362,0,'seek'],[365,0,'arrive'],[365,0,'choose']],'uncredited')
        case('cut',[[1,0,'visit',0],[1,0,'choose'],[1,0,'seek'],[1,1,'visit',1],[1,1,'choose']],'lost')
        case('restart',[[1,0,'visit',0],[1,0,'choose'],[1,0,'seek'],[2,0,'arrive'],[2,0,'choose'],
                        [3,0,'seek'],[4,0,'arrive']],'credited')
    calls=[sum(op[2]=='choose' for op in g['ops']) for g in cases]
    check(len(cases)<=(3 if fixture else 12) and max(calls)<=24 and (not fixture or sum(calls)*2<=96),'budget')
    return dict(schema='synthetic-n8-link/1',fixture=fixture,parents=sources(),
                episodes=cases,calls=sum(calls),per_game=calls,origin='synthetic',trainable=False)


def bridge():
    text=Path('training/PatrolBridge.cs.in').read_text().replace('__OUTPUT__','.')
    for node in ast.walk(ast.parse(Path('patrol/patrol_choice.py').read_text())):
        if isinstance(node,ast.Call) and isinstance(node.func,ast.Name) and node.func.id=='patch' and \
                isinstance(node.args[0],ast.Constant) and node.args[0].value=='PatrolBridge':
            text=cap.once(text,*map(ast.literal_eval,node.args[1:]))
    text=cap.once(text,'value) =>\n        File.AppendAllText','value) { Mirror(name,value); File.AppendAllText')
    text=cap.once(text,'(value,json)+"\\n");','(value,json)+"\\n"); }')
    text=cap.once(text,'? ex.BeforeDecision : null;','? Seen(c,ex.BeforeDecision) : null;')
    text=cap.once(text,'from,to,legal,previous);','from,to,legal,previous); Opened(c,ex,from,legal);')
    text=cap.once(text,'ex.Decide(frame,ex.Count+1,h.ID,goal,null);',
                  '{ ex.Decide(frame,ex.Count+1,h.ID,goal,null); Opened(c,ex,h.ID,null); }')
    return text


def code(plan,lane):
    files=cap.bridge_changes()
    if lane=='observed':
        files=cap.wire(files,{g['game']:(g['opening'],g['geometry']) for g in plan['episodes']})
    files['PatrolBridge']=bridge()
    for k in ('ActionExecutor','PatrolChoice','LinkProbe'):
        files[k]=Path('training/'+k+('.cs.in' if k=='LinkProbe' else '.cs')).read_text()
    return files


def execute(root,plan):
    build={}
    with tempfile.TemporaryDirectory(dir='/private/tmp',prefix='link92-') as scratch:
        env=dict(os.environ,DOTNET_CLI_TELEMETRY_OPTOUT='1',DOTNET_SKIP_FIRST_TIME_EXPERIENCE='1',
                 DOTNET_CLI_HOME=scratch,DOTNET_NOLOGO='1',DOTNET_EnableDiagnostics='0')
        for lane in ('baseline','observed'):
            tmp=cap.scratch(Path(scratch)/lane)
            files=code(plan,lane)
            for name,src in files.items():
                (tmp/(name+'.cs')).write_text(src)
            args=[old.DOTNET,old.CSC,'-nologo','-noconfig','-nostdlib+','-nullable:enable','-optimize+',
                  '-deterministic+','-warnaserror+','-target:exe','-out:Link.dll','-pathmap:'+str(tmp)+'=/scratch',
                  '-resource:'+str(cap.DUTIES/'route-v6.json')+',DDA.HunterPatrolWeights']
            refs=['-reference:'+str(p) for p in sorted(old.REF.glob('*.dll'))]
            res=subprocess.run(args+refs+[k+'.cs' for k in files],cwd=tmp,capture_output=True,env=env)
            check(res.returncode==0,(res.stdout+res.stderr).decode()[:2400])
            put(tmp/'Link.runtimeconfig.json',dict(runtimeOptions=dict(tfm='net11.0',
                framework=dict(name='Microsoft.NETCore.App',version='11.0.1'))))
            build[lane]=dict(sources={k:digest(src.encode()) for k,src in files.items()},
                             assembly=digest((tmp/'Link.dll').read_bytes()))
        put(root/'build.json',build)
        for lane in build:
            tmp=Path(scratch)/lane
            with (root/(lane+'.jsonl')).open('xb') as f:
                subprocess.run([old.DOTNET,'Link.dll'],cwd=tmp,input=encode(plan['episodes']),stdout=f,check=True,env=env)
            # Compare the ordered mirror to every channel written by the unchanged file sink.
            outputs={}
            for line in (root/(lane+'.jsonl')).read_bytes().splitlines():
                row=json.loads(line)
                outputs.setdefault(row['channel'],[]).append(row['data'])
            for file in tmp.glob('*.jsonl'):
                check(outputs[file.stem]==list(map(json.loads,file.read_bytes().splitlines())),'mirror drift')


def materials(root):
    return {k:digest((root/k).read_bytes()) for k in ('build.json','baseline.jsonl','observed.jsonl','events.jsonl')}


def audit(root,plan,seal,verify):
    if verify:
        from patrol.link_review import review
        report=review(root,plan)
    else:
        child=subprocess.run([sys.executable,'-B','-m','patrol.link_review',str(root)],capture_output=True)
        check(child.returncode==0,child.stderr.decode()[-2000:])
        report=json.loads(child.stdout)
    check(report['accepted'] and report['materials']==materials(root) and report['plan']==key(plan)
          and report['trainable']==0 and report['metrics']['choose']==plan['calls'],'audit')
    return report,dict(accepted=True,origin='synthetic',fixture=plan['fixture'],seal=seal,plan=key(plan),
                       audit=key(report),materials=materials(root),metrics=report['metrics'],trainable=0,
                       calls_per_lane=plan['calls'],episodes=len(plan['episodes']),excluded=EXCLUDED)


def controller(root,mode,seal):
    from harness import decision_link as link
    fixture=mode.startswith('fixture')
    verify=mode.endswith('verify')
    if not verify:
        put(root/'started.json',dict(seal=seal,fixture=fixture))
    try:
        if not fixture:
            old.verify_sources(root,seal)
        plan=design(fixture)
        if fixture and not verify:
            put(root/'plan.json',plan)
        check((root/'plan.json').read_bytes()==encode(plan),'plan drift')
        if not verify:
            execute(root,plan)
            with (root/'observed.jsonl').open('rb') as journal,(root/'events.jsonl').open('xb') as sink:
                link.convert(journal,plan['episodes'],sink)
        report,receipt=audit(root,plan,seal,verify)
        check(not (root/'STOP.json').exists(),'stopped')
        if verify:
            check((root/'audit.json').read_bytes()==encode(report) and
                  (root/'receipt.json').read_bytes()==encode(receipt),'receipt')
        else:
            put(root/'audit.json',report)
            put(root/'receipt.json',receipt)
        return key(receipt)
    except Exception as e:
        if not verify:
            put(root/'STOP.json',dict(error=str(e),seal=seal))
        raise


if __name__=='__main__':
    path,mode,seal=sys.argv[1:]
    check(mode in ('run','verify','fixture','fixture-verify'),'mode')
    if mode.endswith('verify'):
        old.guard(True)
    print(controller(Path(path),mode,seal))
