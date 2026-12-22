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

    private static void CheckWeaponHead()
    {
        var hidden = Enumerable.Range(0, 32).Select(_ => new double[89]).ToArray();
        var logits = Enumerable.Range(0, 9).Select(_ => new double[33]).ToArray();
        for (int i = 0; i < 6; i++)
        {
            hidden[i][82 + i] = 1;
            logits[i + 3][i] = 1;
        }
        string[] features = ("hpRatio ammoRatio hasLoadedGun hasFrag hasSmoke hasThermal roleAssault roleSniper " +
            "roleHeavy roleGrenadier underFire distNorm differentRoom enemyClustered enemyHpRatio inSmoke " +
            "allyCountNorm targetVisible gunLoad otherLoad gunReserve otherReserve usingSecondary hasMelee").Split(' ');
        string[] actions = "shoot_hold shoot_push shoot_retreat_cover throw_frag throw_smoke suppress switch_weapon reload melee".Split(' ');
        GuardNeuralModel.CombatModel? Load() => GuardNeuralModel.TryLoadCombat(new MemoryStream(
            System.Text.Json.JsonSerializer.SerializeToUtf8Bytes(new
            {
                schema = "combat-head/2", features, actions, layers = new { hidden, logits }
            })));
        var head = Load() ?? throw new Exception("Combat v2 rejected");
        var input = new double[24];
        var legal = new bool[9];
        Array.Fill(legal, true);
        for (int i = 0; i < 6; i++)
        {
            input[18 + i] = 1;
            if (head.Choose([], input, legal, 0, 0) != i + 3)
                throw new Exception("Combat v2 input or logit offset");
            input[18 + i] = 0;
        }
        Array.Clear(legal);
        legal[0] = legal[1] = legal[2] = true;
        GuardCombatPolicy.WeaponMask(legal, true, false, false, true, true, false, true, false);
        if (!legal[6] || !legal[7] || legal[8] || legal[0] || legal[1] || legal[2])
            throw new Exception("Dry gun must allow switching and reloading");
        Array.Clear(legal);
        GuardCombatPolicy.WeaponMask(legal, true, false, true, true, true, true, true, true);
        if (legal[6] || legal[7] || !legal[8]) throw new Exception("Close melee and switch cooldown");
        Array.Clear(legal);
        legal[2] = true;
        GuardCombatPolicy.WeaponMask(legal, true, true, false, true, false, false, false, false);
        if (legal[6] || legal[8] || !legal[2]) throw new Exception("Unusable weapons must leave cover available");
        if (GuardCombatPolicy.InMeleeReach(76, 0, 75, false) ||
            GuardCombatPolicy.InMeleeReach(50, 70, 75, true) ||
            !GuardCombatPolicy.InMeleeReach(-75, -100, 75, false) ||
            GuardCombatPolicy.InMeleeReach(0, 101, 75, false)) throw new Exception("Native melee reach");
        if (!GuardCombatPolicy.CanCloseForMelee(150, 0, 75, true) ||
            GuardCombatPolicy.CanCloseForMelee(150, 0, 75, false) ||
            GuardCombatPolicy.CanCloseForMelee(45, 125, 75, true) ||
            GuardCombatPolicy.CanCloseForMelee(161, 0, 75, true)) throw new Exception("Melee approach");
        Array.Clear(legal);
        GuardCombatPolicy.WeaponMask(legal, false, true, false, true, true, true, true, true);
        if (head.Choose([], input, legal, .35, 0) != -1) throw new Exception("No contact");
        CheckWeaponOverrides(features, actions);
        (actions[6], actions[7]) = (actions[7], actions[6]);
        if (Load() != null) throw new Exception("Misordered action columns");
        legal[6] = legal[7] = legal[8] = true;
        long before = GC.GetAllocatedBytesForCurrentThread();
        for (uint i = 0; i < 10000; i++)
            if (head.Choose([], input, legal, .35, i) < 6) throw new Exception("V2 mask");
        if (GC.GetAllocatedBytesForCurrentThread() != before) throw new Exception("V2 inference allocated");
    }

    private static void CheckWeaponOverrides(string[] features, string[] actions)
    {
        double[][] hidden = Enumerable.Range(0, 32).Select(_ => new double[83]).ToArray();
        double[][] logits = new[] { .4, 0, -.1, -.3, -.4, 0 }.Select(b =>
            new double[32].Append(b).ToArray()).ToArray();
        double[][] extra = new[] { -.2, -.3, -.4 }.Select(b => new double[38].Append(b).ToArray()).ToArray();
        GuardNeuralModel.CombatModel? Load() => GuardNeuralModel.TryLoadCombat(new MemoryStream(
            System.Text.Json.JsonSerializer.SerializeToUtf8Bytes(new
            {
                schema = "combat-head/3", features, actions, layers = new { hidden, logits, @override = extra }
            })));
        for (int i = 0; i < 6; i++) extra[i % 3][32 + i] = 2;
        var net = Load() ?? throw new Exception("Combat v3 rejected");
        var legal = Enumerable.Repeat(true, 9).ToArray();
        var input = new double[24];
        var actual = new double[9];
        GuardCombatPolicy.WeaponMask(legal, true, true, false, true, true, false, true, true, fallback: true);
        if (!legal.All(b => b)) throw new Exception("Dry v3 actor lost native fallback");
        for (int i = 0; i < 9; i++)
            if (net.OwnsWeapon((GuardCombatAction)i) != (i >= 6)) throw new Exception("v3 ownership");
        // Both sampled stages must match Python, including the original draw after a pass.
        int[] expected = [7, 0, 6, 7, 1, 6, 8, 1, 6, 8, 2, 7, 0, 6, 7, 0];
        for (int i = 0; i < expected.Length; i++)
            if (net.Choose([], input, legal, .35, (uint)((11 + i) * 397 + 5)) != expected[i])
                throw new Exception("v3 sampling parity");
        for (int i = 0; i < 6; i++)
        {
            input[i + 18] = 1;
            net.Logits([], input, actual);
            if (net.Choose([], input, legal, 0, 42) != 6 + i % 3 ||
                Enumerable.Range(0, 6).Any(j => actual[j] != logits[j][32])) throw new Exception("v3 weapon input");
            legal[6 + i % 3] = false;
            if (net.Choose([], input, legal, 0, 42) != 0) throw new Exception("Illegal override");
            legal[6 + i % 3] = true;
            input[i + 18] = 0;
        }
        long before = GC.GetAllocatedBytesForCurrentThread();
        for (uint i = 0; i < 10000; i++) net.Choose([], input, legal, .35, i);
        if (GC.GetAllocatedBytesForCurrentThread() != before) throw new Exception("v3 inference allocated");
        extra[0] = new double[38];
        if (Load() != null) throw new Exception("Malformed v3 channel accepted");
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

        // The embedded champion may still use v1. Exercise the extended ABI independently.
        CheckWeaponHead();
        var combatBytes = Resource("DDA.GuardCombatWeights");
        MovementTests.Run(combatBytes);
        var combatModel = GuardNeuralModel.CombatInstance ?? throw new Exception("Embedded combat head failed to load.");
        if (GuardNeuralModel.TryLoadCombat(new MemoryStream(combatBytes, 0, 20)) != null)
            throw new Exception("Invalid combat head weights must fail cleanly.");
        var cFeats = new double[combatModel.Weapons ? 24 : 18];
        for (int j = 0; j < cFeats.Length; j++) cFeats[j] = (j % 4) * 0.25;
        var cLegal = new bool[combatModel.ActionCount];
        cLegal[0] = cLegal[1] = cLegal[2] = true;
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
        Console.WriteLine($"CombatHead {combatModel.ActionCount} actions ({repeats} passes): {(double)cAlloc / repeats:F3} B/pass ({cAlloc} B total), sum={combatSum}.");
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
