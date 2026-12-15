// Appended to the projected PatrolBridge only. World objects are never stored in G2.
internal static partial class PatrolBridge
{
    internal const string ModulesKey="dda.patrol.intent_modules/1";

    internal static bool TransitRun(Character actor,Hull? goal,double deadline,bool legacy) =>
        GraphActing(actor) && LiveIntent.Enabled(2)
        ? LiveIntent.Gait(actor,goal,deadline,legacy) : legacy;

    internal static int ReportRoute(Character actor,Hull here,Hull? goal,double now,double deadline) =>
        GraphActing(actor) && LiveIntent.Enabled(1)
        ? LiveIntent.Report(actor,here,goal,now,deadline) : GuardSystem.ReportPatrol(actor,here,goal,now);

    internal static void ReceivedRoute(Character actor,Hull here,Hull? goal,double now)
    {
        if (GraphActing(actor) && LiveIntent.Enabled(1)) LiveIntent.Received(actor,here,goal,now);
    }

    private sealed partial class IntentRound
    {
        private sealed record Modules(ModuleModel Model,string[] Modes,Action<string> Sink);
        private readonly Modules? modules;
        private int moduleOrdinal,messageNumber;
        private sealed record Features(int Proposal,int Goal,double[] F,double[] G,double[] X,double[] Scene);
        private sealed class Tools
        {
            internal Features? Current;
            internal int Event, LastInteraction=-1;
            internal readonly HashSet<int> Attempted=new();
            internal Measurement? Run,Climb;
        }
        internal bool Enabled(int i) => modules!=null && modules.Modes[i]!="off";
        private bool Acting(int i) => modules!.Modes[i]=="active";

        private Modules? ReadModules()
        {
            var app=AppDomain.CurrentDomain;
            var data=app.GetData(ModulesKey);
            app.SetData(ModulesKey,null);
            if (data==null) return null;
            if (data is not Tuple<byte[],string,string[],Action<string>> cfg ||
                cfg.Item4==null || cfg.Item1==null || cfg.Item3==null)
                throw new FormatException("module registration");
            var flags=(string[])cfg.Item3.Clone();
            Wire.Require(GraphActive && flags.Length==4 && flags.All(x=>x is "off" or "active" or "shadow") &&
                flags.Any(x=>x!="off") && (flags[0]=="off" || spatial!=null && steer),"module modes");
            return new Modules(new ModuleModel((byte[])cfg.Item1.Clone(),cfg.Item2),flags,cfg.Item4);
        }

        private int RecordModule(Character c,int i,string kind,object data,Offer? preparing=null)
        {
            var m=Owner(c).Mind;
            var t=preparing==null ? m.Task : null;
            int? proposal=preparing?.Event ?? (t==null ? null : m.Tools.Current?.Proposal);
            int next=checked(++m.Tools.Event);
            modules!.Sink(JsonSerializer.Serialize(new {
                schema="intent-modules/1",game=episode,seat=Who(c),actor=(int)c.ID,frame,
                @event=next,ordinal=checked(++moduleOrdinal),graphEvent=m.Event==0 ? (int?)null : m.Event,module=ModuleModel.Names[i],
                mode=modules.Modes[i],kind,taskId=t?.Id,seq=t?.Seq,proposal,data
            },json));
            return next;
        }

        private void CommitModules(Character c,Offer plan,bool keep)
        {
            if (modules==null) return;
            var m=Owner(c).Mind;
            var t=m.Task!;
            var x=plan.Features!;
            Wire.Require(x!=null && x.Proposal==plan.Event && x.Goal==t.Goal &&
                (m.Tools.Current!=null)==keep && plan.Keep==keep,"module commit");
            m.Tools.Current=x;
            for (int i=0;i<4;i++) if (Enabled(i))
                RecordModule(c,i,keep ? "keep":"commit",new {t.Goal,t.Point,t.Binding,t.Deadline});
        }

        private void EndModules(Character c,string reason)
        {
            if (modules==null) return;
            var tools=Owner(c).Mind.Tools;
            for (int i=0;i<4;i++) if (Enabled(i))
                RecordModule(c,i,"end",new {reason,unobserved=i==2 ? tools.Run?.Event :
                    i==3 ? tools.Climb?.Event : null});
            tools.Current=null;
            tools.Attempted.Clear();
            tools.Run=tools.Climb=null;
        }

        internal void CloseModules()
        {
            var app=AppDomain.CurrentDomain;
            var stale=app.GetData(ModulesKey);
            app.SetData(ModulesKey,null);
            Wire.Require(stale==null && message==null && people.All(p=>p.Mind.Tools.Current==null &&
                p.Mind.Tools.Run==null && p.Mind.Tools.Climb==null && p.Mind.Tools.Attempted.Count==0),
                "module cleanup");
        }

        private double Score(int i,Features f,double[] row) => modules!.Model.Score(i,f.F,f.G,row);

        // The old mission may still be visible at this point. Only the bound NEW rank owns this row.
        private int PickPoint(Character c,Request r,Rank rank,int original,int[] ids,double[][] rows,
                              bool overflow,int legacy,string? unavailable=null)
        {
            if (!Enabled(0)) return legacy;
            var plan=r.Plan!;
            Wire.Require(plan is {Keep:false,Bound:true} && plan.Features!=null && plan.Goal==rank.Goal &&
                plan.Features.Goal==rank.Goal && Owner(c).Seq==rank.Seq &&
                seats[c].Active==rank.Seq && seats[c].Target==rank.Goal,"space rank");
            string? reason=unavailable ?? (Busy(c) ? "busy" : overflow ? "overflow" :
                ids.Length==0 ? "empty" : ids.Length==1 ? "single" : null);
            var scores=reason==null ? rows.Select(row=>Score(0,plan!.Features!,row)).ToArray() : Array.Empty<double>();
            int? choice=null;
            for (int i=0;i<scores.Length;i++)
                if (!choice.HasValue || scores[i]>scores[choice.Value]) choice=i;
            bool applied=Acting(0) && choice.HasValue;
            int index=applied ? choice!.Value : legacy;
            RecordModule(c,0,"point",new {rankSeq=rank.Seq,rank.Goal,rank.Binding,original,reason,
                ids,rows,overflow,scores,choice,legacy,applied,index,point=index<0 ? original : ids[index]},plan);
            return index;
        }

        private void PointEnded(Character c,Lease a,string reason)
        {
            var t=Owner(c).Mind.Task;
            if (Enabled(0) && t!=null && t.Seq==a.Seq)
                RecordModule(c,0,"point_end",new {a.Goal,point=a.Id,reason,inside=c.CurrentHull?.ID==t.Goal});
        }

        // Reads only. No Resolve/DropPoint during a query, no new decision or target.
        private string? Live(Character c,int? goal,double now,double deadline,bool issued)
        {
            var p=Owner(c);
            if (Busy(c)) return "busy";
            if (p.Mind.Task is not { } t || p.Mind.Tools.Current is not { } f) return "no_task";
            if (c.CurrentHull is not {Removed:false} h || c.Submarine==null || h.Submarine!=c.Submarine ||
                t.Goal!=goal || f.Goal!=goal || t.Seq!=p.Seq || p.Target!=goal || p.Resumed || p.Rejected ||
                p.Last?.Binding!=t.Binding || p.Aim!=null && !PeekPoint(c,p.Aim)) return "stale";
            if (h.ID==goal) return "inside";
            if (!(now<deadline) || seats[c].Active!=t.Seq || seats[c].Target!=goal) return "inactive";
            if (issued && p.Issued==null) return "unissued";
            return null;
        }

        private static double[]? Health(Character c,out double[]? raw)
        {
            raw=null;
            if (c.CharacterHealth==null) return null;
            double v=c.Vitality, max=c.MaxVitality, oxygen=c.Oxygen;
            if (!double.IsFinite(v) || !(max>0) || !double.IsFinite(max) || !double.IsFinite(oxygen)) return null;
            raw=new[]{v,max,oxygen};
            return new[]{Math.Clamp(v/max,0,1),1,Math.Clamp(oxygen/100,0,1),1};
        }

        private sealed record Measurement(int Event,int Frame,int Proposal,double X,double Y,int? Ladder);
        private static Measurement Measure(Character c,int id,int proposal,int? ladder=null)
        {
            var v=c.WorldPosition-c.Submarine!.WorldPosition;
            return new(id,frame,proposal,v.X,v.Y,ladder);
        }

        internal bool Gait(Character c,Hull? goal,double deadline,bool legacy)
        {
            var tools=Owner(c).Mind.Tools;
            var f=tools.Current;
            string? reason=Live(c,goal?.ID,GameMain.GameSession?.RoundDuration ?? double.NaN,deadline,true);
            if (reason==null && (goal!.Removed || goal.Submarine!=c.Submarine)) reason="invalid_goal";
            double[]? status=null;
            var health=reason==null ? Health(c,out status) : null;
            if (reason==null && health==null) reason="missing_status";
            double[]? local=reason==null ? new[]{health![0],health[1],health[2],health[3],
                f!.X[13],f.X[6],f.Scene[7],f.Scene[13]} : null;
            double? score=local==null ? null : Score(2,f!,local);
            bool requested=score>0, added=requested && Acting(2) && !legacy;
            int id=RecordModule(c,2,"query",new {goal=goal?.ID,reason,status,local,score,requested,legacy,added,
                returned=legacy || added});
            if (local!=null && tools.Run==null) tools.Run=Measure(c,id,f!.Proposal);
            return legacy || added;
        }

        private void ObserveModules(Character c)
        {
            if (modules==null || Busy(c) || c.Submarine==null) return;
            var tools=Owner(c).Mind.Tools;
            void ReportChange(int i,Measurement a)
            {
                var pos=c.WorldPosition-c.Submarine!.WorldPosition;
                RecordModule(c,i,"successor",new {trigger=a.Event,sourceProposal=a.Proposal,at=a.Frame,
                    x0=a.X,y0=a.Y,x=(double)pos.X,y=(double)pos.Y,room=c.CurrentHull?.ID,
                    a.Ladder,climbing=i==3 ? (bool?)c.IsClimbing : null,
                    selected=i==3 ? c.SelectedSecondaryItem?.ID : null});
            }
            if (tools.Run is { } r && frame>r.Frame) { ReportChange(2,r); tools.Run=null; }
            if (tools.Climb is { } l && frame>l.Frame) { ReportChange(3,l); tools.Climb=null; }
        }

        private sealed record ReportScope(int Number,string Sender,int? Task,int? Proposal,int Room,
                                          int? Goal,double Time);
        private ReportScope? message;
        internal int Report(Character c,Hull here,Hull? goal,double now,double deadline)
        {
            var f=Owner(c).Mind.Tools.Current;
            string? reason=Live(c,goal?.ID,now,deadline,false);
            if (reason==null && (!ReferenceEquals(here,c.CurrentHull) || goal!.Removed ||
                goal.Submarine!=c.Submarine)) reason="invalid_room";
            double[]? local=reason==null ? new[]{f!.X[0],f.X[2],f.X[3],f.X[4],f.X[5],f.X[6],
                f.Scene[13],f.Scene[14]} : null;
            double? score=local==null ? null : Score(1,f!,local);
            bool? include=score.HasValue ? score>0 : null;
            Hull? sent=Acting(1) && include==false ? null : goal;
            Wire.Require(message==null,"nested route report");
            var scope=new ReportScope(checked(++messageNumber),Who(c),Owner(c).Mind.Task?.Id,
                                      f?.Proposal,here.ID,sent?.ID,now);
            RecordModule(c,1,"request",new {message=scope.Number,room=here.ID,goal=goal?.ID,now,local,
                score,include,reason,outgoing=sent?.ID});
            int accepted;
            message=scope;
            try { accepted=GuardSystem.ReportPatrol(c,here,sent,now); }
            finally { message=null; }
            RecordModule(c,1,"sent",new {message=scope.Number,room=here.ID,goal=sent?.ID,now,accepted});
            return accepted;
        }

        // This hook is AFTER the receiver's own map lookup and memory.Receive. No recipient discovery.
        internal void Received(Character c,Hull here,Hull? goal,double now)
        {
            if (message is not { } s) return;
            Wire.Require(s.Sender!=Who(c) && s.Room==here.ID && s.Time==now &&
                (goal==null || s.Goal==goal.ID),"route receipt");
            RecordModule(c,1,"receive",new {message=s.Number,s.Sender,senderTask=s.Task,
                senderProposal=s.Proposal,room=here.ID,goal=goal?.ID,now});
        }
    }
}
