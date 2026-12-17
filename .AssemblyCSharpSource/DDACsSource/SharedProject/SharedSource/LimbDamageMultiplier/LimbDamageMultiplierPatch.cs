namespace LimbDamageMultiplier;

/// <summary>
/// Scales gunshot wounds on configured limbs for configured weapons.
/// Ported from Lua/Scripts/PeachTechnology/LimbDamageMultiplier.lua.
///
/// ApplyAttack resolves the firing gun (projectiles report their launcher) and records the profile
/// when the hit lands on a configured limb; AddLimbAffliction then multiplies the configured
/// afflictions and consumes them one by one. Unlike the headshot module there is no resistance
/// compensation: the engine's resistance step still applies afterwards, exactly like Lua.
///
/// The record is dropped by the postfix and by a finalizer, so it can never outlive its attack.
/// </summary>
internal static class LimbDamageMultiplierPatch
{
    private const string LogPrefix = "[LimbDamageMultiplier] ";

    /// <summary>Which of the profile's afflictions this attack already consumed.</summary>
    private readonly record struct PendingHit(LimbDamageMultiplierRules.Profile Profile, LimbType Limb, ulong Consumed);

    /// <summary>Keyed by Character.ID; a record only lives for the duration of one ApplyAttack.</summary>
    private static readonly Dictionary<ushort, PendingHit> Pending = [];

    internal static void Install(Harmony harmony)
    {
        MethodInfo? applyAttack = AccessTools.DeclaredMethod(typeof(Character), "ApplyAttack",
            [typeof(Character), typeof(Vector2), typeof(Attack), typeof(float), typeof(Vector2),
             typeof(bool), typeof(Limb), typeof(float)]);
        if (applyAttack is null)
        {
            DebugConsole.ThrowError(LogPrefix + "Character.ApplyAttack not found; limb multipliers are disabled.");
            return;
        }

        MethodInfo? addAffliction = AccessTools.DeclaredMethod(typeof(CharacterHealth), "AddLimbAffliction",
            [typeof(Limb), typeof(Affliction), typeof(bool), typeof(bool)]);
        if (addAffliction is null)
        {
            DebugConsole.ThrowError(LogPrefix + "CharacterHealth.AddLimbAffliction not found; limb multipliers are disabled.");
            return;
        }

        harmony.Patch(applyAttack,
            prefix: new HarmonyMethod(typeof(LimbDamageMultiplierPatch), nameof(RecordHit)),
            postfix: new HarmonyMethod(typeof(LimbDamageMultiplierPatch), nameof(DropHit)),
            finalizer: new HarmonyMethod(typeof(LimbDamageMultiplierPatch), nameof(DropHitOnFault)));
        harmony.Patch(addAffliction, prefix: new HarmonyMethod(typeof(LimbDamageMultiplierPatch), nameof(ScaleAffliction)));

        DebugConsole.NewMessage(LogPrefix +
            "limb damage multipliers are driven by the DeepLimbDamageMultiplier item XML element.");
    }

    /// <summary>Called from Plugin.ClearRound; pending records never outlive a round anyway.</summary>
    internal static void Clear() => Pending.Clear();

    private static void RecordHit(Character __instance, Attack? attack, Limb? targetLimb)
    {
        // A stale record from a cancelled attack must not leak into this hit.
        Pending.Remove(__instance.ID);

        if (__instance.Removed || targetLimb is null) { return; }

        Item? gun = PeachCombatHelper.SourceGun.Find(attack?.SourceItem);
        if (gun?.Prefab is null) { return; }
        if (!LimbDamageMultiplierRules.TryGet(gun.Prefab.UintIdentifier, out LimbDamageMultiplierRules.Profile profile)) { return; }
        if (!profile.AffectsLimb(targetLimb.type)) { return; }

        Pending[__instance.ID] = new PendingHit(profile, targetLimb.type, 0UL);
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
        // Only the armed limb consumes: another application on a different limb inside the same
        // ApplyAttack window (e.g. a talent marker) must not spend the profile's bits.
        if (limb.type != hit.Limb) { return; }

        AfflictionPrefab? prefab = newAffliction?.Prefab;
        if (prefab is null) { return; }

        int index = hit.Profile.IndexOfAffliction(prefab.Identifier.Value);
        if (index < 0) { return; }

        ulong bit = 1UL << index;
        if ((hit.Consumed & bit) != 0) { return; }

        // Rows are per (limb, affliction): a row for the torso must not scale a leg hit.
        if (!hit.Profile.TryGetMultiplier(hit.Limb, prefab.Identifier.Value, out float multiplier)) { return; }

        // Consume first: one profile entry must not scale the same affliction twice within one attack.
        ulong consumed = hit.Consumed | bit;
        if (consumed == hit.Profile.AllMask)
        {
            Pending.Remove(character.ID);
        }
        else
        {
            Pending[character.ID] = hit with { Consumed = consumed };
        }

        newAffliction!.Strength = newAffliction.Strength * multiplier;
    }
}
