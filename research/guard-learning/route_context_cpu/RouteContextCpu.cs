#nullable enable
using System;
using System.Linq;
using System.Text;
using System.Text.Json;
using static Residual;

// Compile alongside policy110/Residual.cs and probe109/Policy.cs, both unchanged.
// Caller pins a canonical branch already accepted by branch.restore. No cursor or update API.
internal sealed class RouteContextCpu
{
    readonly Residual six;
    readonly int width;
    readonly double[] weights;
    readonly bool active;

    static byte[] CanonicalMember(JsonElement item) =>
        Encoding.UTF8.GetBytes(item.GetRawText() + "\n");

    public RouteContextCpu(byte[] snapshot, string expectedBranch, string expectedBase, string expectedModel)
    {
        if (snapshot == null || snapshot.Length > 65536 || Hash(snapshot) != expectedBranch)
            throw new FormatException("branch digest");
        using var doc = JsonDocument.Parse(snapshot);
        var b = doc.RootElement;
        Fields(b, "schema", "feature", "base", "anchor", "width", "theta", "velocity", "updates", "previous");
        Check(b.GetProperty("schema").GetString() == "frozen-six-plus-context/1" &&
              b.GetProperty("feature").GetString() == "route-reach6/1", "context version");
        var cp = b.GetProperty("base");
        Check(b.GetProperty("anchor").GetString() == expectedBase &&
              Hash(CanonicalMember(cp)) == expectedBase, "checkpoint digest");
        Check(cp.GetProperty("schema").GetString() == "six-checkpoint/1" &&
              cp.GetProperty("policy").GetString() == expectedModel, "model binding");
        six = new Residual(CanonicalMember(cp.GetProperty("model")), expectedModel);

        width = b.GetProperty("width").GetInt32();
        Check(width >= 1 && width <= 32, "width");
        int updates = b.GetProperty("updates").GetInt32();
        string? previous = b.GetProperty("previous").GetString();
        Check(updates >= 0 && (previous == null ? updates == 0 :
              previous.Length == 64 && previous.All(c => "0123456789abcdef".Contains(c))), "branch history");
        double[] Tensor(string key, double cap)
        {
            var a = b.GetProperty(key);
            Check(a.GetArrayLength() == 9 * width, "tensor length");
            return a.EnumerateArray().Select(x => {
                double v = x.GetDouble();
                Check(Math.Abs(v) <= cap, "tensor range");
                return v;
            }).ToArray();
        }
        weights = Tensor("theta", 4);
        var velocity = Tensor("velocity", 1e6);
        active = weights.Skip(8 * width).Any(v => v != 0);
        if (updates == 0)
        {
            Check(!active && velocity.All(v => v == 0), "initial output");
            for (int i = 0; i < 8 * width; i++)
                Check(weights[i] == Draw("route-reach6/1/hidden", i) - .5, "initial hidden");
        }
    }

    double Delta(double[] row, double reach)
    {
        double value = 0;
        for (int i = 0; i < width; i++)
        {
            int j = 8 * i;
            double z = 0;
            for (int k = 0; k < 6; k++) z += weights[j+k] * row[k];
            z += weights[j+6] * reach;
            value += weights[8*width+i] * Math.Tanh(z + weights[j+7]);
        }
        return value;
    }

    // Keep non-overlapping low parts for Python math.fsum's mass and prefix comparisons.
    // All inputs here are bounded, non-negative and K <= 64.
    static double Sum(ReadOnlySpan<double> a)
    {
        Span<double> terms = stackalloc double[64];
        int n = 0;
        foreach (double value in a)
        {
            double x = value;
            int next = 0;
            for (int i = 0; i < n; i++)
            {
                double y = terms[i];
                if (Math.Abs(x) < Math.Abs(y)) (x,y) = (y,x);
                double s = x + y, low = y - (s - x);
                if (low != 0) terms[next++] = low;
                x = s;
            }
            n = next;
            if (x != 0) terms[n++] = x;
        }
        double total = 0;
        while (n > 0)
        {
            double y = terms[--n], s = total + y, low = y - (s - total);
            total = s;
            if (low == 0) continue;
            if (n > 0 && Math.Sign(low) == Math.Sign(terms[n-1]))
            {
                double rounded = s + 2 * low;
                if (rounded - s == 2 * low) total = rounded;
            }
            break;
        }
        return total;
    }

    public Evaluation Evaluate(double[][] rows, bool[] mask, double[]? reach, double? draw)
    {
        if (rows == null || mask == null || rows.Length > 64 || rows.Any(x => x == null))
            throw new FormatException("input");
        if (reach != null)
            Check(reach.Length == rows.Length && reach.All(x => x > 0 && x <= 1), "reach column");
        var original = six.Evaluate(rows, mask, draw);
        if (!active || reach == null || rows.Length == 0) return original;

        // The old head allocated both buffers for this request. Never modify caller inputs.
        var scores = original.scores;
        var p = original.probabilities;
        int best = -1;
        for (int i = 0; i < rows.Length; i++)
        {
            scores[i] += Delta(rows[i], reach[i]);
            if (mask[i] && (best < 0 || scores[i] > scores[best])) best = i;
        }
        for (int i = 0; i < rows.Length; i++)
            p[i] = mask[i] ? Math.Exp(scores[i] - scores[best]) : 0;
        double total = Sum(p);
        for (int i = 0; i < p.Length; i++) p[i] /= total;
        if (!draw.HasValue) return new(scores, p, best, best, 1);
        int chosen = Array.FindLastIndex(mask, x => x);
        for (int i = 0; i < p.Length; i++)
            if (mask[i] && draw.Value < Sum(p.AsSpan(0,i+1))) { chosen = i; break; }
        return new(scores, p, best, chosen, p[chosen]);
    }
}
