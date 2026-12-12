namespace ChipBodyshotPenetration;

/// <summary>
/// Rule for the bodyshot chip (<c>chip_bodyshot</c>): while the chip sits in a gunsmith gun's own
/// inventory, attacks from that gun gain one level of penetration.
/// Ported from Lua/Scripts/PeachTechnology/ChipBodyshotPenetration.lua.
///
/// Nothing is cached on purpose: pulling the chip out has to take effect on the very next hit, so
/// the inventory is scanned per attack (the Lua original did the same).
/// </summary>
internal static class ChipBodyshotPenetrationRule
{
    internal const string ChipIdentifier = "chip_bodyshot";
    internal const string GunsmithTag = "gunsmith";
    internal const float PenetrationBonus = 0.1f;

    internal static readonly Identifier Chip = new(ChipIdentifier);
    internal static readonly Identifier RequiredTag = new(GunsmithTag);

    /// <summary>Whether the gun's own inventory (or, without one, its contained items) holds the chip.</summary>
    internal static bool ContainsChip(Item gun)
    {
        // Same fallback as Lua's "inventory and inventory.AllItems or item.ContainedItems": an empty
        // inventory is still used, ContainedItems only covers items that cannot hold anything.
        IEnumerable<Item> contained = gun.OwnInventory is { } inventory ? inventory.AllItems : gun.ContainedItems;

        foreach (Item item in contained)
        {
            if (item is null || item.Removed) { continue; }
            if (item.Prefab.Identifier == ChipIdentifier) { return true; }
        }

        return false;
    }
}
