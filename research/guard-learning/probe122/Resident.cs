using System;
using System.IO;
using System.Reflection;
using System.Linq;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using System.Collections;
using System.Diagnostics;
using System.Threading;

// Observation only. The real ranker must agree with its own ordered native return.
sealed class Resident
{
    readonly string game;
    readonly Action<string,object> publish;
    readonly int[] calls=new int[2];
    internal int Count { get; private set; }
    static AppDomain App=>AppDomain.CurrentDomain;
    static readonly string[] Slots={"probe.evaluate","probe.life113","eval120.learned"};
    internal static void Check(bool ok,string label) {
        if(!ok) throw new InvalidOperationException(label);
    }
    internal static string Hash(byte[] b)=>Convert.ToHexString(SHA256.HashData(b)).ToLowerInvariant();
    internal static JsonDocument Load() {
        foreach(string f in new[]{"model","policy","state","original"})
            Check(!File.Exists(f+".json"),"unexpected policy");
        foreach(var p in new[]{("permit",Trust.Permit),("plan",Trust.Plan),("jobs",Trust.Jobs)})
            Check(Hash(File.ReadAllBytes(p.Item1+".json"))==p.Item2,"deployment "+p.Item1);
        var doc=JsonDocument.Parse(File.ReadAllBytes("jobs.json"));
        Check(doc.RootElement.GetArrayLength()==2 &&
              doc.RootElement[0].GetProperty("episode").GetString()==Environment.GetEnvironmentVariable("GAME"),"batch");
        return doc;
    }
    internal Resident(JsonElement job,int index,Action<string,object> emit) {
        game=job.GetProperty("episode").GetString();
        publish=emit;
        Check(Slots.All(s=>App.GetData(s)==null),"stale callback");
        Check(Hash(Encoding.UTF8.GetBytes(job.GetRawText()+"\n"))==Trust.Deployed[index],"single deployment");
        App.SetData("eval120.learned",false);
        App.SetData("probe.evaluate",(Func<string,string,int,int,int,int,int[],double[],int>)Evaluate);
        emit("binding",new {episode=game,index,job=Trust.Job[index],deployment=Trust.Deployed[index],
             permit=Trust.Permit,plan=Trust.Plan,baseline=Trust.Baseline,cursor=0,source="native-route-v6",authorized=false});
    }
    int Evaluate(string wire,string seat,int seq,int frame,int origin,int original,int[] legal,double[] scores) {
        int side=seat=="h0"?0:seat=="h1"?1:-1;
        Check(side>=0 && legal.Length==scores.Length,"rank");
        int n=scores.Length==0?-1:Array.IndexOf(scores,scores.Max());
        Check(original==(n<0?0:legal[n]),"native maximum");
        using var doc=JsonDocument.Parse(wire);
        var c=doc.RootElement.GetProperty("context");
        var ticket=new {game,seat,seq,call=++calls[side],frame,binding=Hash(Encoding.UTF8.GetBytes(wire))};
        Check(c.GetProperty("game").GetString()==game && c.GetProperty("seat").GetString()==seat &&
            c.GetProperty("seq").GetInt32()==seq && c.GetProperty("call").GetInt32()==ticket.call &&
            c.GetProperty("frame").GetInt32()==frame && c.GetProperty("origin").GetInt32()==origin &&
            c.GetProperty("legal").EnumerateArray().Select(x=>x.GetInt32()).SequenceEqual(legal),"request");
        publish("proposal",new {ticket,mask=Enumerable.Repeat(true,legal.Length).ToArray(),sample=(object)null});
        publish("choice",new {ticket,source="native-route-v6",n=++Count,nIndex=n,original,index=n,target=original});
        return n;
    }
    const BindingFlags F=BindingFlags.Static|BindingFlags.NonPublic|BindingFlags.Public;
    static int[] ArrayOf(Type bridge,string k)=>(int[])bridge.GetField(k,F).GetValue(null);
    internal static object Tables(Type bridge,bool empty) {
        object Field(string k)=>bridge.GetField(k,F).GetValue(null);
        int Size(string k)=>((ICollection)Field(k)).Count;
        var n=new[]{Size("seats"),Size("observations"),Size("positions")};
        var handles=new[]{"pending","recipient","selector","boat"}.Select(k=>Field(k)!=null).ToArray();
        var bindings=Slots.Select(k=>App.GetData(k)!=null).ToArray();
        var counters=new[]{"frame","sampled","fallbacks","ordinal","calls"}.Select(k=>(int)Field(k))
            .Concat(ArrayOf(bridge,"routeCalls")).Concat(ArrayOf(bridge,"chooseCalls")).ToArray();
        var labels=new[]{"episode","openingKey","layoutKey","cue","prior"}.Select(k=>(string)Field(k)!="").ToArray();
        if(empty) Check(!n.Concat(counters).Any(x=>x!=0) && !handles.Concat(bindings).Concat(labels).Any(x=>x) &&
            !(bool)Field("urgent") && !(bool)Field("contact"),"bridge leak");
        return new {n,handles,bindings,counters,labels};
    }
    internal void Detach(Type bridge,Action<string,object> emit) {
        Check(App.GetData("probe.evaluate") is Delegate d && ReferenceEquals(d.Target,this) &&
            App.GetData("probe.life113") is Delegate && App.GetData("eval120.learned") is false &&
            ArrayOf(bridge,"routeCalls").SequenceEqual(calls),"unowned observer");
        emit("drained",Tables(bridge,false));
        foreach(string s in Slots) App.SetData(s,null);
        foreach(var s in new[]{"episode","openingKey","layoutKey","cue","prior"}) bridge.GetField(s,F).SetValue(null,"");
        foreach(var s in new[]{"contact","urgent"}) bridge.GetField(s,F).SetValue(null,false);
        foreach(var s in new[]{"frame","sampled","fallbacks","ordinal","calls"}) bridge.GetField(s,F).SetValue(null,0);
        foreach(var s in new[]{"routeCalls","chooseCalls"}) Array.Clear(ArrayOf(bridge,s));
        Tables(bridge,true);
    }
    internal static void Collect() {
        GC.Collect(GC.MaxGeneration,GCCollectionMode.Forced,true,true);
        GC.WaitForPendingFinalizers();
        GC.Collect(GC.MaxGeneration,GCCollectionMode.Forced,true,true);
    }
    internal static object Memory() {
        using var process=Process.GetCurrentProcess();
        return new {heap=GC.GetTotalMemory(false),rss=process.WorkingSet64,gen2=GC.CollectionCount(2)};
    }
    // A fresh nonce, current PID and exact byte prefix are required even inside the private root.
    internal static void Pause(int index,string episode,int requests,Action<string,object> emit) {
        int pid=Environment.ProcessId;
        var nonce=Environment.GetEnvironmentVariable("CHALLENGE");
        var folder=Environment.GetEnvironmentVariable("N8_RESEARCH_OUTPUT");
        string Digest(string name)=>Hash(File.ReadAllBytes(Path.Combine(folder,name+".jsonl")));
        emit("round_end",new {index,episode,requests,cursor=0,updates=0,authorized=false});
        string file="gate"+index;
        var offer=JsonSerializer.SerializeToUtf8Bytes(new {index,episode,pid,nonce,events=Digest("events"),runtime=Digest("runtime")});
        File.WriteAllBytes(file+".tmp",offer);
        File.Move(file+".tmp",file+".ready");
        var sw=Stopwatch.StartNew();
        while(!File.Exists(file+".ack")) {
            Check(sw.Elapsed.TotalSeconds<25,"round approval deadline");
            Thread.Sleep(10);
        }
        Check(File.ReadAllText(file+".ack")==Hash(offer),"wrong approval");
        emit("ack",new {index,offer=Hash(offer),seconds=sw.Elapsed.TotalSeconds});
    }
}
