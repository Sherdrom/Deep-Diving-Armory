#if !GRAPH_BCL || SERVER || CLIENT
#error Test world only
#endif
using System.Reflection;
using DDA.EnemyAI;

namespace HarmonyLib
{
    // The BCL world calls the actual projected observer via reflection. There is no detour.
    internal sealed record Patch(MethodInfo PatchMethod);
    internal sealed record Info(Patch[] Prefixes);
    internal static class Harmony
    {
        internal static bool Observed=true;
        internal static MethodInfo? Observer => typeof(PatrolBridge)
            .GetNestedType("InteractionObserver",BindingFlags.NonPublic)?
            .GetMethod("Prefix",BindingFlags.NonPublic|BindingFlags.Static);
        internal static Info? GetPatchInfo(MethodInfo original) =>
            Observed && Observer is { } method ? new Info(new[]{new Patch(method)}) : null;
    }
}

namespace DDA.EnemyAI
{
    internal sealed record SyntheticPath(bool Unreachable,bool Finished)
    {
        internal List<WayPoint> Nodes=new();
        internal WayPoint? CurrentNode=>Nodes.FirstOrDefault();
        internal WayPoint? NextNode=>Nodes.Skip(1).FirstOrDefault();
    }
    internal sealed class IndoorsSteeringManager
    {
        public SyntheticPath? CurrentPath { get; set; }
        public TestLadder? GetCurrentLadder()=>CurrentPath?.CurrentNode?.Ladders;
        public TestLadder? GetNextLadder()=>CurrentPath?.NextNode?.Ladders;
    }

    internal sealed record TestLadder(Item Item);
    internal sealed class Animation { public bool InWater; }
    internal sealed class Item(Submarine sub)
    {
        public ushort ID=>750;
        public Submarine Submarine=>sub;
        public bool Removed;
        public object? ParentInventory;
        public float Condition=1;
        public Vector2 WorldPosition;
        internal bool Accept=true,Allowed=true;
        public bool IsInteractable(Character c)=>Allowed;
        public bool TryInteract(Character user,bool ignoreRequiredItems=false,bool forceSelectKey=false,bool forceUseKey=false)
        {
            if (ignoreRequiredItems || !forceSelectKey || forceUseKey) throw new InvalidOperationException("keys");
            if (HarmonyLib.Harmony.Observed)
                HarmonyLib.Harmony.Observer?.Invoke(null,new object[]{this,user});
            Hand.Record("try",new {item=ID,actor=user.ID,accepted=Accept});
            return Accept;
        }
    }

    internal class AIObjective(Character c) { public readonly Character character=c; }
    internal sealed class AIObjectiveIdle(Character c) : AIObjective(c);
    internal sealed class Signal
    {
        internal bool CanReceive(Signal sender)=>true;
    }
    internal sealed class Station
    {
        internal bool UsesRouteReports=>false;
        internal void ReceivePatrol(Hull h,Hull? goal,double time)=>throw new InvalidOperationException();
    }
    internal sealed class Guard(GuardDutyController duty)
    {
        internal GuardDutyController Duty=>duty;
        internal Station? Station=>null;
        internal GuardAction Action;
    }
    internal static class GuardSystem
    {
        internal static bool SameSquad(Character c,Character d)=>true;
        internal static readonly Dictionary<Character,Guard> guards=new();
        internal static bool Connected;
        internal static Signal? Radio(Character c)=>Connected ? new Signal() : null;
        internal static bool Ask(Character c,bool idle=true,bool native=false)
        {
            var type=typeof(GuardSystem).GetNestedType("PatrolGait",BindingFlags.NonPublic)!;
            object[] args={idle ? new AIObjectiveIdle(c) : new AIObjective(c),native};
            type.GetMethod("Postfix",BindingFlags.NonPublic|BindingFlags.Static)!.Invoke(null,args);
            return (bool)args[1];
        }
        // REPORT_AND_GAIT
    }
}
