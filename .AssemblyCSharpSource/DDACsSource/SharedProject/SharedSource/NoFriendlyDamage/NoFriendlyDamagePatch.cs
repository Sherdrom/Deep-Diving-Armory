using Barotrauma.Items.Components;

namespace NoFriendlyDamage;

/// <summary>
/// Scales gunshot damage against teammates by the <c>deep_friendlydamagemultiplier</c> attribute of the
/// item installed in the firing weapon (see <see cref="NoFriendlyDamageRules"/>).
/// Ported from Lua/Scripts/PeachTechnology/NoFriendlyDamage.lua.
///
/// Two prefixes, matching the Lua's two hooks:
///   A. Character.ApplyAttack stores the multiplier of this shot when the source is a fired round
///      (a <see cref="Projectile"/>) whose launcher holds a qualifying item and the target shares the
///      shooter's team;
///   B. CharacterHealth.ApplyDamage scales the non-buff afflictions before they are applied.
/// The Lua kept a global "attacker stack" armed for every damage producer and gated on a marker carried
/// by the shooter, so a teammate holding the chip also zeroed medicine it applied. Here the token is
/// only armed for gunshots and is cleared by an ApplyAttack postfix, so no other damage path can pick
/// it up.
/// </summary>
internal static class NoFriendlyDamagePatch
{
    private const string LogPrefix = "[NoFriendlyDamage] ";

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
            DebugConsole.ThrowError(LogPrefix + "Character.ApplyAttack not found; friendly-fire scaling is disabled.");
            return;
        }

        MethodInfo? applyDamage = AccessTools.DeclaredMethod(typeof(CharacterHealth), "ApplyDamage",
            [typeof(Limb), typeof(AttackResult), typeof(bool), typeof(bool)]);
        if (applyDamage is null)
        {
            DebugConsole.ThrowError(LogPrefix + "CharacterHealth.ApplyDamage not found; friendly-fire scaling is disabled.");
            return;
        }

        harmony.Patch(applyAttack,
            prefix: new HarmonyMethod(typeof(NoFriendlyDamagePatch), nameof(RecordShot)),
            finalizer: new HarmonyMethod(typeof(NoFriendlyDamagePatch), nameof(RestoreToken)));
        harmony.Patch(applyDamage, prefix: new HarmonyMethod(typeof(NoFriendlyDamagePatch), nameof(ScaleAfflictions)));
        DebugConsole.NewMessage(LogPrefix +
            "gunshots follow the deep_friendlydamagemultiplier attribute of items installed in the firing weapon.");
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

        if (attacker is null || attacker.Removed || __instance.Removed || attacker == __instance) { return; }
        // Fast reject hostile and non-human hits before touching components or enumerating gun contents.
        if (attacker.TeamID != __instance.TeamID) { return; }
        if (!attacker.IsHuman) { return; }

        Item? source = attack?.SourceItem;
        if (source is null || source.Removed) { return; }
        // A fired round is the only source that counts: medicine, thrown and placed items have no
        // Projectile component, so they never reach the multiplier.
        if (source.GetComponent<Projectile>() is not { } projectile) { return; }

        Item? gun = projectile.Launcher;
        if (gun is null || gun.Removed) { return; }
        if (!NoFriendlyDamageRules.TryGetMultiplier(gun, out float multiplier) || multiplier >= 1f) { return; }
        if (NoFriendlyDamageRules.IsBlocked(attacker)) { return; }

        pendingTargetId = __instance.ID;
        pendingMultiplier = multiplier;
        pending = true;
    }

    /// <summary>
    /// Always runs after ApplyAttack exits (normal return or exception) so an attack that never
    /// reaches ApplyDamage cannot leave the multiplier armed, and nested attacks restore prior state.
    /// </summary>
    private static Exception? RestoreToken(PendingState __state, Exception? __exception)
    {
        pending = __state.Active;
        pendingTargetId = __state.TargetId;
        pendingMultiplier = __state.Multiplier;
        return __exception;
    }

    private static void ScaleAfflictions(CharacterHealth __instance, AttackResult attackResult)
    {
        if (!pending) { return; }
        if (__instance.Character is not { } target || target.ID != pendingTargetId) { return; }
        // One shot can trigger several damage applications on the same target before ApplyAttack
        // returns (talent abilities apply their own afflictions through additional ApplyDamage
        // calls). Consuming on the first call let that damage steal the multiplier, leaving the
        // round's own afflictions unscaled. The token stays armed for the whole ApplyAttack
        // window; its finalizer clears it.
        float multiplier = pendingMultiplier;
        if (multiplier >= 1f || attackResult.Afflictions is null) { return; }

        var afflictions = attackResult.Afflictions;
        for (int i = 0; i < afflictions.Count; i++)
        {
            Affliction? affliction = afflictions[i];
            // Buffs are the medicine: the Lua skipped them too, and they must never be scaled.
            if (affliction is null || affliction.Prefab.IsBuff) { continue; }
            affliction.Strength *= multiplier;
        }
    }
}
