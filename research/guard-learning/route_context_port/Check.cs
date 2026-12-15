#nullable enable
using System;
using System.Linq;
using System.Text.Json;

static class Check
{
    static int passed, refused;
    static void Expect(bool ok, string label)
    {
        if (!ok) throw new Exception(label);
        passed++;
    }
    static void Reject(Action action, string reason)
    {
        try { action(); }
        catch (FormatException e) when (e.Message == reason) { refused++; return; }
        throw new Exception("accepted " + reason);
    }
    static double[] Row(int d, int degree) => new[] {0d,1d,0d,1d/d,1d,Math.Min(5,degree)/5d};
    static int[][] Line(int n) => Enumerable.Range(0,n)
        .Select(i => new[]{i-1,i+1}.Where(j => j>=0 && j<n).ToArray()).ToArray();

    static void Fixtures()
    {
        int[] ids = Enumerable.Range(1,9).ToArray(), legal = ids[1..7];
        var graph = Line(9);
        var x = Enumerable.Range(1,6).Select(d => Row(d,2)).ToArray();
        var a = new RouteContextPort("A",ids,graph);
        var v = a.Read("A",ids,graph,1,legal,legal,x)!;
        Expect(v.Length == 6 && v[0] == (60+147)/480d && v[1] == (90+147)/480d, "six-hop boundary");
        var other = Line(8).Append(Array.Empty<int>()).ToArray();
        var b = new RouteContextPort("B",ids,other);
        var w = b.Read("B",ids,other,1,legal,legal,x)!;
        Expect(w[0] == v[0] && w[1] == (90+137)/480d, "same rooms, same inputs, different graph");
        Expect(b.Read("B",ids,other,9,new int[0],new int[0],new double[0][])!.Length==0, "isolated");
        Reject(()=>a.Read("B",ids,graph,1,legal,legal,x), "game or origin");
        Reject(()=>a.Read("A",ids,other,1,legal,legal,x), "graph changed");
        Reject(()=>b.Read("B",ids,graph,1,legal,legal,x), "graph changed");
        Reject(()=>a.Read("A",Enumerable.Reverse(ids).ToArray(),graph,1,legal,legal,x), "graph binding");
        Reject(()=>a.Read("A",null,null,1,legal,legal,x), "graph binding");
        Reject(()=>a.Read("A",ids,graph,10,legal,legal,x), "unknown origin");
        Reject(()=>a.Read("A",ids,graph,1,legal[..5],legal[..5],x[..5]), "legal coverage");
        Reject(()=>a.Read("A",ids,graph,1,legal,Enumerable.Reverse(legal).ToArray(),x), "descriptor order");
        var rev = Enumerable.Reverse(legal).ToArray();
        Reject(()=>a.Read("A",ids,graph,1,rev,rev,x), "descriptor order");
        Reject(()=>a.Read("A",ids,graph,1,legal,legal,Enumerable.Reverse(x).ToArray()), "graph facts");
        Reject(()=>a.Read("A",ids,graph,1,legal,legal,x[..5]), "candidate count");
        x[0][5] = .2;
        Reject(()=>a.Read("A",ids,graph,1,legal,legal,x), "graph facts");
        x[0] = Row(1,2);
        var legacy = new RouteContextPort("A",null,null);
        Expect(legacy.Read("A",null,null,1,legal,legal,x)==null, "absent");
        Reject(()=>legacy.Read("A",ids,graph,1,legal,legal,x), "graph binding");
        x[2][0] = double.NaN;
        Reject(()=>legacy.Read("A",null,null,1,legal,legal,x), "descriptor range");
        x[2] = Row(3,2);
        graph[8] = Array.Empty<int>();
        Reject(()=>a.Read("A",ids,graph,1,legal,legal,x), "graph changed");
        Reject(()=>new RouteContextPort("A",ids,graph), "one-way edge");
        Reject(()=>new RouteContextPort("A",ids,null), "graph shape");
        Reject(()=>new RouteContextPort("A",null,graph), "graph shape");
        Reject(()=>new RouteContextPort("A",new int[0],new int[0][]), "graph shape");
        Reject(()=>new RouteContextPort("A",new[]{1,1},Line(2)), "room order");
        foreach (var bad in new[]{new[]{0},new[]{2},new[]{1,1},new[]{-1}})
            Reject(()=>new RouteContextPort("A",new[]{1,2},new[]{bad,new[]{0}}), "edge order or index");
        var pair = new[]{1,2};
        Expect(new RouteContextPort("C",pair,Line(2)).Read("C",pair,Line(2),2,
               new[]{1},new[]{1},new[]{Row(1,1)})!.Single()==1, "forced");
        foreach (int n in new[]{65,66})
        {
            var rooms = Enumerable.Range(1,n).ToArray();
            var star = rooms.Select(i => i==1 ? Enumerable.Range(1,n-1).ToArray() : new[]{0}).ToArray();
            var port = new RouteContextPort("D",rooms,star);
            var rows = rooms[..^1].Select(i => i==1 ? Row(1,n-1) : Row(2,1)).ToArray();
            double[] Read() => port.Read("D",rooms,star,n,rooms[..^1],rooms[..^1],rows)!;
            if (n==66) Reject(()=>Read(), "candidate count");
            else Expect(Read().SequenceEqual(new[]{1d}.Concat(Enumerable.Repeat(1950/3840d,63))), "degree cap");
        }
    }

    // NDJSON harness: the archived tick-zero snapshot substitutes for a live graph ONLY here.
    public static void Main()
    {
        Fixtures();
        Console.WriteLine(JsonSerializer.Serialize(new {passed, refused}));
        RouteContextPort? port = null;
        int[]? ids = null;
        int[][]? links = null;
        int order = 0;
        string? line;
        while ((line=Console.ReadLine()) != null)
        {
            using var doc = JsonDocument.Parse(line);
            var r = doc.RootElement;
            var game = r.GetProperty("game").GetString()!;
            if (r.TryGetProperty("ids",out var rooms))
            {
                ids = rooms.Deserialize<int[]>()!;
                links = r.GetProperty("links").Deserialize<int[][]>()!;
                port = new RouteContextPort(game,ids,links);
                continue;
            }
            var col = port!.Read(game,ids,links,r.GetProperty("origin").GetInt32(),
                r.GetProperty("legal").Deserialize<int[]>()!,r.GetProperty("rowIds").Deserialize<int[]>()!,
                r.GetProperty("rows").Deserialize<double[][]>()!)!;
            Console.WriteLine(JsonSerializer.Serialize(new {game, order=order++, bits=col.Select(BitConverter.DoubleToInt64Bits)}));
        }
    }
}
