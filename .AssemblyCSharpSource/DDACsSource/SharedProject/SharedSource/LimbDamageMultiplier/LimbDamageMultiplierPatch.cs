using VCE_VirtualizedMagazine;

namespace LimbDamageMultiplier;

/// <summary>
/// Scales gunshot wounds (or other configured afflictions) on configured limbs for configured weapons
/// and ammo items (both physical rounds and VCE virtualized ammo).
/// Ported from Lua/Scripts/PeachTechnology/LimbDamageMultiplier.lua.
///
/// ApplyAttack resolves both the fired round (unwrapping <c>VCE_VirtualizedProjectile</c> via the
/// magazine's top identifier) and the firing gun (via <see cref="PeachCombatHelper.SourceGun"/>),
/// recording any matching profiles when the hit lands on a configured limb. AddLimbAffliction then
/// multiplies matching afflictions and consumes them independently per profile via bitmasks. When
/// both ammo and gun carry matching rules, their multipliers multiply together. Unlike the headshot
/// module there is no resistance compensation: the engine's resistance step still applies afterwards,
/// exactly like Lua.
///
/// The record is saved and restored by a single finalizer, so it survives nested attacks and can
/// never outlive its attack even on early returns or exceptions.
/// </summary>
internal static class LimbDamageMultiplierPatch
{
    private const string LogPrefix = "[LimbDamageMultiplier] ";

    private static readonly Identifier VirtualizedProjectileId = new("VCE_VirtualizedProjectile");

    /// <summary>Which of the ammo/gun profiles' afflictions this attack already consumed.</summary>
    private readonly record struct PendingHit(
        LimbDamageMultiplierRules.Profile? AmmoProfile,
        LimbDamageMultiplierRules.Profile? GunProfile,
        LimbType Limb,
        ulong AmmoConsumed,
        ulong GunConsumed,
        bool IsElite);

    private readonly record struct RestoreState(ushort CharacterId, bool HadPrevious, PendingHit Previous);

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
            finalizer: new HarmonyMethod(typeof(LimbDamageMultiplierPatch), nameof(RestoreHit)));
        harmony.Patch(addAffliction, prefix: new HarmonyMethod(typeof(LimbDamageMultiplierPatch), nameof(ScaleAffliction)));

        DebugConsole.NewMessage(LogPrefix +
            "limb damage multipliers are driven by the DeepLimbDamageMultiplier item XML element.");
    }

    /// <summary>Called from Plugin.ClearRound; pending records never outlive a round anyway.</summary>
    internal static void Clear() => Pending.Clear();

    private static void RecordHit(Character __instance, Attack? attack, Limb? targetLimb, out RestoreState __state)
    {
        ushort id = __instance.ID;
        if (Pending.TryGetValue(id, out PendingHit previous))
        {
            __state = new RestoreState(id, true, previous);
            Pending.Remove(id);
        }
        else
        {
            __state = new RestoreState(id, false, default);
        }

        if (__instance.Removed || targetLimb is null) { return; }

        Item? source = attack?.SourceItem;
        ItemPrefab? ammoPrefab = ResolveAmmoPrefab(source);
        Item? gun = PeachCombatHelper.SourceGun.Find(source);
        ItemPrefab? gunPrefab = gun?.Prefab;

        LimbDamageMultiplierRules.Profile? ammoProfile = null;
        if (ammoPrefab is not null &&
            LimbDamageMultiplierRules.TryGet(ammoPrefab.UintIdentifier, out LimbDamageMultiplierRules.Profile resolvedAmmo) &&
            resolvedAmmo.AffectsLimb(targetLimb.type))
        {
            ammoProfile = resolvedAmmo;
        }

        LimbDamageMultiplierRules.Profile? gunProfile = null;
        if (gunPrefab is not null &&
            (ammoPrefab is null || gunPrefab.UintIdentifier != ammoPrefab.UintIdentifier) &&
            LimbDamageMultiplierRules.TryGet(gunPrefab.UintIdentifier, out LimbDamageMultiplierRules.Profile resolvedGun) &&
            resolvedGun.AffectsLimb(targetLimb.type))
        {
            gunProfile = resolvedGun;
        }

        if (ammoProfile is null && gunProfile is null) { return; }

        bool isElite = (ammoProfile is { HasEliteOverride: true } || gunProfile is { HasEliteOverride: true }) &&
            TalentsEnemy.EnemyTalentsPatch.IsElite(__instance);

        Pending[id] = new PendingHit(ammoProfile, gunProfile, targetLimb.type, 0UL, 0UL, isElite);
    }

    /// <summary>
    /// Always runs when ApplyAttack exits (including early returns and exceptions) so an attack that
    /// never reaches AddLimbAffliction cannot leave a stale record behind, and nested attacks restore
    /// their enclosing state.
    /// </summary>
    private static Exception? RestoreHit(RestoreState __state, Exception? __exception)
    {
        if (__state.HadPrevious)
        {
            Pending[__state.CharacterId] = __state.Previous;
        }
        else
        {
            Pending.Remove(__state.CharacterId);
        }
        return __exception;
    }

    /// <summary>
    /// Resolves the round prefab that produced the attack. Virtualized rounds are placeholders whose
    /// real ammo is the magazine's top identifier. Physical rounds are dropped mid-shot and removed
    /// with a short delay, so the direct lookup deliberately works past <c>Removed</c> (matching
    /// <c>DamageFallOffPatch.TryResolveRule</c>).
    /// </summary>
    private static ItemPrefab? ResolveAmmoPrefab(Item? source)
    {
        if (source is null) { return null; }

        ItemPrefab prefab = source.Prefab;
        if (prefab.Identifier == VirtualizedProjectileId)
        {
            if (source.Removed ||
                source.ParentInventory is not ItemInventory { Container: VirtualizedMagazine magazine }) { return null; }
            Identifier ammo = magazine.TopIdentifier;
            if (ammo.IsEmpty) { return null; }
            return ItemPrefab.Prefabs.TryGet(ammo, out ItemPrefab? ammoPrefab) ? ammoPrefab : null;
        }

        return prefab;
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

        string id = prefab.Identifier.Value;
        float multiplier = 1f;
        bool changed = false;
        ulong ammoConsumed = hit.AmmoConsumed;
        ulong gunConsumed = hit.GunConsumed;

        if (TryConsumeMultiplier(hit.AmmoProfile, hit.Limb, id, hit.IsElite, ref ammoConsumed, out float ammoMult))
        {
            multiplier *= ammoMult;
            changed = true;
        }
        if (TryConsumeMultiplier(hit.GunProfile, hit.Limb, id, hit.IsElite, ref gunConsumed, out float gunMult))
        {
            multiplier *= gunMult;
            changed = true;
        }
        if (!changed) { return; }

        bool ammoDone = hit.AmmoProfile is null || ammoConsumed == hit.AmmoProfile.AllMask;
        bool gunDone = hit.GunProfile is null || gunConsumed == hit.GunProfile.AllMask;
        if (ammoDone && gunDone)
        {
            Pending.Remove(character.ID);
        }
        else
        {
            Pending[character.ID] = hit with { AmmoConsumed = ammoConsumed, GunConsumed = gunConsumed };
        }

        newAffliction!.Strength = newAffliction.Strength * multiplier;
    }

    private static bool TryConsumeMultiplier(
        LimbDamageMultiplierRules.Profile? profile,
        LimbType limb,
        string afflictionId,
        bool isElite,
        ref ulong consumed,
        out float multiplier)
    {
        multiplier = 1f;
        if (profile is null) { return false; }

        int index = profile.IndexOfAffliction(afflictionId);
        if (index < 0) { return false; }

        ulong bit = 1UL << index;
        if ((consumed & bit) != 0) { return false; }

        // Rows are per (limb, affliction): a row for the torso must not scale a leg hit.
        if (!profile.TryGetMultiplier(limb, afflictionId, isElite, out multiplier)) { return false; }

        // Consume first: one profile entry must not scale the same affliction twice within one attack.
        consumed |= bit;
        return true;
    }
}
