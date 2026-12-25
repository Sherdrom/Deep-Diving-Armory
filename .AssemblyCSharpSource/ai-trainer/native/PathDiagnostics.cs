using System.Reflection;
using Button = Barotrauma.Items.Components.Controller;

namespace DDA.EnemyAI;

// Linked only for --paths. Count actual searches inside the patrol dispatch, not
// repeated observations of a cached SteeringPath or unrelated objective searches.
internal static partial class PatrolBridge
{
    private static Character? actor;
    private static readonly Dictionary<string,int> searches = new();
    private static readonly Dictionary<string,object> cuts = new();
    private static readonly Dictionary<string,int> requests = new();
    private static object? survey;
    private static object Survey(Character c,IndoorsSteeringManager sm)
    {
        var pf=sm.PathFinder;
        var nodes=((List<PathNode>)AccessTools.Field(typeof(PathFinder),"nodes").GetValue(pf))
            .Where(n=>n.Waypoint.Submarine==c.Submarine).ToArray();
        var gates=nodes.Where(n=>n.Waypoint.ConnectedDoor!=null).Select(n=>{
            var w=n.Waypoint;
            var d=w.ConnectedDoor!;
            var buttons=d.Item.GetConnectedComponents<Button>(recursive:true,connectionFilter:p=>p.Name is "toggle" or "set_state")
                .Concat(d.Item.linkedTo.OfType<Item>().Select(i=>i.GetComponent<Button>()).OfType<Button>())
                .Distinct().Select(b=>new {id=b.Item.ID,access=b.HasAccess(c)}).ToArray();
            return new {wp=w.ID,hull=w.CurrentHull?.ID,gap=w.ConnectedGap?.ID,door=d.Item.ID,
                ladder=w.Ladders?.Item.ID,neighbors=n.connections.Select(b=>b.WayPointID).ToArray(),
                open=d.IsOpen,integrated=d.HasIntegratedButtons,interactable=d.Item.IsInteractable(c),
                access=d.HasAccess(c),buttons,canAccess=sm.CanAccessDoor(d),rejected=pf.GetSingleNodePenalty(n)==null};
        }).ToArray();
        var rejected=nodes.SelectMany(a=>a.connections.Where(b=>b.Waypoint.Submarine==c.Submarine &&
                (a.Waypoint.ObstructedConnections.Contains(b.Waypoint) || pf.GetNodePenalty(a,b)==null))
            .Select(b=>new {from=a.WayPointID,to=b.WayPointID,door=b.Waypoint.ConnectedDoor?.Item.ID,
                obstruction=a.Waypoint.ObstructedConnections.Contains(b.Waypoint),
                single=pf.GetSingleNodePenalty(b)==null})).ToArray();
        return new {frame,origin=c.CurrentHull?.ID,nodes=nodes.Length,gates,rejected};
    }
    static partial void SurveyOnce(Character c)
    {
        if (survey==null && (c.AIController as HumanAIController)?.SteeringManager is IndoorsSteeringManager sm)
            survey=Survey(c,sm);
    }
    static partial void TraceActor(Character? c)
    {
        actor=c;
        if (c==null) return;
        string key=Route(c);
        requests[key]=requests.GetValueOrDefault(key)+1;
    }
    private static string Route(Character c) =>
        $"{Who(c)}:{c.CurrentHull?.ID}>{seats[c].Target}@{points.GetValueOrDefault(c)?.ID}";
    static partial void ReadPaths(ref object? paths)
    {
        paths=new {survey,requests=new Dictionary<string,int>(requests),searches=new Dictionary<string,int>(searches),
                   cuts=new Dictionary<string,object>(cuts)};
        survey=null;
        requests.Clear(); searches.Clear(); cuts.Clear();
    }
    [HarmonyPatch]
    private static class TraceSearch
    {
        private static MethodBase TargetMethod() => AccessTools.GetDeclaredMethods(typeof(PathFinder))
            .Single(m=>m.Name=="FindPath" && m.GetParameters()[0].ParameterType==typeof(PathNode));
        private static void Postfix(PathFinder __instance,PathNode __0,PathNode __1,SteeringPath __result)
        {
            if (actor is not {} c || (c.AIController as HumanAIController)?.SteeringManager is not
                IndoorsSteeringManager sm || sm.PathFinder!=__instance) return;
            string key=$"{Route(c)}:{__0.WayPointID}>{__1.WayPointID}:{(__result.Unreachable?"fail":"ok")}";
            searches[key]=searches.GetValueOrDefault(key)+1;
            if (!__result.Unreachable) return;
            string origin=$"{Who(c)}:{c.CurrentHull?.ID}@{__0.WayPointID}";
            if (cuts.ContainsKey(origin)) return;
            var visited=new HashSet<PathNode>{__0};
            var queue=new Queue<PathNode>();
            var edges=new List<object>();
            queue.Enqueue(__0);
            while(queue.TryDequeue(out var a))
            foreach(var b in a.connections)
            {
                if (b.state==2)
                {
                    if (visited.Add(b)) queue.Enqueue(b);
                    continue;
                }
                var w=b.Waypoint;
                var d=w.ConnectedDoor;
                edges.Add(new {from=a.WayPointID,to=w.ID,b.state,hull=w.CurrentHull?.ID,
                    gap=w.ConnectedGap?.ID,door=d?.Item.ID,ladder=w.Ladders?.Item.ID,
                    obstruction=a.Waypoint.ObstructedConnections.Contains(w),w.IsTraversable,
                    blocked=b.IsBlocked(),single=__instance.GetSingleNodePenalty(b),
                    penalty=__instance.GetNodePenalty(a,b),integrated=d?.HasIntegratedButtons,
                    access=d?.HasAccess(c),canAccess=d==null ? (bool?)null : sm.CanAccessDoor(d),
                    open=d?.IsOpen,stuck=d?.IsStuck,jammed=d?.IsJammed});
            }
            cuts.Add(origin,new {frame,first=key,x=c.Position.X,y=c.Position.Y,
                    rooms=visited.Select(n=>n.Waypoint.CurrentHull?.ID).Distinct().Order().ToArray(),
                    nodes=visited.Select(n=>n.WayPointID).Order().ToArray(),edges});
        }
    }
}
