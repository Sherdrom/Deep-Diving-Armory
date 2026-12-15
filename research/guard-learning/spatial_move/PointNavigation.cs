// Projected into the isolated patrol bridge. Point leases refer to a single live route execution.
internal static partial class PatrolBridge
{
    internal const string PointKey = "dda.patrol.spatial_move/1";

    internal static void NewPoint(Character c, Hull target, WayPoint original)
    {
        if (seats.ContainsKey(c)) LiveIntent.AssignPoint(c, target, original);
    }

    internal static Vector2 PositionFor(Character c, Hull target, WayPoint original)
    {
        if (seats.ContainsKey(c) && LiveIntent.Resolve(c,target) is { } point)
            return point.WorldPosition;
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
            report!(JsonSerializer.Serialize(new {game=episode,seat=Who(c),actor=(int)c.ID,frame,seq,goal,kind,data}));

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
            if (spatial==null) return;
            var r=Current(c);
            var rank=r.New ?? throw new InvalidOperationException("unranked spatial action");
            var owner=Owner(c);
            Wire.Require(rank.Goal==target.ID && owner.Seq==rank.Seq && r.Key.Origin!=target.ID,"point assignment");
            DropPoint(c,"replaced");
            void Fallback(string why) => LogPoint(c,rank.Seq,target.ID,"fallback",
                new {call=r.Key.Call,binding=rank.Binding,why});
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
            var (index,scores)=spatial.Choose(rows,r.Pred.h);
            int? selected=index<0 ? null : domain[index].id;
            LogPoint(c,rank.Seq,target.ID,"choice",new {call=r.Key.Call,origin=r.Key.Origin,binding=rank.Binding,
                original=(int)original.ID,width=target.Rect.Width,height=target.Rect.Height,ax,ay,
                cx=(double)center.X-sub.WorldPosition.X,cy=(double)center.Y-sub.WorldPosition.Y,
                graph=graph.Values.OrderBy(n=>n.id).ToArray(),ids=domain.Select(n=>n.id).ToArray(),
                overflow,scores,selected,applied=steer && selected.HasValue});
            if (steer && selected.HasValue) owner.Aim=new Lease(rank.Seq,target.ID,byId[selected.Value]);
        }

        internal void DropPoint(Character c,string reason)
        {
            var p=Owner(c);
            if (p.Aim is not { } a) return;
            p.Aim=null;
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
            if (!a.Final)
            {
                a.Final=true;
                LogPoint(c,a.Seq,a.Goal,"final",Location(c,w));
            }
            return true;
        }
    }
}
