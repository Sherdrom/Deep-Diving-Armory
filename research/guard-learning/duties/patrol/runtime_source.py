"""Build text only. The registration and the decision probes are identical in both compilations."""
from pathlib import Path
from patrol import link_study as old
from patrol.route_capture import once
from harness.experience import check


def common():
    files=old.cap.wire(old.cap.bridge_changes(),{'registration':('opening','geometry')})
    files['ChoiceBridge']=once(files['ChoiceBridge'],'''var (opening,geometry) = episode switch {
            "registration" => ("opening", "geometry"),
            _ => throw new InvalidOperationException("Unbound opening")
        };''','var (opening,geometry) = (openingKey,layoutKey);')
    files['HunterPatrol']=once(files['HunterPatrol'],'internal Hull? Choose(double now)','''internal Hull? Choose(double now)
    {
        PatrolBridge.EnterChoose(actor);
        var result=ChooseCore(now);
        PatrolBridge.ExitChoose(actor,result);
        return result;
    }

    private Hull? ChooseCore(double now)''')
    bridge=once(old.bridge(),'string root = ".";',
                'string root = System.Environment.GetEnvironmentVariable("N8_RESEARCH_OUTPUT") ?? "";')
    bridge=once(bridge,'episode = key;', '''episode = key;
        if (!System.IO.Path.IsPathFullyQualified(root)) throw new InvalidOperationException("N8 output not bound");
        Register();''')
    bridge=once(bridge,'// A safety override','''Mirror("seek_enter",new {seat=Who(c),active=ex.Active,goal,origin=c.CurrentHull?.ID ?? 0});
        // A safety override''')
    files['PatrolBridge']=once(bridge,'ex.Dispatch(frame,id,goal,native)','DispatchRecorded(c,ex,id,goal,native)')
    for name in ('ActionExecutor','PatrolChoice','RuntimeTap'):
        files[name]=Path('training/'+name+'.cs'+('.in' if name=='RuntimeTap' else '')).read_text()
    for src in files.values():
        check(not any(x in src for x in ('LinkProbe','"ops"','"world"','"endpoint"','Console.Read','SyntheticPath')),'driver in observer')
    return files


def driver():
    # Use only the frozen engine surface and clock driver. No observer methods on the driver.
    src=Path('training/LinkProbe.cs.in').read_text()
    src=src[:src.index('// Same additive taps')]+'''internal static class EngineFixture
{
'''+src[src.index('    private static Action Hook'):]
    src=src.replace('namespace DDA.EnemyAI;', 'using static DDA.EnemyAI.PatrolBridge;\nnamespace DDA.EnemyAI;')
    src=once(src,'var calls=new int[2];','int frame=0;')
    src=once(src,'tick();','tick(); frame++;')
    src=once(src,'Seek(c,goal,()=>Mirror("callback",new {seat,seq=seats[c].Active,goal}));','Seek(c,goal,()=>{});')
    src='\n'.join(line for line in src.splitlines() if 'Mirror(' not in line and 'var seat=Who(' not in line)+'\n'
    check(all(x not in src for x in ('EnterChoose','ExitChoose','Mirror','endpoint','ordinal','Seats','seats[')),'external instrumentation')
    return src
