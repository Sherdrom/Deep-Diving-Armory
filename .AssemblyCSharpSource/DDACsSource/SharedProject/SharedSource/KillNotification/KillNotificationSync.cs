using System.Runtime.CompilerServices;
using Barotrauma.Items.Components;

namespace KillNotification;

internal enum KillFeedCategory : byte
{
    Neutral = 0,
    TeamDeath = 1,
    SelfKill = 2,
    TeamKill = 3,
}

[NetworkSerialize]
internal readonly record struct KillFeedPacket(
    ushort VictimId,
    ushort KillerId,
    string WeaponPrefabId,
    byte CauseType,
    string CauseAfflictionId,
    bool IsHeadshot) : INetSerializableStruct;

/// <summary>
/// Captures authoritative hit/kill metadata (killer, weapon prefab, headshot limb, cause of death)
/// on both singleplayer and multiplayer, syncing authoritative kill packets from server to client
/// while retaining full local fallback when connected to servers without this plugin.
/// Replaces the event half of Lua/Scripts/PeachTechnology/KillNotification.lua.
/// </summary>
internal static class KillNotificationSync
{
    private const string LogPrefix = "[KillNotification] ";

    /// <summary>
    /// Window (seconds) during which a recorded last attacker/weapon is attributed to a delayed death
    /// (such as slow bleedout from bleeding/bloodloss, burn, or poison).
    /// </summary>
    private const double LastHitAttributionWindowSeconds = 90.0;

    /// <summary>
    /// Tight window (seconds) for the finishing limb hit that directly killed the target.
    /// Ensures a non-head finishing blow after an earlier headshot knockdown never counts as a headshot.
    /// </summary>
    private const double DirectKillLimbWindowSeconds = 0.35;

    private static readonly Identifier HeadshotDeadlyId = new("deep_headshot_deadly");
    private static readonly Identifier HeadshotDeadlyIrresistibleId = new("deep_headshot_deadly_irresistible");
    private static readonly Identifier BloodlossId = new("bloodloss");
    private static readonly Identifier BleedingId = new("bleeding");

    private sealed class LastHitRecord
    {
        internal Character? Attacker;
        internal Identifier WeaponPrefabId;
        internal double Time;
        internal bool LastHitWasHead;
        internal double LastLimbHitTime;
    }

    private static readonly ConditionalWeakTable<Character, LastHitRecord> LastHits = new();

    // Fast-path de-duplication for ApplyAttack -> synchronous DamageLimb on the exact same frame.
    private static Character? _lastApplyAttackVictim;
    private static double _lastApplyAttackTime;
    private static bool _lastApplyAttackHadLimb;

    internal static void Install(Harmony harmony)
    {
        MethodInfo? applyAttack = AccessTools.DeclaredMethod(typeof(Character), nameof(Character.ApplyAttack),
            [typeof(Character), typeof(Vector2), typeof(Attack), typeof(float), typeof(Vector2), typeof(bool), typeof(Limb), typeof(float)]);
        MethodInfo? damageLimb = AccessTools.DeclaredMethod(typeof(Character), nameof(Character.DamageLimb),
            [typeof(Vector2), typeof(Limb), typeof(IEnumerable<Affliction>), typeof(float), typeof(bool), typeof(Vector2),
             typeof(Character), typeof(float), typeof(bool), typeof(float), typeof(bool), typeof(bool), typeof(bool),
             typeof(bool)]);
        MethodInfo? applyAffliction = AccessTools.DeclaredMethod(typeof(CharacterHealth), nameof(CharacterHealth.ApplyAffliction),
            [typeof(Limb), typeof(Affliction), typeof(bool), typeof(bool), typeof(bool)]);
        MethodInfo? kill = AccessTools.DeclaredMethod(typeof(Character), nameof(Character.Kill),
            [typeof(CauseOfDeathType), typeof(Affliction), typeof(bool), typeof(bool)]);
        MethodInfo? revive = AccessTools.DeclaredMethod(typeof(Character), nameof(Character.Revive),
            [typeof(bool), typeof(bool)]);

        // Use Prefix on ApplyAttack / DamageLimb / ApplyAffliction so fatal one-shot hits record
        // attacker, weapon prefab, and head-limb hit BEFORE Character.Kill() executes synchronously.
        if (applyAttack is not null)
        {
            harmony.Patch(applyAttack, prefix: new HarmonyMethod(typeof(KillNotificationSync), nameof(OnApplyAttackPrefix)));
        }
        if (damageLimb is not null)
        {
            harmony.Patch(damageLimb, prefix: new HarmonyMethod(typeof(KillNotificationSync), nameof(OnDamageLimbPrefix)));
        }
        if (applyAffliction is not null)
        {
            harmony.Patch(applyAffliction, prefix: new HarmonyMethod(typeof(KillNotificationSync), nameof(OnApplyAfflictionPrefix)));
        }
        if (kill is not null)
        {
            // Prefix captures alive->dead transition per Character instance (immune to ushort ID reuse
            // and missed session resets); Finalizer guarantees notification even if an OnDeath hook throws.
            harmony.Patch(kill,
                prefix: new HarmonyMethod(typeof(KillNotificationSync), nameof(OnCharacterKillPrefix)),
                finalizer: new HarmonyMethod(typeof(KillNotificationSync), nameof(OnCharacterKillFinalizer)));
        }
        else
        {
            DebugConsole.ThrowError(LogPrefix + "Character.Kill not found; kill notifications are disabled.");
            return;
        }
        if (revive is not null)
        {
            harmony.Patch(revive, postfix: new HarmonyMethod(typeof(KillNotificationSync), nameof(OnCharacterRevivePostfix)));
        }

        DebugConsole.NewMessage(LogPrefix + "tactical kill notification hooks installed.");
    }

#if CLIENT
    internal static void RegisterNetwork()
    {
        DeepDivingArmory.Plugin.Network.RegisterHandler<DeepDivingArmory.NetworkHeader, KillFeedPacket>(
            DeepDivingArmory.NetworkHeader.KillFeed,
            packet =>
            {
                try
                {
                    if (!DeepDivingArmory.PluginSettings.GetBool("KillNotification", true)) { return; }
                    KillNotificationHud.OnAuthoritativePacket(packet);
                }
                catch (Exception ex)
                {
                    DebugConsole.AddWarning(LogPrefix + "error handling KillFeed packet: " + ex.Message);
                }
            });
    }
#endif

    internal static void ClearRound()
    {
        LastHits.Clear();
        _lastApplyAttackVictim = null;
        _lastApplyAttackTime = 0.0;
        _lastApplyAttackHadLimb = false;
#if CLIENT
        KillNotificationHud.ClearRound();
#endif
    }

    private static void OnApplyAttackPrefix(Character __instance, Character? attacker, Attack? attack, Limb? targetLimb)
    {
        if (__instance is null || __instance.IsDead || __instance.Removed) { return; }
#if CLIENT
        if (!KillNotificationHud.IsEnabledCached && !DeepHitmarker.HitmarkerHud.IsEnabledCached) { return; }
#endif
        Item? weapon = ResolveWeaponFromItem(attack?.SourceItem);
        if (attacker is null && weapon is null && targetLimb is null) { return; }

        double now = Timing.TotalTime;
        LastHitRecord record = LastHits.GetOrCreateValue(__instance);
        if (attacker is not null)
        {
            if (!ReferenceEquals(record.Attacker, attacker) && weapon is null)
            {
                record.WeaponPrefabId = Identifier.Empty;
            }
            record.Attacker = attacker;
        }
        if (weapon is not null) { record.WeaponPrefabId = weapon.Prefab.Identifier; }
        if (targetLimb is not null)
        {
            record.LastHitWasHead = targetLimb.type == LimbType.Head;
            record.LastLimbHitTime = now;
        }
        record.Time = now;
        _lastApplyAttackVictim = __instance;
        _lastApplyAttackTime = now;
        _lastApplyAttackHadLimb = targetLimb is not null;
    }

    private static void OnDamageLimbPrefix(Character __instance, Limb? hitLimb, Character? attacker)
    {
        if (__instance is null || __instance.IsDead || __instance.Removed) { return; }
        if (attacker is null && hitLimb is null) { return; }
#if CLIENT
        if (!KillNotificationHud.IsEnabledCached && !DeepHitmarker.HitmarkerHud.IsEnabledCached) { return; }
#endif
        double now = Timing.TotalTime;
        // ApplyAttack synchronously invokes DamageLimb at the exact same Timing.TotalTime; skip duplicate
        // ConditionalWeakTable lookup when ApplyAttack already captured both attacker and target limb.
        if (_lastApplyAttackHadLimb &&
            ReferenceEquals(_lastApplyAttackVictim, __instance) &&
            _lastApplyAttackTime == now)
        {
            return;
        }

        LastHitRecord record = LastHits.GetOrCreateValue(__instance);
        if (attacker is not null)
        {
            // Only clear WeaponPrefabId when switching to a different attacker without an ApplyAttack weapon.
            if (!ReferenceEquals(record.Attacker, attacker))
            {
                record.WeaponPrefabId = Identifier.Empty;
            }
            record.Attacker = attacker;
        }
        if (hitLimb is not null)
        {
            record.LastHitWasHead = hitLimb.type == LimbType.Head;
            record.LastLimbHitTime = now;
        }
        record.Time = now;
    }

    private static void OnApplyAfflictionPrefix(CharacterHealth __instance, Limb? targetLimb, Affliction? affliction)
    {
        // Fast short-circuit: ~98% of ApplyAffliction calls (oxygen, medicine, buffs, environment) have null Source.
        if (affliction is null || affliction.Source is null || affliction.Strength <= 0f || affliction.Prefab.IsBuff) { return; }
#if CLIENT
        if (!KillNotificationHud.IsEnabledCached && !DeepHitmarker.HitmarkerHud.IsEnabledCached) { return; }
#endif
        if (__instance?.Character is not { } victim || victim.IsDead || victim.Removed) { return; }
        Character source = affliction.Source;
        if (ReferenceEquals(source, victim)) { return; }

        double now = Timing.TotalTime;
        LastHitRecord record = LastHits.GetOrCreateValue(victim);
        if (!ReferenceEquals(record.Attacker, source))
        {
            record.WeaponPrefabId = Identifier.Empty;
            record.Attacker = source;
        }
        if (targetLimb is not null)
        {
            record.LastHitWasHead = targetLimb.type == LimbType.Head;
            record.LastLimbHitTime = now;
        }
        record.Time = now;
    }

    private static void OnCharacterRevivePostfix(Character __instance)
    {
        if (__instance is null) { return; }
        LastHits.Remove(__instance);
    }

    private static void OnCharacterKillPrefix(Character __instance, out bool __state)
    {
        __state = __instance is not null && !__instance.IsDead && !__instance.Removed;
    }

    private static Exception? OnCharacterKillFinalizer(Character __instance, bool __state, Exception? __exception)
    {
        if (!__state || __instance is null || !__instance.IsDead)
        {
            return __exception;
        }

        try
        {
#if CLIENT
            bool showKillFeed = DeepDivingArmory.PluginSettings.GetBool("KillNotification", true);
            bool showHitmarker = DeepDivingArmory.PluginSettings.GetBool("DeepHitmarker", true);
            if (!showKillFeed && !showHitmarker)
            {
                return __exception;
            }
#endif
            double now = Timing.TotalTime;
            LastHitRecord? recentHit = null;
            if (LastHits.TryGetValue(__instance, out LastHitRecord? stored) &&
                now - stored.Time <= LastHitAttributionWindowSeconds)
            {
                recentHit = stored;
            }

            CauseOfDeath? cod = __instance.CauseOfDeath;
            Character? killer = cod?.Killer ?? __instance.LastAttacker;
            if (killer is null)
            {
                killer = FindStrongestAfflictionSource(__instance);
            }
            if (killer is null && recentHit?.Attacker is { Removed: false } recordedAttacker)
            {
                killer = recordedAttacker;
            }

            Identifier weaponId = Identifier.Empty;
            if (cod?.DamageSource is Item codItem)
            {
                weaponId = ResolveWeaponFromItem(codItem)?.Prefab.Identifier ?? Identifier.Empty;
            }
            if (weaponId.IsEmpty && __instance.LastDamageSource is Item lastItem)
            {
                weaponId = ResolveWeaponFromItem(lastItem)?.Prefab.Identifier ?? Identifier.Empty;
            }
            if (weaponId.IsEmpty && recentHit is not null && !recentHit.WeaponPrefabId.IsEmpty &&
                (killer is null || ReferenceEquals(recentHit.Attacker, killer)))
            {
                weaponId = recentHit.WeaponPrefabId;
            }
            // Only fall back to killer's currently held weapon when death is immediate (not a long delayed bleedout
            // where the killer may have switched to bandages or tools).
            bool isRecentDirectHit = recentHit is not null && now - recentHit.Time <= 3.5;
            if (weaponId.IsEmpty && killer is not null && !ReferenceEquals(killer, __instance) &&
                killer.IsHuman && (isRecentDirectHit || cod?.Affliction?.Identifier is not { } affId ||
                (affId != BloodlossId && affId != BleedingId)))
            {
                weaponId = FindHeldWeaponIdentifier(killer);
            }

            Identifier codAffId = cod?.Affliction?.Identifier ?? Identifier.Empty;
            bool isHeadshotAffliction = codAffId == HeadshotDeadlyId || codAffId == HeadshotDeadlyIrresistibleId;
            bool isNonHeadDelayedCause = codAffId == BloodlossId || codAffId == BleedingId;
            bool hasRecentFinishingLimbHit = recentHit is not null &&
                                             recentHit.LastLimbHitTime > 0.0 &&
                                             now - recentHit.LastLimbHitTime <= DirectKillLimbWindowSeconds;
            bool isHeadshot = hasRecentFinishingLimbHit
                ? (recentHit!.LastHitWasHead &&
                   (cod?.Type is null or CauseOfDeathType.Affliction or CauseOfDeathType.Unknown))
                : (isHeadshotAffliction && !isNonHeadDelayedCause &&
                   (recentHit is null || recentHit.LastHitWasHead));

            byte causeType = (byte)(cod?.Type ?? CauseOfDeathType.Unknown);
            string causeAffliction = codAffId.Value ?? string.Empty;

            var packet = new KillFeedPacket(
                VictimId: __instance.ID,
                KillerId: killer?.ID ?? Entity.NullEntityID,
                WeaponPrefabId: weaponId.Value ?? string.Empty,
                CauseType: causeType,
                CauseAfflictionId: causeAffliction,
                IsHeadshot: isHeadshot);

            LastHits.Remove(__instance);
            if (ReferenceEquals(_lastApplyAttackVictim, __instance))
            {
                _lastApplyAttackVictim = null;
            }

#if SERVER
            DeepDivingArmory.Plugin.Network.Broadcast(DeepDivingArmory.NetworkHeader.KillFeed, packet);
            DeepHitmarker.HitmarkerSync.OnAuthoritativeKill(__instance, killer, isHeadshot);
#else
            if (showKillFeed)
            {
                KillNotificationHud.OnLocalDeath(__instance, killer, packet);
            }
            if (showHitmarker)
            {
                DeepHitmarker.HitmarkerSync.OnAuthoritativeKill(__instance, killer, isHeadshot);
            }
#endif
        }
        catch (Exception ex)
        {
            DebugConsole.AddWarning(LogPrefix + "error emitting kill notification: " + ex.Message);
        }

        return __exception;
    }

    /// <summary>
    /// Scans the victim's active non-buff afflictions for the strongest vitality-decreasing affliction
    /// that carries a Source character. Recovers attribution when e.g. bloodloss has Source == null
    /// while bleeding/gunshotwound still holds the attacker.
    /// </summary>
    private static Character? FindStrongestAfflictionSource(Character victim)
    {
        CharacterHealth? health = victim.CharacterHealth;
        if (health is null) { return null; }

        Character? bestSource = null;
        float bestVitalityDecrease = -1f;
        foreach (Affliction aff in health.GetAllAfflictions())
        {
            if (aff is null || aff.Strength <= 0f || aff.Prefab.IsBuff) { continue; }
            Character? src = aff.Source;
            if (src is null || src.Removed || ReferenceEquals(src, victim)) { continue; }
            float dec = aff.GetVitalityDecrease(health);
            if (dec > bestVitalityDecrease)
            {
                bestVitalityDecrease = dec;
                bestSource = src;
            }
        }
        return bestSource;
    }

    internal static Item? ResolveWeaponFromItem(Item? source)
    {
        if (source is null) { return null; }
        Projectile? projectile = source.GetComponent<Projectile>();
        if (projectile?.Launcher is { } launcher)
        {
            return launcher;
        }
        return source;
    }

    private static Identifier FindHeldWeaponIdentifier(Character killer)
    {
        Identifier secondary = Identifier.Empty;
        foreach (Item held in killer.HeldItems)
        {
            if (held is null || held.Removed) { continue; }
            if (held.GetComponent<RangedWeapon>() is not null ||
                held.GetComponent<MeleeWeapon>() is not null ||
                held.GetComponent<Turret>() is not null)
            {
                return held.Prefab.Identifier;
            }
            if (secondary.IsEmpty &&
                (held.GetComponent<RepairTool>() is not null || held.GetComponent<Throwable>() is not null))
            {
                secondary = held.Prefab.Identifier;
            }
        }
        return secondary;
    }
}
