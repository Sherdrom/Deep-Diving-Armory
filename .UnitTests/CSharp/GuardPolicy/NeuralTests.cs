using System.Diagnostics;
using System.Security.Cryptography;
using DDA.EnemyAI;

internal static class NeuralTests
{
    private static string Sha(byte[] bytes) => Convert.ToHexString(SHA256.HashData(bytes)).ToLowerInvariant();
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
        var reference = new GraphModel(graph, Sha(graph));
        var heads = new ModuleModel(modules, Sha(modules));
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

        // Sector model + 4-action tactical command head parity & zero-allocation verification.
        var sectorGraph = Resource("DDA.GuardSectorGraphWeights");
        var sectorCmd = Resource("DDA.GuardSectorCommandWeights");
        var sectorRef = new GraphModel(sectorGraph, Sha(sectorGraph));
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
        var cmdLocal = new double[12];
        for (int j = 0; j < cmdLocal.Length; j++) cmdLocal[j] = (j % 3) * 0.4;
        int cmdCheck = 0;
        for (int i = 0; i < 64; i++) { sectorModel.Forward(s, links); cmdCheck += sectorModel.Command(s, 0, cmdLocal); }
        long secBefore = GC.GetAllocatedBytesForCurrentThread();
        for (int i = 0; i < repeats; i++)
        {
            sectorModel.Forward(s, links);
            int d = sectorModel.Command(s, 0, cmdLocal);
            if (d is < 0 or > 3) throw new Exception($"Invalid sector command {d}");
            cmdCheck += d;
        }
        long secAlloc = GC.GetAllocatedBytesForCurrentThread() - secBefore;
        Console.WriteLine($"Sector G1 + CommandHead v2 ({links.Length} nodes, {repeats} passes): {(double)secAlloc / repeats:F3} B/pass ({secAlloc} B total), err={sectorErr:R}, sum={cmdCheck}.");
        if (secAlloc != 0) throw new Exception($"Sector inference allocated {secAlloc} B.");

        // CombatHead (6-action active combat micro-tactics) zero-allocation & action-mask verification.
        var combatBytes = Resource("DDA.GuardCombatWeights");
        var combatModel = GuardNeuralModel.CombatInstance ?? throw new Exception("Embedded combat head failed to load.");
        if (GuardNeuralModel.TryLoadCombat(new MemoryStream(combatBytes, 0, 20)) != null)
            throw new Exception("Invalid combat head weights must fail cleanly.");
        var cFeats = new double[18];
        for (int j = 0; j < cFeats.Length; j++) cFeats[j] = (j % 4) * 0.25;
        var cLegal = new bool[] { true, true, true, false, false, false };
        int combatSum = 0;
        for (int i = 0; i < 64; i++) combatSum += combatModel.Choose(s.Hidden, cFeats, cLegal, 0.0, (uint)i);
        long cBefore = GC.GetAllocatedBytesForCurrentThread();
        for (int i = 0; i < repeats; i++)
        {
            int act = combatModel.Choose(s.Hidden, cFeats, cLegal, 0.35, (uint)i);
            if (act < 0 || act > 2) throw new Exception($"CombatHead violated safety action mask: {act}");
            combatSum += act;
        }
        long cAlloc = GC.GetAllocatedBytesForCurrentThread() - cBefore;
        Console.WriteLine($"CombatHead v1 ({repeats} passes): {(double)cAlloc / repeats:F3} B/pass ({cAlloc} B total), sum={combatSum}.");
        if (cAlloc != 0) throw new Exception($"CombatHead inference allocated {cAlloc} B.");

        // Hot-reload file loader verification (used by dedicated self-play arena).
        string tmpG1 = Path.Combine(Path.GetTempPath(), $"dda_test_g1_{Guid.NewGuid():N}.json");
        string tmpCmd = Path.Combine(Path.GetTempPath(), $"dda_test_cmd_{Guid.NewGuid():N}.json");
        try
        {
            File.WriteAllBytes(tmpG1, sectorGraph);
            File.WriteAllBytes(tmpCmd, sectorCmd);
            var reloaded = GuardNeuralModel.LoadFromFiles(tmpG1, tmpCmd) ?? throw new Exception("Hot-reload LoadFromFiles failed.");
            if (!reloaded.HasCommand) throw new Exception("Hot-reloaded sector model missing command head.");
        }
        finally
        {
            if (File.Exists(tmpG1)) File.Delete(tmpG1);
            if (File.Exists(tmpCmd)) File.Delete(tmpCmd);
        }
    }
}
