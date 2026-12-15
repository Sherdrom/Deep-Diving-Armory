// Process-local verifier, compiled with the archived Evaluate body and inert non-engine adapters.
using System;
using System.IO;
using System.Text;
using System.Text.Json;
using System.Collections.Generic;
using System.Linq;

static class Trust
{
    internal static string[] Packets;
    internal static string Role="L", Source="frozen-six/1";
}
static class Probe
{
    internal static int observed;
    internal static void ObserveRank(string wire, int side, int room) { ++observed; }
}
static class Harness
{
    static readonly AppDomain App=AppDomain.CurrentDomain;
    static string S(JsonElement x,string k)=>x.GetProperty(k).GetString();
    static int I(JsonElement x,string k)=>x.GetProperty(k).GetInt32();
    static int[] Items(JsonElement x,string k)=>x.GetProperty(k).EnumerateArray().Select(a=>a.GetInt32()).ToArray();

    static object One(JsonElement test, byte[] bytes, string pin)
    {
        string game=S(test,"game"), mode=S(test,"mode");
        int[] actors=Items(test,"actors");
        int index=I(test,"index");
        var root=S(test,"dir");
        Environment.SetEnvironmentVariable("N8_RESEARCH_OUTPUT",Path.Combine(root,"capture"));
        Trust.Packets=test.GetProperty("packets").EnumerateArray().Select(x=>x.GetString()).ToArray();
        var trace=new List<string>();
        var actions=new List<object>();
        Probe.observed=0;
        var port=new GraphReceiver(game,actors,mode,mode=="off"?null:bytes,mode=="off"?null:pin,trace.Add);
        string why=null;
        try {
            void Send(string kind, object datum) { actions.Add(new {kind,datum}); }
            var resident=new Resident(game,index,port,Send);
            var evaluate=(Func<string,string,int,int,int,int,int[],double[],int>)App.GetData("probe.evaluate");
            Action<string> accept=null;
            if(mode!="off") {
                var tuple=(Tuple<byte[],string,string,Action<string>>)App.GetData(GraphReceiver.Slot);
                Resident.Check(tuple.Item3==mode && tuple.Item2==pin && !ReferenceEquals(bytes,tuple.Item1) &&
                    GraphReceiver.Digest(tuple.Item1)==pin,"slot");
                App.SetData(GraphReceiver.Slot,null);
                accept=tuple.Item4;
            } else Resident.Check(App.GetData(GraphReceiver.Slot)==null,"off");
            foreach(var step in test.GetProperty("steps").EnumerateArray()) {
                if(step.ValueKind==JsonValueKind.String) { accept(step.GetString()); continue; }
                var scores=step.GetProperty("scores").EnumerateArray().Select(x=>x.GetDouble()).ToArray();
                int selected=evaluate(S(step,"wire"),S(step,"seat"),I(step,"seq"),I(step,"frame"),
                    I(step,"origin"),I(step,"original"),Items(step,"legal"),scores);
                Resident.Check(selected==I(step,"expected"),"answer");
            }
            resident.End();
        } catch(InvalidOperationException ex) { why=ex.Message; }
        finally { port.Close(); App.SetData("probe.evaluate",null); }
        Resident.Check(App.GetData(GraphReceiver.Slot)==null,"leak");
        return new {why,observed=Probe.observed,trace=trace.Count,actions};
    }

    static void Main(string[] args)
    {
        var bytes=File.ReadAllBytes(args[0]);
        using var doc=JsonDocument.Parse(Console.In.ReadToEnd());
        foreach(var test in doc.RootElement.EnumerateArray())
            Console.WriteLine(JsonSerializer.Serialize(One(test,bytes,args[1])));
    }
}
