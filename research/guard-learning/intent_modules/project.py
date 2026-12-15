"""Isolated G2 over the pinned G1 projection. No host, grant or gameplay entry point."""
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace
import runpy

HERE=Path(__file__).resolve().parent
G1=HERE.parent/'intent_graph'
SHA='4acbf74c773db8e8d4ba714ff9591a1dda07e6ba5201a6d139002bdf060e76fd'
ABI='a62dcff71153137bd5cc5a0899725c39f3bd8daafd2a08f2cedff368e581e07e'
DESIGN='6a2d13467155b6c83a9b5dd1184be30f3948f9f9593853f55a86e02d7b4b960d'
PARENT='2bec95e1b172dfed03bc45cfe7858a90d8e2e991ee47c984982516fa40942688'
SLOT='dda.patrol.intent_modules/1'
ORDER=('space','cooperation','state','interaction')
PINS={
    'project.py':'73112d5f8ff572588e49102a312634c1bd0805fbd185f0c7d8a41cd5b2608844',
    'GraphModel.cs':'f821a45fa1c7b5f3629594e1fe33ad2a7b1b353e6647f104208a4fc43e2d4f00',
    'GraphNavigation.cs':'df94e8345fcad2540a391037b32ff5da6e20f2a88915de0dcca0b99371fd7c0e',
    'GraphTasks.cs':'00068ce8de59d38d97633a3b2f8a5176a669e9a567f18e362c8f52abc38c81af',
    'GraphBinding.cs':'89deb0229f51837ecd7ab2ac07a40b0c7a0f3dec0fba300770de7ecf0c3829a0',
    'build.py':'e65cb5a64480c92e84562e605ce7b5425fda4edc0e2e43aeec81978aafa6af12',
    'Fixture.cs':'1efa1ea7bf6d64f1b2ce389b81301d89611fbc93db3cb837e415a351e27aeea3',
    'check_graph.py':'7291542172f8120d5e953a19792467ae969b8a7ae2d4aeb9c6a66818c81234d8',
}


def pinned(path,expected):
    b=path.read_bytes()
    if sha256(b).hexdigest()!=expected:
        raise ValueError('unexpected frozen source '+path.name)
    return b


for name,digest in PINS.items():
    pinned(G1/name,digest)
graph=SimpleNamespace(**runpy.run_path(str(G1/'project.py')))
once=graph.once
project_duty=graph.project_duty
project_resident=graph.project_resident
DUTY=graph.DUTY
parent=graph.parent


def model_bytes():
    pinned(HERE/'architecture.json',ABI)
    pinned(HERE/'DESIGN.md',DESIGN)
    if sha256(graph.model_bytes()).hexdigest()!=PARENT:
        raise ValueError('G1 parent')
    return pinned(HERE/'model.json',SHA)


def project(original):
    model_bytes()
    src=graph.project(original)

    def edit(name,before,after):
        src[name]=once(src[name],before,after)

    def gate(before,after):
        edit('IntentGate',before,after)

    def after(anchor,addition):
        gate(anchor,anchor+'\n'+addition)

    src['Intent']+='\n'+(HERE/'ModuleModel.cs').read_text()
    after('            graph = ReadGraph();','            modules = ReadModules();')
    after('            internal int Event, Count;', '            internal readonly Tools Tools=new();')
    after('            internal bool Bound;', '            internal Features? Features;')
    after('            r.Plan = new Offer(number,now,deadline,result.Hidden,legal,hold,index,goal,choice,ids,defaults,gap);',
          '''            if (modules!=null && goal.HasValue)
            {
                int chosen=Array.IndexOf(ids,goal.Value);
                r.Plan.Features=new Features(number,goal.Value,result.Fused,result.G[chosen],x[chosen],scene);
            }''')
    after('                    Log(c,"keep",new {proposal=plan.Event,task=m.Task,deadline=plan.Deadline},r.Key.Call);',
          '                    CommitModules(c,plan,true);')
    after('                                 source=graph.Active ? "graph" : "parent"},r.Key.Call);',
          '            CommitModules(c,plan,false);')
    after('                Log(c,"end",new {task=t,reason});','                EndModules(c,reason);')
    gate('            PointProgress(c);','            ObserveModules(c);\n            PointProgress(c);')
    after('            p.Aim=null;', '            PointEnded(c,a,reason);')
    edit('PatrolBridge','        LiveIntent.CloseGraph(lost);',
         '        LiveIntent.CloseGraph(lost);\n        LiveIntent.CloseModules();')

    # The old point head remains the off/shadow authority. Only a legal multi-point
    # choice may replace its index. No secondary lease or second navigation request.
    gate('''            void Fallback(string why) => LogPoint(c,rank.Seq,target.ID,"fallback",
                new {call=r.Key.Call,binding=rank.Binding,why});''',
         '''            void Fallback(string why)
            {
                PickPoint(c,r,rank,original.ID,Array.Empty<int>(),Array.Empty<double[]>(),false,-1,why);
                LogPoint(c,rank.Seq,target.ID,"fallback",new {call=r.Key.Call,binding=rank.Binding,why});
            }''')
    after('            var (index,scores)=spatial.Choose(rows,r.Pred.h);',
          '''            int legacyIndex=index;
            index=PickPoint(c,r,rank,original.ID,domain.Select(n=>n.id).ToArray(),rows,overflow,index);
            if (Enabled(0) && Acting(0) && index<0)
                Wire.Require(InMap(original,sub) && ReferenceEquals(original.CurrentHull,target),
                    "invalid space representative");''')
    gate('overflow,scores,selected,applied=steer && selected.HasValue});',
         '''overflow,scores,selected=legacyIndex<0 ? (int?)null : domain[legacyIndex].id,
                applied=steer && selected.HasValue && index==legacyIndex});''')
    # Preserve the original report cadence, filters and Receive storage. A null
    # claim leaves every previous reservation untouched in PatrolRoute.Receive.
    edit('HunterPatrol','GuardSystem.ReportPatrol(actor,map!.Rooms[room],destination < 0 ? null : map.Rooms[destination],now)',
         'PatrolBridge.ReportRoute(actor,map!.Rooms[room],destination < 0 ? null : map.Rooms[destination],now,deadline)')
    edit('HunterPatrol','        received++;','''        PatrolBridge.ReceivedRoute(actor,from,
            goal!=null && map.Index.ContainsKey(goal) ? goal : null,time);
        received++;''')
    edit('HunterPatrol','    internal bool RunInTransit => survey && CanPlan;',
         '''    internal bool RunInTransit => PatrolBridge.TransitRun(actor,
        destination>=0 && CanPlan ? map!.Rooms[destination] : null,deadline,survey && CanPlan);''')
    edit('RuntimeTap','        LiveIntent.GraphSeek(c,id,goal,false,sent);',
         '''        LiveIntent.GraphSeek(c,id,goal,false,sent);
        if (sent) LiveIntent.LadderOpportunity(c,id,goal);''')
    src['IntentGate']+='\n'+(HERE/'ModuleTasks.cs').read_text()+'\n'+(HERE/'ModuleInteraction.cs').read_text()
    return src
