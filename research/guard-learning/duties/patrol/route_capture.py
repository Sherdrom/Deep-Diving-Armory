"""R89. Generate isolated sources only. Never import a server builder."""
import ast
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

from harness.experience import check

ROOT=Path(__file__).resolve().parents[4]
DUTIES=Path(__file__).resolve().parents[1]
NATIVE=ROOT/'.AssemblyCSharpSource/DDACsSource/SharedProject/SharedSource/EnemyAI'
SOURCE={
    NATIVE/'PatrolRoute.cs':'72bd844f7edbde6bba643566f2bd545df33ae345650b04b0f0cd4f2a265c98b5',
    NATIVE/'HunterPatrol.cs':'19674d0d0694063d975f81baf50e5af47fa52193a969c8d37c69015ef1746661',
    NATIVE/'../../SharedItems.props':'96d4d2d3b7fc46578dfca4d3f313fe1d688ec9cb8dce101b6afd4ebea5a2a99d',
    DUTIES/'route-v6.json':'ceee942113da58fc0913f2816d59931591d2ecc2f766ebc439dfb85a56a633f1',
    DUTIES/'patrol/action_smoke.py':'9c5649be2923df6398df69ea363468f2e9cd9ac604fb8faae318e2e5712f2aee',
    DUTIES/'patrol/patrol_choice.py':'165791fc9f785f490387f030b55e7a514f3c850951ff77b9313ae2105f119c49',
    DUTIES/'patrol/failure_timeline.py':'e8b50c572d51fd2b32e10880393383187edcc1e1d91d346da71c3be2a451cca3',
    DUTIES/'training/ChoiceBridge.cs.in':'a45ec4db8f0abf7099a9b360dcefa4fba6ff2967a9dda9b4673444d87d89c6b3',
    DUTIES/'training/PatrolBridge.cs.in':'a1c88fd4e258907c2b7f0936b89435c6b16fa58213fe5c140bef83ffdb32b827',
    DUTIES/'harness/experience.py':'057596e9be112850157ee84ee531097a34119e3a4f293767dca82f83b91e22de',
}


def sources():
    for p,h in SOURCE.items():
        check(sha256(p.read_bytes()).hexdigest()==h,'source drift '+p.name)
    return {str(p.resolve().relative_to(ROOT)):h for p,h in SOURCE.items()}


def once(s,old,new):
    check(s.count(old)==1,'ambiguous instrumentation '+old[:32])
    return s.replace(old,new)


# Preserve every byte of the original weighted calculation, including float temporaries.
# These projections are computed only when recording, before updating the running best.
TAP="""capture?.Add(room, new double[] {
                Age(own[room], now), Age(peer[room], now), Math.Clamp((now - reserved[room]) / 5, 0, 1),
                1.0 / hops, frontier / links[room].Length, Math.Min(links[room].Length, 5) / 5.0
            }, score);
            """


def instrument(text,bridge=False):
    arg='System.Action<int,double>? option=null' if bridge else 'ReadOnlySpan<float> w'
    anchor='option?.Invoke(room,score);' if bridge else 'if (score > bestScore)'
    result=once(text,arg+')',arg+', RouteCapture? capture=null)')
    result=once(result,anchor,TAP+anchor)
    check(result.replace(TAP,'').replace(', RouteCapture? capture=null','')==text,'non-additive patch')
    return result


def bridge_changes():
    # Exact scratch state produced by the three existing patch functions for these files.
    # Read literal edits, never import or execute the surrounding native runner.
    files={n:(NATIVE/(n+'.cs')).read_text() for n in ('PatrolRoute','HunterPatrol')}
    files['ChoiceBridge']=(DUTIES/'training/ChoiceBridge.cs.in').read_text()
    for name in ('action_smoke','patrol_choice','failure_timeline'):
        tree=ast.parse((DUTIES/'patrol'/f'{name}.py').read_text())
        for node in sorted((x for x in ast.walk(tree) if isinstance(x,ast.Call)
                            and isinstance(x.func,ast.Name) and x.func.id=='patch'),key=lambda x:x.lineno):
            if isinstance(node.args[0],ast.Constant) and node.args[0].value in files:
                target,before,after=map(ast.literal_eval,node.args)
                files[target]=once(files[target],before,after)
    return files


def wire(files,bindings):
    """Accept only pinned N8 scratch texts and a predeclared episode → opening, geometry ledger."""
    sources()
    check(files==bridge_changes() and bindings,'unexpected N8 bridge')
    result=dict(files)
    result['PatrolRoute']=instrument(files['PatrolRoute'],True)
    h=once(files['HunterPatrol'],'var legal = new List<int>();',
           'var capture = new RouteCapture(); var legal = new List<int>();')
    h=once(h,'scores.Add(score); });','scores.Add(score); },capture);')
    result['HunterPatrol']=once(h,'int selected=PatrolBridge.Rank(',
        '''PatrolBridge.RouteInput(actor, map.Rooms[room].ID, legal.ToArray(), capture, i=>map.Rooms[i].ID);
        int selected=PatrolBridge.Rank(''')
    entries=[]
    for game,(opening,geometry) in sorted(bindings.items()):
        check(all(type(s) is str and re.fullmatch(r'[A-Za-z0-9_.:/-]+',s)
                  for s in (game,opening,geometry)),'binding text')
        entries.append(f'"{game}" => ("{opening}", "{geometry}"),')
    extra='''
    private static readonly int[] routeCalls = new int[2];
    internal static void RouteInput(Character actor, int origin, int[] legal, RouteCapture capture, Func<int,int> mapId)
    {
        if (!seats.TryGetValue(actor,out var ex)) return;
        var (opening,geometry) = episode switch {
            ENTRIES
            _ => throw new InvalidOperationException("Unbound opening")
        };
        int side = actor==recipient ? 0 : 1;
        var context=new {game=episode,opening,geometry,frame,seat="h"+side,seq=ex.Count+1,
                         call=++routeCalls[side],origin,legal};
        Write("route_inputs",RouteCapture.Seal(context,capture.Snapshot(mapId,legal)));
    }
    '''.replace('ENTRIES','\n            '.join(entries))
    b=once(files['ChoiceBridge'],'calls=0;', 'calls=0; routeCalls[0]=routeCalls[1]=0;')
    result['ChoiceBridge']=once(b,'internal static int Rank(',extra+'internal static int Rank(')
    result['RouteCapture']=(DUTIES/'training/RouteCapture.cs.in').read_text()
    return result


def scratch(path):
    path=path.resolve()
    check(not path.is_relative_to(ROOT) and path.is_relative_to(Path('/private/tmp').resolve())
          and not path.exists(),'require a fresh external scratch directory')
    path.mkdir()
    return path


if __name__=='__main__':
    folder,ledger=sys.argv[1:]
    sources()
    proposal=wire(bridge_changes(),json.loads(Path(ledger).read_text()))
    dest=scratch(Path(folder))
    for name,text in proposal.items():
        (dest/(name+'.cs')).write_text(text)
