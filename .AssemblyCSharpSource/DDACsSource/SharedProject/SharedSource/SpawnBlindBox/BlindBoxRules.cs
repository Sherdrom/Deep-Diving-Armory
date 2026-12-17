using System.Xml.Linq;

namespace SpawnBlindBox;

/// <summary>
/// Weighted equipment pools declared inside an NPC itemset:
/// <code>
/// &lt;ItemSet commonness="100"&gt;
///   &lt;Item identifier="idcard" equip="true" /&gt;
///   &lt;DeepBlindBox deep_rolls="1"&gt;
///     &lt;DeepPrize deep_weight="50"&gt;
///       &lt;Item identifier="deep_m1" equip="true"&gt;
///         &lt;Item identifier="deep_plate_metal_6" /&gt;
///       &lt;/Item&gt;
///     &lt;/DeepPrize&gt;
///     &lt;DeepPrize deep_weight="50" /&gt;
///   &lt;/DeepBlindBox&gt;
/// &lt;/ItemSet&gt;
/// </code>
/// Ported from Lua/Scripts/PeachTechnology/SpawnBlindBox.lua. The Lua version spawned the prizes when a
/// supply crate broke; here the same pools are rolled while the NPC is created, and every prize is spawned
/// by HumanPrefab.InitializeItem so the native item XML semantics (equip, nesting, deep_loadoutammo) apply.
/// Nested &lt;Item&gt; elements replace the Lua "contains" table, multiple &lt;Item&gt; children replace "bundle",
/// and an empty &lt;DeepPrize&gt; is the Lua empty bundle (a roll that grants nothing).
/// </summary>
internal static class BlindBoxRules
{
    internal const string LogPrefix = "[SpawnBlindBox] ";
    internal const string BlindBoxElement = "DeepBlindBox";
    internal const string PrizeElement = "DeepPrize";
    internal const string RollsAttribute = "deep_rolls";
    internal const string WeightAttribute = "deep_weight";

    private static ConditionalWeakTable<HumanPrefab, Sheet> _sheets = new();
    private static string _lastSignature = string.Empty;

    /// <summary>Pools of one human prefab, keyed by the underlying itemset element.</summary>
    internal sealed class Sheet
    {
        internal readonly Dictionary<XElement, Pool> Pools = new();
    }

    /// <summary>One blind box: <c>deep_rolls</c> independent draws, each yielding one prize array.</summary>
    internal sealed class Pool
    {
        internal readonly int Rolls;
        internal readonly float TotalWeight;
        internal readonly float[] Weights;
        internal readonly ContentXElement[][] Prizes;

        internal Pool(int rolls, float totalWeight, float[] weights, ContentXElement[][] prizes)
        {
            Rolls = rolls;
            TotalWeight = totalWeight;
            Weights = weights;
            Prizes = prizes;
        }

        /// <summary>Weighted draw. Returns an empty array for an empty prize, or null when the pool is unusable.</summary>
        internal ContentXElement[]? Pick(Rand.RandSync randSync)
        {
            if (TotalWeight <= 0f) { return null; }

            float roll = Rand.Range(0f, TotalWeight, randSync);
            float accumulated = 0f;
            for (int i = 0; i < Weights.Length; i++)
            {
                accumulated += Weights[i];
                if (roll < accumulated) { return Prizes[i]; }
            }
            return Prizes[Prizes.Length - 1];
        }
    }

    /// <summary>Lazily parses (and caches) the pools of a human prefab; used by the GiveItems prefix.</summary>
    internal static Sheet GetOrBuild(HumanPrefab prefab) => _sheets.GetValue(prefab, Build);

    /// <summary>Releases cached prefab associations so plugin unload can reclaim this AssemblyLoadContext.</summary>
    internal static void Clear()
    {
        _sheets.Clear();
        _lastSignature = string.Empty;
    }

    /// <summary>
    /// Rebuilds every cache after a content load or hot reload. NPC sets from packages loaded after ours
    /// only exist by round start, so this runs there too.
    /// </summary>
    internal static void Warm()
    {
        _sheets = new ConditionalWeakTable<HumanPrefab, Sheet>();

        int prefabCount = 0;
        int poolCount = 0;
        var labels = new List<string>();
        foreach (NPCSet set in NPCSet.Sets)
        {
            foreach (HumanPrefab human in set.Humans)
            {
                Sheet sheet = GetOrBuild(human);
                if (sheet.Pools.Count == 0) { continue; }
                prefabCount++;
                poolCount += sheet.Pools.Count;
                labels.Add($"{human.Identifier.Value}={sheet.Pools.Count}");
            }
        }

        labels.Sort(StringComparer.OrdinalIgnoreCase);
        string signature = string.Join("; ", labels);
        if (signature == _lastSignature) { return; }
        _lastSignature = signature;

        DebugConsole.NewMessage(poolCount > 0
            ? $"{LogPrefix}{poolCount} blind box pool(s) on {prefabCount} NPC prefab(s)."
            : $"{LogPrefix}no NPC itemset defines a <{BlindBoxElement}> element.");
    }

    private static Sheet Build(HumanPrefab prefab)
    {
        var sheet = new Sheet();
        foreach (var itemset in prefab.ItemSets)
        {
            if (itemset.element is null) { continue; }
            foreach (ContentXElement element in itemset.element.GetChildElements(BlindBoxElement))
            {
                Pool? pool = ParsePool(element, prefab);
                if (pool is not null) { sheet.Pools[element.Element] = pool; }
            }
        }
        return sheet;
    }

    private static Pool? ParsePool(ContentXElement element, HumanPrefab prefab)
    {
        int rolls = element.GetAttributeInt(RollsAttribute, 1);
        if (rolls < 0) { rolls = 0; }

        var prizes = new List<ContentXElement[]>();
        var weights = new List<float>();
        float totalWeight = 0f;
        bool sawPrize = false;
        foreach (ContentXElement prize in element.GetChildElements(PrizeElement))
        {
            sawPrize = true;
            float weight = prize.GetAttributeFloat(WeightAttribute, 1f);
            if (!float.IsFinite(weight) || weight <= 0f) { continue; }
            prizes.Add(prize.GetChildElements("item").ToArray());
            weights.Add(weight);
            totalWeight += weight;
        }

        if (!sawPrize)
        {
            DebugConsole.ThrowError(
                $"{LogPrefix}the blind box on NPC \"{prefab.Identifier}\" has no <{PrizeElement}> element; ignored.",
                contentPackage: element.ContentPackage);
            return null;
        }
        if (prizes.Count == 0 || totalWeight <= 0f)
        {
            DebugConsole.ThrowError(
                $"{LogPrefix}the blind box on NPC \"{prefab.Identifier}\" has no prize with a positive " +
                $"{WeightAttribute}; ignored.",
                contentPackage: element.ContentPackage);
            return null;
        }

        return new Pool(rolls, totalWeight, weights.ToArray(), prizes.ToArray());
    }
}
