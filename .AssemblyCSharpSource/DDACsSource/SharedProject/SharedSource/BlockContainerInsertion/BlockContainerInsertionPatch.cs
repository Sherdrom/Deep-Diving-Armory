using Barotrauma.Items.Components;

namespace BlockContainerInsertion;

/// <summary>
/// Blocks inserting an item into the containers listed by its <c>deep_blockedcontainers</c> attribute
/// (see <see cref="BlockContainerInsertionRules"/>).
/// Ported from Lua/Scripts/PeachTechnology/BlockContainerInsertion.lua.
///
/// Both instance overloads of <see cref="ItemContainer.CanBeContained"/> are patched: they are the single
/// gate of every actual insertion path (ItemInventory.FindAllowedSlot / CanBePutInSlot), which covers
/// client drag prediction, server authority, bot AI and cargo placement. The ItemPrefab overloads stay
/// untouched: they only answer UI / spawn pre-queries and never decide an insertion.
/// </summary>
internal static class BlockContainerInsertionPatch
{
    private const string LogPrefix = "[BlockContainerInsertion] ";

    internal static void Install(Harmony harmony)
    {
        MethodInfo? anySlot = AccessTools.DeclaredMethod(typeof(ItemContainer), "CanBeContained", [typeof(Item)]);
        if (anySlot is null)
        {
            DebugConsole.ThrowError(LogPrefix + "ItemContainer.CanBeContained(Item) not found; insertion blocking is disabled.");
        }
        else
        {
            harmony.Patch(anySlot, prefix: new HarmonyMethod(typeof(BlockContainerInsertionPatch), nameof(BlockInsertion)));
        }

        MethodInfo? oneSlot = AccessTools.DeclaredMethod(typeof(ItemContainer), "CanBeContained",
            [typeof(Item), typeof(int)]);
        if (oneSlot is null)
        {
            DebugConsole.ThrowError(LogPrefix +
                "ItemContainer.CanBeContained(Item, int) not found; slot-targeted insertion blocking is disabled.");
        }
        else
        {
            harmony.Patch(oneSlot, prefix: new HarmonyMethod(typeof(BlockContainerInsertionPatch), nameof(BlockInsertion)));
        }

        if (anySlot is null && oneSlot is null) { return; }
        DebugConsole.NewMessage(LogPrefix +
            "items follow the deep_blockedcontainers attribute of their XML definition; listed containers reject them.");
    }

    private static bool BlockInsertion(ItemContainer __instance, Item? item, ref bool __result)
    {
        if (item is null) { return true; }
        if (!BlockContainerInsertionRules.TryGet(item.Prefab.UintIdentifier, out Identifier[] blocked)) { return true; }

        Item? container = __instance.Item;
        if (container is null) { return true; }

        Identifier containerId = container.Prefab.Identifier;
        for (int i = 0; i < blocked.Length; i++)
        {
            if (blocked[i] == containerId)
            {
                __result = false;
                return false;
            }
        }
        return true;
    }
}
