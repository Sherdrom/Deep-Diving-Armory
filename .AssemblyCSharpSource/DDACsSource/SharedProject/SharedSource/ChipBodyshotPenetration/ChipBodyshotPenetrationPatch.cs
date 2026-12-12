namespace ChipBodyshotPenetration;

/// <summary>
/// Adds penetration to attacks fired from a gun that holds the bodyshot chip.
/// Ported from Lua/Scripts/PeachTechnology/ChipBodyshotPenetration.lua.
///
/// Penetration is the last parameter of <c>Character.ApplyAttack</c>, so the prefix rewrites it by
/// reference; the value only reaches the damage path when the attack names a limb, exactly like the
/// Lua version, which also only wrote the parameter. The base penetration still comes from the item
/// XML (RangedWeapon.Penetration), this only adds the chip's flat bonus on top.
/// </summary>
internal static class ChipBodyshotPenetrationPatch
{
    private const string LogPrefix = "[ChipBodyshotPenetration] ";

    internal static void Install(Harmony harmony)
    {
        MethodInfo? target = AccessTools.DeclaredMethod(typeof(Character), "ApplyAttack",
            [typeof(Character), typeof(Vector2), typeof(Attack), typeof(float), typeof(Vector2),
             typeof(bool), typeof(Limb), typeof(float)]);
        if (target is null)
        {
            DebugConsole.ThrowError(LogPrefix + "Character.ApplyAttack not found; the chip no longer adds penetration.");
            return;
        }

        harmony.Patch(target, prefix: new HarmonyMethod(typeof(ChipBodyshotPenetrationPatch), nameof(AddChipPenetration)));
        DebugConsole.NewMessage(LogPrefix + $"chip={ChipBodyshotPenetrationRule.ChipIdentifier} " +
            $"bonus=+{ChipBodyshotPenetrationRule.PenetrationBonus:0.0##} on {ChipBodyshotPenetrationRule.GunsmithTag} weapons.");
    }

    private static void AddChipPenetration(Attack? attack, ref float penetration)
    {
        Item? gun = PeachCombatHelper.SourceGun.Find(attack?.SourceItem);
        if (gun is null || !gun.HasTag(ChipBodyshotPenetrationRule.RequiredTag)) { return; }
        if (!ChipBodyshotPenetrationRule.ContainsChip(gun)) { return; }

        penetration += ChipBodyshotPenetrationRule.PenetrationBonus;
    }
}
