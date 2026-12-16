using System.Xml.Linq;

namespace SpawnBlindBox;

/// <summary>
/// Rolls the &lt;DeepBlindBox&gt; pools of the itemset an NPC spawns with (see <see cref="BlindBoxRules"/>).
/// Ported from Lua/Scripts/PeachTechnology/SpawnBlindBox.lua.
///
/// HumanPrefab.GiveItems picks one weighted &lt;ItemSet&gt; and spawns every &lt;Item&gt; it contains, ignoring
/// unknown elements. The prefix reproduces that pick and walks the itemset in document order: plain
/// &lt;Item&gt; elements and the prizes of each &lt;DeepBlindBox&gt; both go through HumanPrefab.InitializeItem, so
/// equip slots, nested containers, network events and the deep_loadoutammo fill stay native.
///
/// The prefab is only taken over when it declares a blind box; every other NPC keeps the vanilla path.
/// Draws use the randSync the game passes in, so the client and the server roll the same prize.
/// </summary>
internal static class BlindBoxPatch
{
    private const string ItemElement = "item";
    private const string AmountAttribute = "amount";

    internal static void Install(Harmony harmony)
    {
        MethodInfo? giveItems = AccessTools.DeclaredMethod(typeof(HumanPrefab), nameof(HumanPrefab.GiveItems),
            [typeof(Character), typeof(Submarine), typeof(WayPoint), typeof(Rand.RandSync), typeof(bool)]);
        if (giveItems is null)
        {
            DebugConsole.ThrowError(BlindBoxRules.LogPrefix + "HumanPrefab.GiveItems not found; blind boxes are disabled.");
            return;
        }

        harmony.Patch(giveItems, prefix: new HarmonyMethod(typeof(BlindBoxPatch), nameof(GiveItemsPrefix)));
        DebugConsole.NewMessage(BlindBoxRules.LogPrefix +
            "NPC itemsets roll their <DeepBlindBox> pools on spawn; the supply crates are no longer needed.");
    }

    private static bool GiveItemsPrefix(HumanPrefab __instance, Character character, Submarine submarine,
        WayPoint? spawnPoint, Rand.RandSync randSync, bool createNetworkEvents, ref bool __result)
    {
        BlindBoxRules.Sheet sheet = BlindBoxRules.GetOrBuild(__instance);
        if (sheet.Pools.Count == 0) { return true; }

        List<(ContentXElement element, float commonness)> sets = __instance.ItemSets;
        if (sets is null || sets.Count == 0)
        {
            __result = false;
            return false;
        }

        ContentXElement? itemset = ToolBox.SelectWeightedRandom(sets, static set => set.commonness, randSync).element;
        if (itemset is null)
        {
            __result = true;
            return false;
        }

        ContentPackage? package = itemset.ContentPackage;
        foreach (XElement child in itemset.Element.Elements())
        {
            if (string.Equals(child.Name.LocalName, ItemElement, StringComparison.OrdinalIgnoreCase))
            {
                Spawn(new ContentXElement(package, child), character, submarine, __instance, spawnPoint, createNetworkEvents);
            }
            else if (sheet.Pools.TryGetValue(child, out BlindBoxRules.Pool? pool))
            {
                for (int roll = 0; roll < pool.Rolls; roll++)
                {
                    ContentXElement[]? prize = pool.Pick(randSync);
                    if (prize is null || prize.Length == 0) { continue; }
                    for (int i = 0; i < prize.Length; i++)
                    {
                        Spawn(prize[i], character, submarine, __instance, spawnPoint, createNetworkEvents);
                    }
                }
            }
        }

        __result = true;
        return false;
    }

    private static void Spawn(ContentXElement entry, Character character, Submarine submarine,
        HumanPrefab humanPrefab, WayPoint? spawnPoint, bool createNetworkEvents)
    {
        int amount = entry.GetAttributeInt(AmountAttribute, 1);
        for (int i = 0; i < amount; i++)
        {
            HumanPrefab.InitializeItem(character, entry, submarine, humanPrefab, spawnPoint,
                parentItem: null, createNetworkEvents: createNetworkEvents);
        }
    }
}
