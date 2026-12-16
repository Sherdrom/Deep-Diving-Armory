#nullable enable
using System;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using DDA.Research.Intent;

namespace DDA.EnemyAI;

// All long-lived state is by value, per round. No route callback, world or executor is retained.
internal static partial class PatrolBridge
{
    internal const string IntentKey = "dda.patrol.intent.resume/1";
    private static IntentRound? intent;
    private static IntentRound LiveIntent => intent ?? throw new InvalidOperationException("intent not installed");

    private static IntentRound TakeIntent(string game)
    {
        var app = AppDomain.CurrentDomain;
        var input = app.GetData(IntentKey);
        app.SetData(IntentKey,null);
        if (intent != null || input is not Tuple<byte[],string,string,Action<string>> config ||
            config.Item3 is not ("single" or "resume") || config.Item4 == null)
            throw new InvalidOperationException("missing, stale or malformed intent configuration");
        var bytes = (byte[])config.Item1.Clone();
        var model = new IntentModel(bytes,config.Item2);
        using var doc = JsonDocument.Parse(bytes);
        Wire.Require(doc.RootElement.GetProperty("heads").TryGetProperty("reconsider",out _),
                     "missing reconsider head");
        return new IntentRound(game,model,config.Item3,config.Item4);
    }

    private static void StopIntent()
    {
        var round = LiveIntent;
        intent = null;
        var app = AppDomain.CurrentDomain;
        var stale = app.GetData(IntentKey);
        app.SetData(IntentKey,null);
        Wire.Require(stale == null,"unexpected intent rebind");
        round.Close();
    }

    internal static void OriginalIntent(Character c,string branch,int? goal)
    {
        if (seats.ContainsKey(c)) LiveIntent.Original(c,branch,goal);
    }

    internal static bool RenewIntent(Character c,Hull target,Hull[] rooms,int room,int[,] distance,int[][] links)
        => seats.ContainsKey(c) && LiveIntent.Cache(c,target,rooms,room,distance,links);

    // Nested in the per-game patrol bridge. Never retains a world object, route or callback.
    private readonly record struct Pause(int Seq, int Stop, int Origin, int Goal);
    private static void ListenTick(Character c, GuardAction old, bool contact, bool emergency)
    {
        if (seats.ContainsKey(c) && (contact || emergency || old != GuardAction.Listen))
            LiveIntent.Forget(c);
    }

    private static void ListenSwitch(Character c, GuardAction next, bool safety)
    {
        if (!seats.TryGetValue(c, out var ex)) return;
        if (next != GuardAction.Listen || safety) LiveIntent.Forget(c);
        else if (ex.Active != 0) LiveIntent.Suspend(c, ex);
    }

    internal static int AfterListen(Character c, bool noGoal, Hull[] rooms, int room, int[,] dist,
                                    int[][] links, bool beforeDeadline)
    {
        if (!seats.TryGetValue(c, out var ex)) return -1;
        return LiveIntent.Resume(c, ex, noGoal, rooms, room, dist, links, beforeDeadline);
    }

    private sealed partial class IntentRound
    {
        internal void Forget(Character c) => Owner(c).Pending = null;

        // Before the original Yield, consult only this actor's already observed steering state.
        // Yield still closes the action. This marker is not an outstanding request.
        internal void Suspend(Character c, ActionExecutor ex)
        {
            var p = Owner(c);
            p.Pending = null;
            if (graph?.Active==true) return;
            if (p.Dead || p.Rejected || p.Resumed || p.Issued is null || c.CurrentHull == null ||
                p.Last is not { } prior || prior.Seq != ex.Active || prior.Goal != ex.Target ||
                !ex.CanSuspend(frame, c.CurrentHull.ID)) return;
            p.Pending = new Pause(ex.Active, frame, c.CurrentHull.ID, ex.Target);
        }

        // The first subsequent choose consumes the marker even when it cannot restore the goal.
        // Restore the old index only. Keep the original deadline and the original game priority.
        internal int Resume(Character c, ActionExecutor ex, bool noGoal, Hull[] rooms, int room,
                            int[,] dist, int[][] links, bool beforeDeadline)
        {
            var p = Owner(c);
            if (p.Pending is not { } x) return -1;
            p.Pending = null;
            var r = Current(c);
            if (!noGoal || !beforeDeadline || p.Dead || p.Resumed || p.Rejected || !ex.Ready ||
                c.IsDead || c.IsIncapacitated || c.Removed || Ended113(c) ||
                ex.Count != x.Seq || p.Seq != x.Seq || r.Prior is not { } prior ||
                prior.Seq != x.Seq || prior.Goal != x.Goal || frame - prior.Frame >= 360 ||
                frame - x.Stop is < 1 or > 60 || (uint)room >= rooms.Length ||
                !ReferenceEquals(c.CurrentHull, rooms[room]) || rooms[room].Removed ||
                rooms[room].ID != x.Origin || rooms[room].Submarine == null) return -1;
            int i = Array.FindIndex(rooms, h => h.ID == x.Goal);
            if (i < 0 || i == room || rooms[i].Removed || rooms[i].Submarine != rooms[room].Submarine ||
                dist[room,i] is < 1 or > 6 || links[i].Length == 0) return -1;
            r.PauseAt = x.Stop;
            r.Restored = mode == "resume";
            return r.Restored ? i : -1;
        }
    }

    private sealed partial class IntentRound
    {
        private sealed record Rank(int Frame,int Call,int Seq,int? Goal,string Binding,bool ByPolicy);
        private sealed class Personal
        {
            internal Rank? Last;
            internal readonly Mind Mind=new();
            internal readonly Dictionary<int,int> RetryAfter=new();
            internal Lease? Aim;
            internal Pause? Pending;
            internal int Seq, Target;
            internal int? Issued;
            internal bool Dead, Used, Resumed, Rejected;
        }

        private sealed class Request(Turn turn, Prediction? prediction, ActionExecutor ex, Personal owner)
        {
            internal readonly Turn Key = turn;
            internal readonly Prediction? Pred = prediction;
            internal readonly Rank? Prior = owner.Last;
            internal readonly int Active = ex.Active;
            internal readonly int? Goal = ex.Active == 0 ? null : ex.Target;
            internal readonly int? Issued = ex.Active == 0 ? null : owner.Issued;
            internal string? Branch, Reason;
            internal int? Old, PauseAt;
            internal bool Restored;
            internal bool Eligible, Suggested, Applied, Veto;
            internal Rank? New;
            internal Offer? Plan;
            internal int K;
            internal double[]? Selected;
        }

        private readonly Personal[] people = {new(),new()};
        private readonly IntentMemory? memory;
        private readonly string mode;
        private readonly Action<string> sink;
        private Request? open;

        internal IntentRound(string game,IntentModel model,string mode,Action<string> sink)
        {
            memory = new IntentMemory(model,game);
            (spatial,report,steer) = ReadPoint();
            graph = ReadGraph();
            modules = ReadModules();
            this.mode = mode;
            this.sink = sink;
        }

        private Personal Owner(Character c) => people[c == recipient ? 0 : 1];

        internal void ObserveLife(Character c)
        {
            var p = Owner(c);
            if (p.Pending is { } x &&
                (c.Removed || c.IsDead || c.IsIncapacitated || c.CurrentHull?.ID != x.Origin ||
                 frame-x.Stop>60 || Ended113(c))) p.Pending = null;
            ObserveModules(c);
            PointProgress(c);
            GraphLife(c);
            if (!p.Dead && (c.IsDead || Ended113(c)))
            {
                memory?.Death(episode,Who(c),frame);
                p.Dead = true;
            }
        }

        // Called before the original enter mirror, never from Rank.
        internal void Enter(Character c,ActionExecutor ex)
        {
            ObserveLife(c);
            var p = Owner(c);
            Wire.Require(open == null && !c.Removed && !p.Dead && recipient != null &&
                         (ex.Active == 0 || (ex.Active == p.Seq && ex.Target == p.Target)), "intent entry");
            var key = new Turn(episode,Who(c),frame,checked(chooseCalls[c==recipient?0:1]+1),c.CurrentHull?.ID ?? 0);
            open = new Request(key,memory?.Enter(key),ex,p);
            if (graph!=null) Log(c,"enter",new {origin=key.Origin,rankSeq=ex.Count+1,
                rankCall=routeCalls[c==recipient?0:1]+1},key.Call);
        }

        private Request Current(Character c)
        {
            if (open is not { } r || r.Key.Game != episode || r.Key.Seat != Who(c) ||
                r.Key.Frame != frame || r.Key.Call != chooseCalls[c==recipient?0:1])
                throw new InvalidOperationException("intent turn mismatch");
            return r;
        }

        internal void Original(Character c,string branch,int? goal)
        {
            var r = Current(c);
            Wire.Require(r.Branch == null,"duplicate original branch");
            r.Branch = r.Reason = branch;
            r.Old = goal;
        }

        internal bool Cache(Character c,Hull target,Hull[] rooms,int room,int[,] distance,int[][] links)
        {
            var r = Current(c);
            var p = Owner(c);
            Wire.Require(r.Branch == null,"duplicate cache branch");
            r.Branch = "cache";
            r.Old = target.ID;
            if (graph?.Active==true) return DecideGraph(c,r);
            if (memory==null) { r.Reason="native_cache"; return false; }
            string Reason()
            {
                if (p.Dead || c.Removed || c.IsDead || c.IsIncapacitated || Ended113(c)) return "inactive";
                if (r.Key.Origin == target.ID) return "same_room";
                if (r.Key.Origin <= 0 || !ReferenceEquals(c.CurrentHull,rooms[room]) ||
                    rooms[room].Removed || target.Removed || target.ID == 0 ||
                    rooms[room].Submarine == null || rooms[room].Submarine != target.Submarine) return "invalid_room";
                if (r.Active == 0) return "interrupted";
                if (p.Resumed) return "unranked_resume";
                if (r.Prior is not { } prior || prior.Seq != r.Active ||
                    prior.Goal != r.Old || r.Goal != r.Old) return "ticket_mismatch";
                if (p.Rejected) return "dispatch_rejected";
                if (r.Issued == null) return "not_issued";
                if (p.Used) return "used";
                if (frame-prior.Frame < 60) return "too_soon";
                // The same six-hop predicate as PatrolRoute. No call into the scorer, no candidate mutation.
                int count = 0;
                for (int i=0;i<rooms.Length;i++)
                {
                    if (i==room || distance[room,i] is <1 or >6 || links[i].Length==0) continue;
                    if (rooms[i].Removed || rooms[i].Submarine != target.Submarine) return "invalid_room";
                    if (++count>64) return "over_capacity";
                }
                return count == 0 ? "unreachable" : "eligible";
            }
            r.Reason = Reason();
            r.Eligible = r.Reason == "eligible";
            r.Suggested = r.Eligible && r.Pred!.logits["reconsider"] >= 0;
            r.Veto = r.Suggested && r.Prior is { ByPolicy: true };
            r.Applied = r.Suggested && !r.Veto;
            return r.Applied;
        }

        // Copy the exact response of the lower selector. It remains the sole consumer of route draws.
        internal void Stage(Character c,string wire,int index,int[] legal)
        {
            var r = Current(c);
            CheckGraphIndex(r,index);
            using var doc = JsonDocument.Parse(wire);
            var ctx = doc.RootElement.GetProperty("context");
            var packet = doc.RootElement.GetProperty("packet");
            var ids = ctx.GetProperty("legal");
            var rows = packet.GetProperty("rows");
            int call = ctx.GetProperty("call").GetInt32(), seq = ctx.GetProperty("seq").GetInt32();
            Wire.Require(r.Branch != null && r.New == null && (r.Branch != "cache" || r.Applied) &&
                         ctx.GetProperty("game").GetString() == r.Key.Game &&
                         ctx.GetProperty("seat").GetString() == r.Key.Seat &&
                         ctx.GetProperty("frame").GetInt32() == r.Key.Frame &&
                         ctx.GetProperty("origin").GetInt32() == r.Key.Origin &&
                         call == (r.Prior?.Call ?? 0)+1 && seq == seats[c].Count+1 &&
                         packet.GetProperty("version").GetString()=="route-descriptor/1" &&
                         ids.GetArrayLength()==legal.Length && rows.GetArrayLength()==legal.Length &&
                         legal.Length<=64 && (legal.Length==0 ? index==-1 : (uint)index<legal.Length),
                         "intent rank identity");
            for (int i=0;i<legal.Length;i++)
                Wire.Require(ids[i].GetInt32()==legal[i] && rows[i].GetProperty("id").GetInt32()==legal[i],
                             "intent order");
            r.K = legal.Length;
            r.Selected = index<0 ? null : Wire.Vector(rows[index].GetProperty("values"),6);
            var hash = Convert.ToHexString(SHA256.HashData(Encoding.UTF8.GetBytes(wire))).ToLowerInvariant();
            r.New = new Rank(frame,call,seq,index<0 ? null : legal[index],hash,r.Applied);
        }

        // Observed after the original execution mirror, including unranked resumptions.
        internal void Opened(Character c,ActionExecutor ex,int[]? legal)
        {
            var p = Owner(c);
            Wire.Require(ex.Active == p.Seq+1 && ex.Target>0 && !p.Dead,"intent execution order");
            if (legal != null)
            {
                var r = Current(c);
                Wire.Require(r.New?.Seq == ex.Active && r.New.Goal == ex.Target &&
                             r.K == legal.Length,"intent execution target");
            }
            else Wire.Require(open == null,"resume during rank");
            p.Seq = ex.Active;
            p.Target = ex.Target;
            p.Issued = null;
            p.Resumed = legal == null;
            p.Rejected = false;
        }

        // Only a successful return from the original Dispatch counts as an issue.
        internal void Dispatched(Character c,int seq,int target,bool sent)
        {
            var p = Owner(c);
            Wire.Require(seq == p.Seq && target == p.Target && open == null,"intent dispatch owner");
            p.Rejected = !sent;
            if (sent) p.Issued ??= frame;
        }

        internal void Complete(Character c,ActionExecutor ex,int? goal)
        {
            var r = Current(c);
            var p = Owner(c);
            bool ranked = r.New != null;
            Wire.Require(r.Branch != null && r.Reason != null &&
                         ranked == (r.Branch=="cache" ? r.Applied : r.Branch!="no_room") &&
                         (ranked ? r.New!.Goal==goal : r.Old==goal) &&
                         (!ranked || goal==null || (ex.Active==r.New!.Seq && ex.Target==goal)) &&
                         (!r.Applied || r.K>0 || graph?.Active==true && r.New?.Goal==null),"intent return");
            memory?.Complete(r.Key,ranked,goal,r.K,r.Selected);
            CommitGraph(c,r,goal);
            if (ranked && goal==null) DropPoint(c,"empty");
            if (ranked) { p.Last = r.New; p.Used = false; }
            else if (r.Eligible) p.Used = true;
            if (r.Pred==null) { open=null; return; }
            var t = r.Key;
            var data = JsonSerializer.Serialize(new {
                schema="patrol-intent-resume/1", game=t.Game, seat=t.Seat, actor=(int)c.ID, frame=t.Frame,
                call=t.Call, origin=t.Origin, mode, branch=r.Branch, reason=r.Reason, oldGoal=r.Old,
                activeSeq=r.Active, activeGoal=r.Goal, issued=r.Issued, rankFrame=r.Prior?.Frame,
                rankCall=r.Prior?.Call, rankSeq=r.Prior?.Seq, rankGoal=r.Prior?.Goal, rankBinding=r.Prior?.Binding,
                eligible=r.Eligible, pauseAt=r.PauseAt, restored=r.Restored, suggested=r.Suggested, protectedRank=r.Prior?.ByPolicy ?? false, veto=r.Veto, applied=r.Applied,
                ranked, goal, options=r.K, selected=r.Selected, r.Pred.x, r.Pred.h, r.Pred.logits
            });
            if (graph!=null) Log(c,"return",new {ranked,goal,proposal=r.Plan?.Event,
                binding=r.New?.Binding},t.Call);
            open = null;
            sink(data);
        }

        internal void Close()
        {
            Wire.Require(open == null,"unfinished intent request");
            foreach (var p in people) p.Aim=null;
            memory?.Close();
        }
    }
}

// Projected after IntentGate.cs. This head never calls the room chooser or consumes a route draw.
internal sealed class PointHead
{
    internal const int Limit = 64;
    internal const double Radius = 70;
    internal const int FinishFrames = 120;
    private readonly double[] w;

    internal PointHead(byte[] bytes, string pin)
    {
        Wire.Require(Convert.ToHexString(SHA256.HashData(bytes)).ToLowerInvariant()==pin,"point pin");
        using var document = JsonDocument.Parse(bytes);
        var m = document.RootElement;
        Wire.Fields(m,"schema","name","inputs","memory","width","limit","reduction","hidden","origin","weights");
        Wire.Require(m.GetProperty("schema").GetString()=="spatial-move/1" &&
            m.GetProperty("name").GetString()=="spatial_move" && m.GetProperty("width").GetInt32()==8 &&
            m.GetProperty("limit").GetInt32()==Limit && m.GetProperty("reduction").GetString()=="first-maximum" &&
            m.GetProperty("hidden").GetString()=="tanh" && m.GetProperty("memory").GetString()=="intent.h/16" &&
            m.GetProperty("origin").GetString()=="synthetic-geometry/1" &&
            m.GetProperty("inputs").EnumerateArray().Select(x=>x.GetString()).SequenceEqual(
                new[]{"localX","localY","absX","absY","travel","links","hops","clearance"}),"point version");
        w = Wire.Vector(m.GetProperty("weights"),208);
        Wire.Require(w.All(x=>Math.Abs(x)<=32),"point weights");
    }

    internal static double[] Features(double x, double y, double width, double height, double ax, double ay, int links, int hops)
    {
        Wire.Require(width>0 && height>0 && Math.Abs(x)*2<=width && Math.Abs(y)*2<=height &&
            double.IsFinite(ax) && double.IsFinite(ay) && links>0 && hops>=0,"point geometry");
        double u = 2*x/width, v = 2*y/height;
        return new[] {u,v,Math.Abs(u),Math.Abs(v), Math.Min(1,Math.Sqrt((ax-x)*(ax-x)+(ay-y)*(ay-y))/1500),
                      Math.Min(1,links/4d), Math.Min(1,hops/24d), 1-Math.Max(Math.Abs(u),Math.Abs(v))};
    }

    internal (int chosen, double[] scores) Choose(double[][] rows, double[] memory)
    {
        Wire.Require(rows.Length<=Limit && memory.Length==16 && memory.All(x=>Math.Abs(x)<=1),"point domain");
        double[] scores = new double[rows.Length];
        int chosen = -1;
        for (int i=0; i<rows.Length; i++)
        {
            var row = rows[i];
            Wire.Require(row.Length==8 && row.All(x=>Math.Abs(x)<=1),"point feature");
            for (int j=0; j<8; j++)
            {
                double a = w[192+j];
                for (int k=0; k<8; k++) a += w[j*24+k]*row[k];
                for (int k=0; k<16; k++) a += w[j*24+8+k]*memory[k];
                scores[i] += w[200+j]*Math.Tanh(a);
            }
            if (chosen<0 || scores[i]>scores[chosen]) chosen=i;
        }
        return (chosen,scores);
    }
}

// Projected into the isolated patrol bridge. Point leases refer to a single live route execution.
internal static partial class PatrolBridge
{
    internal const string PointKey = "dda.patrol.spatial_move/1";

    internal static void NewPoint(Character c, Hull target, WayPoint original)
    {
        if (!seats.ContainsKey(c)) return;
        LiveIntent.AssignPoint(c, target, original);
        points[c]=LiveIntent.Resolve(c,target) ?? original;
    }

    internal static Vector2 PositionFor(Character c, Hull target, WayPoint original)
    {
        if (seats.ContainsKey(c) && LiveIntent.Resolve(c,target) is { } point)
            return point.WorldPosition;
        if (GraphActing(c) && ReferenceEquals(c.CurrentHull,target)) return c.WorldPosition;
        return original.WorldPosition;
    }

    internal static bool FinishInside(Character c, Hull target) =>
        seats.ContainsKey(c) && LiveIntent.OnFinalLeg(c,target);

    private sealed partial class IntentRound
    {
        private sealed record Node(int id, int hull, double x, double y, bool transit, int[] links);
        private sealed class Lease(int seq, int goal, WayPoint point)
        {
            internal readonly int Seq=seq, Goal=goal, Id=point.ID;
            internal readonly WeakReference<WayPoint> Target = new(point);
            internal int? Entered;
            internal bool Sent, Final;
        }
        private readonly PointHead? spatial;
        private readonly Action<string>? report;
        private readonly bool steer;

        private static (PointHead?, Action<string>?, bool) ReadPoint()
        {
            var app = AppDomain.CurrentDomain;
            var input = app.GetData(PointKey);
            app.SetData(PointKey,null);
            if (input == null) return (null,null,false);
            if (input is not Tuple<byte[],string,string,Action<string>> config ||
                config.Item3 is not ("shadow" or "active") || config.Item4==null)
                throw new InvalidOperationException("point configuration");
            return (new PointHead((byte[])config.Item1.Clone(),config.Item2),config.Item4,config.Item3=="active");
        }

        private void LogPoint(Character c,int seq,int goal,string kind,object data) =>
            report?.Invoke(JsonSerializer.Serialize(new {game=episode,seat=Who(c),actor=(int)c.ID,frame,seq,goal,kind,data}));

        private static bool InMap(WayPoint w,Submarine sub) =>
            !w.Removed && !w.IsDisabled && w.SpawnType==SpawnType.Path &&
            w.CurrentHull is {Removed:false} h && ReferenceEquals(h.Submarine,sub) &&
            float.IsFinite(w.WorldPosition.X) && float.IsFinite(w.WorldPosition.Y);

        private static bool Interior(WayPoint w,Hull h)
        {
            var p=w.WorldPosition;
            var center=h.WorldPosition;
            return ReferenceEquals(w.CurrentHull,h) && w.Ladders==null && w.ConnectedGap==null &&
                   Math.Abs((double)p.X-center.X)*2<=h.Rect.Width &&
                   Math.Abs((double)p.Y-center.Y)*2<=h.Rect.Height;
        }

        internal void AssignPoint(Character c,Hull target,WayPoint original)
        {
            if (spatial==null && !Enabled(0)) return;
            var r=Current(c);
            var rank=r.New ?? throw new InvalidOperationException("unranked spatial action");
            var owner=Owner(c);
            Wire.Require(rank.Goal==target.ID && owner.Seq==rank.Seq && r.Key.Origin!=target.ID,"point assignment");
            DropPoint(c,"replaced");
            void Fallback(string why)
            {
                PickPoint(c,r,rank,original.ID,Array.Empty<int>(),Array.Empty<double[]>(),false,-1,why);
                LogPoint(c,rank.Seq,target.ID,"fallback",new {call=r.Key.Call,binding=rank.Binding,why});
            }
            if (c.Removed || c.IsDead || c.IsIncapacitated || target.Removed || c.CurrentHull==null ||
                target.Submarine is not { } sub || !ReferenceEquals(c.CurrentHull.Submarine,sub) ||
                target.Rect.Width<=0 || target.Rect.Height<=0)
            { Fallback("unavailable"); return; }

            var center=target.WorldPosition;
            double ax=(double)c.WorldPosition.X-center.X, ay=(double)c.WorldPosition.Y-center.Y;
            if (!double.IsFinite(ax) || !double.IsFinite(ay)) { Fallback("position"); return; }
            var live=WayPoint.WayPointList.Where(w=>InMap(w,sub)).OrderBy(w=>w.ID).ToArray();
            var byId=live.ToDictionary(w=>(int)w.ID);
            var graph=new Dictionary<int,Node>();
            foreach (var w in live)
            {
                int[] links=w.linkedTo.OfType<WayPoint>().Where(t=>w!=t &&
                    byId.TryGetValue(t.ID,out var actual) && ReferenceEquals(t,actual))
                    .Select(t=>(int)t.ID).Distinct().OrderBy(v=>v).ToArray();
                graph.Add(w.ID,new Node(w.ID,w.CurrentHull!.ID,(double)w.WorldPosition.X-center.X,
                    (double)w.WorldPosition.Y-center.Y,w.Ladders!=null || w.ConnectedGap!=null,links));
            }
            var root=graph.Values.Where(n=>n.hull==r.Key.Origin)
                .OrderBy(n=>(n.x-ax)*(n.x-ax)+(n.y-ay)*(n.y-ay)).ThenBy(n=>n.id).FirstOrDefault();
            var distance=new Dictionary<int,int>();
            var queue=new Queue<int>();
            if (root!=null) { queue.Enqueue(root.id); distance[root.id]=0; }
            while (queue.Count>0)
            {
                int id=queue.Dequeue();
                foreach (int to in graph[id].links)
                    if (distance.TryAdd(to,distance[id]+1)) queue.Enqueue(to);
            }
            var domain=graph.Values.Where(n=>n.hull==target.ID && n.links.Length>0 &&
                     distance.ContainsKey(n.id) && Interior(byId[n.id],target))
                .OrderBy(n=>n.x).ThenBy(n=>n.y).ThenBy(n=>n.id)
                .DistinctBy(n=>(n.x,n.y)).ToArray();
            bool overflow=domain.Length>PointHead.Limit;
            var rows=overflow ? Array.Empty<double[]>() : domain.Select(n=>PointHead.Features(n.x,n.y,
                     target.Rect.Width,target.Rect.Height,ax,ay,n.links.Length,distance[n.id])).ToArray();
            var (index,scores)=spatial?.Choose(rows,r.Pred!.h) ?? (-1,Array.Empty<double>());
            int legacyIndex=index;
            index=PickPoint(c,r,rank,original.ID,domain.Select(n=>n.id).ToArray(),rows,overflow,index);
            if (Enabled(0) && Acting(0) && index<0)
                Wire.Require(InMap(original,sub) && ReferenceEquals(original.CurrentHull,target),
                    "invalid space representative");
            int? selected=index<0 ? null : domain[index].id;
            LogPoint(c,rank.Seq,target.ID,"choice",new {call=r.Key.Call,origin=r.Key.Origin,binding=rank.Binding,
                original=(int)original.ID,width=target.Rect.Width,height=target.Rect.Height,ax,ay,
                cx=(double)center.X-sub.WorldPosition.X,cy=(double)center.Y-sub.WorldPosition.Y,
                graph=graph.Values.OrderBy(n=>n.id).ToArray(),ids=domain.Select(n=>n.id).ToArray(),
                overflow,scores,selected=legacyIndex<0 ? (int?)null : domain[legacyIndex].id,
                applied=steer && selected.HasValue && index==legacyIndex});
            if (steer && selected.HasValue) owner.Aim=new Lease(rank.Seq,target.ID,byId[selected.Value]);
        }

        internal void DropPoint(Character c,string reason)
        {
            var p=Owner(c);
            if (p.Aim is not { } a) return;
            p.Aim=null;
            PointEnded(c,a,reason);
            GraphPoint(c,a,reason);
            LogPoint(c,a.Seq,a.Goal,"end",new {id=a.Id,reason});
        }

        // Re-read the world position. Never hold a world vector fixed across submarine motion.
        internal WayPoint? Resolve(Character c,Hull? expected=null)
        {
            var p=Owner(c);
            if (p.Aim is not { } a) return null;
            if (c.Removed || c.IsDead || c.IsIncapacitated || p.Dead)
            { DropPoint(c,"inactive"); return null; }
            if (a.Seq!=p.Seq || a.Goal!=p.Target || !a.Target.TryGetTarget(out var w) ||
                w.Removed || w.ID!=a.Id || w.CurrentHull is not { } h || h.ID!=a.Goal ||
                (expected!=null && !ReferenceEquals(h,expected)) || h.Submarine is not { } s ||
                !ReferenceEquals(c.Submarine,s) || !InMap(w,s) || !Interior(w,h) ||
                !w.linkedTo.OfType<WayPoint>().Any(t=>t!=w && InMap(t,s)))
            { DropPoint(c,"invalid"); return null; }
            return w;
        }

        internal bool OnFinalLeg(Character c,Hull hull) =>
            ReferenceEquals(c.CurrentHull,hull) && Resolve(c,hull)!=null &&
            Owner(c).Aim?.Entered is int enter && frame-enter<PointHead.FinishFrames;

        private static object Location(Character c,WayPoint w) => new {
            id=(int)w.ID, room=c.CurrentHull==null ? 0 : (int)c.CurrentHull.ID,
            bx=(double)c.Submarine!.WorldPosition.X,by=(double)c.Submarine.WorldPosition.Y,
            ax=(double)c.WorldPosition.X,ay=(double)c.WorldPosition.Y,
            px=(double)w.WorldPosition.X,py=(double)w.WorldPosition.Y
        };

        internal void PointProgress(Character c)
        {
            if (Resolve(c) is not { } w) return;
            var a=Owner(c).Aim!;
            if (!ReferenceEquals(c.CurrentHull,w.CurrentHull))
            {
                if (a.Entered.HasValue) DropPoint(c,"left");
                return;
            }
            if (!a.Entered.HasValue)
            {
                a.Entered=frame;
                LogPoint(c,a.Seq,a.Goal,"enter",Location(c,w));
            }
            var delta=c.WorldPosition-w.WorldPosition;
            if (!a.Sent) DropPoint(c,"unissued");
            else if ((double)delta.X*delta.X+(double)delta.Y*delta.Y<=PointHead.Radius*PointHead.Radius)
            {
                LogPoint(c,a.Seq,a.Goal,"arrive",Location(c,w));
                DropPoint(c,"reached");
            }
            else if (frame-a.Entered.Value>=PointHead.FinishFrames) DropPoint(c,"timeout");
        }

        internal void PointSent(Character c,int seq,int goal)
        {
            if (Resolve(c) is not { } w) return;
            var a=Owner(c).Aim!;
            Wire.Require(a.Seq==seq && a.Goal==goal,"point seek binding");
            if (a.Sent) return;
            a.Sent=true;
            LogPoint(c,a.Seq,a.Goal,"sent",Location(c,w));
        }

        internal bool FinalSeek(Character c,int goal,Action native)
        {
            if (c.CurrentHull is not { } hull || hull.ID!=goal || !OnFinalLeg(c,hull)) return false;
            var a=Owner(c).Aim!;
            var w=Resolve(c,hull)!;
            native();
            GraphSeek(c,a.Seq,goal,true,true);
            if (!a.Final)
            {
                a.Final=true;
                LogPoint(c,a.Seq,a.Goal,"final",Location(c,w));
            }
            return true;
        }
    }
}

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
            Wire.Require(cfg.Item2=="2bec95e1b172dfed03bc45cfe7858a90d8e2e991ee47c984982516fa40942688","unapproved graph version");
            return new Graph(new GraphModel((byte[])cfg.Item1.Clone(),cfg.Item2),cfg.Item3,cfg.Item4);
        }

        private sealed record Mission(int Id,int Seq,string Kind,int Goal,int Original,int Point,
                                      int Start,double IssuedAt,double Deadline,double Gap,string Phase,
                                      string Binding,double OriginalDeadline);
        private sealed record Signal(int? Goal,double Age,double Duration,bool Confirmed,bool Covered);
        private sealed class Mind
        {
            internal int Event, Count;
            internal readonly G3Policy Behavior=new();
            internal readonly Tools Tools=new();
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
            internal Features? Features;
        }

        private int Log(Character c,string kind,object data,int? call=null)
        {
            var mind = Owner(c).Mind;
            var task = mind.Task;
            int ordinal = checked(++mind.Event);
            if (memory==null) return ordinal;
            graph!.Trace(JsonSerializer.Serialize(new {
                schema="intent-graph/1",game=episode,seat=Who(c),actor=(int)c.ID,frame,
                @event=ordinal,mode=graph.Mode,kind,taskId=task?.Id,call,seq=task?.Seq,data
            },json));
            return ordinal;
        }

        // Steering may reuse the previous task's path until the next search. A
        // cached failure must never veto a new task which has not been tried.
        internal void SearchResult(Character c,int goal,bool blocked)
        {
            var retry=Owner(c).RetryAfter;
            if (blocked)
            {
                retry[goal]=frame+30*60;
                counts.failedSearches++;
            }
            else retry.Remove(goal);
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
            bool allowKeep=canKeep;
            if (replan && this.memory==null && !final && p.RetryAfter.Count>0)
            {
                // Retain the original legal order, graph and blocked feature. Only
                // filter the selector, with an oldest-first retry if all paths failed.
                int Retry(int goal)=>Math.Max(0,p.RetryAfter.GetValueOrDefault(goal)-frame);
                int earliest=canKeep ? Retry(t!.Goal) : int.MaxValue;
                for (int i=0;i<mask.Length;i++)
                    if (mask[i]) earliest=Math.Min(earliest,Retry(legal[i]));
                for (int i=0;i<mask.Length;i++)
                    if (mask[i] && Retry(legal[i])>earliest) mask[i]=false;
                if (canKeep && Retry(t!.Goal)>earliest)
                {
                    allowKeep=false;
                    counts.blockedReplans++;
                }
            }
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
            Wire.Require(graph.Active,"G3 requires active graph");
            double[] scores=domain.Select(i=>result.Scores[i]).ToArray();
            bool hold;
            int index;
            var g3=this.memory==null
                ? Greedy(allowKeep ? result.Scores[dest] : null,mask,scores,out hold,out index)
                : m.Behavior.Select(episode,Who(c),(int)c.ID,t?.Id,t?.Seq,
                canKeep ? t!.Goal : null,canKeep ? result.Scores[dest] : null,
                signal?.Goal,signal?.Confirmed==true,signal?.Covered==true,legal,mask,scores,
                out hold,out index);
            if (path==false)
            {
                counts.blockedDecisions++;
                if (hold) counts.blockedKeeps++;
            }
            Wire.Require(hold || index>=0 || legal.Length==0, "no valid graph target");
            int? goal = hold ? t!.Goal : index<0 ? null : legal[index];
            string choice = hold ? "keep" : index<0 ? "empty" :
                signal?.Goal==goal ? "investigate" : "patrol";
            int number = Log(c,"proposal",new {choice,goal,index=hold ? (int?)null : index,
                legal,viaRank=graph.Active && !hold,source="graph",after=result.Hidden,value=result.Value,
                fused=result.Fused,
                scores,mask,g3,keepScore=canKeep ? result.Scores[dest] : (double?)null},
                r.Key.Call);
            r.Plan = new Offer(number,now,deadline,result.Hidden,legal,hold,index,goal,choice,ids,defaults,gap);
            if (modules!=null && goal.HasValue)
            {
                int chosen=Array.IndexOf(ids,goal.Value);
                r.Plan.Features=new Features(number,goal.Value,result.Fused,result.G[chosen],x[chosen],scene);
            }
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

// The action executor owns cross-room tickets. A mission may continue after its ticket
// closes on entry. The point lease and the native deadline remain authoritative.
internal static partial class PatrolBridge
{
    private sealed partial class IntentRound
    {
        private bool DecideGraph(Character c,Request r)
        {
            var plan = r.Plan ?? throw new InvalidOperationException("cache without graph");
            r.Eligible = true;
            r.Reason = plan.Keep ? "graph_keep" : "graph_replace";
            r.Applied = r.Suggested = !plan.Keep;
            return r.Applied;
        }

        private void CheckGraphIndex(Request r,int index)
        {
            if (graph?.Active==true)
                Wire.Require(r.Plan is { Bound:true, Keep:false } plan && plan.Index==index,
                    "graph rank response");
        }

        private void CommitGraph(Character c,Request r,int? goal)
        {
            if (graph==null) return;
            var p=Owner(c);
            var m=p.Mind;
            var before=m.Task;
            if (r.Plan is not { } plan)
            {
                Wire.Require(r.Branch=="no_room" && goal==null && r.New==null,"missing graph plan");
                EndGraph(c,"no_room");
                return;
            }
            bool ranked=r.New!=null;
            Wire.Require(!graph.Active || (plan.Bound==ranked && plan.Keep!=ranked && goal==plan.Goal),
                         "graph return mismatch");
            m.Hidden=plan.Hidden;
            m.LastTime=plan.Now;
            m.Signal=null;
            if (goal==null)
            {
                EndGraph(c,"empty");
                Log(c,"empty",new {proposal=plan.Event,ranked},r.Key.Call);
                return;
            }
            int i=Array.IndexOf(plan.Ids,goal.Value);
            Wire.Require(i>=0,"unknown task room");
            if (!ranked)
            {
                if (before!=null && before.Goal==goal && before.Seq==p.Seq)
                {
                    m.Task=before with {Gap=plan.Gaps[i],Deadline=plan.Deadline};
                    m.LastGap=plan.Gaps[i]; m.GapPoint=before.Point;
                    Log(c,"keep",new {proposal=plan.Event,task=m.Task,deadline=plan.Deadline},r.Key.Call);
                    CommitModules(c,plan,true);
                    return;
                }
                // A legacy cache can be resumed without ranking. It receives its real seq only
                // in Opened, after the return. It must not borrow the retired identity.
                Wire.Require(!graph.Active,"inactive graph keep");
                Log(c,"legacy_cache",new {proposal=plan.Event,goal,deadline=plan.Deadline},r.Key.Call);
                return;
            }

            string reason = r.Branch=="expired" ? "expired" :
                r.Branch=="arrived" ? "entered" : before?.Goal==goal ? "retry" : "reassigned";
            EndGraph(c,reason);
            var aim=p.Aim;
            int point=aim?.Id ?? plan.Defaults[i];
            double gap=aim!=null && aim.Target.TryGetTarget(out var wp) ? Gap(c,wp) : plan.Gaps[i];
            m.Task=new Mission(++m.Count,p.Seq,graph.Active ? plan.Kind : "parent",goal.Value,
                               plan.Defaults[i],point,frame,plan.Now,plan.Now+6,gap,"requested",
                               r.New!.Binding,plan.Now+6);
            m.GapPoint=point; m.LastGap=gap;
            Log(c,"commit",new {proposal=plan.Event,before,task=m.Task,binding=r.New!.Binding,
                                 source=graph.Active ? "graph" : "parent"},r.Key.Call);
            CommitModules(c,plan,false);
        }

        internal void GraphSeek(Character c,int seq,int goal,bool final,bool sent)
        {
            if (graph==null) return;
            var p=Owner(c);
            if (p.Mind.Task is not { } t || p.Resumed)
            {
                // The parent allows unranked resumption, or one last steering callback after
                // reaching a point. Record this separately, never fabricate a graph decision.
                Log(c,"unbound_seek",new {seq,goal,final,sent,resumed=p.Resumed});
                return;
            }
            Wire.Require(t.Seq==seq && t.Goal==goal, "graph seek identity");
            if (sent) p.Mind.Task=t with {Phase=final ? "final" : "transit"};
            Log(c,"seek",new {goal,point=t.Point,final,sent,phase=p.Mind.Task!.Phase});
        }

        internal void GraphReceipt(Character c,ActionResult? previous)
        {
            if (graph==null) return;
            var r=Current(c);
            Wire.Require(previous==null || previous.Episode==episode && previous.Actor==r.Key.Seat &&
                         previous.End<=frame && previous.Seq==seats[c].Count,"graph receipt");
            Owner(c).Mind.Delivered=previous?.Seq;
            Log(c,"feedback",new {previous,proposal=r.Plan?.Event},r.Key.Call);
        }

        internal bool CanSeek(Character c,ActionExecutor ex,int goal)
        {
            var p=Owner(c);
            if (!Busy(c) && p.Mind.Task is { } t && t.Goal==goal && t.Seq==p.Seq &&
                (p.Aim==null || Resolve(c)!=null) &&
                (ex.Active==t.Seq && ex.Target==goal && c.CurrentHull?.ID!=goal ||
                 ex.Active==0 && c.CurrentHull is { } h && h.ID==goal && OnFinalLeg(c,h))) return true;
            Log(c,"unbound_seek",new {seq=ex.Active,goal,final=false,sent=false,resumed=p.Resumed});
            return false;
        }

        private void GraphPoint(Character c,Lease lease,string reason)
        {
            if (graph==null || Owner(c).Mind.Task is not { } t || lease.Seq!=t.Seq) return;
            Log(c,"point_end",new {id=lease.Id,reason});
            if (reason=="invalid")
            {
                if (graph.Active) { EndGraph(c,"invalid"); return; }
                var m=Owner(c).Mind;
                m.Task=t with {Point=t.Original};
                m.GapPoint=null;
            }
            else if (reason is "reached" or "left" or "timeout" or "unissued" or "inactive")
                EndGraph(c,reason=="inactive" ? Retired(c) : reason);
        }

        internal void EndGraph(Character c,string reason)
        {
            if (graph==null) return;
            var m=Owner(c).Mind;
            if (m.Task is { } t)
            {
                Log(c,"end",new {task=t,reason});
                EndModules(c,reason);
                m.Task=null;
                m.GapPoint=null;
            }
        }

        private static string Retired(Character c) => c.Removed ? "removed" :
            c.IsDead || Ended113(c) ? "dead" : "incapacitated";

        internal void GraphLife(Character c)
        {
            if (graph==null) return;
            var p=Owner(c);
            if (p.Dead || c.IsDead || c.Removed || c.IsIncapacitated || Ended113(c))
            {
                EndGraph(c,Retired(c));
                if (p.Dead || c.IsDead || c.Removed || Ended113(c)) Array.Clear(p.Mind.Hidden);
                p.Mind.Signal=null;
            }
            else if (p.Mind.Task is { } t && c.CurrentHull?.ID==t.Goal)
            {
                if (p.Aim==null) EndGraph(c,"entered");
                else if (t.Phase!="final")
                {
                    p.Mind.Task=t with {Phase="final"};
                    Log(c,"enter_room",new {task=p.Mind.Task});
                }
            }
        }

        internal void CloseGraph(bool lost)
        {
            var app=AppDomain.CurrentDomain;
            var stale=app.GetData(GraphKey);
            app.SetData(GraphKey,null);
            Wire.Require(stale==null,"unexpected graph rebind");
            if (graph==null) return;
            foreach (var c in seats.Keys) EndGraph(c,lost ? "record_lost" : "episode_end");
        }
    }
}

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
            if (memory==null) { moduleOrdinal++; return next; }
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

// Passive attempt observer. Never skips, replaces or edits a native call or its return value.
internal static partial class PatrolBridge
{
    [HarmonyPatch(typeof(Item),nameof(Item.TryInteract))]
    private static class InteractionObserver
    {
        private static void Prefix(Item __instance,Character __0)
        {
            if (__0!=null && GraphActing(__0) && LiveIntent.Enabled(3))
                LiveIntent.SawInteraction(__0,__instance.ID);
        }

        internal static bool Installed()
        {
            var original=typeof(Item).GetMethod(nameof(Item.TryInteract),
                new[]{typeof(Character),typeof(bool),typeof(bool),typeof(bool)});
            return original!=null && HarmonyLib.Harmony.GetPatchInfo(original)?.Prefixes
                .Any(p=>p.PatchMethod.DeclaringType==typeof(InteractionObserver) &&
                        p.PatchMethod.Name==nameof(Prefix))==true;
        }
    }

    private sealed partial class IntentRound
    {
        internal void SawInteraction(Character c,int id)
        {
            var m=Owner(c).Mind;
            m.Tools.LastInteraction=frame;
            if (m.Task!=null) m.Tools.Attempted.Add(id);
        }

        // Runs AFTER an acknowledged cross-room native steering callback. If the native AI
        // already tried to interact (even unsuccessfully), there is no second attempt.
        internal void LadderOpportunity(Character c,int seq,int goal)
        {
            if (!Enabled(3)) return;
            var mind=Owner(c).Mind;
            var tools=mind.Tools;
            var task=mind.Task;
            void Skip(string reason) => RecordModule(c,3,"skip",new {reason,goal});
            if (task==null || task.Seq!=seq) { Skip("no_task"); return; }
            if (Live(c,goal,GameMain.GameSession?.RoundDuration ?? double.NaN,task.Deadline,true) is string why)
            { Skip(why); return; }
            var f=tools.Current!;
            if (f.X[9]!=1 || f.Scene[15]!=1 || f.Scene[6]!=1 || f.Scene[7]!=0)
            { Skip("no_continuation"); return; }
            if (tools.LastInteraction==frame) { Skip("native_attempt"); return; }
            if (c.IsClimbing || !c.CanClimb || c.BothHandsDisabled || c.SelectedItem!=null ||
                c.SelectedSecondaryItem!=null || c.SelectedCharacter!=null ||
                c.AnimController==null || c.AnimController.InWater)
            { Skip("occupied"); return; }
            if (c.AIController is not HumanAIController ai ||
                ai.SteeringManager is not IndoorsSteeringManager steering ||
                steering.CurrentPath is not {Unreachable:false,Finished:false} path ||
                path.CurrentNode is not { } a || path.NextNode is not { } b ||
                path.Nodes.Count<2 || path.Nodes[^1].CurrentHull?.ID!=goal ||
                c.Submarine is not { } sub || !InMap(a,sub) || !InMap(b,sub) ||
                !InMap(path.Nodes[^1],sub) || !ReferenceEquals(a.CurrentHull,c.CurrentHull) ||
                !a.linkedTo.Any(n=>ReferenceEquals(n,b)) ||
                a.ConnectedGap!=null || b.ConnectedGap!=null)
            { Skip("path"); return; }
            if (a.Ladders is not { } ladder || !ReferenceEquals(ladder,b.Ladders) ||
                ladder.Item is not {Removed:false} item || !ReferenceEquals(item.Submarine,sub) ||
                item.ParentInventory!=null || !(item.Condition>0) ||
                !ReferenceEquals(steering.GetCurrentLadder(),ladder) ||
                !ReferenceEquals(steering.GetNextLadder(),ladder))
            { Skip("ladder"); return; }
            int id=item.ID;
            if (tools.Attempted.Contains(id)) { Skip("spent"); return; }
            double actorX=c.WorldPosition.X,itemX=item.WorldPosition.X;
            double fromY=a.WorldPosition.Y,toY=b.WorldPosition.Y;
            double dx=Math.Abs(actorX-itemX), dy=toY-fromY;
            if (!(dx<=50 && Math.Abs(dy)>=50 && Math.Abs(a.WorldPosition.X-b.WorldPosition.X)<=20 &&
                  Math.Abs(a.WorldPosition.Y-c.WorldPosition.Y)<=100 &&
                  (b.WorldPosition.Y-c.WorldPosition.Y)*Math.Sign(dy)>0) ||
                !item.IsInteractable(c) || !c.CanInteractWith(item,checkLinked:false))
            { Skip("range"); return; }
            var health=Health(c,out var status);
            if (health==null) { Skip("missing_status"); return; }
            if (!InteractionObserver.Installed()) { Skip("no_observer"); return; }
            double progress=f.Scene[4]==1 ? f.Scene[5] : 0;
            var local=new[]{health[0],health[1],health[2],health[3],Math.Min(dx/200,1),
                Math.Min(Math.Abs(dy)/400,1),dy>0 ? 1d : 0,progress};
            double score=Score(3,f,local);
            bool requested=score>0, apply=requested && Acting(3);
            int request=RecordModule(c,3,"ladder",new {goal,ladder=id,from=a.ID,to=b.ID,
                actorX,itemX,fromY,toY,dx,dy,status,local,score,requested,apply});
            if (!apply) return;
            Wire.Require(tools.Attempted.Add(id),"duplicate ladder");
            bool accepted=item.TryInteract(c,forceSelectKey:true);
            Wire.Require(tools.LastInteraction==frame,"missing interaction observer");
            int result=RecordModule(c,3,"result",new {request,ladder=id,accepted});
            tools.Climb=Measure(c,result,f.Proposal,id);
        }
    }
}

// One instance belongs to one Mind. No engine, sampler service or persistent counter.
internal sealed class G3Policy
{
    internal const string Contract = "90c14dab3f5652e36ab36c926d0fd7967cb146d2227f7dc96699383bb558a86a";
    private readonly System.Collections.Generic.HashSet<(int,int)> cued = new();
    private (string game,string seat,int actor)? owner;
    private int draws;

    private static double Uniform(string tag,string seat,int n)
    {
        string key=FormattableString.Invariant($"dda-g3-first/1|{tag}|{seat}|{n}");
        var bytes=System.Security.Cryptography.SHA256.HashData(System.Text.Encoding.ASCII.GetBytes(key));
        ulong bits=System.Buffers.Binary.BinaryPrimitives.ReadUInt64BigEndian(bytes)>>12;
        return (bits+0.5)/4503599627370496.0;
    }

    internal object Select(string game,string seat,int actor,int? task,int? seq,int? keep,double? keepScore,
        int? signal,bool confirmed,bool covered,int[] legal,bool[] mask,double[] scores,
        out bool hold,out int index)
    {
        int last=game.LastIndexOf('-');
        int cut=last>0 ? game.LastIndexOf('-',last-1) : -1;
        string tag="";
        if (cut>=3 && game[cut-2]=='-' && game[cut-1] is >= 'a' and <= 'd' &&
            game.EndsWith("-L",StringComparison.Ordinal) && last-cut is 2 or 3)
        {
            string number=game.Substring(cut+1,last-cut-1);
            if (int.TryParse(number,System.Globalization.NumberStyles.None,
                System.Globalization.CultureInfo.InvariantCulture,out int indexOfGame) &&
                indexOfGame is >= 0 and <25 && number==indexOfGame.ToString(System.Globalization.CultureInfo.InvariantCulture))
                tag=game[cut-1]+number;
        }
        if (tag=="" || seat is not ("h0" or "h1") || actor<=0 ||
            owner.HasValue && owner.Value!=(game,seat,actor) || legal.Length>64 ||
            legal.Length!=mask.Length || legal.Length!=scores.Length ||
            keep.HasValue!=keepScore.HasValue || keep.HasValue &&
            (!task.HasValue || !seq.HasValue || !double.IsFinite(keepScore!.Value)))
            throw new InvalidOperationException("G3 identity/domain");
        // Arm -1 is the current task. It precedes the original legal array in both orders.
        hold=keep.HasValue;
        index=-1;
        double best=keepScore??double.NegativeInfinity;
        int patrol=0,investigate=0;
        var rooms=new System.Collections.Generic.HashSet<int>();
        for (int i=0;i<legal.Length;i++)
        {
            if (!rooms.Add(legal[i]) || !double.IsFinite(scores[i]) || (mask[i] && keep==legal[i]))
                throw new InvalidOperationException("G3 invalid candidate");
            if (!mask[i]) continue;
            if (legal[i]==signal) investigate++; else patrol++;
            if (scores[i]>best) { best=scores[i]; index=i; hold=false; }
        }
        int count=patrol+investigate+(keep.HasValue?1:0);
        if (count==0 && legal.Length!=0)
            throw new InvalidOperationException("nonempty_domain_without_choice");
        owner=(game,seat,actor);
        string reason=count==0 ? "empty" : count==1 ? "forced" : !keep.HasValue ? "open" :
            confirmed && !covered && signal!=keep && investigate==1 && cued.Add((task!.Value,seq!.Value))
            ? "cue" : "greedy";
        int? draw=null;
        double? u=null;
        double? pKeep=keep.HasValue ? 0d : null;
        var p=new double[legal.Length];
        if (reason is "open" or "cue")
        {
            draw=checked(++draws);
            u=Uniform(tag,seat,draw.Value);
            double top=keepScore??double.NegativeInfinity;
            for (int i=0;i<p.Length;i++) if (mask[i])
            {
                p[i]=scores[i]-Math.Log(legal[i]==signal ? investigate : patrol);
                top=Math.Max(top,p[i]);
            }
            if (keepScore.HasValue) pKeep=Math.Exp(keepScore.Value-top);
            double sum=pKeep??0;
            for (int i=0;i<p.Length;i++) if (mask[i]) sum+=p[i]=Math.Exp(p[i]-top);
            pKeep/=sum;
            double cdf=pKeep??0;
            hold=cdf>u.Value;
            index=-1;
            bool found=hold;
            for (int i=0;i<p.Length;i++) if (mask[i])
            {
                p[i]/=sum;
                if (found) continue;
                index=i;
                cdf+=p[i];
                found=cdf>u.Value;
            }
        }
        else if (hold) pKeep=1;
        else if (index>=0) p[index]=1;
        double? chosenProb=hold ? pKeep : index<0 ? null : p[index];
        if (count!=0 && !(chosenProb>0 && chosenProb<=1))
            throw new InvalidOperationException("G3 invalid probability");
        return new {schema="intent-behavior/1",contract=Contract,tag,reason,draw,u,pKeep,p,chosenProb,
                    logProb=chosenProb.HasValue ? Math.Log(chosenProb.Value) : (double?)null};
    }
}
