using System.Diagnostics;
using DDA.EnemyAI;

internal static class NeuralTests
{
    private static byte[] Resource(string name)
    {
        using var input = typeof(GuardNeuralModel).Assembly.GetManifestResourceStream(name)!;
        using var buffer = new MemoryStream();
        input.CopyTo(buffer);
        return buffer.ToArray();
    }

    internal static void Run()
    {
        var graph = Resource("DDA.GuardGraphWeights");
        var modules = Resource("DDA.GuardModuleWeights");
        var reference = new GraphModel(graph, "403ea7c1cbc45695755abd4d2c31dc788cff3e7ad310945bbd9b74f4484694ba");
        var heads = new ModuleModel(modules, ModuleModel.Pin);
        var model = GuardNeuralModel.Instance ?? throw new Exception("Embedded guard weights failed to load.");
        if (GuardNeuralModel.TryLoad(null, new MemoryStream(modules)) != null ||
            GuardNeuralModel.TryLoad(new MemoryStream(graph), new MemoryStream(modules, 0, 20)) != null ||
            GuardNeuralModel.TryLoad(new MemoryStream(modules), new MemoryStream(graph)) != null)
            throw new Exception("Invalid weights must disable neural patrol.");

        var s = new GuardNeuralModel.Scratch();
        var random = new Random(17);
        var hidden = new double[64];
        var local = new double[8];
        double error = 0;
        void Compare(double actual, double expected) => error = Math.Max(error, Math.Abs(actual - expected));
        int[][] links = [];
        for (int step = 0; step < 32; step++)
        {
            int n = step switch { 0 => 1, 1 => 7, 2 => 48, _ => 36 };
            s.Reserve(n);
            links = new int[n][];
            var x = new double[n][];
            for (int i = 0; i < n; i++)
            {
                links[i] = i == n - 1 ? [] : [(i + 1) % (n - 1), (i + n - 2) % (n - 1)];
                var row = s.Node(i);
                for (int j = 0; j < row.Length; j++) row[j] = random.NextDouble();
                row[6] = i == n - 1 ? 0 : row[6];
                row[8] = i == step % n ? 1 : 0;
                row[9] = step % 3 != 0 && i == (step + 1) % n ? 1 : 0;
                x[i] = row.ToArray();
            }
            for (int j = 0; j < s.Scene.Length; j++) s.Scene[j] = random.NextDouble() * 2 - 1;
            for (int j = 0; j < s.Extra.Length; j++) s.Extra[j] = random.NextDouble();
            for (int j = 0; j < local.Length; j++) local[j] = Math.Sin(j + step);
            var expected = reference.Forward(x, links, s.Scene, s.Extra, hidden);
            hidden = expected.Hidden;
            model.Forward(s, links);
            Compare(s.Value, expected.Value);
            for (int j = 0; j < 64; j++)
            {
                Compare(s.Hidden[j], hidden[j]);
                Compare(s.Fused[j], expected.Fused[j]);
            }
            for (int i = 0; i < n; i++)
            {
                Compare(s.Scores[i], expected.Scores[i]);
                for (int j = 0; j < 32; j++) Compare(s.G[i * 32 + j], expected.G[i][j]);
                for (int slot = 0; slot < 4; slot++)
                    Compare(model.Score(slot, s, i, local), heads.Score(slot, expected.Fused, expected.G[i], local));
            }
        }
        if (!(error < 1e-13)) throw new Exception($"Neural parity failed: {error:R}");
        Console.WriteLine($"32 recurrent steps and all four heads: max absolute error {error:R}.");

        var referenceNodes = Enumerable.Range(0, links.Length).Select(i => s.Node(i).ToArray()).ToArray();
        double ReferencePass()
        {
            var output = reference.Forward(referenceNodes, links, s.Scene, s.Extra, hidden);
            hidden = output.Hidden;
            double result = output.Value;
            for (int slot = 0; slot < 4; slot++) result += heads.Score(slot, output.Fused, output.G[slot], local);
            return result;
        }

        double Infer()
        {
            model.Forward(s, links);
            double result = s.Value;
            for (int slot = 0; slot < 4; slot++) result += model.Score(slot, s, slot, local);
            return result;
        }
        for (int i = 0; i < 64; i++) ReferencePass();
        long baseline = GC.GetAllocatedBytesForCurrentThread();
        for (int i = 0; i < 128; i++) ReferencePass();
        double referenceBytes = (GC.GetAllocatedBytesForCurrentThread() - baseline) / 128d;
        Console.WriteLine($"Reference G1 + 4 heads ({links.Length} nodes): {referenceBytes:F0} B/pass.");
        for (int i = 0; i < 512; i++) Infer();
        const int repeats = 2048;
        double checksum = 0;
        long start = Stopwatch.GetTimestamp();
        long before = GC.GetAllocatedBytesForCurrentThread();
        for (int i = 0; i < repeats; i++) checksum += Infer();
        long allocated = GC.GetAllocatedBytesForCurrentThread() - before;
        double ms = Stopwatch.GetElapsedTime(start).TotalMilliseconds / repeats;
        Console.WriteLine($"G1 + 4 heads ({links.Length} nodes, {repeats} passes): {ms:F6} ms, {(double)allocated / repeats:F3} B/pass ({allocated} B total).");
        if (allocated >= 1024L * repeats || !double.IsFinite(checksum)) throw new Exception("Neural inference budget failed.");

        // Sector model + 3-action tactical command head parity & zero-allocation verification.
        var sectorGraph = Resource("DDA.GuardSectorGraphWeights");
        var sectorCmd = Resource("DDA.GuardSectorCommandWeights");
        var sectorRef = new GraphModel(sectorGraph, "5ba5fa933738230a1ee9ff59c908563674d7007d0d49e5c7342c9e11490ccf77");
        var sectorModel = GuardNeuralModel.SectorInstance ?? throw new Exception("Embedded sector weights failed to load.");
        if (!sectorModel.HasCommand || GuardNeuralModel.TryLoad(new MemoryStream(sectorGraph), new MemoryStream(modules), new MemoryStream(sectorCmd, 0, 20)) != null)
            throw new Exception("Invalid sector command weights must fail cleanly.");
        Array.Clear(s.Hidden);
        Array.Clear(hidden);
        var sectorExpected = sectorRef.Forward(referenceNodes, links, s.Scene, s.Extra, hidden);
        sectorModel.Forward(s, links);
        double sectorErr = Math.Abs(s.Value - sectorExpected.Value);
        for (int i = 0; i < links.Length; i++) sectorErr = Math.Max(sectorErr, Math.Abs(s.Scores[i] - sectorExpected.Scores[i]));
        if (!(sectorErr < 1e-13)) throw new Exception($"Sector parity failed: {sectorErr:R}");
        int cmdCheck = 0;
        for (int i = 0; i < 64; i++) { sectorModel.Forward(s, links); cmdCheck += sectorModel.Command(s, 0, local); }
        long secBefore = GC.GetAllocatedBytesForCurrentThread();
        for (int i = 0; i < repeats; i++)
        {
            sectorModel.Forward(s, links);
            int d = sectorModel.Command(s, 0, local);
            if (d is < 0 or > 2) throw new Exception($"Invalid sector command {d}");
            cmdCheck += d;
        }
        long secAlloc = GC.GetAllocatedBytesForCurrentThread() - secBefore;
        Console.WriteLine($"Sector G1 + CommandHead ({links.Length} nodes, {repeats} passes): {(double)secAlloc / repeats:F3} B/pass ({secAlloc} B total), err={sectorErr:R}, sum={cmdCheck}.");
        if (secAlloc != 0) throw new Exception($"Sector inference allocated {secAlloc} B.");
    }
}
