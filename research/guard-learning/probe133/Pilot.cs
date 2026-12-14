// The harness adds a small graph mode to the same BCL image. Cases.cs stays byte-identical.
using System;
using System.Reflection;
using System.Text.Json;
using Synthetic;

static class Pilot {
    static Paths.Root Root(Type owner,string field,string basis="observed") =>
        new("dispatch",owner.Assembly.GetName().Name,owner.FullName,field,basis,
            Identity.Bind(owner,"case anchor",false));
    static Paths.Root Existing(string field) {
        Reads.Read(typeof(Store).GetField(field),null,"fixture.existing");
        return Root(typeof(Store),field);
    }
    static void Trace(string name,WeakReference watch,Paths.Root[] roots,Action action=null) {
        var value=Paths.Trace(new[]{watch},roots,action);
        Console.WriteLine(JsonSerializer.Serialize(new {name,value}));
    }
    public static int Main(string[] args) {
        if(args.Length==2)return Cases.Main(args);
        if(args.Length!=1 || args[0]!="--precheck")return 2;
        // Only private methods of this exact synthetic harness, never game code.
        const BindingFlags F=BindingFlags.Static|BindingFlags.NonPublic;
        var target=new Pad();
        var weak=new WeakReference(target);
        Reads.Begin(0);
        Plain.Large=new object[]{new Pad()};
        Plain.Small=new Node132(new object[]{target});
        Trace("sliced",weak,new[]{Root(typeof(Plain),"Large","no-cctor"),Root(typeof(Plain),"Small","no-cctor")});
        Plain.Large=Plain.Small=null;
        typeof(Cases).GetMethod("Revoke",F).Invoke(null,null);
        Identity.Bind(typeof(Sleep),"untrusted name alone",true);
        Reads.Begin(1);
        Store.First=new Node132(target);
        Store.Second=new Node132(new Pad());
        Trace("exact",weak,new[]{Existing("First"),Root(typeof(Store),"Second")});
        Identity.Bind(typeof(AICharacter),"actual actor",true);
        var actor=new AICharacter();
        Character.CharacterList.Add(actor);
        Reads.CharacterCount();
        Trace("base-read",new WeakReference(actor),new[]{Root(typeof(Character),"CharacterList"),Root(typeof(Character),"Other")});
        Character.CharacterList.Clear();
        typeof(Cases).GetMethod("Twins",F).Invoke(null,new object[]{target,weak});
        Store.Second=new object[]{new Box{link=target}};
        Trace("boxed",weak,new[]{Existing("Second")});
        Trace("replaced-edge",weak,new[]{Existing("First")},()=>Store.First=new Node132(target));
        GC.KeepAlive(actor);
        GC.KeepAlive(target);
        return Cases.initializers==0?0:3;
    }
}
