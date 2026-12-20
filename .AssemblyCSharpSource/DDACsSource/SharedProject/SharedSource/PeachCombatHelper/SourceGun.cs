using Barotrauma.Items.Components;

namespace PeachCombatHelper;

/// <summary>
/// Finds the gun item behind an attack's source item.
/// Ported from HelperFunctions.lua (AfflictionHelper.FindSourceGun), shared by the chip and
/// limb-damage modules.
///
/// Projectiles report the projectile item as their source, so the launcher is the gun; direct and
/// hitscan attacks report the weapon itself. The Lua version cached results in a weak table; two
/// component lookups on an already-cached item are cheap enough that no cache is used here.
/// </summary>
internal static class SourceGun
{
    internal static Item? Find(Item? source)
    {
        if (source is null || source.Removed) { return null; }

        Item? launcher = source.GetComponent<Projectile>()?.Launcher;
        if (launcher is not null && !launcher.Removed) { return launcher; }

        // The Lua original also probed "SwitchableRangedWeapon", which does not exist in 1.15.
        return source.GetComponent<RangedWeapon>() is not null ? source : null;
    }
}
