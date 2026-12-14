// Compiled into Flow116 only. A separate session checks the masked port and replay rejection.
using System;
using System.IO;
using System.Linq;
using System.Text.Json;
using System.Collections.Generic;

static class Checks116 {
    public static void Run(JsonElement job,JsonElement script) {
        if (Environment.GetEnvironmentVariable("CHECK116")!="1") return;
        var rejected=new Dictionary<string,string>();
        void Reject(string name,Action fn) {
            try { fn(); }
            catch (FormatException ex) { rejected.Add(name,ex.Message); return; }
            throw new Exception("accepted "+name);
        }
        var model=File.ReadAllBytes("policy.json");
        var state=File.ReadAllBytes("state.json");
        var original=File.ReadAllBytes("original.json");
        var plan=File.ReadAllBytes("plan.json");
        var parent=File.ReadAllBytes("parent.json");
        var jobs=File.ReadAllBytes("jobs.json");
        string game=job.GetProperty("episode").GetString();
        Session116 Open(byte[] m,byte[] cp,byte[] p,byte[] a,string id)=>new(m,cp,original,id,p,a,jobs);
        Reject("model",()=>Open(original,state,plan,parent,game));
        Reject("checkpoint",()=>Open(model,parent,plan,parent,game));
        Reject("parent",()=>Open(model,state,plan,state,game));
        Reject("plan",()=>Open(model,state,jobs,parent,game));
        Reject("episode",()=>Open(model,state,plan,parent,game+"-foreign"));
        var d=script.GetProperty("frames").EnumerateArray().First(x=>x.GetProperty("kind").GetString()=="request" &&
            x.GetProperty("data").GetProperty("context").GetProperty("seat").GetString()=="h1").GetProperty("data");
        var c=d.GetProperty("context");
        var legal=c.GetProperty("legal").Deserialize<int[]>();
        var wire=d.GetRawText();
        var session=Open(model,state,plan,parent,game);
        DecisionPort.Receipt Act(Session116 s,bool[] mask)=>s.Choose(wire,"h1",1,c.GetProperty("frame").GetInt32(),71,legal,mask);
        bool[] enabled={false,true,false};
        var first=Act(session,enabled);
        Reject("old request",()=>Act(session,enabled));
        Reject("mask",()=>Act(Open(model,state,plan,parent,game),new bool[3]));
        var legacy=new Port(new Policy(original),game);
        var (ticket,index)=legacy.Ask(wire,"h1",1,c.GetProperty("frame").GetInt32(),71,legal);
        legacy.Consume(ticket,index,ticket.frame);
        Reject("spent ticket",()=>legacy.Consume(ticket,index,ticket.frame));
        File.WriteAllBytes("checks.json",JsonSerializer.SerializeToUtf8Bytes(new {first,rejected,cursor=session.Cursor}));
    }
}
