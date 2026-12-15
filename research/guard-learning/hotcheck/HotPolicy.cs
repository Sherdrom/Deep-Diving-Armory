using System;
using System.IO;
using System.Text;
using System.Text.Json;
using System.Linq;

// One immutable snapshot per match. No optimizer or inherited recurrent state lives in the engine.
sealed class HotPolicy {
    readonly Residual scorer;
    readonly long start;
    readonly int slot;
    internal readonly string Packet;
    internal HotPolicy(string game,int index) {
        var dir=Environment.GetEnvironmentVariable("N8_RESEARCH_OUTPUT");
        var path=Path.Combine(dir,"..","packet"+index+".json");
        if(index==0) {
            // The parent observes both ready events before atomically delivering packet 0.
            // The original native cold watchdog also covers this wait and map loading.
            var watch=System.Diagnostics.Stopwatch.StartNew();
            while(!File.Exists(path)) {
                Resident.Check(watch.Elapsed.TotalSeconds<177,"pair start deadline");
                System.Threading.Thread.Sleep(10);
            }
        }
        var raw=File.ReadAllBytes(path);
        Packet=Resident.Hash(raw);
        using var doc=JsonDocument.Parse(raw);
        var p=doc.RootElement;
        start=p.GetProperty("start").GetInt64();
        slot=p.GetProperty("slot").GetInt32();
        Resident.Check(p.GetProperty("game").GetString()==game && slot>=0 && slot<2 &&
            p.GetProperty("index").GetInt32()==index && start>=0,"wrong weight assignment");
        scorer=new Residual(Encoding.UTF8.GetBytes(p.GetProperty("weights").GetString()),
                            p.GetProperty("model").GetString());
    }
    internal int Choose(JsonElement wire, int ordinal, object ticket, Action<string,object> emit) {
        var rows=wire.GetProperty("packet").GetProperty("rows").EnumerateArray()
            .Select(r=>r.GetProperty("values").EnumerateArray().Select(v=>v.GetDouble()).ToArray()).ToArray();
        var mask=Enumerable.Repeat(true,rows.Length).ToArray();
        long counter=checked(start+ordinal*2L+slot);
        double draw=Residual.Draw("sample",counter);
        var e=scorer.Evaluate(rows,mask,draw);
        emit("proposal",new {ticket,mask,sample=new {counter,draw,e.scores,e.probabilities,e.index}});
        return e.index;
    }
}
