"""Runs only the BCL world. All model parameters come from pinned exports."""
from pathlib import Path
from types import SimpleNamespace
import json
import os
import runpy
import shutil
import subprocess
import sys
import tempfile
import zipfile

HERE=Path(__file__).resolve().parent
g2=SimpleNamespace(**runpy.run_path(str(HERE/'project.py')))
base=SimpleNamespace(**runpy.run_path(str(g2.G1/'check_graph.py')))
api=runpy.run_path(str(HERE.parent/'intent_gate/check.py'))
once,need,sha,enc,read=g2.once,base.need,base.sha,base.enc,base.read
GUARD='f1db2aee9d6fffca2c37fbc74d89bfda961b7e7bf1cb2c550c514bb0cc7b5b53'
NORMAL='listen safety contact entry inside_invalid timeout death stall_clue expire empty zero'.split()
SPECIFIC='radio mute room_only geometry single nolanding overflow fit status'.split()
LADDER=['ladder_'+s for s in 'climbed failed idle native nohook busy hands water forbid missing far flat denied disconnected blocked wrong inventory removed low drag'.split()]
CASES=NORMAL+SPECIFIC+LADDER
FAULTS='badCount badMode badOff badModel badPin badGraph badDisabled badPoint badRebind'.split()


def world(types):
    stub=base.world(types)
    stub=stub[:stub.index('internal static class GuardSystem')]
    stub=stub[:stub.index('internal record SyntheticPath')]+stub[stub.index('internal class HumanAIController'):]
    stub=once(stub,'object? Ladders','TestLadder? Ladders')
    stub=once(stub,'public bool IsBot => true;','''public bool CanClimb=true,BothHandsDisabled,IsClimbing;
    public Item? SelectedItem,SelectedSecondaryItem;
    public Character? SelectedCharacter;
    public Animation AnimController=new();
    public bool CanInteractWith(Item item,bool checkLinked=true)=>!checkLinked && item.Allowed;
    public bool IsBot => true;''')
    path=HERE.parents[2]/'.AssemblyCSharpSource/DDACsSource/SharedProject/SharedSource/EnemyAI/GuardSystem.cs'
    guard=g2.pinned(path,GUARD).decode()
    def method(start):
        start=guard.index(start)
        return guard[start:guard.index('\n    }',start)+6]
    code=method('    internal static int ReportPatrol(')+'\n'+method('    private static class PatrolGait')
    return dict(WorldTypes=stub,World=once((HERE/'World.cs').read_text(),'        // REPORT_AND_GAIT',code))


def fixture():
    hand=(g2.G1/'Fixture.cs').read_text()
    def patch(a,b):
        nonlocal hand
        hand=once(hand,a,b)
    patch('static class Hand','static partial class Hand')
    patch('        Install(PatrolBridge.PointKey,"point","active",','        Install(PatrolBridge.PointKey,"point",layout=="badPoint"?"shadow":"active",')
    patch('                Line("graph",line);','                Line("graph",line); Line("joint",line);')
    patch('        PatrolBridge.Start(game,actors);','''        Setup(layout,actors,duty,points,alt);
        RegisterModules(layout);
        PatrolBridge.Start(game,actors);
        Started();''')
    patch('        if(mode!="off")','        if(mode!="off" && layout!="badDisabled")')
    patch('Install(PatrolBridge.GraphKey,"graph",mode,Deliver);',
          'Install(PatrolBridge.GraphKey,"graph",layout=="badGraph"?"shadow":mode,Deliver);')
    patch('            if(!go || urgent) return;', '''            if(!go || urgent) { Query(c,action,tick); return; }''')
    patch('()=>Record("native",new {tick,who,goal=ctrl.TraceGoal,x=v.X,y=v.Y}));',
          '''()=>{NativeAttempt(layout,c);Record("native",new {tick,who,goal=ctrl.TraceGoal,x=v.X,y=v.Y});});
            Query(c,action,tick);''')
    patch('                    if(layout is "multi" or "death") Think(1);',
          '''                    if(layout is "multi" or "death" or "radio" or "mute" or "room_only") Think(1);''')
    patch('                if(tick==21 && layout=="clue")',
          '''                if(tick==22 && layout=="ladder_climbed")
                {
                    a.IsClimbing=true;
                    a.SelectedSecondaryItem=a.AIController!.SteeringManager.GetCurrentLadder()!.Item;
                }
                if(tick==2 && layout=="fit") a.Offset=new(60,0);
                if(layout.StartsWith("ladder") && tick is 3 or 21 or 23) Think(0);
                if(tick is 21 or 63 && layout is "radio" or "mute" or "room_only") { Think(0); Think(1); }
                if(tick==21 && layout is "fit" or "status") Think(0);
                if(tick==21 && layout=="clue")''')
    patch('        PatrolBridge.Stop(false);','''        if(layout=="badRebind") App.SetData("dda.patrol.intent_modules/1",new object());
        PatrolBridge.Stop(false);''')
    patch('        Character.CharacterList.Clear();','        Finish();\n        Character.CharacterList.Clear();')
    return hand


def compile_bcl(tmp,projected):
    d=tmp/('modules' if projected else 'g1')
    d.mkdir()
    resident,hot,_,_=base.historical()
    types=api['inputs']()['fixture_sources']()
    texts=(g2.project if projected else g2.graph.project)(api['original']())
    texts.update(**world(types),Scorer=types['Scorer'],HotPolicy=hot,Resident=g2.project_resident(resident),
                 GuardDutyController=g2.project_duty(base.duty()),Fixture=fixture())
    for k,s in texts.items():
        (d/(k+'.cs')).write_text(s)
    dll=d/'Fixture.dll'
    api['compile_bcl'](dll,sorted(d.glob('*.cs'))+[HERE/'Probes.cs'],
        ['-define:GRAPH_BCL;GRAPH_PROJECTED'+(';MODULE_PROJECTED' if projected else ''),
         '-resource:'+str(HERE.parent/'duties/route-v6.json')+',DDA.HunterPatrolWeights'])
    return dll


def drive(tmp,exe,label,modes,cases,high,low,fault=False):
    d=tmp/label
    d.mkdir()
    for key,b in dict(high=high,graph=g2.graph.model_bytes(),point=g2.parent.model_bytes(),
                      modules=g2.model_bytes()).items():
        (d/key).write_bytes(b)
    (d/'switches').write_text('\n'.join(modes)+'\n')
    for case in cases:
        game='bcl_'+case
        packet=dict(game=game,index=0,domain='patrol-point/1/'+game,weights=enc(low).decode(),
                    model=sha(enc(low)),schema='patrol-point-weights/1')
        (d/(game+'.packet')).write_bytes(enc(packet))
    result=subprocess.run([api['DOT'],exe,'reject' if fault else 'active',*cases],cwd=d,timeout=60,
        env=dict(api['env'](d),N8_RESEARCH_OUTPUT=str(d/'capture')),capture_output=True)
    need(result.returncode==0,result.stderr.decode()[:1500])
    return result.stdout.decode().strip() if fault else d


def modes():
    settings={'baseline':['off']*4,'off':['off']*4,'shadow':['shadow']*4,'active':['active']*4}
    for name in g2.ORDER:
        settings[name]=['active' if h==name else 'off' for h in g2.ORDER]
    return settings


def exercise(tmp):
    old=compile_bcl(tmp,False)
    new=compile_bcl(tmp,True)
    _,_,high,low=base.historical()
    settings=modes()
    groups={k:drive(tmp,old if k=='baseline' else new,k,m,CASES,high,low) for k,m in settings.items()}
    bad={n:drive(tmp,new,n,settings['active'],[n],high,low,True) for n in FAULTS}
    return groups,settings,bad


def main(out):
    need(out.resolve()==out and out.parent==Path('/private/tmp') and out.stat().st_uid==os.getuid()
         and not out.stat().st_mode&0o077 and not list(out.iterdir()),'use empty private mktemp directory')
    verify=runpy.run_path(str(HERE/'verify.py'))
    with tempfile.TemporaryDirectory(prefix='g2-bcl-',dir='/private/tmp') as tmp:
        groups,flags,bad=exercise(Path(tmp))
        report,samples=verify['summarize'](groups,flags,bad)
        folder=out/'evidence'
        folder.mkdir()
        (folder/'report.json').write_bytes(enc(report))
        (folder/'samples.jsonl').write_bytes(b''.join(map(enc,samples)))
        for label,d in groups.items():
            for case in CASES:
                dest=folder/label/case
                dest.mkdir(parents=True)
                for f in (d/case).glob('*.jsonl'):
                    shutil.copyfile(f,dest/f.name)
    bundle=out/'g2-bcl.zip'
    with zipfile.ZipFile(bundle,'x',compression=zipfile.ZIP_DEFLATED) as z:
        for path in sorted(folder.rglob('*')):
            if path.is_file():
                z.write(path,path.relative_to(out))
    print(json.dumps(dict(bundle=str(bundle),sha=sha(bundle.read_bytes()),report=sha(enc(report)),
        cases=len(CASES),groups=len(flags),negative=len(bad),samples=len(samples),
        active=report['counts']['active']),sort_keys=True))


if __name__=='__main__':
    os.umask(0o077)
    main(Path(sys.argv[1]))
