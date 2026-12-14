using System;
using System.IO;
using System.Linq;
using System.Text;
using System.Text.Json;
using static Residual;

// The immutable pin arrays are generated from the reviewed release, not from the run directory.
sealed class Session116
{
    readonly DecisionPort decisions;
    public long Cursor {get; private set;}
    public readonly long Start;
    public readonly string State, Plan;
    public readonly int Step, Seed;

    static string Text(JsonElement x,string key)=>x.GetProperty(key).GetString();
    static byte[] ObjectBytes(JsonElement x)=>Encoding.UTF8.GetBytes(x.GetRawText()+"\n");
    static void Checkpoint(JsonElement x) {
        Fields(x,"schema","optimizer","seed","cursor","previous","model","policy","step","velocity");
        var m=x.GetProperty("model");
        var bytes=ObjectBytes(m);
        _=new Residual(bytes,Text(x,"policy"));
        var opt=x.GetProperty("optimizer");
        Fields(opt,"name","outputOnly","rate","momentum");
        Check(Text(x,"schema")=="six-checkpoint/1" && x.GetProperty("seed").GetInt32()==110 &&
            x.GetProperty("step").GetInt32()==m.GetProperty("step").GetInt32() &&
            Text(opt,"name")=="momentum-ascent/1" && opt.GetProperty("outputOnly").GetInt32()==2 &&
            opt.GetProperty("rate").GetDouble()==0.24 && opt.GetProperty("momentum").GetDouble()==0.5,
            "checkpoint format");
        var velocity=x.GetProperty("velocity");
        Check(velocity.GetArrayLength()==64 && velocity.EnumerateArray().All(v=>double.IsFinite(v.GetDouble())),"velocity");
    }
    public Session116(byte[] policy,byte[] checkpoint,byte[] original,string game,byte[] plan,byte[] parent,byte[] jobs) {
        Plan=Hash(plan);
        Check(Trust116.Approved.Contains(Plan),"unapproved plan");
        using var pdoc=JsonDocument.Parse(plan);
        var p=pdoc.RootElement;
        Fields(p,"schema","scope","source","job","episode","model","state","previous","parent","step","cursor","seed");
        Check(Text(p,"schema")=="probe-plan/116" && Text(p,"scope")==Trust116.Scope &&
            Text(p,"episode")==game && Text(p,"job")==Hash(jobs) && Text(p,"model")==Hash(policy) &&
            Text(p,"state")==Hash(checkpoint) && Hash(parent)==Trust116.Anchor,"plan identity");
        using var jdoc=JsonDocument.Parse(jobs);
        Check(Text(jdoc.RootElement.EnumerateArray().Single(),"episode")==game,"job");
        using var adoc=JsonDocument.Parse(parent);
        using var sdoc=JsonDocument.Parse(checkpoint);
        var a=adoc.RootElement;
        var cp=sdoc.RootElement;
        Checkpoint(a);
        Checkpoint(cp);
        State=Hash(checkpoint);
        Step=cp.GetProperty("step").GetInt32();
        Seed=cp.GetProperty("seed").GetInt32();
        Start=Cursor=cp.GetProperty("cursor").GetInt64();
        var m=cp.GetProperty("model");
        Check(Start>=0 && Start<long.MaxValue && Step==p.GetProperty("step").GetInt32() &&
            Start==p.GetProperty("cursor").GetInt64() && Seed==p.GetProperty("seed").GetInt32() &&
            Text(cp,"previous")==Text(p,"previous") && Text(m,"parent")==Text(p,"parent") &&
            Text(cp,"policy")==Text(p,"model") && ObjectBytes(m).SequenceEqual(policy),"checkpoint binding");
        Check(State==Trust116.Anchor || (Text(cp,"previous")==Trust116.Anchor && Text(m,"parent")==Text(a,"policy") &&
            Step==a.GetProperty("step").GetInt32()+1 && Start>a.GetProperty("cursor").GetInt64()),"checkpoint lineage");
#if !OFFLINE116
        Check(Text(p,"source")=="native-reviewed" && Text(p,"model")!=Trust116.Synthetic && State!=Trust116.Anchor &&
              !game.StartsWith("fixture-",StringComparison.Ordinal),"native only");
#endif
        decisions=new DecisionPort(new Residual(policy,Text(p,"model")),original,game);
    }
    public DecisionPort.Receipt Choose(string wire,string seat,int seq,int tick,int origin,int[] legal,bool[] mask=null) {
        Check(Cursor<long.MaxValue,"counter limit");
        var r=decisions.Choose(wire,seat,seq,tick,origin,legal,mask??Enumerable.Repeat(true,legal.Length).ToArray(),Cursor);
        Check(r.counter==Cursor,"draw cursor");
        Cursor++;
        return r;
    }
}
