using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Linq;
using System.Reflection;
using System.Runtime.CompilerServices;

// Merged with the pinned 131 types, exclusions and independent Replay, never its shared FIFO.
static partial class Paths {
    const int Slice=32;
    sealed class Cost {
        public int root {get;init;}
        public string reason {get;set;}="not-started";
        public Reads.Stamp witness {get;set;}
        public bool read {get;set;}
        public int nodes {get;set;}
        public int cursor {get;set;}
        public int pending=>nodes-cursor;
        public int next {get;set;}
        public int reads {get;set;}
        public int slices {get;set;}
        public long workTicks {get;set;}
        public int replayBudget {get;set;}
        public int errors {get;set;}
        public int depthLimit {get;set;}
        public int maxDepth {get;set;}
        public int weak {get;set;}
        public int excluded {get;set;}
        public int skippedArrays {get;set;}
        public string stop {get;set;}="";
        public int discarded {get;set;}
    }
    // These are the only structures surviving Find. Candidate.witnesses are weak.
    sealed class Accounting {
        public string group {get;init;}
        public Cost[] byRoot {get;init;}
        public int roots=>byRoot.Length;
        public int[] accepted=>byRoot.Where(x=>x.read).Select(x=>x.root).ToArray();
        public int[] rejected=>byRoot.Where(x=>!x.read).Select(x=>x.root).ToArray();
        public int nodes {get;set;}
        public int cursor=>byRoot.Sum(x=>x.cursor);
        public int reads {get;set;}
        public int replayBudget=>byRoot.Sum(x=>x.replayBudget);
        public int errors=>byRoot.Sum(x=>x.errors);
        public int depthLimit=>byRoot.Sum(x=>x.depthLimit);
        public int skippedArrays=>byRoot.Sum(x=>x.skippedArrays);
        public int weak=>byRoot.Sum(x=>x.weak);
        public int excluded=>byRoot.Sum(x=>x.excluded);
        public int maxDepth=>byRoot.Max(x=>x.maxDepth);
        public string cutoff {get;set;}="";
        public double seconds {get;set;}
    }
    sealed class Lane {
        public readonly List<Node> queue=new();
        public readonly HashSet<object> seen=new(ReferenceEqualityComparer.Instance);
        public readonly Dictionary<int,Candidate> candidates=new();
    }
    static FieldInfo Lookup(Root r)=>Inspect(r,new Cost());
    static FieldInfo Inspect(Root r,Cost c) {
        FieldInfo Deny(string s) { c.reason=s;return null; }
        var a=Identity.Resolve(r.instance,r.assembly);
        if(a==null)return Deny("unbound-instance");
        var t=a.GetType(r.owner,false,false);
        if(t==null || !ReferenceEquals(t.Assembly,a))return Deny("wrong-owner");
        if(t.ContainsGenericParameters || t.IsGenericType || t.IsByRefLike || t.IsImport || t.IsInterface)
            return Deny("unsupported-owner");
        var f=t.GetField(r.field,Static);
        if(f==null || !ReferenceEquals(t,f.DeclaringType))return Deny("not-declared-static");
        c.witness=Reads.Witness(r.instance,f);
        if(f.IsLiteral || f.IsDefined(typeof(ThreadStaticAttribute),false))return Deny("literal-or-thread");
        if(Weak(f.FieldType))return Deny("weak-field");
        if(Leaf(f.FieldType))return Deny("leaf-field");
        if(Omit(f.FieldType))return Deny("excluded-field");
        if(t.TypeInitializer==null) {
            if(r.basis!="no-cctor")return Deny("catalog-mismatch");
            c.reason="no-cctor";
        } else {
            if(r.basis!="observed")return Deny("catalog-mismatch");
            if(c.witness==null)return Deny("no-field-read");
            c.reason="witness";
        }
        return f;
    }
    static bool Recoverable(Exception e)=>e is TypeLoadException or NotSupportedException or FieldAccessException
        or System.IO.FileNotFoundException or System.IO.FileLoadException or AmbiguousMatchException;
    static Candidate Capture(int target,Root root,List<Node> queue) {
        var edges=new Edge[queue[^1].depth+1];
        var refs=new WeakReference[edges.Length];
        for(int k=queue.Count-1;k>=0;k=queue[k].parent) {
            var n=queue[k];
            var u=n.obj.GetType();
            edges[n.depth]=new Edge(n.field==null?"[]":Name(n.field.DeclaringType),
                n.field?.Name,n.index,Name(u),u.IsValueType);
            if(!u.IsValueType)refs[n.depth]=new WeakReference(n.obj);
        }
        return new Candidate(target,root,edges,refs);
    }
    // No node, strong witness or traversal frame is live at the GC/replay boundary.
    [MethodImpl(MethodImplOptions.NoInlining)]
    static Batch Find(Root[] roots,WeakReference[] targets) {
        var clock=Stopwatch.StartNew();
        var costs=roots.Select((_,i)=>new Cost{root=i}).ToArray();
        var stats=new Accounting{group=roots[0].group,byRoot=costs};
        var lanes=roots.Select(_=>new Lane()).ToArray();
        var members=new Dictionary<Type,FieldInfo[]>();
        var paths=new List<Candidate>();
        bool Full() {
            if(stats.nodes>=Nodes)stats.cutoff="nodes";
            else if(stats.reads>=ReadsLimit)stats.cutoff="reads";
            else if(clock.Elapsed.TotalSeconds>=2.85)stats.cutoff="time";
            return stats.cutoff!="";
        }
        void Add(int i,object obj,int parent,int depth,FieldInfo field,int index) {
            if(obj==null)return;
            var c=costs[i];
            var lane=lanes[i];
            var type=obj.GetType();
            if(Weak(type)){c.weak++;return;}
            if(Leaf(type)||Omit(type)){c.excluded++;return;}
            if(depth>Levels){c.depthLimit++;return;}
            if(!type.IsValueType && !lane.seen.Add(obj))return;
            lane.queue.Add(new Node(obj,parent,depth,field,index,i));
            c.nodes++; stats.nodes++; c.maxDepth=Math.Max(c.maxDepth,depth);
            for(int j=0;j<targets.Length;j++)
                if(!type.IsValueType && !lane.candidates.ContainsKey(j) && ReferenceEquals(obj,targets[j].Target))
                    lane.candidates[j]=Capture(j,roots[i],lane.queue);
        }
        for(int i=0;i<roots.Length && !Full();i++) {
            var c=costs[i];
            long begun=Stopwatch.GetTimestamp();
            try {
                var field=Inspect(roots[i],c);
                if(field==null)continue;
                if(Full()){c.reason="budget";break;}
                stats.reads++;c.reads++;
                var value=field.GetValue(null);
                c.read=true;
                Add(i,value,-1,0,field,-1);
            } catch(Exception e) when(Recoverable(e)) {
                c.errors++;c.reason="lookup-"+e.GetType().Name;
            } finally { c.workTicks+=Stopwatch.GetTimestamp()-begun; }
        }
        // At most Slice member/array reads OR completions per visit. A single giant
        // adjacency list must yield even when most elements are null or duplicates.
        bool more=true;
        while(more && !Full()) {
            more=false;
            for(int i=0;i<roots.Length && !Full();i++) {
                var c=costs[i];
                if(c.pending==0)continue;
                long begun=Stopwatch.GetTimestamp();
                c.slices++;
                var lane=lanes[i];
                for(int step=0;step<Slice && c.pending>0 && !Full();step++) {
                    var n=lane.queue[c.cursor];
                    try {
                        if(n.obj is Array a) {
                            if(a.Rank!=1 || a.GetLowerBound(0)!=0)c.skippedArrays++;
                            else if(c.next<a.Length) {
                                int at=c.next++;
                                c.reads++;stats.reads++;
                                Add(i,a.GetValue(at),c.cursor,n.depth+1,null,at);
                                continue;
                            }
                        } else {
                            var t=n.obj.GetType();
                            if(!members.TryGetValue(t,out var fs))members.Add(t,fs=Members(t));
                            if(c.next<fs.Length) {
                                var f=fs[c.next++];
                                if(Weak(f.FieldType)){c.weak++;continue;}
                                c.reads++;stats.reads++;
                                Add(i,f.GetValue(n.obj),c.cursor,n.depth+1,f,-1);
                                continue;
                            }
                        }
                    } catch(Exception e) when(Recoverable(e)) { c.errors++; }
                    c.next=0;c.cursor++;
                }
                c.workTicks+=Stopwatch.GetTimestamp()-begun;
                more|=c.pending>0;
            }
        }
        for(int i=0;i<costs.Length;i++) {
            var c=costs[i];
            c.stop=c.errors>0?"error":!c.read?(c.reason=="not-started"||c.reason=="budget"?stats.cutoff:"refused"):
                c.pending>0?stats.cutoff:c.depthLimit>0?"depth":c.skippedArrays>0?"array":"complete";
            foreach(var candidate in lanes[i].candidates.Values) {
                if(c.stop=="complete")paths.Add(candidate);
                else c.discarded++;
            }
        }
        stats.seconds=clock.Elapsed.TotalSeconds;
        if(stats.seconds>=3)throw new TimeoutException("group time");
        return new Batch(paths,stats);
    }

    [MethodImpl(MethodImplOptions.NoInlining)]
    internal static object Trace(WeakReference[] targets,Root[] roots,Action beforeReplay=null) {
        var total=Stopwatch.StartNew();
        var before=targets.Select(x=>x.IsAlive).ToArray();
        var searches=new List<object>();
        var work=new List<(Accounting,Root[],List<Candidate>)>();
        foreach(var group in roots.GroupBy(r=>r.group)) {
            var list=group.ToArray();
            if(list.Distinct().Count()!=list.Length)throw new InvalidOperationException("duplicate root");
            var batch=Find(list,targets);
            var stats=(Accounting)batch.stats;
            work.Add((stats,list,batch.paths));
            searches.Add(new {stats,roots=list});
        }
        beforeReplay?.Invoke();
        Resident.Collect();
        var after=targets.Select(x=>x.IsAlive).ToArray();
        var proofs=new List<Evidence>();
        foreach(var (stats,list,hits) in work) {
            var clock=Stopwatch.StartNew();
            foreach(var hit in hits) {
                var c=stats.byRoot[Array.IndexOf(list,hit.root)];
                int charge=hit.edges.Length;
                if(stats.reads+stats.replayBudget+charge>ReadsLimit) {
                    c.discarded++;stats.cutoff="reads";continue;
                }
                c.replayBudget+=charge;
                if(stats.seconds+clock.Elapsed.TotalSeconds>=3)throw new TimeoutException("replay");
                long begun=Stopwatch.GetTimestamp();
                proofs.Add(Replay(hit,targets));
                c.workTicks+=Stopwatch.GetTimestamp()-begun;
            }
            stats.seconds+=clock.Elapsed.TotalSeconds;
            if(stats.seconds>=3)throw new TimeoutException("group time");
        }
        return new {before,after,searches,proofs,seconds=total.Elapsed.TotalSeconds,
            limits=new {Levels,Nodes,Reads=ReadsLimit,seconds=3,slice=Slice,frequency=Stopwatch.Frequency}};
    }
}
