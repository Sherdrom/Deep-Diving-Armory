#nullable enable
using System;
using System.Collections.Generic;
using System.Linq;
using System.Security.Cryptography;
using System.Text.Json;
using System.Text.RegularExpressions;

namespace DDA.Research.Intent;

internal static class Wire
{
    internal static void Require(bool ok, string error)
    {
        if (!ok) throw new FormatException("patrol intent: " + error);
    }

    internal static void Fields(JsonElement item, params string[] fields)
    {
        var remaining = new HashSet<string>(fields, StringComparer.Ordinal);
        foreach (var field in item.EnumerateObject())
            Require(remaining.Remove(field.Name), "unexpected or duplicate field");
        Require(remaining.Count == 0, "missing field");
    }

    internal static double[] Vector(JsonElement item, int size)
    {
        Require(item.GetArrayLength() == size, "vector size");
        var values = new double[size];
        for (int i = 0; i < size; i++)
        {
            values[i] = item[i].GetDouble();
            Require(double.IsFinite(values[i]), "nonfinite input");
        }
        return values;
    }
}

// Immutable parameters shared by seats. Only feature values and the previous hidden vector reach Forward.
internal sealed class IntentModel
{
    internal const string Route = "a4f838220c3c1df13d6622e856d9784f4bf8fd16bc4ab4cb4f4093c25294e91e";
    internal const int Width = 16;
    readonly double[][] encoder, update, reset, proposal;
    readonly Dictionary<string,double[]> heads = new(StringComparer.Ordinal);

    static double[][] Matrix(JsonElement m, int rows, int cols)
    {
        Wire.Require(m.GetArrayLength() == rows, "matrix rows");
        return m.EnumerateArray().Select(row => Wire.Vector(row, cols)).ToArray();
    }

    static void Sorted(JsonElement obj)
    {
        string? previous = null;
        foreach (var field in obj.EnumerateObject())
        {
            Wire.Require(!string.IsNullOrWhiteSpace(field.Name) &&
                string.CompareOrdinal(previous, field.Name) < 0, "model key order");
            previous = field.Name;
        }
    }

    internal IntentModel(byte[] bytes, string sha)
    {
        var data = (byte[])bytes.Clone();
        Wire.Require(Convert.ToHexString(SHA256.HashData(data)).ToLowerInvariant() == sha, "model SHA");
        Wire.Require(data.Length > 1 && data[^1] == 10, "model LF");
        bool quoted = false, escaped = false;
        for (int i = 0; i < data.Length - 1; i++)
        {
            byte b = data[i];
            if (escaped) { escaped = false; continue; }
            if (b == 34) quoted = !quoted;
            else if (quoted && b == 92) escaped = true;
            else Wire.Require(quoted || b > 32, "compact model");
        }
        using var doc = JsonDocument.Parse(data);
        var root = doc.RootElement;
        Wire.Fields(root, "schema","features","route","width","weights","heads");
        Sorted(root);
        Wire.Require(root.GetProperty("schema").GetString() == "patrol-intent/1" &&
                     root.GetProperty("features").GetString() == "enter-prefix/1" &&
                     root.GetProperty("route").GetString() == Route &&
                     root.GetProperty("width").GetInt32() == Width, "model identity");
        var w = root.GetProperty("weights");
        Wire.Fields(w, "encoder","update","reset","proposal");
        Sorted(w);
        encoder = Matrix(w.GetProperty("encoder"), Width, Width+1);
        update = Matrix(w.GetProperty("update"), Width, 2*Width+1);
        reset = Matrix(w.GetProperty("reset"), Width, 2*Width+1);
        proposal = Matrix(w.GetProperty("proposal"), Width, 2*Width+1);
        var h = root.GetProperty("heads");
        Sorted(h);
        foreach (var pair in h.EnumerateObject())
        {
            Wire.Require(heads.Count < 32 && Regex.IsMatch(pair.Name, @"\A[a-z][a-z0-9_]{0,30}\z") &&
                         !w.TryGetProperty(pair.Name,out _), "head name or count");
            heads.Add(pair.Name, Matrix(pair.Value, 1, Width+1)[0]);
        }
        Wire.Require(heads.Count >= 1, "empty heads");
    }

    static double Affine(double[] row, double[] a, double[]? b = null)
    {
        double sum = 0;
        for (int i = 0; i < Width; i++) sum += a[i]*row[i];
        if (b != null)
            for (int i = 0; i < Width; i++) sum += b[i]*row[Width+i];
        sum += row[^1];
        Wire.Require(double.IsFinite(sum), "nonfinite score");
        return sum;
    }

    internal static double Sigmoid(double v)
    {
        if (v >= 0) return 1 / (1 + Math.Exp(-v));
        double t = Math.Exp(v);
        return t / (1+t);
    }

    internal (double[] hidden, Dictionary<string,double> logits) Forward(double[] x, double[] previous)
    {
        Wire.Require(x.Length == Width && previous.Length == Width, "input dimensions");
        var e = new double[Width];
        var gated = new double[Width];
        var h = new double[Width];
        for (int i = 0; i < Width; i++) e[i] = Math.Tanh(Affine(encoder[i],x));
        for (int i = 0; i < Width; i++)
            gated[i] = Sigmoid(Affine(reset[i],e,previous))*previous[i];
        for (int i = 0; i < Width; i++)
        {
            double z = Sigmoid(Affine(update[i],e,previous));
            double u = Math.Tanh(Affine(proposal[i],e,gated));
            h[i] = (1-z)*previous[i] + z*u;
        }
        var logits = new Dictionary<string,double>(StringComparer.Ordinal);
        foreach (var head in heads) logits.Add(head.Key, Affine(head.Value,h));
        return (h,logits);
    }
}

internal readonly record struct Turn(string Game, string Seat, int Frame, int Call, int Origin);
internal sealed record Prediction(string game, string seat, int frame, int call, double[] x,
                                  double[] h, Dictionary<string,double> logits)
{
    public double Probability(string head) => IntentModel.Sigmoid(logits[head]);
}

internal sealed partial class IntentMemory
{
    sealed class State
    {
        public int Call, Frame, Origin, Since, Cached, Count;
        public int? Goal, RankedAt;
        public double[] Hidden = new double[IntentModel.Width];
        public double[]? Selected;
        public bool Dead;
        public (Turn Turn, double[] Hidden, double? Renew)? Pending;
    }

    readonly IntentModel model;
    readonly State[] seats = {new(),new()};
    internal string Game { get; }
    bool closed;

    internal IntentMemory(IntentModel model, string game)
    {
        Wire.Require(!string.IsNullOrWhiteSpace(game), "game");
        Game = game;
        this.model = model;
    }

    State Get(string game, string seat)
    {
        Wire.Require(!closed && game == Game && (seat == "h0" || seat == "h1"), "session");
        return seats[seat == "h0" ? 0 : 1];
    }

    static double Age(int now, int since) => Math.Min(now-since,360)/360d;

    internal Prediction Enter(Turn turn)
    {
        var p = Get(turn.Game,turn.Seat);
        Wire.Require(!p.Dead && !p.Pending.HasValue && turn.Frame >= p.Frame &&
                     turn.Call == checked(p.Call+1) && turn.Origin >= 0, "enter order or life");
        var x = new double[IntentModel.Width];
        if (p.Call > 0)
        {
            bool moved = p.Origin != turn.Origin;
            x[0] = 1;
            x[1] = moved ? 1 : 0;
            x[2] = p.Goal.HasValue ? 1 : 0;
            x[3] = p.Goal == turn.Origin ? 1 : 0;
            x[4] = Age(turn.Frame,p.Frame);
            x[5] = moved ? 0 : Age(turn.Frame,p.Since);
            x[6] = p.RankedAt is int r ? Age(turn.Frame,r) : 0;
            x[7] = p.Cached/32d;
            x[8] = p.Selected == null ? 0 : 1;
            x[9] = p.Count/64d;
            p.Selected?.CopyTo(x,10);
        }
        var (h,logits) = model.Forward(x,p.Hidden);
        p.Pending = (turn,(double[])h.Clone(),logits.TryGetValue("renew",out double score) ? score : null);
        return new(turn.Game,turn.Seat,turn.Frame,turn.Call,x,h,logits);
    }

    internal void Complete(Turn turn, bool ranked, int? goal, int options, double[]? selected)
    {
        var p = Get(turn.Game,turn.Seat);
        if (p.Dead || p.Pending is not { } next || next.Turn != turn)
            throw new InvalidOperationException("patrol intent: unpaired return");
        Wire.Require((uint)options <= 64, "option count");
        if (!ranked)
            Wire.Require(options == 0 && selected == null && (goal == null || goal == p.Goal), "cache goal");
        else if (options == 0)
            Wire.Require((goal is null or 0) && selected == null, "empty ranking");
        else
            Wire.Require(goal > 0 && selected is {Length: 6} &&
                         selected.All(v => v >= 0 && v <= 1), "selected row or goal");
        if (p.Call == 0 || p.Origin != turn.Origin) p.Since = turn.Frame;
        p.Call = turn.Call;
        p.Frame = turn.Frame;
        p.Origin = turn.Origin;
        p.Goal = goal;
        if (ranked)
        {
            p.RankedAt = turn.Frame;
            p.Count = options;
            p.Selected = (double[]?)selected?.Clone();
            p.Cached = 0;
        }
        else p.Cached = Math.Min(32,p.Cached+1);
        p.Hidden = next.Hidden;
        p.Pending = null;
    }

    internal void Death(string game, string seat, int frame)
    {
        var p = Get(game,seat);
        Wire.Require(frame >= p.Frame && !p.Pending.HasValue && !p.Dead, "death order");
        p.Dead = true;
    }

    internal void Close()
    {
        Wire.Require(!closed && seats.All(s => !s.Pending.HasValue), "unfinished session");
        closed = true;
        Array.Clear(seats);
    }
}

// Appended to the isolated Intent unit. Pure BCL inference, no access to an actor or global clock.
internal sealed class GraphModel
{
    internal const int Width = 64;
    private const string Extra = "vitality vitalityKnown oxygen oxygenKnown legalCount anyFreshClaim ammoRatio isSniper isHeavy isGrenadier isMedic isAssault waterSafe";
    private const string Nodes = "ownAge ownKnown peerAge peerKnown claimAge claimKnown inverseHops degree here goal clue width height distance water fire breach combatHeat";
    private const string Scene = "ongoing timeLeft elapsed gap progressKnown progress pathKnown blocked final interval clueKnown clueAge duration confirmed covered issued";

    private sealed class Layer
    {
        private readonly double[][] weights;
        internal Layer(JsonElement layers, string name, int inputs, int outputs)
        {
            var matrix = layers.GetProperty(name);
            Wire.Require(matrix.GetArrayLength()==outputs, "graph layer "+name);
            weights = matrix.EnumerateArray().Select(row=>Wire.Vector(row,inputs+1)).ToArray();
            Wire.Require(weights.All(row=>row.All(x=>Math.Abs(x)<=32)), "graph parameters");
        }

        internal double[] Run(double[] x, bool linear=false, bool sigmoid=false)
        {
            Wire.Require(x.Length+1==weights[0].Length,"graph width");
            var y = new double[weights.Length];
            for (int i=0;i<weights.Length;i++)
            {
                var row = weights[i];
                double s = row[^1];
                for (int k=0;k<x.Length;k++) s += row[k]*x[k];
                y[i] = linear ? s : sigmoid ? 1/(1+Math.Exp(-s)) : Math.Tanh(s);
            }
            return y;
        }
    }

    private readonly Layer encoder1,encoder2,graphContext,neighbor1,neighbor2,update,reset,proposal,
                           fusion,actor,score,critic,value;
    internal GraphModel(byte[] bytes,string pin)
    {
        Wire.Require(bytes.Length is >0 and <=4194304 && bytes[^1]==10 &&
            Convert.ToHexString(SHA256.HashData(bytes)).ToLowerInvariant()==pin,"graph SHA");
        using var doc = JsonDocument.Parse(bytes);
        var root = doc.RootElement;
        Wire.Fields(root,"schema","nodes","scene","origin","extra","layers");
        Wire.Require(root.GetProperty("schema").GetString()=="patrol-graph/4" &&
            root.GetProperty("origin").GetString()=="synthetic-navigation/4" &&
            root.GetProperty("nodes").EnumerateArray().Select(x=>x.GetString()).SequenceEqual(Nodes.Split(' ')) &&
            root.GetProperty("scene").EnumerateArray().Select(x=>x.GetString()).SequenceEqual(Scene.Split(' ')) &&
            root.GetProperty("extra").EnumerateArray().Select(x=>x.GetString()).SequenceEqual(Extra.Split(' ')),
            "graph ABI");
        var p = root.GetProperty("layers");
        Wire.Fields(p,"encoder1","encoder2","graphContext","neighbor1","neighbor2","update","reset",
                    "proposal","fusion","actor","score","critic","value");
        encoder1 = new(p,"encoder1",83,128);
        encoder2 = new(p,"encoder2",128,64);
        graphContext = new(p,"graphContext",64,16);
        neighbor1 = new(p,"neighbor1",68,32);
        neighbor2 = new(p,"neighbor2",64,32);
        update = new(p,"update",128,64);
        reset = new(p,"reset",128,64);
        proposal = new(p,"proposal",128,64);
        fusion = new(p,"fusion",160,64);
        actor = new(p,"actor",116,32);
        score = new(p,"score",32,1);
        critic = new(p,"critic",64,32);
        value = new(p,"value",32,1);
    }

    private static double[] Join(params double[][] xs)
    {
        var result = new double[xs.Sum(x=>x.Length)];
        int offset = 0;
        foreach (var x in xs) { x.CopyTo(result,offset); offset += x.Length; }
        return result;
    }

    private static double[] Mean(double[][] x, int[] ids)
    {
        var mean = new double[x[0].Length];
        foreach (int i in ids)
            for (int j=0;j<mean.Length;j++) mean[j]+=x[i][j]/ids.Length;
        return mean;
    }

    private static double[][] Aggregate(Layer layer,double[][] x,int[][] links)
    {
        var output = new double[x.Length][];
        for (int i=0;i<x.Length;i++) output[i] = layer.Run(Join(x[i],Mean(x,links[i])));
        return output;
    }

    internal sealed record Output(double[] Scores, double[] Hidden, double Value, double[] Fused, double[][] G);

    internal Output Forward(double[][] x,int[][] links,double[] scene,double[] extra,double[] previous)
    {
        int n = x.Length;
        Wire.Require(n>0 && links.Length==n &&
            links.All(row=>row.All(id=>(uint)id<n) && row.Length==row.Distinct().Count()) &&
            x.All(row=>row.Length==18 && row.All(v=>v is >=0 and <=1)) &&
            x.All(row=>row[8] is 0 or 1 && row[9] is 0 or 1) &&
            extra.Length==13 && extra.All(v=>v is >=0 and <=1) &&
            scene.Length==16 && scene.All(v=>Math.Abs(v)<=1) &&
            previous.Length==Width && previous.All(v=>Math.Abs(v)<=1),"graph input");
        int[] region = Enumerable.Range(0,n).Where(i=>x[i][6]>0 || x[i][8]>0).ToArray();
        int here = Enumerable.Range(0,n).Single(i=>x[i][8]==1);
        int goal = Enumerable.Range(0,n).Where(i=>x[i][9]==1).DefaultIfEmpty(-1).Single();
        double[] Pool(double[][] a) => Join(a[here],Mean(a,region),goal<0 ? new double[a[0].Length] : a[goal]);
        var enc = encoder2.Run(encoder1.Run(Join(scene,Pool(x),extra)));
        var context = graphContext.Run(enc);
        var nodes = x.Select(row=>Join(row,context)).ToArray();
        var g = Aggregate(neighbor2,Aggregate(neighbor1,nodes,links),links);

        // The recurrence and the message passing share the encoder, never one another.
        var both = Join(enc,previous);
        var z = update.Run(both,sigmoid:true);
        var r = reset.Run(both,sigmoid:true);
        for (int j=0;j<Width;j++) r[j]*=previous[j];
        var h = proposal.Run(Join(enc,r));
        for (int j=0;j<Width;j++) h[j]=previous[j]+z[j]*(h[j]-previous[j]);
        var fused = fusion.Run(Join(h,Pool(g)));
        var scores = new double[n];
        for (int i=0;i<n;i++)
        {
            double[] flags = {x[i][9],x[i][10]*(1-x[i][9])};
            scores[i]=score.Run(actor.Run(Join(fused,g[i],x[i],flags)),linear:true)[0];
        }
        double v = value.Run(critic.Run(fused),linear:true)[0];
        return new Output(scores,h,v,fused,g);
    }
}

// Projected into the isolated DDA.Research.Intent unit. The head has no actor or history API.
internal sealed class ModuleModel
{
    internal const string Pin="4acbf74c773db8e8d4ba714ff9591a1dda07e6ba5201a6d139002bdf060e76fd";
    internal const string Parent="2bec95e1b172dfed03bc45cfe7858a90d8e2e991ee47c984982516fa40942688";
    internal static readonly string[] Names={"space","cooperation","state","interaction"};
    private static readonly string[] Columns={
        "localX localY absX absY travel links hops clearance",
        "ownAge peerAge peerKnown claimAge claimKnown inverseHops confirmed covered",
        "vitality vitalityKnown oxygen oxygenKnown distance inverseHops blocked confirmed",
        "vitality vitalityKnown oxygen oxygenKnown dx absDy up progress"
    };

    private sealed record Head(double[][] Hidden,double[] Score);
    private readonly Head[] heads=new Head[4];

    internal ModuleModel(byte[] bytes,string sha)
    {
        Wire.Require(sha==Pin && bytes.Length==141134 && bytes[^1]==10 &&
            Convert.ToHexString(SHA256.HashData(bytes)).ToLowerInvariant()==sha,"module SHA");
        using var document=JsonDocument.Parse(bytes);
        var root=document.RootElement;
        Wire.Fields(root,"schema","origin","parent","heads");
        Wire.Require(root.GetProperty("schema").GetString()=="patrol-modules/1" &&
            root.GetProperty("origin").GetString()=="synthetic-modules/1" &&
            root.GetProperty("parent").GetString()==Parent,"module parent");
        var named=root.GetProperty("heads");
        Wire.Fields(named,Names);
        for (int i=0;i<heads.Length;i++)
        {
            var h=named.GetProperty(Names[i]);
            Wire.Fields(h,"features","hidden","score");
            Wire.Require(h.GetProperty("features").EnumerateArray().Select(v=>v.GetString())
                .SequenceEqual(Columns[i].Split(' ')),"module columns");
            var hidden=h.GetProperty("hidden");
            var score=h.GetProperty("score");
            Wire.Require(hidden.GetArrayLength()==16 && score.GetArrayLength()==1,"module shape");
            heads[i]=new(hidden.EnumerateArray().Select(v=>Wire.Vector(v,105)).ToArray(),Wire.Vector(score[0],17));
        }
    }

    internal double Score(int slot,double[] f,double[] g,double[] local)
    {
        Wire.Require(f.Length==64 && g.Length==32 && local.Length==8 &&
            local.All(v=>Math.Abs(v)<=1),"module input");
        var head=heads[slot];
        double result=head.Score[16];
        for (int i=0;i<16;i++)
        {
            var row=head.Hidden[i];
            double v=row[104];
            for (int j=0;j<64;j++) v+=row[j]*f[j];
            for (int j=0;j<32;j++) v+=row[64+j]*g[j];
            for (int j=0;j<8;j++) v+=row[96+j]*local[j];
            result+=head.Score[i]*Math.Tanh(v);
        }
        Wire.Require(double.IsFinite(result),"module score");
        return result;
    }
}
