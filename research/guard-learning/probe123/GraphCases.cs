using System;
using System.Collections.Generic;
using System.Runtime.CompilerServices;
using static Resident;

// Compiled only into Flow, never into Probe.
static class GraphCases
{
    sealed class Node {
        public object Link;
        public int Property {get {propertyHits++;throw new InvalidOperationException("getter");}}
        public void OnEvent(){}
        public override bool Equals(object other)=>other is Node;
        public override int GetHashCode()=>0;
    }
    static class Dormant {
        static Dormant(){initializerHits++;}
        internal static Node Value=new Node();
    }
    static int initializerHits,propertyHits;
    static Node Direct,Other,Anchor,MayRelease;
    static Dictionary<int,List<Node>> Map;
    static Action Signal;
    static object OnlyWeak;
    static object Conditional;
    static object Ephemeron;
    [MethodImpl(MethodImplOptions.NoInlining)]
    static WeakReference[] Setup() {
        Direct=new(); Other=new(); Anchor=new(); MayRelease=new();
        var nested=new Node();
        nested.Link=nested;
        Map=new(){{7,new(){Other,nested}}};
        var listener=new Node();
        Signal=Other.OnEvent;
        Signal+=listener.OnEvent;
        var temp=new Node();
        var weak=new Node();
        OnlyWeak=new WeakReference(weak);
        var dependent=new Node();
        var cwt=new ConditionalWeakTable<Node,Node>();
        cwt.Add(Anchor,dependent);
        Conditional=cwt;
        var retained=new Node();
        Ephemeron=new System.Runtime.DependentHandle(Anchor,retained);
        return new[]{Direct,nested,listener,temp,weak,dependent,retained,MayRelease}.Select(o=>new WeakReference(o)).ToArray();
    }
    internal static object Run() {
        var targets=Setup();
        Collect();
        var report=Paths.Trace(targets,Catalog.Roots,()=>MayRelease=null);
        Check(propertyHits==0 && initializerHits==0,"side effect");
        ((System.Runtime.DependentHandle)Ephemeron).Dispose();
        Ephemeron=null;
        return new {report,propertyHits,initializerHits};
    }
}
