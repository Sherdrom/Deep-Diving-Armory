using System.Text.Json;

namespace DDA.EnemyAI;

// Immutable process-wide parameters. All recurrent and intermediate data belongs to the caller.
internal sealed class GuardNeuralModel
{
    private static readonly Lazy<GuardNeuralModel?> cached = new(() => LoadEmbedded("DDA.GuardGraphWeights", "DDA.GuardModuleWeights", null));
    private static readonly Lazy<GuardNeuralModel?> sectorCached = new(() => LoadEmbedded("DDA.GuardSectorGraphWeights", "DDA.GuardModuleWeights", "DDA.GuardSectorCommandWeights"));
    private static readonly Lazy<CombatModel?> combatCached = new(LoadEmbeddedCombat);
    internal static GuardNeuralModel? Instance => cached.Value;
    internal static GuardNeuralModel? SectorInstance => sectorCached.Value;
    internal static CombatModel? CombatInstance => combatCached.Value;

    private static CombatModel? LoadEmbeddedCombat()
    {
        try
        {
            using var s = typeof(GuardNeuralModel).Assembly.GetManifestResourceStream("DDA.GuardCombatWeights");
            return TryLoadCombat(s);
        }
        catch (Exception) { return null; }
    }

    internal static CombatModel? LoadCombatFromFile(string? path)
    {
        if (string.IsNullOrEmpty(path)) return CombatInstance;
        try
        {
            using var s = System.IO.File.OpenRead(path);
            return TryLoadCombat(s);
        }
        catch (Exception) { return null; }
    }

    internal static CombatModel? TryLoadCombat(System.IO.Stream? stream)
    {
        if (stream == null) return null;
        try
        {
            using var doc = JsonDocument.Parse(stream);
            return new CombatModel(doc.RootElement);
        }
        catch (Exception) { return null; }
    }

    internal sealed class CombatModel
    {
        private readonly Layer hidden, logits;
        private readonly Layer? weaponOverride;
        internal readonly GuardMovementIntent? Movement;
        internal bool Fallback => weaponOverride != null;
        internal readonly bool Weapons;
        internal int ActionCount => Weapons ? 9 : 6;
        internal bool OwnsWeapon(GuardCombatAction action) => Weapons && (!Fallback ||
            action is GuardCombatAction.SwitchWeapon or GuardCombatAction.Reload or GuardCombatAction.Melee);

        internal CombatModel(JsonElement root)
        {
            static void CheckCols(JsonElement parent, string name, string expected)
            {
                var cols = parent.GetProperty(name);
                var fields = expected.Split(' ');
                if (cols.GetArrayLength() != fields.Length) throw new JsonException(name);
                int idx = 0;
                foreach (var c in cols.EnumerateArray())
                    if (c.GetString() != fields[idx++]) throw new JsonException(name);
            }
            string? schema = root.GetProperty("schema").GetString();
            Weapons = schema switch
            {
                "combat-head/1" => false,
                "combat-head/2" or "combat-head/3" => true,
                _ => throw new JsonException("combat schema")
            };
            CheckCols(root, "features", "hpRatio ammoRatio hasLoadedGun hasFrag hasSmoke hasThermal roleAssault roleSniper roleHeavy roleGrenadier underFire distNorm differentRoom enemyClustered enemyHpRatio inSmoke allyCountNorm targetVisible" +
                (Weapons ? " gunLoad otherLoad gunReserve otherReserve usingSecondary hasMelee" : ""));
            CheckCols(root, "actions", "shoot_hold shoot_push shoot_retreat_cover throw_frag throw_smoke suppress" +
                (Weapons ? " switch_weapon reload melee" : ""));
            var l = root.GetProperty("layers");
            if (root.TryGetProperty("movementIntent", out var movement))
            {
                if (Weapons) throw new JsonException("intent requires combat-head/1");
                Movement = new GuardMovementIntent(movement);
            }
            if (schema == "combat-head/3") weaponOverride = new(l, "override", 38, 3);
            hidden = new(l, "hidden", Weapons && !Fallback ? 88 : 82, 32);
            logits = new(l, "logits", 32, Fallback ? 6 : ActionCount);
        }

        internal void Logits(ReadOnlySpan<double> gruHidden, ReadOnlySpan<double> features, Span<double> output)
        {
            Span<double> input = stackalloc double[88];
            Span<double> h = stackalloc double[32];
            if (gruHidden.Length == 64) gruHidden.CopyTo(input);
            else input[..64].Clear();
            features[..(Weapons ? 24 : 18)].CopyTo(input[64..]);
            hidden.Run(input, h);
            logits.LinearVec(h, output);
            if (weaponOverride != null)
            {
                h.CopyTo(input);
                features.Slice(18, 6).CopyTo(input[32..]);
                weaponOverride.LinearVec(input, output[6..]);
            }
        }

        internal int Choose(ReadOnlySpan<double> gruHidden, ReadOnlySpan<double> features, ReadOnlySpan<bool> legal,
            double temperature, uint seed)
        {
            Span<double> raw = stackalloc double[9];
            Logits(gruHidden, features, raw);
            if (Fallback)
            {
                // Index zero preserves the incumbent draw and leaves weapons to TryArm.
                Span<double> gate = stackalloc double[4] { 0, raw[6], raw[7], raw[8] };
                Span<bool> allowed = stackalloc bool[4] { true, legal[6], legal[7], legal[8] };
                int choice = Sample(gate, allowed, temperature, unchecked(seed + 397u * 65536u));
                if (choice > 0) return choice + 5;
            }
            return Sample(raw[..(Fallback ? 6 : ActionCount)], legal, temperature, seed);
        }

        private static int Sample(ReadOnlySpan<double> raw, ReadOnlySpan<bool> legal, double temperature, uint seed)
        {
            int best = -1;
            double maxL = double.NegativeInfinity;
            for (int i = 0; i < raw.Length; i++)
            {
                if (!legal[i]) continue;
                if (best < 0 || raw[i] > maxL) { best = i; maxL = raw[i]; }
            }
            if (best < 0 || temperature <= 1e-6) return best;
            double sum = 0;
            Span<double> probs = stackalloc double[9];
            for (int i = 0; i < raw.Length; i++)
            {
                if (!legal[i]) { probs[i] = 0; continue; }
                double w = Math.Exp(Math.Clamp((raw[i] - maxL) / temperature, -20, 0));
                probs[i] = w;
                sum += w;
            }
            if (!(sum > 0)) return best;
            uint h = seed * 2654435761u;
            h ^= h >> 16;
            double draw = (h / (double)uint.MaxValue) * sum;
            double acc = 0;
            for (int i = 0; i < raw.Length; i++)
            {
                if (!legal[i]) continue;
                acc += probs[i];
                if (draw <= acc) return i;
            }
            return best;
        }
    }

    private static GuardNeuralModel? LoadEmbedded(string graphName, string moduleName, string? commandName)
    {
        try
        {
            var assembly = typeof(GuardNeuralModel).Assembly;
            using var graph = assembly.GetManifestResourceStream(graphName);
            using var modules = assembly.GetManifestResourceStream(moduleName);
            using var command = commandName == null ? null : assembly.GetManifestResourceStream(commandName);
            return TryLoad(graph, modules, command);
        }
        catch (Exception) { return null; }
    }

    internal static GuardNeuralModel? LoadFromFiles(string? graphPath, string? commandPath = null, string? modulesPath = null, bool sectorDefault = false)
    {
        try
        {
            var assembly = typeof(GuardNeuralModel).Assembly;
            using var graph = string.IsNullOrEmpty(graphPath)
                ? assembly.GetManifestResourceStream(sectorDefault ? "DDA.GuardSectorGraphWeights" : "DDA.GuardGraphWeights")
                : System.IO.File.OpenRead(graphPath);
            using var modules = string.IsNullOrEmpty(modulesPath)
                ? assembly.GetManifestResourceStream("DDA.GuardModuleWeights")
                : System.IO.File.OpenRead(modulesPath);
            using var command = string.IsNullOrEmpty(commandPath)
                ? (sectorDefault ? assembly.GetManifestResourceStream("DDA.GuardSectorCommandWeights") : null)
                : System.IO.File.OpenRead(commandPath);
            return TryLoad(graph, modules, command);
        }
        catch (Exception) { return null; }
    }

    internal static GuardNeuralModel? TryLoad(System.IO.Stream? graph, System.IO.Stream? modules, System.IO.Stream? command = null)
    {
        if (graph == null || modules == null) return null;
        try
        {
            using var g1 = JsonDocument.Parse(graph);
            using var g2 = JsonDocument.Parse(modules);
            using var cmd = command == null ? null : JsonDocument.Parse(command);
            return new(g1.RootElement, g2.RootElement, cmd?.RootElement);
        }
        catch (Exception) { return null; }
    }

    private sealed class Layer
    {
        private readonly int inputs, outputs;
        private readonly double[] weights;

        internal Layer(JsonElement group, string name, int inputs, int outputs)
        {
            this.inputs = inputs;
            this.outputs = outputs;
            var matrix = group.GetProperty(name);
            if (matrix.GetArrayLength() != outputs) throw new JsonException(name);
            weights = new double[(inputs + 1) * outputs];
            int offset = 0;
            foreach (var row in matrix.EnumerateArray())
            {
                if (row.GetArrayLength() != inputs + 1) throw new JsonException(name);
                foreach (var item in row.EnumerateArray())
                {
                    double v = item.GetDouble();
                    if (!double.IsFinite(v) || Math.Abs(v) > 32) throw new JsonException(name);
                    weights[offset++] = v;
                }
            }
        }

        internal void Run(ReadOnlySpan<double> x, Span<double> y, bool sigmoid = false)
        {
            for (int i = 0, offset = 0; i < outputs; i++, offset += inputs + 1)
            {
                double sum = weights[offset + inputs];
                for (int j = 0; j < inputs; j++) sum += weights[offset + j] * x[j];
                y[i] = sigmoid ? 1 / (1 + Math.Exp(-sum)) : Math.Tanh(sum);
            }
        }

        internal double Linear(ReadOnlySpan<double> x)
        {
            double sum = weights[inputs];
            for (int j = 0; j < inputs; j++) sum += weights[j] * x[j];
            return sum;
        }

        internal void LinearVec(ReadOnlySpan<double> x, Span<double> y)
        {
            for (int i = 0, offset = 0; i < outputs; i++, offset += inputs + 1)
            {
                double sum = weights[offset + inputs];
                for (int j = 0; j < inputs; j++) sum += weights[offset + j] * x[j];
                y[i] = sum;
            }
        }
    }

    private readonly Layer encoder1, encoder2, graphContext, neighbor1, neighbor2, update, reset, proposal,
                           fusion, actor, score, critic, value;
    private readonly (Layer Hidden, Layer Score)[] heads = new (Layer, Layer)[4];
    private readonly (Layer Hidden, Layer Logits)? commandHead;
    internal bool HasCommand => commandHead.HasValue;

    private GuardNeuralModel(JsonElement graph, JsonElement modules, JsonElement? command)
    {
        static void Columns(JsonElement parent, string name, string expected)
        {
            var columns = parent.GetProperty(name);
            var fields = expected.Split(' ');
            if (columns.GetArrayLength() != fields.Length) throw new JsonException(name);
            int index = 0;
            foreach (var column in columns.EnumerateArray())
                if (column.GetString() != fields[index++]) throw new JsonException(name);
        }
        if (graph.GetProperty("schema").GetString() != "patrol-graph/4" ||
            graph.GetProperty("origin").GetString() != "synthetic-navigation/4" ||
            modules.GetProperty("schema").GetString() != "patrol-modules/1" ||
            modules.GetProperty("origin").GetString() != "synthetic-modules/1") throw new JsonException();
        Columns(graph, "nodes", "ownAge ownKnown peerAge peerKnown claimAge claimKnown inverseHops degree here goal clue width height distance water fire breach combatHeat");
        Columns(graph, "scene", "ongoing timeLeft elapsed gap progressKnown progress pathKnown blocked final interval clueKnown clueAge duration confirmed covered issued");
        Columns(graph, "extra", "vitality vitalityKnown oxygen oxygenKnown legalCount anyFreshClaim ammoRatio isSniper isHeavy isGrenadier isMedic isAssault waterSafe");
        var p = graph.GetProperty("layers");
        encoder1 = new(p, "encoder1", 83, 128);
        encoder2 = new(p, "encoder2", 128, 64);
        graphContext = new(p, "graphContext", 64, 16);
        neighbor1 = new(p, "neighbor1", 68, 32);
        neighbor2 = new(p, "neighbor2", 64, 32);
        update = new(p, "update", 128, 64);
        reset = new(p, "reset", 128, 64);
        proposal = new(p, "proposal", 128, 64);
        fusion = new(p, "fusion", 160, 64);
        actor = new(p, "actor", 116, 32);
        score = new(p, "score", 32, 1);
        critic = new(p, "critic", 64, 32);
        value = new(p, "value", 32, 1);

        void Head(int slot, string name, string columns)
        {
            var h = modules.GetProperty("heads").GetProperty(name);
            Columns(h, "features", columns);
            heads[slot] = (new(h, "hidden", 104, 16), new(h, "score", 16, 1));
        }
        Head(0, "space", "localX localY absX absY travel links hops clearance");
        Head(1, "cooperation", "ownAge peerAge peerKnown claimAge claimKnown inverseHops confirmed covered");
        Head(2, "state", "vitality vitalityKnown oxygen oxygenKnown distance inverseHops blocked confirmed");
        Head(3, "interaction", "vitality vitalityKnown oxygen oxygenKnown dx absDy up progress");

        if (command is { } cmd)
        {
            if (cmd.GetProperty("schema").GetString() != "sector-command/2") throw new JsonException("command schema");
            Columns(cmd, "features", "hasIdle idleFrac ordDistGoal ordDistHome clueKnown clueConfirmed eliteHomeHops ordReport hasSniper targetHazard squadLowAmmo combatHeat");
            Columns(cmd, "actions", "hold_cover push_probe converge overwatch_regroup");
            var cl = cmd.GetProperty("layers");
            commandHead = (new(cl, "hidden", 108, 16), new(cl, "logits", 16, 4));
        }
    }

    internal sealed class Scratch
    {
        internal readonly double[] Scene = new double[16], Extra = new double[13],
            Hidden = new double[64], Fused = new double[64];
        internal double[] X = [], ContextNodes = [], First = [], G = [], Scores = [];
        internal int[] Region = [];
        internal double Value;
        internal void Reserve(int count)
        {
            if (count <= Scores.Length) return;
            X = new double[count * 18];
            ContextNodes = new double[count * 34];
            First = new double[count * 32];
            G = new double[count * 32];
            Scores = new double[count];
            Region = new int[count];
        }
        internal Span<double> Node(int i) => X.AsSpan(i * 18, 18);
    }

    // Divide each term before addition, in the reference traversal order.
    private static void Mean(double[] rows, ReadOnlySpan<int> ids, Span<double> output)
    {
        output.Clear();
        foreach (int id in ids)
        {
            int offset = id * output.Length;
            for (int j = 0; j < output.Length; j++) output[j] += rows[offset + j] / ids.Length;
        }
    }

    private static void Pool(double[] rows, int width, int here, int goal, ReadOnlySpan<int> region, Span<double> output)
    {
        rows.AsSpan(here * width, width).CopyTo(output);
        Mean(rows, region, output.Slice(width, width));
        var last = output.Slice(2 * width, width);
        if (goal < 0) last.Clear();
        else rows.AsSpan(goal * width, width).CopyTo(last);
    }

    private static void Aggregate(Layer layer, double[] rows, int width, int[][] links, double[] result)
    {
        Span<double> input = stackalloc double[68];
        var slice = input[..(width * 2)];
        for (int i = 0; i < links.Length; i++)
        {
            rows.AsSpan(i * width, width).CopyTo(slice);
            Mean(rows, links[i], slice.Slice(width, width));
            layer.Run(slice, result.AsSpan(i * 32, 32));
        }
    }

    internal void Forward(Scratch s, int[][] links)
    {
        int n = links.Length, here = 0, goal = -1, count = 0;
        for (int i = 0; i < n; i++)
        {
            var x = s.Node(i);
            if (x[6] > 0 || x[8] > 0) s.Region[count++] = i;
            if (x[8] == 1) here = i;
            if (x[9] == 1) goal = i;
        }
        var region = s.Region.AsSpan(0, count);
        Span<double> input = stackalloc double[160];
        Span<double> intermediate = stackalloc double[128];
        Span<double> enc = stackalloc double[64];
        s.Scene.CopyTo(input);
        Pool(s.X, 18, here, goal, region, input[16..]);
        s.Extra.CopyTo(input[70..]);
        encoder1.Run(input[..83], intermediate);
        encoder2.Run(intermediate, enc);
        graphContext.Run(enc, intermediate);
        for (int i = 0; i < n; i++)
        {
            var row = s.ContextNodes.AsSpan(i * 34, 34);
            s.Node(i).CopyTo(row);
            intermediate[..16].CopyTo(row[18..]);
        }
        Aggregate(neighbor1, s.ContextNodes, 34, links, s.First);
        Aggregate(neighbor2, s.First, 32, links, s.G);

        enc.CopyTo(input);
        s.Hidden.CopyTo(input[64..]);
        var z = intermediate[..64];
        var r = intermediate[64..];
        update.Run(input[..128], z, sigmoid: true);
        reset.Run(input[..128], r, sigmoid: true);
        for (int j = 0; j < 64; j++) input[64 + j] = r[j] * s.Hidden[j];
        proposal.Run(input[..128], r);
        for (int j = 0; j < 64; j++) s.Hidden[j] += z[j] * (r[j] - s.Hidden[j]);

        s.Hidden.CopyTo(input);
        Pool(s.G, 32, here, goal, region, input[64..]);
        fusion.Run(input, s.Fused);
        s.Fused.CopyTo(input);
        for (int i = 0; i < n; i++)
        {
            s.G.AsSpan(i * 32, 32).CopyTo(input[64..]);
            var x = s.Node(i);
            x.CopyTo(input[96..]);
            input[114] = x[9];
            input[115] = x[10] * (1 - x[9]);
            actor.Run(input[..116], intermediate);
            s.Scores[i] = score.Linear(intermediate);
        }
        critic.Run(s.Fused, intermediate);
        s.Value = value.Linear(intermediate);
    }

    internal double Score(int slot, Scratch s, int node, ReadOnlySpan<double> local)
    {
        Span<double> input = stackalloc double[104];
        Span<double> hidden = stackalloc double[16];
        s.Fused.CopyTo(input);
        s.G.AsSpan(node * 32, 32).CopyTo(input[64..]);
        local.CopyTo(input[96..]);
        var head = heads[slot];
        head.Hidden.Run(input, hidden);
        return head.Score.Linear(hidden);
    }

    internal int Command(Scratch s, int node, ReadOnlySpan<double> local)
    {
        if (commandHead is not { } head) return -1;
        Span<double> input = stackalloc double[108];
        Span<double> hidden = stackalloc double[16];
        Span<double> logits = stackalloc double[4];
        s.Fused.CopyTo(input);
        s.G.AsSpan(node * 32, 32).CopyTo(input[64..]);
        local.CopyTo(input[96..]);
        head.Hidden.Run(input, hidden);
        head.Logits.LinearVec(hidden, logits);
        int best = 0;
        for (int i = 1; i < 4; i++) if (logits[i] > logits[best]) best = i;
        return best;
    }
}
