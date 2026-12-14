using System;
using System.Text;
using System.Text.Json;

// Stateless apart from the immutable head and an audit count. No path, reward,
// sibling data or target IDs on this wire. One response per reserved request.
static class Striped
{
    static void Main()
    {
        using var boot = JsonDocument.Parse(Console.ReadLine());
        var b = boot.RootElement;
        Residual.Fields(b, "digest", "model", "scope");
        Residual.Check(b.GetProperty("scope").GetString()=="synthetic-only/126", "domain");
        var bytes = Encoding.UTF8.GetBytes(b.GetProperty("model").GetRawText()+"\n");
        var head = new Residual(bytes, b.GetProperty("digest").GetString());
        int count = 0;
        Console.WriteLine(JsonSerializer.Serialize(new {policy=head.Digest, pid=Environment.ProcessId}));
        string line;
        while ((line=Console.ReadLine())!=null)
        {
            using var doc = JsonDocument.Parse(line);
            var x = doc.RootElement;
            Residual.Fields(x,"start","slot","k","rows","mask");
            long start=x.GetProperty("start").GetInt64(), k=x.GetProperty("k").GetInt64();
            int slot=x.GetProperty("slot").GetInt32();
            Residual.Check(start>=0 && k>=0 && slot is 0 or 1, "stripe");
            long limit=checked(start+2*(k+1)), counter=limit-2+slot;
            double draw=Residual.Draw("sample",counter);
            var evaluation=head.Evaluate(x.GetProperty("rows").Deserialize<double[][]>(),
                                         x.GetProperty("mask").Deserialize<bool[]>(),draw);
            Console.WriteLine(JsonSerializer.Serialize(new {counter,draw,evaluation,number=++count}));
        }
    }
}
