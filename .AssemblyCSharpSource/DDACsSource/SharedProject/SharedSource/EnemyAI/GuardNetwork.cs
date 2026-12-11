using System.Buffers.Binary;

namespace DDA.EnemyAI;

internal sealed class GuardNetwork(float[] weights)
{
    private const int Hidden = 6, Outputs = 3;
    internal int InputCount => (weights.Length - Outputs * (Hidden + 1)) / Hidden - 1;
    internal static GuardNetwork? Load(string? packed, int inputs = 6)
    {
        if (inputs is not (6 or 7 or 8)) return null;
        int count = Hidden * (inputs + 1) + Outputs * (Hidden + 1);
        Span<byte> bytes = stackalloc byte[count * sizeof(float)];
        if (packed == null || packed.Length != 4 * ((bytes.Length + 2) / 3) ||
            !Convert.TryFromBase64String(packed, bytes, out int size) || size != bytes.Length) { return null; }
        float[] values = new float[count];
        for (int i = 0; i < count; i++)
        {
            values[i] = BinaryPrimitives.ReadSingleLittleEndian(bytes[(i * sizeof(float))..]);
            if (!float.IsFinite(values[i]) || Math.Abs(values[i]) > 32) { return null; }
        }
        return new(values);
    }

    internal int Predict(ReadOnlySpan<float> input)
    {
        int offset = 0;
        Span<float> hidden = stackalloc float[Hidden];
        for (int j = 0; j < Hidden; j++)
        {
            float sum = weights[offset++];
            foreach (float value in input) { sum += value * weights[offset++]; }
            hidden[j] = MathF.Tanh(sum);
        }
        int best = 0;
        float highest = float.NegativeInfinity;
        for (int j = 0; j < Outputs; j++)
        {
            float score = weights[offset++];
            foreach (float value in hidden) { score += value * weights[offset++]; }
            if (score > highest) { best = j; highest = score; }
        }
        return best;
    }
}
