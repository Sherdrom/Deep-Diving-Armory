using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Linq;
using System.Reflection;
using System.Runtime.CompilerServices;
using System.Text.Json;

// No address, object snapshot, property, IEnumerable or user-defined comparator.
// Output consists of metadata, array indices, ordinal witness identities and counts.
static class Paths
{
    internal record Root(string group,string assembly,string owner,string field,string basis);
    internal record Edge(string owner,string field,int index,string type,bool boxed);
    internal record Evidence(int target,Root root,Edge[] edges,bool confirmed,string reason);
    sealed record Candidate(int target,Root root,Edge[] edges,WeakReference[] witnesses);
    sealed record Batch(List<Candidate> paths,object stats);
    readonly record struct Node(object obj,int parent,int depth,FieldInfo field,int index,int root);
    const BindingFlags Static=BindingFlags.Public|BindingFlags.NonPublic|BindingFlags.Static|BindingFlags.DeclaredOnly;
    const BindingFlags Instance=BindingFlags.Public|BindingFlags.NonPublic|BindingFlags.Instance|BindingFlags.DeclaredOnly;
    const int Levels=56,Nodes=630000,Reads=4500000;
    static string Name(Type t)=>(t.IsConstructedGenericType?t.GetGenericTypeDefinition():t).FullName??t.Name;
    static bool Weak(Type t) {
        for(Type u=t;u!=null;u=u.BaseType) {
            if(u==typeof(WeakReference) || u==typeof(System.Runtime.DependentHandle) || u==typeof(System.Runtime.InteropServices.GCHandle))return true;
            if(u.IsGenericType && (u.GetGenericTypeDefinition()==typeof(WeakReference<>) ||
               u.GetGenericTypeDefinition()==typeof(ConditionalWeakTable<,>)))return true;
        }
        return false;
    }
    static bool Leaf(Type t) => t.IsPrimitive || t.IsEnum || t.IsPointer || t.IsFunctionPointer ||
        t.IsByRefLike || t.IsByRef || t==typeof(string) || t==typeof(decimal) ||
        t==typeof(Version) || t==typeof(DateTime) || t==typeof(TimeSpan) || t==typeof(Guid) ||
        t.Namespace=="Microsoft.Xna.Framework" && t.IsValueType ||
        t.FullName is "Barotrauma.Identifier" or "Barotrauma.LocalizedString" ||
        t.IsArray && (t.GetElementType().IsPrimitive || t.GetElementType()==typeof(string));
    static bool Omit(Type t) {
        string ns=t.Namespace??"";
        return typeof(MemberInfo).IsAssignableFrom(t) || typeof(Assembly).IsAssignableFrom(t) ||
            typeof(Module).IsAssignableFrom(t) || typeof(System.Threading.Thread).IsAssignableFrom(t) ||
            typeof(System.Runtime.InteropServices.SafeHandle).IsAssignableFrom(t) ||
            ns.StartsWith("System.Reflection") || ns.StartsWith("System.Xml") || ns.StartsWith("System.IO") ||
            ns.StartsWith("System.Net") || ns.StartsWith("Microsoft.CodeAnalysis") ||
            ns.StartsWith("System.Text.Json") || ns.StartsWith("System.Security") ||
            ns.StartsWith("System.Runtime.Loader") || ns.StartsWith("Mono.Cecil") ||
            ns.StartsWith("Steamworks") || t.IsCOMObject;
    }
    static bool Permitted(Type t,Root root) {
        if(t==null || t.ContainsGenericParameters || t.IsByRefLike || t.IsInterface || t.IsImport)return false;
        if(t.TypeInitializer==null)return root.basis=="no-cctor";
        return root.basis=="observed" && Catalog.Witnessed(t.Assembly.GetName().Name,t.FullName);
    }
    static FieldInfo Lookup(Root r) {
        var a=AppDomain.CurrentDomain.GetAssemblies().SingleOrDefault(x=>!x.IsDynamic && x.GetName().Name==r.assembly);
        var t=a?.GetType(r.owner,false,false);
        if(!Permitted(t,r))return null;
        var f=t.GetField(r.field,Static);
        return f==null || f.IsLiteral || f.IsDefined(typeof(ThreadStaticAttribute),false) ||
            Leaf(f.FieldType) || Weak(f.FieldType) || Omit(f.FieldType)?null:f;
    }
    static FieldInfo[] Members(Type t) {
        var list=new List<FieldInfo>();
        for(var u=t;u!=null && u!=typeof(object);u=u.BaseType)
            foreach(var f in u.GetFields(Instance))
                if(!Leaf(f.FieldType) && !Omit(f.FieldType))list.Add(f);
        return list.ToArray();
    }

    // This frame is the only owner of discovery nodes. Neither the root object nor the nodes escape.
    [MethodImpl(MethodImplOptions.NoInlining)]
    static Batch Find(Root[] roots,WeakReference[] targets) {
        var watch=Stopwatch.StartNew();
        var queue=new List<Node>();
        var seen=new HashSet<object>(ReferenceEqualityComparer.Instance);
        var fields=new Dictionary<Type,FieldInfo[]>();
        var hits=new List<Candidate>();
        var done=new bool[targets.Length];
        int reads=0,weak=0,excluded=0,depthLimit=0,skippedArrays=0,errors=0,maxDepth=0;
        var accepted=new List<int>();var rejected=new List<int>();
        string cutoff="";
        bool Stop() {
            if(queue.Count>=Nodes)cutoff="nodes";
            if(reads>=Reads)cutoff="reads";
            if(watch.Elapsed.TotalSeconds>=18)cutoff="time";
            return cutoff!="";
        }
        void Add(object obj,int parent,int depth,FieldInfo f,int index,int root) {
            if(obj==null)return;
            var t=obj.GetType();
            if(Weak(t)){weak++;return;}
            if(Leaf(t) || Omit(t)){excluded++;return;}
            if(depth>Levels){depthLimit++;return;}
            if(!t.IsValueType && !seen.Add(obj))return;
            maxDepth=Math.Max(depth,maxDepth);
            queue.Add(new Node(obj,parent,depth,f,index,root));
            for(int j=0;j<targets.Length;j++) {
                if(done[j] || !ReferenceEquals(targets[j].Target,obj)) continue;
                done[j]=true;
                var edges=new Edge[depth+1];
                var refs=new WeakReference[edges.Length];
                for(int k=queue.Count-1;k>=0;k=queue[k].parent) {
                    var n=queue[k];
                    var u=n.obj.GetType();
                    edges[n.depth]=new Edge(n.field==null?"[]":Name(n.field.DeclaringType),
                        n.field?.Name,n.index,Name(u),u.IsValueType);
                    if(!u.IsValueType)refs[n.depth]=new WeakReference(n.obj);
                }
                hits.Add(new Candidate(j,roots[root],edges,refs));
            }
        }
        for(int i=0;i<roots.Length;i++) {
            try {
                var f=Lookup(roots[i]);
                if(f==null) {rejected.Add(i);continue;}
                var obj=f.GetValue(null);
                accepted.Add(i);
                Add(obj,-1,0,f,-1,i);
            } catch(Exception e) when(e is TypeLoadException or NotSupportedException or FieldAccessException
                or System.IO.FileNotFoundException or System.IO.FileLoadException) {errors++;rejected.Add(i);}
        }
        int cursor=0;
        for(;cursor<queue.Count && !Stop();cursor++) {
            var n=queue[cursor];
            try {
                if(n.obj is Array a) {
                    if(a.Rank!=1 || a.GetLowerBound(0)!=0) {skippedArrays++;continue;}
                    for(int j=0;j<a.Length;j++) {
                        if((j&255)==0 && Stop())break;
                        reads++;
                        Add(a.GetValue(j),cursor,n.depth+1,null,j,n.root);
                    }
                } else {
                    var type=n.obj.GetType();
                    if(!fields.TryGetValue(type,out var fs))fields[type]=fs=Members(type);
                    foreach(var f in fs) {
                        if(Weak(f.FieldType)) {weak++;continue;}
                        reads++;
                        Add(f.GetValue(n.obj),cursor,n.depth+1,f,-1,n.root);
                    }
                }
            } catch(Exception e) when(e is TypeLoadException or NotSupportedException or FieldAccessException
                or System.IO.FileNotFoundException or System.IO.FileLoadException) {errors++;}
        }
        return new Batch(hits,new {group=roots[0].group,roots=roots.Length,accepted,rejected,nodes=queue.Count,
            cursor,reads,weak,excluded,depthLimit,skippedArrays,errors,maxDepth,cutoff,seconds=watch.Elapsed.TotalSeconds});
    }

    // A new stack, fresh reflection lookup per step, no queue and no inherited object-valued handles.
    [MethodImpl(MethodImplOptions.NoInlining)]
    static Evidence Replay(Candidate c,WeakReference[] targets) {
        var r=c.root;
        Evidence Result(string reason)=>new(c.target,r,c.edges,reason=="same-object",reason);
        object current=null;
        for(int j=0;j<c.edges.Length;j++) {
            var e=c.edges[j];
            if(j==0) {
                var module=AppDomain.CurrentDomain.GetAssemblies().Single(m=>!m.IsDynamic && m.GetName().Name==r.assembly);
                Type t=module.GetType(r.owner,true);
                if(!Permitted(t,r) || e.owner!=Name(t) || e.field!=r.field || e.index!=-1)return Result("unsafe-root");
                var f=t.GetFields(Static).Single(x=>x.Name==e.field);
                if(f.IsLiteral || f.IsDefined(typeof(ThreadStaticAttribute),false) || Weak(f.FieldType))return Result("unsafe-field");
                current=f.GetValue(null);
            } else if(e.field==null) {
                if(current is not Array arr || arr.Rank!=1 || e.index<0 || e.index>=arr.Length)return Result("changed-array");
                current=arr.GetValue(e.index);
            } else {
                Type t=current.GetType();
                while(t!=null && Name(t)!=e.owner)t=t.BaseType;
                var f=t?.GetField(e.field,Instance);
                if(f==null || Weak(f.FieldType) || e.index!=-1)return Result("changed-field");
                current=f.GetValue(current);
            }
            if(current==null || Weak(current.GetType()) || Name(current.GetType())!=e.type ||
                current.GetType().IsValueType!=e.boxed || !e.boxed && !ReferenceEquals(current,c.witnesses[j].Target))
                return Result("changed-reference");
        }
        return Result(ReferenceEquals(current,targets[c.target].Target)?"same-object":"changed-target");
    }

    [MethodImpl(MethodImplOptions.NoInlining)]
    internal static object Trace(WeakReference[] targets,Root[] roots,Action beforeReplay=null) {
        var watch=Stopwatch.StartNew();
        var before=targets.Select(x=>x.IsAlive).ToArray();
        var searches=new List<object>();
        var candidates=new List<Candidate>();
        foreach(var g in roots.GroupBy(r=>r.group)) {
            var batch=Find(g.ToArray(),targets);
            searches.Add(batch.stats);
            candidates.AddRange(batch.paths);
        }
        beforeReplay?.Invoke();
        Resident.Collect();
        var after=targets.Select(x=>x.IsAlive).ToArray();
        var proofs=candidates.Select(x=>Replay(x,targets)).ToArray();
        return new {before,after,searches,proofs,seconds=watch.Elapsed.TotalSeconds,limits=new {Levels,Nodes,Reads,seconds=18}};
    }
}
