using System.Text.Json;

namespace DDA.EnemyAI;

// Optional extension of combat-head/1. No state is shared between characters.
internal sealed class GuardMovementIntent
{
    private readonly double[] weights;
    private readonly int window;
    internal GuardMovementIntent(JsonElement data)
    {
        if (data.GetProperty("schema").GetString() != "movement-intent/1") throw new JsonException("intent schema");
        window = data.TryGetProperty("window", out var ticks) ? ticks.GetInt32() : 4;
        if (window is not (4 or 8)) throw new JsonException("intent window");
        int width = data.GetProperty("mode").GetString() switch
        {
            "fixed" => 0,
            "learned" => 15,
            _ => throw new JsonException("intent mode")
        };
        var values = data.GetProperty("weights");
        if (values.GetArrayLength() != width) throw new JsonException("intent width");
        weights = new double[width];
        for (int i = 0; i < width; i++)
        {
            weights[i] = values[i].GetDouble();
            if (!(Math.Abs(weights[i]) <= 32)) throw new JsonException("intent coefficient");
        }
    }

    internal static double Draw(uint seed)
    {
        unchecked
        {
            uint x = seed + 0x9e3779b9u;
            x = (x ^ (x >> 16)) * 0x7feb352du;
            x = (x ^ (x >> 15)) * 0x846ca68bu;
            return ((x ^ (x >> 16)) + .5) / 4294967296.0;
        }
    }

    internal double Probability(int age, int previous, int next, ReadOnlySpan<double> f)
    {
        var w = weights;
        if (w.Length == 0) return 0;
        double z = w[0] + w[1] * ((double)age / (window - 1)) + w[2] * f[0] + w[3] * f[1] + w[4] * f[2] +
            w[5] * f[10] + w[6] * f[11] + w[7] * f[12] + w[8] * f[15] + w[9 + previous] + w[12 + next];
        return 1.0 / (1.0 + Math.Exp(-Math.Clamp(z, -40, 40)));
    }

    internal struct Counts
    {
        internal long Choices, Held, Early, Forced, Safety, Illegal;
        public static Counts operator +(Counts a, Counts b) => new()
        {
            Choices = a.Choices + b.Choices, Held = a.Held + b.Held, Early = a.Early + b.Early,
            Forced = a.Forced + b.Forced, Safety = a.Safety + b.Safety, Illegal = a.Illegal + b.Illegal
        };
    }

    internal struct Window
    {
        private int age, previous, target, length;
        private double until;
        internal bool Active => age > 0;

        internal void Cancel(bool danger, ref Counts counts)
        {
            if (age > 0 && age < length)
            {
                counts.Forced++;
                if (danger) counts.Safety++;
            }
            this = default;
        }

        internal int Decide(GuardMovementIntent policy, int next, int visibleId, double now, bool safe,
            ReadOnlySpan<double> features, ReadOnlySpan<bool> legal, uint seed, ref Counts counts)
        {
            bool move = safe && visibleId >= 0 && features[17] > 0 && next is >= 0 and < 3 && legal[next];
            if (length != policy.window || age >= length || now >= until) this = default;
            if (Active && (!move || target != visibleId || !legal[previous])) Cancel(!safe, ref counts);
            if (!move) return next;
            if (Active)
            {
                bool change = next != previous;
                if (change) counts.Choices++;
                if (!change || Draw(seed) >= policy.Probability(age, previous, next, features))
                {
                    if (change) counts.Held++;
                    age++;
                    return previous;
                }
                counts.Early++;
            }
            age = 1;
            target = visibleId;
            previous = next;
            length = policy.window;
            until = now + length * .25;
            return next;
        }
    }
}
