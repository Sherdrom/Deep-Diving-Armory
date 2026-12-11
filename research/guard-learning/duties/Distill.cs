using DDA.EnemyAI;

internal static class Distill
{
    internal static float[] Fit(DutyAction[] teacher, Random rng)
    {
        var keys = Enumerable.Range(0, teacher.Length).Where(k => Reachable(k, teacher.Length)).ToArray();
        int inputs = System.Numerics.BitOperations.Log2((uint)teacher.Length), stride = inputs + 1, head = 6 * stride;
        int bestCount = -1;
        float[] best = [];
        for (int restart = 0; restart < 12; restart++)
        {
            float[] w = Enumerable.Range(0, head + 21).Select(_ => (float)(rng.NextDouble()-0.5)).ToArray();
            float[] h = new float[6], q = new float[3], dh = new float[6];
            for (int epoch = 0; epoch < 3500; epoch++)
            {
                rng.Shuffle(keys.AsSpan());
                foreach (int k in keys)
                {
                    for (int j = 0; j < 6; j++)
                    {
                        float sum = w[stride*j];
                        for (int i = 0; i < inputs; i++) if ((k & (1<<i)) != 0) sum += w[stride*j+i+1];
                        h[j] = MathF.Tanh(sum);
                    }
                    int correct = (int)teacher[k];
                    for (int a = 0; a < 3; a++)
                    {
                        float v = w[head+7*a];
                        for (int j = 0; j < 6; j++) v += w[head+1+7*a+j]*h[j];
                        q[a] = v;
                    }
                    float max = q.Max(), total = 0;
                    for (int a = 0; a < 3; a++) { q[a] = MathF.Exp(q[a]-max); total += q[a]; }
                    Array.Clear(dh);
                    for (int a = 0; a < 3; a++)
                    {
                        float delta = 0.055f * (q[a]/total - (a == correct ? 1 : 0));
                        for (int j = 0; j < 6; j++)
                        {
                            dh[j] += delta*w[head+1+7*a+j];
                            w[head+1+7*a+j] -= delta*h[j];
                        }
                        w[head+7*a] -= delta;
                    }
                    for (int j = 0; j < 6; j++)
                    {
                        float d = dh[j]*(1-h[j]*h[j]);
                        w[stride*j] -= d;
                        for (int i = 0; i < inputs; i++) if ((k & (1<<i)) != 0) w[stride*j+i+1] -= d;
                    }
                }
                if (epoch % 20 != 0) continue;
                var table = DutyObservation.Policy(new(w));
                int matches = keys.Count(k => teacher[k] == table[k]);
                if (matches > bestCount) { best = (float[])w.Clone(); bestCount = matches; }
                if (matches == keys.Length) return best;
            }
        }
        return best;
    }
    internal static bool Reachable(int k, int length)
    {
        if ((k & 2) == 0) return (k & (4|32|64|128)) == 0;
        if (length < 256) return true;
        // If at the post, a clue in the current room is exactly a clue at the post.
        bool clueAtPost = (k & 4) != 0, atPost = (k & 8) != 0, atClue = (k & 128) != 0;
        return atPost ? clueAtPost == atClue : !(clueAtPost && atClue);
    }
}
