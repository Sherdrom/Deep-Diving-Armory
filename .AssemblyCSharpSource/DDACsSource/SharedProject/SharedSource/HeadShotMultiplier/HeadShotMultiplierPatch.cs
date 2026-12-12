namespace HeadShotMultiplier;

/// <summary>
/// Scales the afflictions of a head hit by the multipliers tagged on the hit source.
/// Ported from Lua/Scripts/PeachTechnology/HeadShotMultiplier.lua.
///
/// ApplyAttack records the multipliers of the source item (ammo carries
/// <c>deep_headshot_&lt;affliction&gt;_&lt;multiplier&gt;</c> tags) and AddLimbAffliction consumes
/// them one by one, so one attack with several afflictions scales each of them exactly once. The
/// record is dropped by the postfix and by a finalizer, replacing the Lua After hook, which did not
/// run when an earlier prefix cancelled the hit.
///
/// Resistance is compensated like Lua: the strength is divided by (1 - resistance), because the
/// engine multiplies by that factor afterwards, so the effective damage matches the tagged
/// multiplier. Near-total resistance (divisor &lt;= 0.001) skips the compensation, and
/// <see cref="HeadShotMultiplierRule.BypassResistance"/> forces that behaviour for every hit.
/// </summary>
internal static class HeadShotMultiplierPatch
{
    private const string LogPrefix = "[HeadShotMultiplier] ";

    /// <summary>Which of the profile's afflictions this attack already consumed.</summary>
    private readonly record struct PendingHit(HeadShotMultiplierRule.AfflictionMultipliers Profile, ulong Consumed);

    /// <summary>Keyed by Character.ID; a record only lives for the duration of one ApplyAttack.</summary>
    private static readonly Dictionary<ushort, PendingHit> Pending = [];

    internal static void Install(Harmony harmony)
    {
        MethodInfo? applyAttack = AccessTools.DeclaredMethod(typeof(Character), "ApplyAttack",
            [typeof(Character), typeof(Vector2), typeof(Attack), typeof(float), typeof(Vector2),
             typeof(bool), typeof(Limb), typeof(float)]);
        if (applyAttack is null)
        {
            DebugConsole.ThrowError(LogPrefix + "Character.ApplyAttack not found; headshot multipliers are disabled.");
            return;
        }

        MethodInfo? addAffliction = AccessTools.DeclaredMethod(typeof(CharacterHealth), "AddLimbAffliction",
            [typeof(Limb), typeof(Affliction), typeof(bool), typeof(bool)]);
        if (addAffliction is null)
        {
            DebugConsole.ThrowError(LogPrefix + "CharacterHealth.AddLimbAffliction not found; headshot multipliers are disabled.");
            return;
        }

        harmony.Patch(applyAttack,
            prefix: new HarmonyMethod(typeof(HeadShotMultiplierPatch), nameof(RecordHit)),
            postfix: new HarmonyMethod(typeof(HeadShotMultiplierPatch), nameof(DropHit)),
            finalizer: new HarmonyMethod(typeof(HeadShotMultiplierPatch), nameof(DropHitOnFault)));
        harmony.Patch(addAffliction, prefix: new HarmonyMethod(typeof(HeadShotMultiplierPatch), nameof(ScaleAffliction)));

        DebugConsole.NewMessage($"{LogPrefix}head hits scale tagged afflictions " +
            $"({(HeadShotMultiplierRule.BypassResistance ? "resistance bypassed" : "resistance compensated")}).");
    }

    /// <summary>Called from Plugin.ClearRound; pending records never outlive a round anyway.</summary>
    internal static void Clear()
    {
        Pending.Clear();
        HeadShotMultiplierRule.ClearCache();
    }

    private static void RecordHit(Character __instance, Attack? attack, Limb? targetLimb)
    {
        // A stale record from a cancelled attack must not leak into this hit.
        Pending.Remove(__instance.ID);

        if (targetLimb is null || targetLimb.type != LimbType.Head) { return; }

        Item? source = attack?.SourceItem;
        if (source is null || source.Removed) { return; }

        HeadShotMultiplierRule.AfflictionMultipliers? profile = HeadShotMultiplierRule.Get(source.Tags);
        if (profile is null) { return; }

        Pending[__instance.ID] = new PendingHit(profile, 0UL);
    }

    private static void DropHit(Character __instance) => Pending.Remove(__instance.ID);

    /// <summary>A finalizer still runs when the original throws, where the postfix is skipped.</summary>
    private static Exception? DropHitOnFault(Character __instance, Exception? __exception)
    {
        if (__exception is not null) { Pending.Remove(__instance.ID); }
        return __exception;
    }

    private static void ScaleAffliction(CharacterHealth __instance, Limb? limb, Affliction? newAffliction)
    {
        Character? character = __instance.Character;
        if (character is null || limb is null) { return; }
        if (!Pending.TryGetValue(character.ID, out PendingHit hit)) { return; }

        AfflictionPrefab? prefab = newAffliction?.Prefab;
        if (prefab is null) { return; }

        int index = hit.Profile.IndexOf(prefab.Identifier.Value);
        if (index < 0) { return; }

        ulong bit = 1UL << index;
        if ((hit.Consumed & bit) != 0) { return; }

        // Consume first: one tag must not scale the same affliction twice within one attack.
        ulong consumed = hit.Consumed | bit;
        if (consumed == hit.Profile.AllMask)
        {
            Pending.Remove(character.ID);
        }
        else
        {
            Pending[character.ID] = hit with { Consumed = consumed };
        }

        float multiplier = hit.Profile.MultiplierAt(index);
        float oldStrength = newAffliction!.Strength;
        float resistance = __instance.GetResistance(prefab, limb.type);
        float divisor = 1f - resistance;

        newAffliction.Strength = HeadShotMultiplierRule.BypassResistance || divisor <= 0.001f
            ? oldStrength * multiplier
            : oldStrength * multiplier / divisor;
    }
}
