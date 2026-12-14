namespace Hs3000ExoskeletonLock;

/// <summary>
/// HS-3000 grip lock (ported from Lua/Scripts/PeachTechnology/Hs3000ExoskeletonLock.lua).
///
/// A. <c>CharacterInventory.CanBePutInSlot(Item, int, bool, bool)</c> is the single gate used by
///    drag &amp; drop, TryPutItem, FindAllowedSlot and slot swapping. The prefix rejects
///    deep_hs3000 for hand slots unless the exoskeleton is worn, which covers both the client's
///    local prediction and the server's authoritative check.
/// B. <c>CharacterInventory.RemoveItem(Item, bool)</c> is reached by unequip, Item.Remove and
///    Item.Drop. The postfix drops held deep_hs3000 once the exoskeleton leaves the inventory,
///    on the authoritative side only, so the two ends cannot drop twice.
/// </summary>
internal static class Hs3000ExoskeletonLockPatch
{
    private const string LogPrefix = "[Hs3000ExoskeletonLock] ";

    internal static void Install(Harmony harmony)
    {
        InstallSlotGuard(harmony);
        InstallDropOnUnequip(harmony);
    }

    private static void InstallSlotGuard(Harmony harmony)
    {
        // Two CanBePutInSlot overloads exist; pick the Item one.
        MethodInfo? target = AccessTools.DeclaredMethod(typeof(CharacterInventory), "CanBePutInSlot",
            [typeof(Item), typeof(int), typeof(bool), typeof(bool)]);
        if (target is null)
        {
            DebugConsole.ThrowError(LogPrefix + "CharacterInventory.CanBePutInSlot not found; deep_hs3000 can be held without the exoskeleton.");
            return;
        }

        harmony.Patch(target, prefix: new HarmonyMethod(typeof(Hs3000ExoskeletonLockPatch), nameof(RequireExoskeleton)));
    }

    private static void InstallDropOnUnequip(Harmony harmony)
    {
        MethodInfo? target = AccessTools.DeclaredMethod(typeof(CharacterInventory), "RemoveItem",
            [typeof(Item), typeof(bool)]);
        if (target is null)
        {
            DebugConsole.ThrowError(LogPrefix + "CharacterInventory.RemoveItem(Item, bool) not found; held deep_hs3000 stays in hand after unequipping.");
            return;
        }

        harmony.Patch(target, postfix: new HarmonyMethod(typeof(Hs3000ExoskeletonLockPatch), nameof(DropWhenExoskeletonRemoved)));
        DebugConsole.NewMessage(LogPrefix + $"deep_hs3000 requires {Hs3000ExoskeletonLockRule.RequiredOuterClothes} to be held.");
    }

    /// <summary>False rejects the insertion (= Lua's PreventExecution + return false).</summary>
    private static bool RequireExoskeleton(CharacterInventory __instance, Item? item, int i, ref bool __result)
    {
        if (item is null || item.Removed) { return true; }
        if (!Hs3000ExoskeletonLockRule.IsLockedItem(item.Prefab.Identifier)) { return true; }
        if (!__instance.IsHandSlot(i)) { return true; }

        if (__instance.Owner is Character owner
            && !owner.Removed
            && Hs3000ExoskeletonLockRule.WearsUnlockItem(owner))
        {
            return true;
        }

        __result = false;
        return false;
    }

    private static void DropWhenExoskeletonRemoved(CharacterInventory __instance, Item? item)
    {
        if (item is null) { return; }
        if (!Hs3000ExoskeletonLockRule.IsUnlockItem(item.Prefab.Identifier)) { return; }
#if !SERVER
        // Mirrors Lua's "SERVER or not Game.IsMultiplayer": the server is authoritative, the
        // client build only acts in single player.
        if (GameMain.IsMultiplayer) { return; }
#endif
        if (__instance.Owner is not Character owner) { return; }
        // Removing a spare exoskeleton from a pocket/hand must not drop HS-3000 while one is still worn.
        if (Hs3000ExoskeletonLockRule.WearsUnlockItem(owner)) { return; }

        DropLockedItemsInHands(owner);
    }

    private static void DropLockedItemsInHands(Character character)
    {
        if (character.Removed || character.IsDead) { return; }

        CharacterInventory? inventory = character.Inventory;
        if (inventory is null) { return; }

        // Drop re-enters this postfix with the locked item, which returns early above.
        TryDropFromHand(inventory, character, InvSlotType.RightHand);
        TryDropFromHand(inventory, character, InvSlotType.LeftHand);
    }

    private static void TryDropFromHand(CharacterInventory inventory, Character character, InvSlotType handSlot)
    {
        Item? held = inventory.GetItemInLimbSlot(handSlot);
        if (held is null || held.Removed) { return; }
        if (!Hs3000ExoskeletonLockRule.IsLockedItem(held.Prefab.Identifier)) { return; }
        if (held.ParentInventory != inventory) { return; }

        held.Drop(character);
    }
}
