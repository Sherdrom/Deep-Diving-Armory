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
