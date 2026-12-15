// Per-game graph configuration. No mutable static state or actor references added.
internal static partial class PatrolBridge
{
    internal const string GraphKey = "dda.patrol.intent_graph/1";
    internal static bool GraphEnabled(Character c) => seats.ContainsKey(c) && intent?.GraphEnabled==true;
    internal static bool GraphActing(Character c) => GraphEnabled(c) && LiveIntent.GraphActive;
    internal static bool GraphBusy(Character c) => GraphActing(c) && LiveIntent.Busy(c);
    internal static bool GraphContinuing(Character c,Hull? goal,double now,double deadline) =>
        !GraphActing(c) || LiveIntent.Continuing(c,goal,now,deadline);

    internal static bool GraphListen(Character c, int goal, double now, double deadline, bool patrolling,
                                      double age, double duration) =>
        GraphEnabled(c) && LiveIntent.Listen(c,goal,now,deadline,patrolling,age,duration);

    internal static bool GraphClue(Character c, int? goal, double age, double duration, bool confirmed, bool covered) =>
        GraphEnabled(c) && LiveIntent.Clue(c,goal,age,duration,confirmed,covered);

    internal static void Preview(Character c,Hull[] rooms,WayPoint[] goals,int at,int[][] links,int[,] dist,
                                 PatrolRoute memory,double now,double deadline,int dest,bool cache)
    {
        if (GraphEnabled(c))
            LiveIntent.Plan(c,rooms,goals,at,links,dist,memory,now,deadline,dest,cache);
    }

    private sealed partial class IntentRound
    {
        private sealed record Graph(GraphModel Model,string Mode,Action<string> Trace)
        {
            internal bool Active => Mode=="active";
        }
        private readonly Graph? graph;
        internal bool GraphEnabled => graph!=null;
        internal bool GraphActive => graph?.Active==true;

        private static Graph? ReadGraph()
        {
            var app = AppDomain.CurrentDomain;
            var data = app.GetData(GraphKey);
            app.SetData(GraphKey,null);
            if (data==null) return null;
            if (data is not Tuple<byte[],string,string,Action<string>> cfg ||
                cfg.Item3 is not ("shadow" or "active") || cfg.Item4==null)
                throw new InvalidOperationException("graph configuration");
            return new Graph(new GraphModel((byte[])cfg.Item1.Clone(),cfg.Item2),cfg.Item3,cfg.Item4);
        }

        private sealed record Mission(int Id,int Seq,string Kind,int Goal,int Original,int Point,
                                      int Start,double IssuedAt,double Deadline,double Gap,string Phase,
                                      string Binding,double OriginalDeadline);
        private sealed record Signal(int? Goal,double Age,double Duration,bool Confirmed,bool Covered);
        private sealed class Mind
        {
            internal int Event, Count;
            internal double[] Hidden = new double[GraphModel.Width];
            internal Mission? Task;
            internal Signal? Signal;
            internal double? LastTime;
            internal int? GapPoint;
            internal double LastGap;
            internal bool Unsafe;
            internal int? Delivered;
        }

        private sealed record Offer(int Event,double Now,double Deadline,double[] Hidden,int[] Legal,
                                    bool Keep,int Index,int? Goal,string Kind,int[] Ids,int[] Defaults,double[] Gaps)
        {
            internal bool Bound;
        }

        private int Log(Character c,string kind,object data,int? call=null)
        {
            var mind = Owner(c).Mind;
            var task = mind.Task;
            int ordinal = checked(++mind.Event);
            graph!.Trace(JsonSerializer.Serialize(new {
                schema="intent-graph/1",game=episode,seat=Who(c),actor=(int)c.ID,frame,
                @event=ordinal,mode=graph.Mode,kind,taskId=task?.Id,call,seq=task?.Seq,data
            },json));
            return ordinal;
        }

        private static bool? OpenPath(Character c)
        {
            var path = ((c.AIController as HumanAIController)?.SteeringManager as IndoorsSteeringManager)?.CurrentPath;
            return path==null ? null : path.Unreachable ? false : path.Finished ? null : true;
        }

        internal void ContextGraph(Character c,bool contact,bool emergency)
        {
            if (graph==null) return;
            var m=Owner(c).Mind;
            m.Unsafe=contact || emergency;
            m.Signal=null;
        }

        internal bool Busy(Character c) => Owner(c).Mind.Unsafe || Owner(c).Dead ||
            c.Removed || c.IsDead || c.IsIncapacitated || Ended113(c);

        internal bool Continuing(Character c,Hull? goal,double now,double deadline)
        {
            var p=Owner(c);
            if (Busy(c) || p.Rejected || p.Resumed || goal==null || goal.Removed ||
                p.Mind.Task is not { } t || t.Goal!=goal.ID || t.Seq!=p.Seq ||
                p.Target!=t.Goal || c.CurrentHull==null || goal.Submarine!=c.Submarine || now>=deadline)
                return false;
            if (p.Aim!=null && Resolve(c,goal)==null) return false;
            if (goal==c.CurrentHull) return OnFinalLeg(c,goal);
            return seats[c].Active==t.Seq && seats[c].Target==t.Goal;
        }

        // Called at the duty boundary before Listen could reset the destination. Later priority
        // checks still have the last word. A suggestion here is not evidence of an actual seek.
        internal bool Listen(Character c,int goal,double now,double deadline,bool patrolling,
                             double age,double duration)
        {
            var p = Owner(c);
            var t = p.Mind.Task;
            var ex = seats[c];
            bool final = p.Aim is { Entered: int enter, Sent: true } a && a.Goal==goal &&
                         frame-enter<PointHead.FinishFrames && c.CurrentHull?.ID==goal;
            bool? path = OpenPath(c);
            bool valid = t!=null && t.Goal==goal && t.Seq==p.Seq && p.Target==goal &&
                (ex.Active==t.Seq && ex.Target==goal || final) && p.Issued.HasValue && !p.Rejected &&
                !p.Dead && !c.Removed && !c.IsDead && !c.IsIncapacitated && !Ended113(c) &&
                patrolling && now<deadline && path!=false;
            // Never ask the mutating spatial resolver to validate a shadow decision.
            valid &= !Busy(c) && !p.Resumed && (p.Aim==null || PeekPoint(c,p.Aim)) &&
                     p.Mind.Task!=null && (final || c.CurrentHull?.ID!=goal);
            valid &= duration>=0 && duration<0.28;
            bool keep = graph!.Active && valid;
            Log(c,"listen",new {task=t,goal,now,deadline,patrolling,age,duration,final,path,valid,keep});
            return keep;
        }

        private bool PeekPoint(Character c,Lease a)
        {
            var p=Owner(c);
            return a.Seq==p.Seq && a.Goal==p.Target && a.Target.TryGetTarget(out var w) &&
                w.ID==a.Id && w.CurrentHull is { } h && h.ID==a.Goal && h.Submarine is { } s &&
                ReferenceEquals(c.Submarine,s) && InMap(w,s) && Interior(w,h) &&
                w.linkedTo.OfType<WayPoint>().Any(next=>next!=w && InMap(next,s));
        }

        internal bool Clue(Character c,int? goal,double age,double duration,bool confirmed,bool covered)
        {
            Owner(c).Mind.Signal = goal.HasValue ? new Signal(goal,age,duration,confirmed,covered) : null;
            return graph!.Active && goal.HasValue;
        }

        private static double Gap(Character c,WayPoint point)
        {
            var d = point.WorldPosition-c.WorldPosition;
            return Math.Sqrt((double)d.X*d.X+(double)d.Y*d.Y);
        }

        // Only the pre-decision snapshot is read here. Preview neither requests a ranking nor
        // mutates the visit table, route RNG, spatial lease, previous receipt or hidden vector.
        internal void Plan(Character c,Hull[] rooms,WayPoint[] goals,int at,int[][] links,int[,] dist,
                           PatrolRoute memory,double now,double deadline,int dest,bool cache)
        {
            var r = Current(c);
            var p = Owner(c);
            var m = p.Mind;
            var t = m.Task;
            if (t!=null && dest>=0 && rooms[dest].ID==t.Goal && t.Deadline!=deadline)
                m.Task=t=t with {Deadline=deadline};
            var signal = m.Signal;
            int[] ids = rooms.Select(h=>(int)h.ID).ToArray();
            int[] defaults = goals.Select(w=>(int)w.ID).ToArray();
            int[] domain = Enumerable.Range(0,ids.Length)
                .Where(i=>i!=at && dist[at,i] is >=1 and <=6 && links[i].Length>0).ToArray();
            int[] legal = domain.Select(i=>ids[i]).ToArray();
            Wire.Require(r.Plan==null && now>=0 && (m.LastTime==null || now>=m.LastTime) &&
                ReferenceEquals(rooms[at],c.CurrentHull) && r.Key.Origin==ids[at] &&
                ids.Distinct().Count()==ids.Length && legal.Length<=64, "graph context");
            bool final = cache && dest==at && p.Aim is { Sent:true, Entered:int enter } finalAim &&
                frame-enter<PointHead.FinishFrames && t!=null && finalAim.Seq==t.Seq &&
                finalAim.Id==t.Point && finalAim.Goal==t.Goal;
            bool matched = cache && t!=null && t.Seq==p.Seq && t.Goal==ids[dest] &&
                (final || dest!=at && r.Active==t.Seq && r.Goal==t.Goal) && !p.Rejected &&
                !p.Resumed && !rooms[dest].Removed && !Busy(c) && rooms[dest].Submarine==c.Submarine;
            bool canKeep = matched && (final || legal.Contains(t!.Goal));
            bool? path = canKeep && p.Issued.HasValue ? OpenPath(c) : null;
            var gap = goals.Select(w=>Gap(c,w)).ToArray();
            if (canKeep && p.Aim is { } activePoint && activePoint.Seq==t!.Seq &&
                activePoint.Target.TryGetTarget(out var w)) gap[dest]=Gap(c,w);
            bool progress = canKeep && m.GapPoint==t!.Point;
            var table = memory.GraphVisits(now);
            var x = new double[ids.Length][];
            for (int i=0;i<ids.Length;i++)
            {
                var (own,peer,claim) = table[i];
                x[i] = new[] { Math.Min(1,(own??24)/24),own.HasValue ? 1d : 0,
                    Math.Min(1,(peer??24)/24),peer.HasValue ? 1d : 0,
                    Math.Min(1,(claim??5)/5),claim.HasValue ? 1d : 0,
                    dist[at,i]>0 ? 1d/dist[at,i] : 0,Math.Min(1,links[i].Length/5d),
                    i==at ? 1d : 0,canKeep && i==dest ? 1d : 0,signal?.Goal==ids[i] ? 1d : 0,
                    Math.Clamp(rooms[i].Rect.Width/2000d,0,1),Math.Clamp(rooms[i].Rect.Height/500d,0,1),
                    Math.Min(1,gap[i]/1500) };
            }
            double[] scene = {
                canKeep ? 1 : 0, canKeep ? Math.Clamp((deadline-now)/6,0,1) : 0,
                canKeep ? Math.Clamp((now-t!.IssuedAt)/6,0,1) : 0, canKeep ? x[dest][13] : 0,
                progress ? 1 : 0, progress ? Math.Clamp((m.LastGap-gap[dest])/375,-1,1) : 0,
                path.HasValue ? 1 : 0, path==false ? 1 : 0, final ? 1 : 0,
                Math.Min(1,now-(m.LastTime??now)), signal==null ? 0 : 1,
                Math.Clamp((signal?.Age??0)/4,0,1), Math.Clamp(signal?.Duration??0,0,1),
                signal?.Confirmed==true ? 1 : 0,signal?.Covered==true ? 1 : 0,
                canKeep && p.Issued.HasValue ? 1 : 0
            };
            bool[] mask = domain.Select(i=>!(canKeep && (final || i==dest)) && !rooms[i].Removed &&
                ReferenceEquals(rooms[i].Submarine,rooms[at].Submarine) &&
                InMap(goals[i],rooms[at].Submarine!) && ReferenceEquals(goals[i].CurrentHull,rooms[i])).ToArray();
            static double? Reading(float n) => float.IsFinite(n) ? n : null;
            double? vitality=null, maximum=null, oxygen=null;
            if (c.CharacterHealth!=null)
            {
                vitality=Reading(c.Vitality);
                maximum=Reading(c.MaxVitality);
                oxygen=Reading(c.Oxygen);
            }
            bool known=vitality.HasValue && maximum>0;
            bool fresh=x.Any(row=>(row[6]>0 || row[8]>0) && row[5]==1 && row[4]<1);
            double[] extra = {
                known ? Math.Clamp(vitality!.Value/maximum!.Value,0,1) : 0, known ? 1 : 0,
                Math.Clamp((oxygen??0)/100,0,1), oxygen.HasValue ? 1 : 0,
                legal.Length/64d, fresh ? 1 : 0
            };
            var available = seats[c].BeforeDecision;
            Log(c,"observation",new {origin=r.Key.Origin,now,deadline,cache,task=t,signal,ids,defaults,
                links,at,dest,own=table.Select(z=>z.own),peer=table.Select(z=>z.peer),claim=table.Select(z=>z.claim),
                gap,path,legal,mask,canKeep,x,scene,extra,before=m.Hidden,vitality,maximum,oxygen,
                width=rooms.Select(h=>h.Rect.Width),height=rooms.Select(h=>h.Rect.Height),
                available=available?.Seq,delivered=m.Delivered,active=r.Active,issued=r.Issued},r.Key.Call);
            var result = graph!.Model.Forward(x,links,scene,extra,m.Hidden);
            int index = -1;
            bool hold = canKeep;
            double best = canKeep ? result.Scores[dest] : double.NegativeInfinity;
            for (int j=0;j<legal.Length;j++)
            {
                double score = result.Scores[domain[j]];
                if (!mask[j] || score<=best) continue;
                best=score; index=j; hold=false;
            }
            Wire.Require(hold || index>=0 || legal.Length==0, "no valid graph target");
            int? goal = hold ? t!.Goal : index<0 ? null : legal[index];
            string choice = hold ? "keep" : index<0 ? "empty" :
                signal?.Goal==goal ? "investigate" : "patrol";
            int number = Log(c,"proposal",new {choice,goal,index=hold ? (int?)null : index,
                legal,viaRank=graph.Active && !hold,source="graph",after=result.Hidden,value=result.Value,
                fused=result.Fused,
                scores=domain.Select(i=>result.Scores[i]),mask,keepScore=canKeep ? result.Scores[dest] : (double?)null},
                r.Key.Call);
            r.Plan = new Offer(number,now,deadline,result.Hidden,legal,hold,index,goal,choice,ids,defaults,gap);
        }

        internal void BindGraph(Character c,string wire,int[] legal)
        {
            if (graph?.Active!=true) return;
            var r = Current(c);
            var plan = r.Plan ?? throw new InvalidOperationException("rank without graph proposal");
            Wire.Require(!plan.Keep && !plan.Bound && plan.Legal.SequenceEqual(legal),"graph rank domain");
            using var doc = JsonDocument.Parse(wire);
            var ctx = doc.RootElement.GetProperty("context");
            int rankCall = ctx.GetProperty("call").GetInt32(), rankSeq = ctx.GetProperty("seq").GetInt32();
            Wire.Require(rankSeq==seats[c].Count+1 && rankCall==(r.Prior?.Call??0)+1 &&
                rankCall==routeCalls[c==recipient ? 0 : 1] &&
                ctx.GetProperty("frame").GetInt32()==frame && ctx.GetProperty("origin").GetInt32()==r.Key.Origin &&
                ctx.GetProperty("seat").GetString()==Who(c) && ctx.GetProperty("game").GetString()==episode &&
                ctx.GetProperty("legal").EnumerateArray().Select(v=>v.GetInt32()).SequenceEqual(legal),
                "graph rank identity");
            string binding = Convert.ToHexString(SHA256.HashData(Encoding.UTF8.GetBytes(wire))).ToLowerInvariant();
            plan.Bound = true;
            Log(c,"rank_bind",new {proposal=plan.Event,viaRank=true,origin=r.Key.Origin,rankCall,rankSeq,binding,
                legal,index=plan.Index,target=plan.Goal??0,source="graph",choice=plan.Kind},r.Key.Call);
        }
    }
}
