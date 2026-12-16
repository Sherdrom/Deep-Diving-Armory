using VCE_VirtualizedMagazine;

namespace DamageFallOff;

/// <summary>
/// Applies the <c>DeepDamageFallOffAll</c> element of the fired round (see <see cref="DamageFallOffRules"/>).
/// Ported from Lua/Scripts/PeachTechnology/DamageFallOffAll.lua.
///
/// The Lua decided the profile from talent markers written onto the shooter and from the
/// <c>deep_condition_100</c> gun tag. Both are gone: the round that was fired is the single source of
/// truth, and virtualized rounds are resolved through the magazine's top identifier (the same value
/// the projectile data was parsed from, right before the shot).
///
/// Two prefixes, matching the Lua's two hooks:
///   A. Character.ApplyAttack records the multiplier of this shot (distance, water, leviathan);
///   B. CharacterHealth.ApplyDamage scales the affliction strengths before they are applied.
/// The hand-off is a thread-static token: both calls happen synchronously on the same thread inside
/// one shot, so no per-character table or TTL is needed, and an unrelated damage source cannot pick
/// up a stale multiplier.
/// </summary>
internal static class DamageFallOffPatch
{
    private const string LogPrefix = "[DamageFallOff] ";

    /// <summary>Below this distance the shot counts as point-blank and is never reduced.</summary>
    private const float MeleeThreshold = 150f;

    /// <summary>Original Lua constant: humans count as leviathans above this mass.</summary>
    private const float LeviathanMassThreshold = 3000f;

    private static readonly Identifier VirtualizedProjectileId = new("VCE_VirtualizedProjectile");

    /// <summary>
    /// "Underwater Drag Optimization" weapon chip. The Lua gave the shooter a talent marker while the
    /// chip was mounted on a held weapon; reading the accessory from the firing weapon keeps the module
    /// independent of AdjustEquipmentStatvalue.lua (whose scripts can fail across campaign rounds on a
    /// server) and needs no marker bookkeeping. A mounted chip cancels the in-water multiplier only,
    /// exactly like the Lua's <c>inWater = false</c>.
    /// </summary>
    private static readonly Identifier InWaterChipId = new("chip_gun_in_water");

    private readonly struct PendingState
    {
        internal readonly bool Active;
        internal readonly ushort TargetId;
        internal readonly float Multiplier;

        internal PendingState(bool active, ushort targetId, float multiplier)
        {
            Active = active;
            TargetId = targetId;
            Multiplier = multiplier;
        }
    }

    [ThreadStatic] private static float pendingMultiplier;
    [ThreadStatic] private static ushort pendingTargetId;
    [ThreadStatic] private static bool pending;

    internal static void Install(Harmony harmony)
    {
        MethodInfo? applyAttack = AccessTools.DeclaredMethod(typeof(Character), "ApplyAttack",
            [typeof(Character), typeof(Vector2), typeof(Attack), typeof(float), typeof(Vector2),
             typeof(bool), typeof(Limb), typeof(float)]);
        if (applyAttack is null)
        {
            DebugConsole.ThrowError(LogPrefix + "Character.ApplyAttack not found; ammo damage falloff is disabled.");
            return;
        }

        MethodInfo? applyDamage = AccessTools.DeclaredMethod(typeof(CharacterHealth), "ApplyDamage",
            [typeof(Limb), typeof(AttackResult), typeof(bool), typeof(bool)]);
        if (applyDamage is null)
        {
            DebugConsole.ThrowError(LogPrefix + "CharacterHealth.ApplyDamage not found; ammo damage falloff is disabled.");
            return;
        }

        harmony.Patch(applyAttack,
            prefix: new HarmonyMethod(typeof(DamageFallOffPatch), nameof(RecordShot)),
            finalizer: new HarmonyMethod(typeof(DamageFallOffPatch), nameof(RestoreToken)));
        harmony.Patch(applyDamage, prefix: new HarmonyMethod(typeof(DamageFallOffPatch), nameof(ScaleAfflictions)));
        DebugConsole.NewMessage(LogPrefix + "ranged damage follows the DeepDamageFallOffAll element of the fired round.");
    }

    /// <summary>Drops a token left over from an interrupted shot (also called on round end).</summary>
    internal static void Clear()
    {
        pending = false;
        pendingTargetId = 0;
        pendingMultiplier = 1f;
    }

    private static void RecordShot(Character __instance, Character? attacker, Attack? attack, out PendingState __state)
    {
        __state = new PendingState(pending, pendingTargetId, pendingMultiplier);
        pending = false;
        pendingTargetId = 0;
        pendingMultiplier = 1f;

        if (attacker is null || attacker.Removed || __instance.Removed) { return; }
        if (!TryResolveRule(attack?.SourceItem, out DamageFallOffRule rule)) { return; }

        float multiplier = 1f;
        float distance = Vector2.Distance(attacker.WorldPosition, __instance.WorldPosition);
        if (distance > MeleeThreshold) { multiplier *= rule.DistanceMultiplier(distance); }

        if (rule.InWaterMultiplier < 1f && (attacker.InWater || __instance.InWater) && !HasInWaterChip(attack?.SourceItem))
        {
            multiplier *= rule.InWaterMultiplier;
        }
        if (rule.LeviathanMultiplier < 1f && attacker.IsHuman && __instance.Mass >= LeviathanMassThreshold)
        {
            multiplier *= rule.LeviathanMultiplier;
        }

        if (multiplier >= 1f) { return; }
        pendingTargetId = __instance.ID;
        pendingMultiplier = multiplier;
        pending = true;
    }

    /// <summary>
    /// Always runs when ApplyAttack exits (including early returns and exceptions) so an attack that
    /// never reaches ApplyDamage cannot leave a stale multiplier armed for unrelated damage, and
    /// nested attacks restore their enclosing state.
    /// </summary>
    private static Exception? RestoreToken(PendingState __state, Exception? __exception)
    {
        pending = __state.Active;
        pendingTargetId = __state.TargetId;
        pendingMultiplier = __state.Multiplier;
        return __exception;
    }

    /// <summary>
    /// Resolves the round that produced the attack. Projectiles report the projectile item as their
    /// source; a virtualized round is a placeholder whose real ammo is the magazine's top identifier
    /// (the magazine pops it only after the shot, so it still names the round being fired).
    /// </summary>
    private static bool TryResolveRule(Item? source, out DamageFallOffRule rule)
    {
        rule = default;
        if (source is null || source.Removed) { return false; }

        ItemPrefab prefab = source.Prefab;
        if (prefab.Identifier == VirtualizedProjectileId)
        {
            if (source.ParentInventory is not ItemInventory { Container: VirtualizedMagazine magazine }) { return false; }
            Identifier ammo = magazine.TopIdentifier;
            if (ammo.IsEmpty) { return false; }
            if (!ItemPrefab.Prefabs.TryGet(ammo, out ItemPrefab? ammoPrefab) || ammoPrefab is null) { return false; }
            prefab = ammoPrefab;
        }

        return DamageFallOffRules.TryGet(prefab.UintIdentifier, out rule);
    }

    /// <summary>
    /// Whether the weapon that fired this shot carries the underwater chip. Only in-water shots whose
    /// round declares <c>deep_inwatermultiplier</c> reach this check, so the launched-item lookup and the
    /// container walk stay off the common path. The launcher comes from the same helper the chip
    /// modules use, so a virtualized round resolves to the weapon that owns the magazine.
    /// </summary>
    private static bool HasInWaterChip(Item? source)
    {
        Item? gun = PeachCombatHelper.SourceGun.Find(source);
        ItemInventory? own = gun?.OwnInventory;
        if (own is null) { return false; }

        foreach (Item contained in own.AllItems)
        {
            if (contained is null || contained.Removed) { continue; }
            if (contained.Prefab.Identifier == InWaterChipId) { return true; }
        }
        return false;
    }

    private static void ScaleAfflictions(CharacterHealth __instance, AttackResult attackResult)
    {
        if (!pending) { return; }
        if (__instance.Character is not { } target || target.ID != pendingTargetId) { return; }
        pending = false;
        pendingTargetId = 0;
        float multiplier = pendingMultiplier;
        pendingMultiplier = 1f;
        if (multiplier >= 1f || attackResult.Afflictions is null) { return; }

        var afflictions = attackResult.Afflictions;
        for (int i = 0; i < afflictions.Count; i++)
        {
            Affliction? affliction = afflictions[i];
            if (affliction is null) { continue; }
            affliction.Strength *= multiplier;
        }
    }
}
