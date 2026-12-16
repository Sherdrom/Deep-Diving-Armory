namespace ChipBodyshotPenetration;

/// <summary>
/// Applies the <c>deep_adjustpenetration</c> item attribute to attacks fired from a gunsmith gun that
/// carries such an item in its own inventory (the bodyshot chip is one of them).
/// Converted from the hardcoded chip_bodyshot +0.1 rule (Lua/Scripts/PeachTechnology/
/// ChipBodyshotPenetration.lua).
///
/// Penetration is the last parameter of <c>Character.ApplyAttack</c>, so the prefix rewrites it by
/// reference; the value only reaches the damage path when the attack names a limb, exactly like the
/// Lua version. The base penetration is whatever the caller passes (Attack.DoDamageToLimb passes
/// Attack.Penetration + RangedWeapon.Penetration); this only adds the installed item's value.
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
            DebugConsole.ThrowError(LogPrefix + "Character.ApplyAttack not found; installed items no longer adjust penetration.");
            return;
        }

        harmony.Patch(target, prefix: new HarmonyMethod(typeof(ChipBodyshotPenetrationPatch), nameof(AdjustPenetration)));
        DebugConsole.NewMessage(LogPrefix + "penetration is adjusted by the deep_adjustpenetration item XML attribute on " +
            $"{ChipBodyshotPenetrationRules.GunsmithTag} weapons.");
        // Do NOT Warm() here: this package's XML loads after PluginInfo.xml; warm in OnContentLoaded/RoundStarted.
    }

    private static void AdjustPenetration(Attack? attack, ref float penetration)
    {
        Item? gun = PeachCombatHelper.SourceGun.Find(attack?.SourceItem);
        if (gun is null || !gun.HasTag(ChipBodyshotPenetrationRules.GunsmithTag)) { return; }

        float adjustment = ChipBodyshotPenetrationRules.GetAdjustment(gun);
        if (adjustment == 0f) { return; }

        // Limb.AddDamage feeds this into Lerp(damageModifier, 1, penetration). Keep the result in
        // [0,1]: a negative value still subtracts from the base penetration (an AP round's
        // Attack.Penetration + RangedWeapon.Penetration) but can never push the final multiplier
        // negative, which would reduce already-existing afflictions through the stacking branch of
        // CharacterHealth.AddLimbAffliction. The upper bound stops typos from exceeding full
        // penetration.
        penetration = Math.Clamp(penetration + adjustment, 0f, 1f);
    }
}
