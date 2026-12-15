"""Opt-in projection of the frozen spatial controller. No host, deployment or game entry point."""
from hashlib import sha256
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT/'spatial_move'))
import point_project as parent

once = parent.parent.policy.adapter()['once']
SLOT = 'dda.patrol.intent_graph/1'
SHA = '2bec95e1b172dfed03bc45cfe7858a90d8e2e991ee47c984982516fa40942688'
ABI = '1b2919e0150b420b500c4faf80de7e8e47be9b3fd46d97f9e3e56d027302cccd'
DUTY = '42cbfb57918dfd14a1fcae7d44783d299576e6ffbed5934cc540019af75138c7'
RESIDENT = '3d970984d99ac7bb6a990309a38d0e96eb762a96a617502a215309b3e2153e9b'


def project_resident(text):
    """Input is the original spatial Resident.cs, prior to any host-specific edits."""
    if sha256(text.encode()).hexdigest()!=RESIDENT:
        raise ValueError('unverified resident')
    text=once(text,'    readonly string game;', (HERE/'GraphBinding.cs').read_text()+'\n    readonly string game;')
    text=once(text,'        game=job.GetProperty("episode").GetString();','''        Check(Trust.Role=="L" && Trust.GraphMode is "off" or "shadow" or "active","graph lane");
        game=job.GetProperty("episode").GetString();''')
    text=once(text,'        int pick=n;', '''        Check((graphSession==null)==(Trust.GraphMode=="off"),"graph registration");
        int answer=graphSession?.Consume(side,seq,frame,origin,ticket.call,legal,ticket.binding) ?? -1;
        if (Trust.GraphMode=="active")
        {
            publish("proposal",new {ticket,mask=Enumerable.Repeat(true,legal.Length).ToArray(),
                    source="graph",sample=(object)null});
            publish("choice",new {ticket,source="graph",n=++Count,nIndex=n,original,index=answer,
                    target=answer<0 ? 0 : legal[answer]});
            return answer;
        }
        int pick=n;''')
    text=once(text,'source=Trust.Source,packet=', 'source=Trust.GraphMode=="active"?"graph":Trust.Source,packet=')
    text=once(text,'        emit("drained",Tables(bridge,false));','''        Check((graphSession==null)==(Trust.GraphMode=="off") &&
              App.GetData("dda.patrol.intent_graph/1")==null,"graph detach");
        graphSession?.Close(Count);
        graphSession=null;
        emit("drained",Tables(bridge,false));''')
    return once(text,'cursor=Trust.Role=="L"?requests:0','cursor=Trust.GraphMode=="active"?0:requests')


def model_bytes():
    if sha256((HERE/'architecture.json').read_bytes()).hexdigest() != ABI:
        raise ValueError('graph ABI')
    raw = (HERE/'model.json').read_bytes()
    if sha256(raw).hexdigest() != SHA:
        raise ValueError('graph checkpoint')
    return raw


def project_duty(text):
    """Exactly the staged N8 GuardDutyController, not the installed mod."""
    if sha256(text.encode()).hexdigest() != DUTY:
        raise ValueError('staged duty changed')
    boundary = '        if (o.Contact != 0 || rule == GuardAction.Listen || actor.CurrentHull == null || home == null)'
    text = once(text, boundary, '''        if (hunter && PatrolBridge.GraphBusy(actor))
        {
            nextCheck=0;
            return rule;
        }
        if (hunter && o.Contact==0 && rule==GuardAction.Listen && actor.CurrentHull!=null &&
            home!=null && Relay?.Inspecting!=true && Route is { CanPlan:true } hearing &&
            hearing.HearWhileMoving(GameMain.GameSession.RoundDuration,current==GuardAction.Patrol,
                                    destination,o.CueAge,o.CueDuration))
        {
            nextCheck=0;
            return current;
        }
''' + boundary)
    text = once(text, 'if (o.Time < nextCheck && oldCue', '''if ((current!=GuardAction.Patrol || Route==null ||
             Route.MayThrottle(destination,GameMain.GameSession.RoundDuration)) &&
            o.Time < nextCheck && oldCue''')
    text = once(text, 'if (Route.Survey(GameMain.GameSession.RoundDuration))',
        '''if (!(PatrolBridge.GraphActing(actor) && destination!=null &&
                PatrolBridge.FinishInside(actor,destination)) && Route.Survey(GameMain.GameSession.RoundDuration))''')
    follow = '        if (selected == DutyAction.Follow && fresh && (hunter || clue.Sub == home.Submarine))'
    return once(text, follow, '''        bool graphClue = hunter && Route is { CanPlan:true } route &&
            route.NoteClue(clueHull,o.CueAge,o.CueDuration,
                o.Cue is CueKind.Report or CueKind.LastSeen || o.CueDuration-o.CueAge>=0.15,
                o.AnotherGuardResponding);
        if (!graphClue && selected == DutyAction.Follow && fresh && (hunter || clue.Sub == home.Submarine))''')


def project(original):
    src = parent.project(original)

    def edit(name, old, new):
        src[name] = once(src[name], old, new)

    src['Intent'] += '\n' + (HERE/'GraphModel.cs').read_text()
    src['IntentGate'] += '\n' + (HERE/'GraphNavigation.cs').read_text() + '\n' + (HERE/'GraphTasks.cs').read_text()
    edit('IntentGate', 'return new Graph(new GraphModel(', 'Wire.Require(cfg.Item2=="'+SHA+
         '","unapproved graph version");\n            return new Graph(new GraphModel(')
    for before, after in [
        ('internal Rank? Last;', 'internal Rank? Last;\n            internal readonly Mind Mind=new();'),
        ('internal Rank? New;', 'internal Rank? New;\n            internal Offer? Plan;'),
        ('(spatial,report,steer) = ReadPoint();',
         '(spatial,report,steer) = ReadPoint();\n            graph = ReadGraph();'),
        ('            PointProgress(c);', '            PointProgress(c);\n            GraphLife(c);'),
        ('            open = new Request(key,memory.Enter(key),ex,p);',
         '''            open = new Request(key,memory.Enter(key),ex,p);
            if (graph!=null) Log(c,"enter",new {origin=key.Origin,rankSeq=ex.Count+1,
                rankCall=routeCalls[c==recipient?0:1]+1},key.Call);'''),
        ('            open = null;', '''            if (graph!=null) Log(c,"return",new {ranked,goal,proposal=r.Plan?.Event,
                binding=r.New?.Binding},t.Call);
            open = null;'''),
        ('            r.Old = target.ID;', '''            r.Old = target.ID;
            if (graph?.Active==true) return DecideGraph(c,r);'''),
        ('(!r.Applied || r.K>0)', '(!r.Applied || r.K>0 || graph?.Active==true && r.New?.Goal==null)'),
        ('            using var doc = JsonDocument.Parse(wire);\n            var ctx = doc.RootElement.GetProperty("context");\n            var packet',
         '''            CheckGraphIndex(r,index);
            using var doc = JsonDocument.Parse(wire);
            var ctx = doc.RootElement.GetProperty("context");
            var packet'''),
        ('            memory.Complete(r.Key,ranked,goal,r.K,r.Selected);',
         '            memory.Complete(r.Key,ranked,goal,r.K,r.Selected);\n            CommitGraph(c,r,goal);'),
        ('            p.Aim=null;\n            LogPoint', '            p.Aim=null;\n            GraphPoint(c,a,reason);\n            LogPoint'),
        ('            native();\n            if (!a.Final)',
         '            native();\n            GraphSeek(c,a.Seq,goal,true,true);\n            if (!a.Final)'),
        ('            var p = Owner(c);\n            p.Pending = null;\n            if (p.Dead',
         '''            var p = Owner(c);
            p.Pending = null;
            if (graph?.Active==true) return;
            if (p.Dead'''),
    ]:
        edit('IntentGate', before, after)
    edit('PatrolBridge', '        LiveIntent.DropPoint(c,"yield");',
         '        LiveIntent.EndGraph(c,reason);\n        LiveIntent.DropPoint(c,"yield");')
    edit('PatrolBridge', '        EndTrace(); seats.Clear(); StopIntent();',
         '        LiveIntent.CloseGraph(lost);\n        EndTrace(); seats.Clear(); StopIntent();')
    edit('RuntimeTap', '        if (sent) LiveIntent.PointSent(c,id,goal);',
         '        if (sent) LiveIntent.PointSent(c,id,goal);\n        LiveIntent.GraphSeek(c,id,goal,false,sent);')
    edit('ChoiceBridge', '        bool first=c==recipient && calls++==0;',
         '        LiveIntent.BindGraph(c,pending!,legal);\n        bool first=c==recipient && calls++==0;')
    edit('ChoiceBridge','        ListenTick(c,old,hasContact,emergency);',
         '''        if (GraphEnabled(c)) LiveIntent.ContextGraph(c,hasContact,emergency);
        ListenTick(c,old,hasContact,emergency);''')
    edit('RuntimeTap','        Mirror("before",new {seat=Who(c),previous});',
         '''        Mirror("before",new {seat=Who(c),previous});
        LiveIntent.GraphReceipt(c,previous);''')
    edit('IntentGate','        return original.WorldPosition;',
         '''        if (GraphActing(c) && ReferenceEquals(c.CurrentHull,target)) return c.WorldPosition;
        return original.WorldPosition;''')
    edit('PatrolBridge','        if (ex.Active==0 && LiveIntent.FinalSeek(c,goal,native)) return;',
         '''        if (GraphActing(c) && !LiveIntent.CanSeek(c,ex,goal)) return;
        if (ex.Active==0 && LiveIntent.FinalSeek(c,goal,native)) return;''')
    # Expiry marks the old original route table as attempted. Keep physical visits separate.
    edit('PatrolRoute', '    internal void Visit(int room, double now) => own[room] = now;', '''    private readonly double[] actualVisits = Empty(rooms);
    internal void Visit(int room, double now) => own[room] = now;
    internal void Arrived(int room, double now) => actualVisits[room] = own[room] = now;
    internal (double? own,double? peer,double? claim)[] GraphVisits(double now)
    {
        double? AgeOf(double at) => double.IsNegativeInfinity(at) ? null : Math.Max(0,now-at);
        return Enumerable.Range(0,own.Length)
            .Select(i=>(AgeOf(actualVisits[i]),AgeOf(peer[i]),AgeOf(reserved[i]))).ToArray();
    }''')
    edit('HunterPatrol', '        memory!.Visit(room,now);', '        memory!.Arrived(room,now);')
    edit('HunterPatrol', '    internal bool CanPlan => room >= 0;', '''    internal bool CanPlan => room >= 0;

    internal bool MayThrottle(Hull? goal,double now) =>
        PatrolBridge.GraphContinuing(actor,goal,now,deadline);

    internal bool HearWhileMoving(double now,bool patrol,Hull? dutyGoal,double age,double duration)
    {
        if (!PatrolBridge.GraphEnabled(actor) || room<0) return false;
        var goal = destination<0 ? null : map!.Rooms[destination];
        bool valid = patrol && goal!=null && !goal.Removed && goal==dutyGoal &&
            actor.CurrentHull==map!.Rooms[room] && goal.Submarine==actor.Submarine &&
            (room==destination || map.Distance[room,destination] is >=1 and <=6);
        return PatrolBridge.GraphListen(actor,goal?.ID??0,now,deadline,valid,age,duration);
    }

    internal bool NoteClue(Hull? clue,double age,double duration,bool confirmed,bool covered)
    {
        if (!PatrolBridge.GraphEnabled(actor) || room<0) return false;
        int? id = clue is { Removed:false } && map!.Index.TryGetValue(clue,out int target) &&
            target!=room && map.Distance[room,target] is >=1 and <=6 && map.Links[target].Length>0
            ? clue.ID : null;
        return PatrolBridge.GraphClue(actor,id,age,duration,confirmed,covered);
    }''')
    old = 'destination >= 0 && (destination != room || PatrolBridge.FinishInside(actor,map!.Rooms[destination]) || survey && !AtWaypoint()) && now < deadline'
    edit('HunterPatrol', '        if ('+old+')', '        bool cachedPlan = '+
        old.replace('survey && !AtWaypoint()', 'survey && !PatrolBridge.GraphActing(actor) && !AtWaypoint()')+''';
        PatrolBridge.Preview(actor,map!.Rooms,map.Goals,room,map.Links,map.Distance,
            memory!,now,deadline,destination,cachedPlan);
        if (cachedPlan)''')
    return src
