namespace Hs3000ExoskeletonLock;

/// <summary>
/// Grip-lock rules (ported from Lua/Scripts/PeachTechnology/Hs3000ExoskeletonLock.lua):
/// deep_hs3000 may only be held while deep_exoskeleton_ast_rivet is worn in the OuterClothes
/// slot. Bags and the any-slot are unaffected.
/// </summary>
internal static class Hs3000ExoskeletonLockRule
{
    internal const string LockedItem = "deep_hs3000";
    internal const string RequiredOuterClothes = "deep_exoskeleton_ast_rivet";

    // Identifier equality is OrdinalIgnoreCase and allocation free.
    internal static bool IsLockedItem(Identifier identifier) => identifier == LockedItem;

    internal static bool IsUnlockItem(Identifier identifier) => identifier == RequiredOuterClothes;

    internal static bool WearsUnlockItem(Character? character)
    {
        CharacterInventory? inventory = character?.Inventory;
        if (inventory is null) { return false; }

        Item? worn = inventory.GetItemInLimbSlot(InvSlotType.OuterClothes);
        return worn is not null && !worn.Removed && IsUnlockItem(worn.Prefab.Identifier);
    }
}
