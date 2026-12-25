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

// Only L replaces the verified native proposal. F must never reach this route port.
sealed class Resident
{
// Embedded in Resident. Register before Play; fetch the independent roster after Stage.
// This object never owns a character or a game assembly.
    private GraphSession graphSession;
    internal Action<string> BindGraph(Func<int[]> ids,string mode,Action<string> sink)
    {
        Check(graphSession==null && Count==0 && policy!=null && ids!=null && sink!=null &&
              mode==Trust.GraphMode && mode is "active" or "shadow","graph host binding");
        graphSession=new GraphSession(game,mode,ids,sink);
        return graphSession.Accept;
    }

    private sealed class GraphSession(string game,string mode,Func<int[]> roster,Action<string> sink)
    {
        private readonly int[] ordinals=new int[2], turns=new int[2], ranks=new int[2];
        private int[] actors;
        private int side=-1, frame, turnFrame, origin, proposed, seq, pick, target;
        private int[] domain;
        private string digest, previous;
        private bool via, served, closed, observed;
        private readonly int thread=Environment.CurrentManagedThreadId;
        private static int N(JsonElement r,string key)=>r.GetProperty(key).GetInt32();
        private static int[] Legal(JsonElement d)=>d.GetProperty("legal").EnumerateArray().Select(i=>i.GetInt32()).ToArray();
        private static string Prior(JsonElement r)=>r.GetProperty("taskId").GetRawText()+"/"+r.GetProperty("seq").GetRawText();

        internal void Accept(string line)
        {
            Check(!closed && thread==Environment.CurrentManagedThreadId,"graph callback lifecycle");
            using var doc=JsonDocument.Parse(line);
            var row=doc.RootElement;
            int i=row.GetProperty("seat").GetString() switch { "h0"=>0,"h1"=>1,_=>-1 };
            actors??=roster().Take(2).ToArray();
            Check(i>=0 && actors.Length==2 && actors[0]>0 && actors[1]>0 && actors[0]!=actors[1] &&
                N(row,"actor")==actors[i] && row.GetProperty("game").GetString()==game &&
                row.GetProperty("schema").GetString()=="intent-graph/1" &&
                row.GetProperty("mode").GetString()==mode && N(row,"event")==++ordinals[i] &&
                N(row,"frame")>=frame,"graph event owner");
            frame=N(row,"frame");
            var d=row.GetProperty("data");
            string kind=row.GetProperty("kind").GetString();
            if(kind=="enter")
            {
                Check(side<0 && N(row,"call")==++turns[i],"graph turn start");
                side=i; turnFrame=frame; origin=N(d,"origin"); seq=N(d,"rankSeq");
                Check(N(d,"rankCall")==ranks[i]+1 && seq>0,"graph turn counters");
                served=via=observed=false; proposed=0; domain=null; digest=null;
            }
            if(side>=0)
                Check(i==side && N(row,"frame")==turnFrame &&
                    (row.GetProperty("call").ValueKind==JsonValueKind.Null ||
                     N(row,"call")==turns[i]),"graph turn owner");
            if(kind is "observation" or "proposal" or "rank_bind" or "return")
                Check(side==i && N(row,"call")==turns[i],"graph orphan");
            if(kind=="observation")
            {
                Check(!observed && !served && N(d,"origin")==origin,"observation order");
                observed=true;
                domain=Legal(d);
            }
            if(kind=="proposal")
            {
                Check(observed && domain.SequenceEqual(Legal(d)) && proposed==0 && !served &&
                    d.GetProperty("source").GetString()=="graph","graph proposal order");
                proposed=ordinals[i]; previous=Prior(row);
                via=d.GetProperty("viaRank").GetBoolean();
                Check(!via || mode=="active","shadow binding");
                if(via)
                {
                    pick=N(d,"index");
                    Check(domain.Length<=64 && domain.Distinct().Count()==domain.Length &&
                        domain.All(h=>h>0 && h!=origin) &&
                        (domain.Length==0 ? pick==-1 : (uint)pick<domain.Length),"graph proposal index");
                    target=pick<0 ? 0 : domain[pick];
                    Check((target==0 ? d.GetProperty("goal").ValueKind==JsonValueKind.Null :
                          N(d,"goal")==target && d.GetProperty("mask")[pick].GetBoolean()),"graph proposal target");
                }
                else if(mode=="active") Check(d.GetProperty("index").ValueKind==JsonValueKind.Null,"keep index");
            }
            if(kind=="rank_bind")
            {
                Check(mode=="active" && via && !served && digest==null && Prior(row)==previous &&
                    d.GetProperty("source").GetString()=="graph" && d.GetProperty("viaRank").GetBoolean() &&
                    N(d,"proposal")==proposed && N(d,"origin")==origin && N(d,"rankSeq")==seq &&
                    N(d,"rankCall")==ranks[i]+1 && N(d,"index")==pick && N(d,"target")==target &&
                    Legal(d).SequenceEqual(domain),"unmatched graph binding");
                digest=d.GetProperty("binding").GetString();
                Check(digest?.Length==64,"missing graph digest");
            }
            if(kind=="return")
            {
                Check(observed==(proposed!=0) && served==d.GetProperty("ranked").GetBoolean() &&
                    (observed ? N(d,"proposal")==proposed : !served && d.GetProperty("goal").ValueKind==JsonValueKind.Null) &&
                    (mode!="active" || (served==via && (proposed!=0 || !served))) &&
                    (!via || (d.GetProperty("binding").GetString()==digest &&
                        (target==0 ? d.GetProperty("goal").ValueKind==JsonValueKind.Null :
                                        N(d,"goal")==target))),"unconsumed graph turn");
                side=-1;
            }
            sink(line);
        }

        internal int Consume(int i,int number,int tick,int from,int call,int[] legal,string binding)
        {
            Check(!closed && thread==Environment.CurrentManagedThreadId && side==i && !served && observed &&
                  proposed>0 && domain.SequenceEqual(legal) &&
                  seq==number && turnFrame==tick && origin==from && ++ranks[i]==call &&
                  (mode=="active" ? via && digest==binding
                                  : !via && digest==null),"graph Evaluate binding");
            served=true;
            return pick;
        }

        internal void Close(int count)
        {
            var actual=roster().Take(2).ToArray();
            Check(!closed && side==-1 && ranks.Sum()==count && actual.Length==2 && actual.All(id=>id>0) &&
                  actual[0]!=actual[1] && (actors==null || actual.SequenceEqual(actors)),"graph host drain");
            closed=true;
        }
    }

    readonly string game;
    readonly HotPolicy policy;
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
        Check(doc.RootElement.GetArrayLength()==Trust.Job.Length &&
              doc.RootElement[0].GetProperty("episode").GetString()==Environment.GetEnvironmentVariable("GAME"),"batch");
        return doc;
    }
    internal Resident(JsonElement job,int index,Action<string,object> emit) {
        Check(Trust.Role=="L" && Trust.GraphMode is "off" or "shadow" or "active","graph lane");
        game=job.GetProperty("episode").GetString();
        publish=emit;
        Check(Slots.All(s=>App.GetData(s)==null),"stale callback");
        Check(Hash(Encoding.UTF8.GetBytes(job.GetRawText()+"\n"))==Trust.Deployed[index],"single deployment");
        if(Trust.Role=="L") policy=new HotPolicy(game,index);
        App.SetData("eval120.learned",policy!=null);
        App.SetData("probe.evaluate",(Func<string,string,int,int,int,int,int[],double[],int>)Evaluate);
        emit("binding",new {episode=game,index,job=Trust.Job[index],deployment=Trust.Deployed[index],
             permit=Trust.Permit,plan=Trust.Plan,baseline=Trust.Baseline,cursor=0,source=Trust.GraphMode=="active"?"graph":Trust.Source,packet=Trust.Packets[index],authorized=false});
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
        Check(Trust.Role!="F","unexpected follow ranking");
        Probe.ObserveRank(wire,side,origin);
        Check((graphSession==null)==(Trust.GraphMode=="off"),"graph registration");
        int answer=graphSession?.Consume(side,seq,frame,origin,ticket.call,legal,ticket.binding) ?? -1;
        if (Trust.GraphMode=="active")
        {
            publish("proposal",new {ticket,mask=Enumerable.Repeat(true,legal.Length).ToArray(),
                    source="graph",sample=(object)null});
            publish("choice",new {ticket,source="graph",n=++Count,nIndex=n,original,index=answer,
                    target=answer<0 ? 0 : legal[answer]});
            return answer;
        }
        int pick=n;
        if(policy!=null) pick=policy.Choose(doc.RootElement,Count,ticket,publish);
        else publish("proposal",new {ticket,mask=Enumerable.Repeat(true,legal.Length).ToArray(),sample=(object)null});
        publish("choice",new {ticket,source=Trust.Source,n=++Count,nIndex=n,original,index=pick,target=pick<0?0:legal[pick]});
        return pick;
    }
    const BindingFlags F=BindingFlags.Static|BindingFlags.NonPublic|BindingFlags.Public;
    static int[] ArrayOf(Type bridge,string k)=>(int[])Reads.Read(bridge.GetField(k,F),null,"Resident.Tables");
    internal static object Tables(Type bridge,bool empty) {
        object Field(string k)=>Reads.Read(bridge.GetField(k,F),null,"Resident.Tables");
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
            App.GetData("probe.life113") is Delegate && App.GetData("eval120.learned") is bool learned && learned==(Trust.Role=="L") &&
            ArrayOf(bridge,"routeCalls").SequenceEqual(calls),"unowned observer");
        Check((graphSession==null)==(Trust.GraphMode=="off") &&
              App.GetData("dda.patrol.intent_graph/1")==null,"graph detach");
        graphSession?.Close(Count);
        graphSession=null;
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
        string Digest(string name) { using var f=File.OpenRead(Path.Combine(folder,name+".jsonl"));return Convert.ToHexString(SHA256.HashData(f)).ToLowerInvariant(); }
        emit("round_end",new {index,episode,requests,cursor=Trust.GraphMode=="active"?0:requests,updates=0,authorized=false});
        string file="gate"+index;
        var offer=JsonSerializer.SerializeToUtf8Bytes(new {index,episode,pid,nonce,events=Digest("events"),runtime=Digest("runtime")});
        File.WriteAllBytes(file+".tmp",offer);
        File.Move(file+".tmp",file+".ready");
        var sw=Stopwatch.StartNew();
        while(!File.Exists(file+".ack")) {
            Check(sw.Elapsed.TotalSeconds<421,"round approval deadline");
            Thread.Sleep(10);
        }
        Check(File.ReadAllText(file+".ack")==Hash(offer),"wrong approval");
        emit("ack",new {index,offer=Hash(offer),seconds=sw.Elapsed.TotalSeconds});
    }
}
