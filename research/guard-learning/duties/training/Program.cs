using System.Buffers.Binary;
using System.Text.Json;
using DDA.EnemyAI;

bool timed = args.Length > 0 && args[0] is "clock-train" or "clock-test"
    or "recovery-train" or "recovery-test" or "recovery-stress"
    or "coverage-train" or "coverage-test" or "coverage-bound" or "coverage-fork"
    or "coverage-window" or "coverage-confirm" or "coverage-openings" or "coverage-delivery"
    or "coverage-order-fit" or "coverage-order-test" or "coverage-departure" or "coverage-retry" or "coverage-origin" or "coverage-onset";
if (args.Length != (timed ? 4 : 3) || !timed && args[0] is not
    ("train" or "refine" or "evaluate" or "confirm" or "squad" or "audit" or "mission" or "final" or "paired"
    or "replicate" or "arrival" or "transfer" or "route-train" or "route-test" or "search-train" or "search-test"
    or "room-train" or "room-test" or "itinerary-train" or "itinerary-test" or "itinerary-duration-train" or "itinerary-duration-test"))
    throw new ArgumentException("Choose a training or evaluation command and provide ROOM_GRAPHS.json MODEL. "
        + "For clock commands supply patrol-durations.json, for recovery or coverage commands supply patrol-moves.json.");
var maps = JsonSerializer.Deserialize<Dictionary<string, Dictionary<string, int[][]>>>(File.ReadAllText(args[1]))!;
if (maps.Values.SelectMany(x => x.Keys).Distinct().Count() != maps.Sum(x => x.Value.Count))
    throw new InvalidDataException("Layout splits overlap.");
if (timed && args[0].StartsWith("coverage-"))
{
    RouteTraining.CoverageExperiment(args[0], maps, args[2], args[3]);
    return;
}
if (timed)
{
    RouteTraining.ClockExperiment(args[0], maps, args[2], args[3]);
    return;
}
if (args[0] is "itinerary-duration-train" or "itinerary-duration-test")
{
    RouteTraining.Commitments(args[0], maps, args[2]);
    return;
}
if (args[0] is "itinerary-train" or "itinerary-test")
{
    RouteTraining.Itineraries(args[0], maps, args[2]);
    return;
}
if (args[0] is "route-train" or "route-test" or "search-train" or "search-test" or "room-train" or "room-test")
{
    RouteTraining.Run(args[0], maps, args[2]);
    return;
}
var rng = new Random(131);
var fixedActions = Enum.GetValues<DutyAction>().Select(a => Enumerable.Repeat(a, 64).ToArray()).ToArray();

Encounter[][] Cases(string split, int offset, int size)
{
    var decks = maps[split].Values.Select(g => new Deck(g)).ToArray();
    bool mission = args[0] is "mission" or "final" or "paired" or "replicate" or "arrival" or "transfer";
    bool dispersed = mission || args[0] is "squad" or "audit";
    return new[] { true, false }.Select(h => decks.SelectMany((d, i) =>
        Enumerable.Range(offset + i * 20000, size).Select(s => new Encounter(d, s, h, dispersed, mission))).ToArray()).ToArray();
}
double Mean(Encounter[] episodes, DutyAction[]? table) => episodes.Average(e => e.Run(table).Score);
double Merit(Encounter[][] set, DutyAction[] table, double[] reference)
{
    double hunter = Mean(set[0], table) - reference[0], guard = Mean(set[1], table) - reference[1];
    return Math.Min(hunter, guard) + 0.35 * (hunter + guard);
}
double[] Reference(Encounter[][] set) => set.Select(s =>
    Math.Max(Mean(s, null), fixedActions.Max(a => Mean(s, a)))).ToArray();
string Pack(float[] w)
{
    var bytes = new byte[w.Length * 4];
    for (int i = 0; i < w.Length; i++) BinaryPrimitives.WriteSingleLittleEndian(bytes.AsSpan(i*4), w[i]);
    return Convert.ToBase64String(bytes);
}
if (args[0] == "train")
{
    if (File.Exists(args[2])) throw new IOException("Use a new candidate model path.");
    var validation = Cases("validation", 300000, 256);
    var refValid = Reference(validation);
    var elite = new List<float[]>();
    float[]? best = null;
    double bestScore = double.NegativeInfinity;
    for (int gen = 0; gen < 42; gen++)
    {
        var train = Cases("train", 10000 + gen * 97, 40);
        var reference = Reference(train);
        var candidates = new List<(double Score, float[] W, DutyAction[] Table)>();
        var known = new HashSet<string>();
        for (int c = 0; c < 144; c++)
        {
            bool random = elite.Count == 0 || c >= 114;
            float[] w = random ? new float[63] : (float[])elite[c % elite.Count].Clone();
            if (random || c >= elite.Count)
            {
                double scale = random ? 1.7 : (c % 3 + 1) * 0.42;
                for (int j = 0; j < w.Length; j++)
                    if (random || rng.NextDouble() < 0.23) w[j] = Math.Clamp(w[j] + (float)((2*rng.NextDouble()-1)*scale), -12, 12);
            }
            var table = DutyObservation.Policy(new GuardNetwork(w));
            if (!known.Add(string.Concat(table.Select(a => (char)('0'+(int)a))))) continue;
            candidates.Add((Merit(train, table, reference), w, table));
        }
        var top = candidates.OrderByDescending(c => c.Score).Take(12).ToArray();
        elite = top.Select(c => c.W).ToList();
        foreach (var c in top.Take(4))
        {
            double score = Merit(validation, c.Table, refValid);
            if (score > bestScore) { bestScore = score; best = c.W; }
        }
        if (best != null) elite.Add(best);
        if (gen % 7 == 0) Console.WriteLine($"generation {gen} validation objective {bestScore:F4}");
    }
    File.WriteAllText(args[2], Pack(best!) + "\n");
    Console.WriteLine($"Frozen model. Validation selection score {bestScore:F4}");
}
else if (args[0] is "refine" or "squad" or "mission" or "arrival")
{
    if (File.Exists(args[2])) throw new IOException("Use a new candidate model path.");
    bool arrival = args[0] == "arrival";
    int states = arrival ? 256 : args[0] is "squad" or "mission" ? 128 : 64;
    var target = new DutyAction[states];
    var train = Cases("train", arrival ? 710000 : 410000, arrival ? 768 : 420);
    var valid = Cases("validation", arrival ? 915000 : 540000, arrival ? 1536 : 768);
    string priorFile = Path.Combine(Path.GetDirectoryName(args[2]) ?? ".", arrival ? "mission-v4.b64" : "roles-v2a.b64");
    var init = GuardNetwork.Load(File.ReadAllText(priorFile).Trim(), arrival ? 7 : 6);
    var initial = DutyObservation.Policy(init ?? throw new InvalidDataException("Invalid starting model."));
    for (int role = 0; role < 2; role++)
    {
        int row = role;
        var keys = Enumerable.Range(0, states).Where(k => (k & 1) == (role == 0 ? 1 : 0) &&
            Distill.Reachable(k, states)).ToArray();
        double bestValidation = double.NegativeInfinity;
        for (int restart = 0; restart < 8; restart++)
        {
            var policy = restart == 0 ? Enumerable.Range(0, states).Select(k => initial[k & (initial.Length-1)]).ToArray() : Enumerable.Range(0, states)
                .Select(_ => (DutyAction)rng.Next(3)).ToArray();
            // Compare entire counterfactual episodes at identical layout/opponent seeds.
            for (int pass = 0; pass < 6; pass++)
            {
                bool changed = false;
                foreach (int key in keys.OrderBy(_ => rng.Next()))
                {
                    var old = policy[key];
                    var chosen = old;
                    double top = Mean(train[row], policy);
                    foreach (var a in Enum.GetValues<DutyAction>())
                    {
                        if (a == old) continue;
                        policy[key] = a;
                        double value = Mean(train[row], policy);
                        if (value > top + 0.00005) { top = value; chosen = a; }
                    }
                    policy[key] = chosen;
                    changed |= chosen != old;
                }
                if (!changed) break;
            }
            double quality = Mean(valid[row], policy);
            if (quality > bestValidation)
            {
                bestValidation = quality;
                foreach (int k in keys) target[k] = policy[k];
            }
        }
        Console.WriteLine($"role {role} validation table score {bestValidation:F4}");
    }
    var instance = Distill.Fit(target, rng);
    Console.WriteLine($"distilled validation hunter {Mean(valid[0], DutyObservation.Policy(new GuardNetwork(instance))):F4}, outpost {Mean(valid[1], DutyObservation.Policy(new GuardNetwork(instance))):F4}");
    File.WriteAllText(args[2], Pack(instance) + "\n");
}
else
{
    int inputs = args[0] == "transfer" ? 8 : args[0] is "audit" or "final" or "paired" or "replicate" ? 7 : 6;
    var net = GuardNetwork.Load(File.ReadAllText(args[2]).Trim(), inputs) ?? throw new InvalidDataException("Invalid network.");
    var model = DutyObservation.Policy(net);
    string split = args[0] switch { "transfer" => "transfer", "replicate" => "replication", "final" or "paired" => "final", "audit" => "audit", "confirm" => "confirmation", _ => "test" };
    int size = split is "replication" or "transfer" ? 4096 : 384;
    int firstSeed = split switch { "transfer" => 12000000, "replication" => 10000000, "final" => 5000000, "audit" => 2400000, "confirmation" => 1500000, _ => 800000 };
    var set = Cases(split, firstSeed, size);
    var names = new[] { "rule", "follow", "anchor", "patrol", "net" };
    var layouts = maps[split].Keys.ToArray();
    for (int role = 0; role < 2; role++)
    {
        for (int layout = -1; layout < layouts.Length; layout++)
        {
            var rows = layout < 0 ? set[role] : set[role].Skip(layout * size).Take(size).ToArray();
            if (args[0] is "paired" or "replicate" or "transfer")
            {
                // Same opening and random draws for both policies. Resample within each layout.
                var learnedOutcomes = rows.Select(r => r.Run(model)).ToArray();
                var fixedOutcomes = rows.Select(r => r.Run(fixedActions[(int)DutyAction.Follow])).ToArray();
                var scores = learnedOutcomes.Select(r => r.Score).ToArray();
                var baseline = fixedOutcomes.Select(r => r.Score).ToArray();
                var delta = scores.Zip(baseline, (learned, fixedScore) => learned - fixedScore).ToArray();
                var means = new double[4000];
                for (int b = 0; b < means.Length; b++)
                {
                    double sum = 0;
                    for (int i = 0; i < delta.Length; i++) sum += delta[i / size * size + rng.Next(size)];
                    means[b] = sum / delta.Length;
                }
                Array.Sort(means);
                var styles = new[] { "advance", "feint", "quiet", "withdraw" };
                var byStyle = Enumerable.Range(0, rows.Length).GroupBy(i => styles[rows[i].OpponentStyle])
                    .ToDictionary(g => g.Key, g => new { episodes = g.Count(), net = g.Average(i => scores[i]), follow = g.Average(i => baseline[i]) });
                Console.WriteLine(JsonSerializer.Serialize(new { role = role == 0 ? "hunter" : "outpost",
                    layout = layout < 0 ? "all" : layouts[layout], baseline = "follow",
                    modelScore = scores.Average(), fixedScore = baseline.Average(), meanDifference = delta.Average(),
                    ruleScore = Mean(rows, null), anchorScore = Mean(rows, fixedActions[(int)DutyAction.Anchor]),
                    patrolScore = Mean(rows, fixedActions[(int)DutyAction.Patrol]),
                    better = delta.Count(x => x > 0), tied = delta.Count(x => x == 0), worse = delta.Count(x => x < 0),
                    low95 = means[99], high95 = means[3899], byStyle,
                    modelEndings = learnedOutcomes.GroupBy(r => r.End).ToDictionary(g => g.Key.ToString(), g => g.Count()),
                    fixedEndings = fixedOutcomes.GroupBy(r => r.End).ToDictionary(g => g.Key.ToString(), g => g.Count()) }));
                continue;
            }
            for (int i = 0; i < names.Length; i++)
            {
                var table = i == 0 ? null : i == 4 ? model : fixedActions[i-1];
                var results = rows.Select(r => r.Run(table)).ToArray();
                Console.WriteLine(JsonSerializer.Serialize(new { role = role == 0 ? "hunter" : "outpost", arm = names[i], layout = layout < 0 ? "all" : layouts[layout],
                    episodes = results.Length, score = results.Average(x => x.Score), downed = results.Count(x => x.Downed),
                    found = results.Count(x => x.Found), wipe = results.Count(x => x.End == Ending.Wipe),
                    withdraw = results.Count(x => x.End == Ending.Withdraw), cleared = results.Count(x => x.End == Ending.Cleared),
                    draw = results.Count(x => x.End == Ending.Draw), meanDepth = results.Average(x => x.Deepest) }));
            }
        }
    }
}
