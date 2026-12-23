using System.Text.Json;
using System.Text.Json.Nodes;
using DDA.EnemyAI;

internal static class MovementTests
{
    internal static void Run(byte[] original)
    {
        static void Check(bool ok, string label)
        {
            if (!ok) throw new Exception("movement intent: " + label);
        }
        var root = JsonNode.Parse(original)!.AsObject();
        GuardNeuralModel.CombatModel? Load() =>
            GuardNeuralModel.TryLoadCombat(new MemoryStream(JsonSerializer.SerializeToUtf8Bytes(root)));
        if (root.ContainsKey("movementIntent"))
        {
            Check(Load() is { Movement: not null }, "deployed intent checkpoint");
            root.Remove("movementIntent");
        }
        Check(Load() is { Movement: null }, "legacy checkpoint");
        GuardMovementIntent? Gate(string mode, params double[] weights)
        {
            root["movementIntent"] = JsonSerializer.SerializeToNode(new { schema = "movement-intent/1", mode, weights });
            return Load()?.Movement;
        }
        Check(Gate("fixed", 1) == null && Gate("learned", 1) == null && Gate("bad") == null, "invalid mode or width");
        var hold = Gate("fixed") ?? throw new Exception("fixed model");
        var learned = Gate("learned", Enumerable.Range(0, 15).Select(i => i * .01 - .06).ToArray())
            ?? throw new Exception("learned model");
        var f = new double[18];
        f[0] = .25; f[1] = .5; f[2] = f[10] = f[15] = f[17] = 1; f[11] = .375;
        var legal = Enumerable.Repeat(true, 6).ToArray();
        var stats = new GuardMovementIntent.Counts();
        var window = new GuardMovementIntent.Window();
        const uint seed = 42 * 397 + 347;
        Check(GuardMovementIntent.Draw(seed) == .44912864675279707 &&
              Math.Abs(learned.Probability(2, 1, 2, f) - .4979166787229101) < 1e-14, "Python vectors");
        int Pick(int action, double now, int target = 3, bool safe = true, GuardMovementIntent? gate = null) =>
            window.Decide(gate ?? hold, action, target, now, safe, f, legal, seed, ref stats);
        Check(Pick(1, 0) == 1 && Pick(0, .25) == 1 && Pick(2, .5) == 1 &&
              Pick(0, .75) == 1 && Pick(2, 1) == 2, "four ticks only");
        Check(Pick(1, 1.25, 4) == 1, "new target");
        legal[1] = false;
        Check(Pick(0, 1.5, 4) == 0, "old action masked");
        legal[1] = true;
        Check(Pick(1, 1.75, 4, false) == 1 && !window.Active, "safety break");
        foreach (int action in new[] { 3, 4, 5 })
        {
            Pick(1, action);
            Check(Pick(action, action + .25) == action && !window.Active, "special action");
        }
        Pick(1, 6);
        Check(Pick(2, 6.25, -1) == 2 && !window.Active, "lost sight");
        Pick(1, 7, gate: learned);
        Check(Pick(1, 7.25, gate: learned) == 1 && Pick(2, 7.5, gate: learned) == 2, "learned break");
        Check(stats.Choices == 4 && stats.Held == 3 && stats.Early == 1 &&
              stats.Safety == 1 && stats.Illegal == 0, "choice accounting");
        window.Cancel(true, ref stats);
        Check(!window.Active && stats.Safety == 2, "between-tick interruption");
        var field = root["movementIntent"]!;
        field["window"] = 6;
        Check(Load() == null, "invalid window");
        field["window"] = 8;
        var longLearned = Load()?.Movement ?? throw new Exception("long learned");
        Check(Math.Abs(longLearned.Probability(7, 1, 2, f) - learned.Probability(3, 1, 2, f)) < 1e-14,
            "normalized age");
        Gate("fixed");
        root["movementIntent"]!["window"] = 8;
        var extended = Load()?.Movement ?? throw new Exception("extended window");
        Check(Pick(0, 8, gate: extended) == 0, "start extended");
        for (int i = 1; i <= 7; i++) Check(Pick(1, 8 + i * .25, gate: extended) == 0, "extend to 8 beats");
        Check(Pick(1, 10, gate: extended) == 1, "two seconds maximum");
        Check(Pick(2, 10.25, -1, gate: extended) == 2 && !window.Active, "extended sight break");
        Pick(2, 11, gate: extended);
        Check(Pick(1, 11.25, safe: false, gate: extended) == 1 && !window.Active, "extended safety break");
        Console.WriteLine("Movement intent ABI, Python parity, interruption and safety checks passed.");
    }
}
