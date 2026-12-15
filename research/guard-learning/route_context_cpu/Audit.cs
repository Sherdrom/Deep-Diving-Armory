#nullable enable
using System;
using System.Linq;
using System.Text;
using System.Text.Json;
using static Residual;

static class Audit
{
    static int negatives;
    static void Reject(Action action, string reason)
    {
        try { action(); }
        catch (FormatException e) when (e.Message == reason) { negatives++; return; }
        throw new Exception("accepted invalid " + reason);
    }

    static void Faults(RouteContextCpu blank, RouteContextCpu updated)
    {
        var row = new[] {0d,0,0,1,0,.4};
        var x = new[] {row};
        var ok = new[] {true};
        var z = new[] {.35};
        foreach (var m in new[] {blank, updated})
        {
            Reject(() => m.Evaluate(x,ok,Array.Empty<double>(),0), "reach column");
            foreach (double bad in new[] {0, -.1, 1.01, double.NaN, double.PositiveInfinity})
                Reject(() => m.Evaluate(x,ok,new[]{bad},0), "reach column");
            Reject(() => m.Evaluate(x,new[]{false},z,0), "mask");
            Reject(() => m.Evaluate(x,Array.Empty<bool>(),null,0), "mask");
            Reject(() => m.Evaluate(Enumerable.Repeat(row,65).ToArray(),
                Enumerable.Repeat(true,65).ToArray(),null,0), "input");
            Reject(() => m.Evaluate(new[]{row[..5]},ok,z,0), "descriptor");
            foreach (double bad in new[] {-1,1,double.NaN})
                Reject(() => m.Evaluate(x,ok,z,bad), "draw");
            foreach (var (j,bad) in new[]{(3,.7),(5,.5),(0,double.NaN)})
            {
                double[] invalid = (double[])row.Clone();
                invalid[j] = bad;
                Reject(() => m.Evaluate(new[]{row,invalid},new[]{true,false},null,0), "descriptor");
            }
        }
    }

    static void Same(Evaluation a, Evaluation b)
    {
        Check(a.scores.SequenceEqual(b.scores) && a.probabilities.SequenceEqual(b.probabilities) &&
              a.greedy == b.greedy && a.index == b.index && a.probability == b.probability, "migration");
    }

    static byte[] Bytes(JsonElement x) => Encoding.UTF8.GetBytes(x.GetRawText()+"\n");
    static T Get<T>(JsonElement obj, string field) => obj.GetProperty(field).Deserialize<T>()!;

    static void Main()
    {
        using var header = JsonDocument.Parse(Console.ReadLine()!);
        var h = header.RootElement;
        var anchor = Get<string>(h,"anchor");
        var model = Get<string>(h,"model");
        var pins = Get<string[]>(h,"pins");
        var snapshots = h.GetProperty("branches").EnumerateArray().ToArray();
        var cpu = snapshots.Select((v,i) => new RouteContextCpu(Bytes(v),pins[i],anchor,model)).ToArray();
        var old = new Residual(Bytes(snapshots[0].GetProperty("base").GetProperty("model")), model);
        var raw = Bytes(snapshots[0]);
        Reject(() => new RouteContextCpu(raw,pins[1],anchor,model), "branch digest");
        Reject(() => new RouteContextCpu(raw,pins[0],model,model), "checkpoint digest");
        Reject(() => new RouteContextCpu(raw,pins[0],anchor,anchor), "model binding");
        foreach (var bad in h.GetProperty("negative").EnumerateArray())
        {
            var data = Bytes(bad.GetProperty("value"));
            // Re-pin only inside this negative fixture to reach the nested checks.
            Reject(() => new RouteContextCpu(data,Hash(data),anchor,model), Get<string>(bad,"reason"));
        }
        Faults(cpu[0],cpu[2]);
        Console.WriteLine(JsonSerializer.Serialize(new {negatives}));

        RouteContextPort? port = null;
        int[]? ids = null;
        int[][]? links = null;
        string? line;
        int order = 0;
        while ((line = Console.ReadLine()) != null)
        {
            using var doc = JsonDocument.Parse(line);
            var r = doc.RootElement;
            if (r.TryGetProperty("ids", out _))
            {
                ids = Get<int[]>(r,"ids");
                links = Get<int[][]>(r,"links");
                port = new RouteContextPort(Get<string>(r,"game"),ids,links);
                continue;
            }
            var rows = Get<double[][]>(r,"rows");
            var mask = Get<bool[]>(r,"mask");
            var draw = Get<double?>(r,"draw");
            var reach = r.TryGetProperty("reach",out var col) ? col.Deserialize<double[]>() :
                port!.Read(Get<string>(r,"game"),ids,links,Get<int>(r,"origin"),
                           Get<int[]>(r,"legal"),Get<int[]>(r,"rowIds"),rows);
            var baseline = old.Evaluate(rows,mask,draw);
            Same(baseline,cpu[0].Evaluate(rows,mask,reach,draw));
            Same(baseline,cpu[1].Evaluate(rows,mask,reach,draw));
            Same(baseline,cpu[2].Evaluate(rows,mask,null,draw));
            Same(baseline,cpu[3].Evaluate(rows,mask,null,draw));
            var expanded = cpu[2].Evaluate(rows,mask,reach,draw);
            Same(expanded,cpu[3].Evaluate(rows,mask,reach,draw));
            Console.WriteLine(JsonSerializer.Serialize(new {order=order++,reach,baseline,expanded}));
        }
    }
}
