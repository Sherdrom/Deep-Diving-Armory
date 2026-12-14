using System;
using System.IO;
using System.Text.Json;
using System.Reflection;
using System.Linq;
using static Residual;

// The launcher supplies an exact job. Trust121 is generated from an externally pinned pair.
static class Binding
{
    internal static string Game, Arm;
    internal static PairPort Port;
    internal static object Data;
    static byte[] Get(string name,string expected) {
        var b=File.ReadAllBytes(name+".json");
        Check(Hash(b)==expected,name+" digest");
        return b;
    }
    internal static void Open(Action<string,object> publish) {
        Get("permit",Trust121.Permit);
        Get("plan",Trust121.Plan);
        var bytes=File.ReadAllBytes("job.json");
        int i=Array.IndexOf(Trust121.Jobs,Hash(bytes));
        Check(i>=0 && Port==null,"one approved job");
        Get("jobs",Trust121.Deployed[i]);
        using var input=JsonDocument.Parse(bytes);
        var j=input.RootElement;
        Game=j.GetProperty("episode").GetString();
        Arm=j.GetProperty("arm").GetString();
        bool learning=i==1;
        Check(Game==Environment.GetEnvironmentVariable("GAME") && Arm==(learning?"L":"N") &&
              !j.GetProperty("authorized").GetBoolean() && !j.GetProperty("trainable").GetBoolean(),"pair order");
        foreach(var file in new[]{"model","original","state"})
            Check(File.Exists(file+".json")==learning,"policy files");
        Residual model=null;
        byte[] original=null;
        if(learning) {
            byte[] m=Get("model",Trust121.Model);
            using var cp=JsonDocument.Parse(Get("state",Trust121.State));
            var state=cp.RootElement;
            Check(state.GetProperty("step").GetInt32()==10 && state.GetProperty("seed").GetInt32()==110 &&
                state.GetProperty("policy").GetString()==Trust121.Model &&
                System.Text.Encoding.UTF8.GetString(m)==state.GetProperty("model").GetRawText()+"\n","state binding");
            model=new Residual(m,Trust121.Model);
            original=Get("original",Trust121.Original);
        }
        Data=new {episode=Game,source=j.GetProperty("source").GetString(),model=model?.Digest,
            stream=j.GetProperty("stream").Clone(),arm=Arm,job=Hash(bytes),deployment=Trust121.Deployed[i],
            plan=Trust121.Plan,permit=Trust121.Permit,state=learning?Trust121.State:null,baseline=Trust121.Baseline,
            cursor=0,trainable=false,authorized=false};
        Port=new PairPort(Game,j.GetProperty("pair").GetString(),model,original,publish);
    }
    internal static object Done(int worlds,double elapsed) => new {episode=Game,arm=Arm,plan=Trust121.Plan,
        permit=Trust121.Permit,requests=Port.Count,cursor=Port.Cursor,worlds,elapsed,dev=false,updates=0,authorized=false};
    internal static object Graph(Type patrol,object sub,Func<object,int> id) {
        // Read the same topology constructor without accessing policy memory or modifying game objects.
        const BindingFlags all=BindingFlags.Public|BindingFlags.NonPublic|BindingFlags.Instance;
        var type=patrol.GetNestedType("Map",BindingFlags.NonPublic);
        var map=Activator.CreateInstance(type,all,null,new[]{sub},null);
        var rooms=(Array)type.GetField("Rooms",all).GetValue(map);
        var ids=rooms.Cast<object>().Select(id).ToArray();
        var links=(int[][])type.GetField("Links",all).GetValue(map);
        using var s=patrol.Assembly.GetManifestResourceStream("DDA.HunterPatrolWeights");
        using var b=new MemoryStream();
        s.CopyTo(b);
        Check(Hash(b.ToArray())==Trust121.Baseline,"baseline resource");
        return new {ids,links,weights=Trust121.Baseline};
    }
}
