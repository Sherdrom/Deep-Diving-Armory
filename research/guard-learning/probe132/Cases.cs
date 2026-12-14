// Only the BCL harness defines synthetic roots. Never part of project.py's production projection.
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Runtime.CompilerServices;
using System.Runtime.Loader;
using System.Text.Json;
using Synthetic;

namespace Synthetic {
    public class Character {
        public static readonly List<Character> CharacterList=new();
        public static object Other;
        static Character() {}
    }
    public sealed class AICharacter : Character {}
}
public static class Sleep {
    public static object Item;
    static Sleep() { Cases.initializers++; Item=new object(); }
}
public static class Store {
    public static object First,Second,Third;
    public static int[] Numbers;
    public static WeakReference Weak;
    [ThreadStatic] public static object PerThread;
    static Store() {}
}
public static class Plain { public static object Large,Small; }
sealed class Node132 {
    public object value;
    public Node132(object v) { value=v; }
    public object Invalid=>throw new Exception("property evaluated");
    public override bool Equals(object o)=>throw new Exception("user equals");
    public override int GetHashCode()=>throw new Exception("user hash");
}
sealed class Pad {}
struct Box { public object link; }
public static class Cases {
    public static int initializers;
    const BindingFlags Flags=BindingFlags.Public|BindingFlags.NonPublic|BindingFlags.Static|BindingFlags.DeclaredOnly;
    static Paths.Root R(Type t,string field,int? id=null,string basis="observed") =>
        new("dispatch",t.Assembly.GetName().Name,t.FullName,field,basis,id??Identity.Bind(t,"case anchor",false));
    static Paths.Root Existing(string field) {
        var f=typeof(Store).GetField(field,Flags);
        Reads.Read(f,null,"fixture.existing");
        return R(typeof(Store),field);
    }
    static void Emit(string name,object value) {
        Console.WriteLine(JsonSerializer.Serialize(new {name,value}));
        Console.Out.Flush();
    }
    static void Run(string name,WeakReference weak,Paths.Root[] roots,Action detach=null) {
        Emit(name,Paths.Trace(new[]{weak},roots,detach));
    }

    [MethodImpl(MethodImplOptions.NoInlining)]
    static WeakReference Install(bool big) {
        var obj=new Pad();
        Plain.Small=new Node132(new object[]{obj});
        if(big)Plain.Large=Enumerable.Range(0,149998).Select(_=>new Pad()).ToArray();
        return new WeakReference(obj);
    }
    static void Compare() {
        var weak=Install(true);
        var p=typeof(Plain);
        int old=Previous.Identity.Bind(p,"strict fixture",false);
        Previous.Paths.Root Prior(string field)=>new("dispatch",p.Assembly.GetName().Name,p.FullName,field,"no-cctor",old);
        Emit("fifo",Previous.Paths.Trace(new[]{weak},new[]{Prior("Large"),Prior("Small")}));
        var roots=new[]{R(p,"Large",null,"no-cctor"),R(p,"Small",null,"no-cctor")};
        Run("sliced",weak,roots);
        Plain.Large=Plain.Small=null;
        Resident.Collect();
        Emit("post-queue",weak.IsAlive);
    }
    [MethodImpl(MethodImplOptions.NoInlining)]
    static WeakReference OnlyStatic() {
        var o=new Pad();
        Store.First=new Node132(o);
        return new WeakReference(o);
    }
    static void Revoke() {
        var weak=OnlyStatic();
        Run("cut-link",weak,new[]{Existing("First")},()=>Store.First=null);
        Resident.Collect();
        Emit("post-cut",weak.IsAlive);
    }
    static void Twins(object target,WeakReference watch) {
        var ctx=new AssemblyLoadContext("other",isCollectible:true);
        using var input=File.OpenRead(typeof(Store).Assembly.Location);
        var clone=ctx.LoadFromStream(input).GetType(typeof(Store).FullName,true);
        var a=Existing("First");
        var b=R(clone,"First");
        Emit("images",Identity.Report(new[]{a with {instance=-1}}));
        Run("wrong-image",watch,new[]{b});
        var field=clone.GetField("First",Flags);
        field.SetValue(null,new Node132(new Pad()));
        Reads.Read(field,null,"fixture.clone");
        Run("different-instance",watch,new[]{a,b});
        field.SetValue(null,null);
        ctx.Unload();
        GC.KeepAlive(target);
    }
    static void Check() {
        Reads.Begin(0);
        Compare();
        Revoke();
        var target=new Pad();
        var watch=new WeakReference(target);
        Store.First=new Node132(target);
        Store.Second=new Node132(new Pad());
        Store.Third=new object[]{new WeakReference(target),new WeakReference<object>(target)};
        Store.Numbers=new[]{3};
        Store.Weak=watch;
        Identity.Bind(typeof(Sleep),"untrusted name alone",true);
        Run("dormant",watch,new[]{R(typeof(Sleep),"Item"),R(typeof(Sleep),"Item",-1)});
        Emit("cctor-count",initializers);
        Reads.Begin(1);
        var a=Existing("First");
        Run("exact",watch,new[]{a,R(typeof(Store),"Second")});
        Run("other-object",watch,new[]{Existing("Second")});
        Run("weak",watch,new[]{Existing("Third"),Existing("Weak")});
        var map=new ConditionalWeakTable<object,object>();
        var key=new object();
        map.Add(key,target);
        Store.Third=map;
        Run("weak-table",watch,new[]{Existing("Third")});
        var dependent=new System.Runtime.DependentHandle(key,target);
        try {
            Store.Third=dependent;
            Run("dependent",watch,new[]{Existing("Third")});
        } finally { Store.Third=null; dependent.Dispose(); }
        Store.Third=new object[,]{{target}};
        Run("array-rank",watch,new[]{Existing("Third")});
        Run("excluded",watch,new[]{Existing("Numbers"),R(typeof(Store),"PerThread"),R(typeof(Store),"Absent"),
                                    R(typeof(Store),"First",null,"no-cctor")});
        Identity.Bind(typeof(AICharacter),"actual actor",true);
        Run("derived",watch,new[]{R(typeof(Character),"CharacterList"),R(typeof(AICharacter),"CharacterList")});
        var actor=new AICharacter();
        Character.CharacterList.Add(actor);
        Reads.CharacterCount();
        Run("base-read",new WeakReference(actor),new[]{R(typeof(Character),"CharacterList"),R(typeof(Character),"Other")});
        Character.CharacterList.Clear();
        Twins(target,watch);
        Store.Second=new object[]{new Box{link=target}};
        Run("boxed",watch,new[]{Existing("Second")});
        Store.First=Store.Second=new Node132(target);
        Run("two-roots",watch,new[]{Existing("First"),Existing("Second")});
        Run("replaced-edge",watch,new[]{Existing("First")},()=>Store.First=new Node132(target));
        object deep=target;
        for(int i=0;i<58;i++)deep=new Node132(deep);
        Store.First=deep;
        Run("depth",watch,new[]{Existing("First")});
        var wide=new object[1000003];
        wide[0]=target;
        Store.First=wide;
        Run("read-cap",watch,new[]{Existing("First")});
        Store.First=new Node132(target);
        Reads.Begin(2);
        Run("later-round",watch,new[]{a});
        Store.First=Store.Second=Store.Third=null;
        GC.KeepAlive(actor); GC.KeepAlive(target); GC.KeepAlive(key);
    }
    public static int Main(string[] args) {
        try {
            if(args.Length!=2)throw new ArgumentException("two data files");
            Emit("engine-meta",Metadata.Describe(args[0],"75b302925372d358d38a4a52ef24df9058bbcf590e54138a8d078ff3789c3a62"));
            Emit("physics-meta",Metadata.Describe(args[1],"86f88bf2720bb6c953f9884f6c5a9507c3fdf7ffe20c4a0fc562dc5c2bd447d0"));
            Check();
            Emit("end",new {initializers,gameLoaded=AppDomain.CurrentDomain.GetAssemblies()
                .Any(x=>x.GetName().Name is "DedicatedServer" or "Farseer.NetStandard" or "BarotraumaCore" or "Barotrauma")});
            return 0;
        } catch(Exception e) {
            Emit("error",new {type=e.GetType().Name,where=e.TargetSite?.Name});
            return 1;
        }
    }
}
