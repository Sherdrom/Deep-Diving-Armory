using System;
using System.IO;
using System.Linq;
using System.Text;
using System.Text.Json;
using static Residual;

// Pure policy host only. Trust118 is stamped once per reviewed distribution.
sealed class Session118
{
    readonly DecisionPort decisions;
    public long Cursor {get; private set;}
    public readonly long Start;
    public readonly string State, Plan;
    public readonly int Step, Seed;
    static string S(JsonElement x,string key)=>x.GetProperty(key).GetString();
    static long N(JsonElement x,string key)=>x.GetProperty(key).GetInt64();
    static string H(string raw)=>Hash(Encoding.UTF8.GetBytes(raw+"\n"));
    static string D(JsonElement x)=>H(x.GetRawText());
    static string Child(JsonElement x,string k)=>D(x.GetProperty(k));
    static void Checkpoint(JsonElement x) {
        Fields(x,"schema","optimizer","seed","cursor","previous","model","policy","step","velocity");
        var m=x.GetProperty("model");
        _=new Residual(Encoding.UTF8.GetBytes(m.GetRawText()+"\n"),S(x,"policy"));
        var opt=x.GetProperty("optimizer");
        Fields(opt,"name","outputOnly","rate","momentum");
        Check(S(x,"schema")=="six-checkpoint/1" && N(x,"seed")==110 &&
            N(x,"step")==N(m,"step") && S(opt,"name")=="momentum-ascent/1" &&
            N(opt,"outputOnly")==2 && opt.GetProperty("rate").GetDouble()==.24 &&
            opt.GetProperty("momentum").GetDouble()==.5,"checkpoint format");
        var v=x.GetProperty("velocity");
        Check(v.GetArrayLength()==64 && v.EnumerateArray().All(y=>double.IsFinite(y.GetDouble())),"velocity");
    }

    static JsonElement Walk(JsonElement chain,JsonElement authority,byte[] parent) {
        Fields(chain,"schema","root","links");
        var prev=chain.GetProperty("root");
        Check(S(chain,"schema")=="six-lineage/1" && D(prev)==Trust118.Root &&
              S(authority,"root")==Trust118.Root && S(authority,"schema")=="lineage-release/1" &&
              authority.GetProperty("native").GetArrayLength()==0,"release");
        Checkpoint(prev);
        var used=new System.Collections.Generic.HashSet<string>();
        bool test=false;
        int n=0;
        var links=chain.GetProperty("links");
        foreach(var link in links.EnumerateArray()) {
            Fields(link,"source","update","model","state");
            var cp=link.GetProperty("state");
            var m=link.GetProperty("model");
            var s=link.GetProperty("source");
            var u=link.GetProperty("update");
            Checkpoint(cp);
            string kind=S(s,"kind");
            Check((kind=="native" || kind=="fixture") && (!test || kind=="fixture") &&
                  S(s,"episode").StartsWith("fixture-",StringComparison.Ordinal)==(kind=="fixture") &&
                  used.Add(S(s,"episode")) && used.Add(S(s,"receipt")) && used.Add(S(u,"receipt")),"provenance");
            test|=kind=="fixture";
            Check(D(m)==Child(cp,"model") && S(cp,"policy")==D(m) && S(m,"parent")==S(prev,"policy") &&
                  S(cp,"previous")==D(prev) && N(cp,"step")==N(prev,"step")+1 &&
                  Child(cp,"optimizer")==Child(prev,"optimizer"),"ancestry");
            Check(S(s,"job")==Trust118.Job && S(s,"state")==D(prev) && S(s,"policy")==S(prev,"policy") &&
                  N(s,"start")==N(prev,"cursor") && N(s,"draws")>0 &&
                  checked(N(s,"start")+N(s,"draws"))==N(cp,"cursor") && N(cp,"cursor")<long.MaxValue,"clock");
            Check(S(u,"kind")==kind && S(u,"source")==D(s) && S(u,"previous")==D(prev) &&
                  S(u,"parent")==S(prev,"policy") && S(u,"oldVelocity")==Child(prev,"velocity") &&
                  S(u,"state")==D(cp) && S(u,"policy")==D(m) && S(u,"velocity")==Child(cp,"velocity") &&
                  S(u,"optimizer")==Child(cp,"optimizer") && N(u,"step")==N(cp,"step") &&
                  N(u,"seed")==N(cp,"seed") && N(u,"start")==N(prev,"cursor") && N(u,"next")==N(cp,"cursor"),
                  "update binding");
            string edge=H("["+s.GetRawText()+","+u.GetRawText()+"]");
            Check(authority.GetProperty("edges").TryGetProperty(edge,out var approved) &&
                  approved.GetString()==kind,"unreviewed edge");
            Check(n!=0 || (!test && D(cp)==Trust118.Known),"first child");
            if(++n==links.GetArrayLength()) Check(Hash(parent)==D(prev),"wrong immediate parent");
            prev=cp;
        }
        Check(test,"fixture ancestry required");
        return prev;
    }

    public Session118(byte[] policy,byte[] checkpoint,byte[] original,string game,byte[] plan,byte[] parent,byte[] jobs) {
        var trust=File.ReadAllBytes("authority.json");
        Check(Hash(trust)==Trust118.Authority,"distribution");
        using var anchor=JsonDocument.Parse(trust);
        using var tree=JsonDocument.Parse(File.ReadAllBytes("lineage.json"));
        var authority=anchor.RootElement;
        var cp=Walk(tree.RootElement,authority,parent);
        Plan=Hash(plan);
        using var doc=JsonDocument.Parse(plan);
        var p=doc.RootElement;
        using var j=JsonDocument.Parse(jobs);
        Check(authority.GetProperty("fixture").EnumerateArray().Any(x=>x.GetString()==Plan) &&
              S(p,"schema")=="probe-plan/118" && S(p,"scope")=="fixture" && S(p,"source")=="fixture-handwritten" &&
              S(p,"job")==Hash(jobs) && S(p,"episode")==game && game.StartsWith("fixture-",StringComparison.Ordinal) &&
              S(j.RootElement.EnumerateArray().Single(),"episode")==game,"fixture grant");
        State=Hash(checkpoint);
        Step=cp.GetProperty("step").GetInt32();
        Seed=cp.GetProperty("seed").GetInt32();
        Start=Cursor=N(cp,"cursor");
        Check(S(p,"lineage")==D(tree.RootElement) && N(p,"depth")==tree.RootElement.GetProperty("links").GetArrayLength() &&
              State==D(cp) && State==S(p,"state") && Hash(policy)==S(cp,"policy") && Hash(policy)==S(p,"model") &&
              S(p,"previous")==Hash(parent) && S(p,"parent")==S(cp.GetProperty("model"),"parent") &&
              N(p,"step")==Step && N(p,"cursor")==Start && N(p,"seed")==Seed,"plan binding");
        decisions=new DecisionPort(new Residual(policy,S(p,"model")),original,game);
    }

    public DecisionPort.Receipt Choose(string wire,string seat,int seq,int tick,int origin,int[] legal) {
        Check(Cursor<long.MaxValue,"counter");
        var r=decisions.Choose(wire,seat,seq,tick,origin,legal,Enumerable.Repeat(true,legal.Length).ToArray(),Cursor);
        Check(r.counter==Cursor,"draw cursor");
        Cursor++;
        return r;
    }
}
