using System;
using System.Collections;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Runtime.CompilerServices;

// The package ships as a native plugin. Its assembly keeps legacy CLR type names.
// Resolve via the native registry and the live instance, never Assembly.Load or a name alone.
static partial class Paths
{
    const string ScriptImage="8fb9ee08850a52a4ab007669833a7f351f940ec84e881276f9f4cc0a6f70eabd";
    static (Root root, FieldInfo anchor, object controller) Scripts() {
        var matches=new List<(Root,FieldInfo,object)>();
        foreach(var mod in Plugins().Distinct()) {
            var t=mod.GetType("Barotrauma.LuaCsSetup",false);
            if(t==null)continue;
            Resident.Check(t.Assembly==mod && t.TypeInitializer==null,"plugin identity");
            var f=t.GetField("_luaCsSetup",Static);
            var active=f.GetValue(null);
            if(active==null)continue;
            Resident.Check(active.GetType()==t && Resident.Hash(File.ReadAllBytes(mod.Location))==ScriptImage,
                "plugin contents");
            int i=Identity.Bind(t,"registered active script controller");
            observedRoots[(i,f.MetadataToken)]=f.Module.ModuleVersionId;
            matches.Add((new Root("owner",mod.GetName().Name,t.FullName,f.Name,"no-cctor",i),f,active));
        }
        Resident.Check(matches.Count==1,"script controller count");
        return matches.Single();
    }
    static string State(object owner)=>owner.GetType().GetField("_runState",Instance).GetValue(owner).ToString();

    // A fresh GC is required after this method returns. No stack root, script object or
    // field value escapes. Follow the VM's runtime values, not bytecode, text, type
    // descriptors or arbitrary plugin methods. Look up the same edges again after GC.
    [MethodImpl(MethodImplOptions.NoInlining)]
    static (List<Link> links,object costs) ScriptScan(List<WeakReference> old,
            List<(int round,string kind,WeakReference[] refs)> sets) {
        var (root,anchor,controller)=Scripts();
        var watch=Stopwatch.StartNew();
        var wanted=new Dictionary<object,(string kind,int n,WeakReference target)>(ReferenceEqualityComparer.Instance);
        void Add(WeakReference w,string kind,int n) {
            if(w.Target is {} x)wanted.TryAdd(x,(kind,n,w));
        }
        for(int i=0;i<old.Count;i++)Add(old[i],"primary",i);
        foreach(var s in sets)
            for(int i=0;i<s.refs.Length;i++)Add(s.refs[i],s.round+"/"+s.kind,i);
        var seen=new HashSet<object>(ReferenceEqualityComparer.Instance);
        var members=new Dictionary<Type,FieldInfo[]>();
        var links=new List<Link>();
        var q=new List<Node>();
        var plugin=controller.GetType().Assembly;
        int depthHits=0,reads=1,vm=0,timers=0,closures=0,values=0,retained=0,skips=0;
        string limit="";
        bool Budget() {
            if(q.Count>=Nodes)limit="nodes";
            else if(reads+64*(Levels+1)>=ReadsLimit)limit="reads";
            else if(watch.Elapsed.TotalSeconds>2.7)limit="clock";
            return limit=="";
        }
        void Visit(object v,int parent,int depth,FieldInfo via,int index) {
            if(v==null || v is string)return;
            var t=v.GetType();
            if(Leaf(t)||Weak(t)||Omit(t)||(!t.IsValueType && !seen.Add(v)))return;
            if(depth>Levels){depthHits++;return;}
            var name=t.FullName??"";
            if(wanted.TryGetValue(v,out var x)) {
                retained++;
                if(links.Count<64) {
                    q.Add(new Node(v,parent,depth,via,index,0));
                    var z=Capture(x.n,root,q);
                    q.RemoveAt(q.Count-1);
                    links.Add(new Link(root,x.kind,x.n,z.edges,z.witnesses,x.target,anchor.MetadataToken,
                               anchor.Module.ModuleVersionId,Identity.Context(root.instance)));
                }
                return;
            }
            if(t.Assembly!=plugin && !t.IsArray && !(v is Delegate) && !name.StartsWith("System.Collections.") &&
               !name.StartsWith("System.Lazy") && !name.StartsWith("System.ValueTuple") &&
               !name.StartsWith("System.Tuple") && !name.StartsWith("OneOf.") &&
               !name.StartsWith("MoonSharp.Interpreter.") && !name.StartsWith("System.Runtime.CompilerServices.StrongBox")) {
                skips++;return;
            }
            if(name.StartsWith("MoonSharp.Interpreter.Interop.") || name.StartsWith("MoonSharp.Interpreter.Debugging."))return;
            if(name=="MoonSharp.Interpreter.Script")vm++;
            if(name=="Barotrauma.LuaCsTimer+TimedAction")timers++;
            if(name=="MoonSharp.Interpreter.Closure")closures++;
            if(name=="MoonSharp.Interpreter.UserData")values++;
            q.Add(new Node(v,parent,depth,via,index,0));
        }
        Visit(controller,-1,0,anchor,-1);
        for(int j=0;j<q.Count && Budget();j++) {
            var n=q[j];
            if(n.obj is Array a) {
                if(a.Rank!=1 || a.GetLowerBound(0)!=0){skips++;continue;}
                for(int k=0;k<a.Length && Budget();k++) {
                    reads++;Visit(a.GetValue(k),j,n.depth+1,null,k);
                }
                continue;
            }
            var t=n.obj.GetType();
            if(!members.TryGetValue(t,out var list))members.Add(t,list=Members(t));
            foreach(var f in list) {
                if(!Budget())break;
                if(Weak(f.FieldType) || f.Name is "m_ByteCode" or "m_RootChunk" or "m_Sources" or
                    "m_Debugger" or "m_Debug" or "<Descriptor>k__BackingField")continue;
                reads++;Visit(f.GetValue(n.obj),j,n.depth+1,f,-1);
            }
        }
        return(links,new{root,token=anchor.MetadataToken,module=anchor.Module.ModuleVersionId,
            context=Identity.Context(root.instance),source=ScriptImage,state=State(controller),
            nodes=q.Count,reads,depthHits,limit,vm,timers,closures,values,retained,skips,
            seconds=watch.Elapsed.TotalSeconds});
    }

    [MethodImpl(MethodImplOptions.NoInlining)]
    internal static void ScriptBoundary(List<WeakReference> old,
            List<(int round,string kind,WeakReference[] refs)> sets,Action<string,object> emit) {
        var (paths,costs)=ScriptScan(old,sets);
        Resident.Collect();
        int confirmed=0;
        var proofs=paths.Select(x=>{
            var p=Replay(new Candidate(0,x.root,x.edges,x.witnesses),new[]{x.target});
            if(p.confirmed)confirmed++;
            return new{x.population,x.ordinal,x.edges,p.confirmed,p.reason,p.replay};
        }).ToArray();
        emit("script_paths",new {costs,proofs,confirmed,old=old.Select(x=>x.IsAlive).ToArray()});
    }
}
