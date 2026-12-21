using Barotrauma.Items.Components;

namespace DeepDivingArmory.Quests;

/// <summary>
/// Direct C# replacements for all 12 enemy affliction contracts in <c>operation_tidal_hunt</c>,
/// eliminating their 2s <c>ScriptedEvent</c> polling loops, marker <c>Affliction</c> definitions,
/// and enemy talent polling blocks.
///
/// Hot path guarantees:
/// - Single <c>bool</c> short-circuits when the relevant contract(s) are inactive.
/// - Targets are identified directly by <see cref="Character.JobIdentifier"/> matching any of the
///   four deep enemy jobs via <see cref="TalentsEnemy.EnemyTalentsPatch.IsAnyDeepEnemy"/>.
/// - Stat, flag, and resistance modifiers hook the exact vanilla read sites on
///   <see cref="CharacterHealth"/> and <see cref="Character"/>, staying in sync across client and
///   server via <see cref="ContractRuntime"/> state with zero extra network packets.
/// - <c>deep_diving_marksman</c> reads <see cref="Affliction.Source"/> inside
///   <c>CharacterHealth.ApplyDamage</c> without consuming any attack-window token.
/// - <c>narrow_escape</c> uses an event-driven pooled timer list (zero per-frame polling when idle)
///   keyed by <see cref="Character"/> instance rather than reusable entity IDs.
/// </summary>
internal static class ContractEnemyEffects
{
    private const string LogPrefix = "[ContractEnemyEffects] ";

    private const string NeverEndingBattleId = "never_ending_battle";
    private const string MarksmanId = "deep_diving_marksman";
    private const string NarrowEscapeId = "narrow_escape";
    private const string SurrenderId = "surrender_without_fight";
    private const string TheBravestId = "the_bravest";
    private const string DemolitionExpertId = "demolition_expert";
    private const string StrongBodyId = "strongbody";
    private const string RaidCommandId = "raid_command";
    private const string PrecisionShootingId = "precision_shooting";
    private const string ExquisiteArmorId = "exquisite_armor";
    private const string WeaponModificationId = "weapon_modification";
    private const string HarshTrainingId = "harsh_training";

    private const float StrongBodyMaxHealthBonus = 0.6f;
    private const float RaidCommandMovementSpeedBonus = 0.3f;
    private const float PrecisionShootingSpreadReductionBonus = 0.4f;
    private const float WeaponModRangedDamageBonus = 0.2f;
    private const float WeaponModRangedSpeedBonus = 0.2f;
    private const float DemolitionExplosionDamageBonus = 0.5f;
    private const float DemolitionExplosionRadiusBonus = 0.2f;
    private const float DemolitionThrowForceMultiplier = 1.5f;
    private const float TheBravestHighHpAttackBonus = 0.3f;
    private const float TheBravestLowHpResistanceBonus = 0.3f;
    private const float ExquisiteArmorResistanceBonus = 0.5f;
    private const float NeverEndingBleedResistanceBonus = 2.0f;
    private const float DownedDamageMultiplier = 8.0f;
    // Vanilla CharacterAbilityModifyAffliction computes Strength * (1 + addedMultiplier):
    // addedmultiplier="-0.3" -> 0.7f, addedmultiplier="5" -> 6.0f.
    private const float MarksmanGunshotMultiplier = 0.7f;
    private const float MarksmanHeadshotMultiplier = 6.0f;
    private const float NarrowEscapeDelaySeconds = 8.0f;
    private const float NarrowEscapeFractureImmunitySeconds = 1.0f;
    private const float NarrowEscapeHealthThreshold = 50.0f;
    private const float NarrowEscapeFractureResistanceBonus = 10.0f;
    private const int MaxPooledEntries = 16;

    private static readonly Identifier BleedingId = AfflictionPrefab.BleedingType;
    private static readonly Identifier DamageId = AfflictionPrefab.DamageType;
    private static readonly Identifier BurnId = AfflictionPrefab.BurnType;
    private static readonly Identifier BloodlossId = "bloodloss".ToIdentifier();
    private static readonly Identifier OxygenLowId = "oxygenlow".ToIdentifier();
    private static readonly Identifier StunId = AfflictionPrefab.StunType;
    private static readonly Identifier DeepGunwoundId = "deep_gunwound".ToIdentifier();
    private static readonly Identifier ShrapnelResidueId = "Shrapnel_residue".ToIdentifier();
    private static readonly Identifier GunshotWoundId = "gunshotwound".ToIdentifier();
    private static readonly Identifier DeepHeadshotDeadlyId = "deep_headshot_deadly".ToIdentifier();
    private static readonly Identifier DeepHeadshotDeadlyIrresistibleId = "deep_headshot_deadly_irresistible".ToIdentifier();
    private static readonly Identifier DeepBulletInjuryId = "deep_bullet_injury".ToIdentifier();
    private static readonly Identifier DeepBulletInjuryArmId = "deep_bullet_injury_arm".ToIdentifier();
    private static readonly Identifier DeepBulletInjuryGroinId = "deep_bullet_injury_groin".ToIdentifier();
    private static readonly Identifier FracturesId = "fractures".ToIdentifier();

    private sealed class NarrowEscapeEntry
    {
        internal Character? Character;
        internal float DelayRemaining;
        internal float FractureImmunityRemaining;
        internal bool Healed;

        internal void Reset()
        {
            Character = null;
            DelayRemaining = 0f;
            FractureImmunityRemaining = 0f;
            Healed = false;
        }
    }

    private static readonly List<NarrowEscapeEntry> activeNarrowEscape = new();
    private static readonly Stack<NarrowEscapeEntry> narrowEscapePool = new();

    private static bool _neverEndingBattleActive;
    private static bool _marksmanActive;
    private static bool _narrowEscapeActive;
    private static bool _surrenderActive;
    private static bool _theBravestActive;
    private static bool _demolitionExpertActive;
    private static bool _strongBodyActive;
    private static bool _raidCommandActive;
    private static bool _precisionShootingActive;
    private static bool _exquisiteArmorActive;
    private static bool _weaponModificationActive;
    private static bool _harshTrainingActive;
    private static bool _anyStatActive;
    private static bool _anyResistanceActive;
    private static bool _installed;

    internal static bool IsSurrenderActive => _surrenderActive;
    internal static bool IsHarshTrainingActive => _harshTrainingActive;

    internal static bool IsDeepEnemy(Character? character)
        => TalentsEnemy.EnemyTalentsPatch.IsAnyDeepEnemy(character);

    internal static void Install(Harmony harmony)
    {
        if (_installed) { return; }

        int patched = 0;

        MethodInfo? getStatTarget = AccessTools.DeclaredMethod(typeof(CharacterHealth), nameof(CharacterHealth.GetStatValue), [typeof(StatTypes)]);
        if (getStatTarget is null)
        {
            DebugConsole.ThrowError(LogPrefix + "CharacterHealth.GetStatValue not found; enemy contract stat effects disabled.");
        }
        else
        {
            harmony.Patch(getStatTarget, postfix: new HarmonyMethod(typeof(ContractEnemyEffects), nameof(PostfixGetStatValue)));
            patched++;
        }

        MethodInfo? hasFlagTarget = AccessTools.DeclaredMethod(typeof(CharacterHealth), nameof(CharacterHealth.HasFlag), [typeof(AbilityFlags)]);
        if (hasFlagTarget is null)
        {
            DebugConsole.ThrowError(LogPrefix + "CharacterHealth.HasFlag not found; never_ending_battle second health bar disabled.");
        }
        else
        {
            harmony.Patch(hasFlagTarget, postfix: new HarmonyMethod(typeof(ContractEnemyEffects), nameof(PostfixHasFlag)));
            patched++;
        }

        MethodInfo? getAbilityResTarget = AccessTools.DeclaredMethod(typeof(Character), nameof(Character.GetAbilityResistance), [typeof(AfflictionPrefab)]);
        if (getAbilityResTarget is null)
        {
            DebugConsole.ThrowError(LogPrefix + "Character.GetAbilityResistance not found; downed 8x damage modifier disabled.");
        }
        else
        {
            harmony.Patch(getAbilityResTarget, postfix: new HarmonyMethod(typeof(ContractEnemyEffects), nameof(PostfixGetAbilityResistance)));
            patched++;
        }

        MethodInfo? getResistanceTarget = AccessTools.DeclaredMethod(typeof(CharacterHealth), nameof(CharacterHealth.GetResistance),
            [typeof(AfflictionPrefab), typeof(LimbType)]);
        if (getResistanceTarget is null)
        {
            DebugConsole.ThrowError(LogPrefix + "CharacterHealth.GetResistance not found; enemy contract resistances disabled.");
        }
        else
        {
            var postfix = new HarmonyMethod(typeof(ContractEnemyEffects), nameof(PostfixGetResistance))
            {
                priority = Priority.High
            };
            harmony.Patch(getResistanceTarget, postfix: postfix);
            patched++;
        }

        MethodInfo? applyDamageTarget = AccessTools.DeclaredMethod(typeof(CharacterHealth), "ApplyDamage",
            [typeof(Limb), typeof(AttackResult), typeof(bool), typeof(bool)]);
        if (applyDamageTarget is null)
        {
            DebugConsole.ThrowError(LogPrefix + "CharacterHealth.ApplyDamage not found; deep_diving_marksman contract disabled.");
        }
        else
        {
            harmony.Patch(applyDamageTarget, prefix: new HarmonyMethod(typeof(ContractEnemyEffects), nameof(PrefixApplyDamage)));
            patched++;
        }

        MethodInfo? throwableUpdateTarget = AccessTools.DeclaredMethod(typeof(Throwable), nameof(Throwable.Update),
            [typeof(float), typeof(Camera)]);
        if (throwableUpdateTarget is null)
        {
            DebugConsole.ThrowError(LogPrefix + "Throwable.Update not found; demolition_expert throw range bonus disabled.");
        }
        else
        {
            harmony.Patch(throwableUpdateTarget,
                prefix: new HarmonyMethod(typeof(ContractEnemyEffects), nameof(PrefixThrowableUpdate)),
                finalizer: new HarmonyMethod(typeof(ContractEnemyEffects), nameof(FinalizerThrowableUpdate)));
            patched++;
        }

        MethodInfo? recalcVitalityTarget = AccessTools.DeclaredMethod(typeof(CharacterHealth), nameof(CharacterHealth.RecalculateVitality));
        if (recalcVitalityTarget is null)
        {
            DebugConsole.ThrowError(LogPrefix + "CharacterHealth.RecalculateVitality not found; narrow_escape contract disabled.");
        }
        else
        {
            harmony.Patch(recalcVitalityTarget, postfix: new HarmonyMethod(typeof(ContractEnemyEffects), nameof(PostfixRecalculateVitality)));
            patched++;
        }

        if (patched == 0) { return; }

        _installed = true;
        RebuildActive();
        DebugConsole.NewMessage(LogPrefix + "direct enemy contract effects installed (12 tidal hunt contracts).");
    }

    internal static void RebuildActive()
    {
        _neverEndingBattleActive = ContractRuntime.IsContractActive(NeverEndingBattleId);
        _marksmanActive = ContractRuntime.IsContractActive(MarksmanId);
        _narrowEscapeActive = ContractRuntime.IsContractActive(NarrowEscapeId);
        _surrenderActive = ContractRuntime.IsContractActive(SurrenderId);
        _theBravestActive = ContractRuntime.IsContractActive(TheBravestId);
        _demolitionExpertActive = ContractRuntime.IsContractActive(DemolitionExpertId);
        _strongBodyActive = ContractRuntime.IsContractActive(StrongBodyId);
        _raidCommandActive = ContractRuntime.IsContractActive(RaidCommandId);
        _precisionShootingActive = ContractRuntime.IsContractActive(PrecisionShootingId);
        _exquisiteArmorActive = ContractRuntime.IsContractActive(ExquisiteArmorId);
        _weaponModificationActive = ContractRuntime.IsContractActive(WeaponModificationId);
        _harshTrainingActive = ContractRuntime.IsContractActive(HarshTrainingId);

        _anyStatActive = _strongBodyActive || _raidCommandActive || _precisionShootingActive ||
                         _weaponModificationActive || _demolitionExpertActive || _theBravestActive;
        _anyResistanceActive = _neverEndingBattleActive || _theBravestActive || _exquisiteArmorActive;

        if (!_narrowEscapeActive && activeNarrowEscape.Count > 0)
        {
            ClearNarrowEscapeEntries();
        }
    }

    internal static void ClearRound()
    {
        _neverEndingBattleActive = false;
        _marksmanActive = false;
        _narrowEscapeActive = false;
        _surrenderActive = false;
        _theBravestActive = false;
        _demolitionExpertActive = false;
        _strongBodyActive = false;
        _raidCommandActive = false;
        _precisionShootingActive = false;
        _exquisiteArmorActive = false;
        _weaponModificationActive = false;
        _harshTrainingActive = false;
        _anyStatActive = false;
        _anyResistanceActive = false;
        ClearNarrowEscapeEntries();
    }

    internal static void Dispose()
    {
        ClearRound();
        narrowEscapePool.Clear();
    }

    internal static void Update(float deltaTime)
    {
        if (deltaTime <= 0f || activeNarrowEscape.Count == 0) { return; }
        if (!IsAuthoritySide() || GameMain.GameSession is not { IsRunning: true }) { return; }

        for (int i = activeNarrowEscape.Count - 1; i >= 0; i--)
        {
            NarrowEscapeEntry entry = activeNarrowEscape[i];
            Character? character = entry.Character;
            if (character is null || character.Removed || character.IsDead || character.CharacterHealth is not { } health)
            {
                RemoveNarrowEscapeAt(i);
                continue;
            }

            if (!entry.Healed)
            {
                entry.DelayRemaining -= deltaTime;
                if (entry.DelayRemaining > 0f) { continue; }

                if (health.Vitality < NarrowEscapeHealthThreshold)
                {
                    ApplyNarrowEscapeHeal(health);
                    entry.Healed = true;
                    entry.FractureImmunityRemaining = NarrowEscapeFractureImmunitySeconds;
                }
                else
                {
                    RemoveNarrowEscapeAt(i);
                }
            }
            else
            {
                entry.FractureImmunityRemaining -= deltaTime;
                if (entry.FractureImmunityRemaining <= 0f)
                {
                    RemoveNarrowEscapeAt(i);
                }
            }
        }
    }

    private static bool IsAuthoritySide()
    {
#if SERVER
        return true;
#else
        return !GameMain.IsMultiplayer;
#endif
    }

    private static void ClearNarrowEscapeEntries()
    {
        for (int i = 0; i < activeNarrowEscape.Count; i++)
        {
            ReleaseNarrowEscape(activeNarrowEscape[i]);
        }
        activeNarrowEscape.Clear();
    }

    private static void RemoveNarrowEscapeAt(int index)
    {
        int lastIndex = activeNarrowEscape.Count - 1;
        NarrowEscapeEntry removed = activeNarrowEscape[index];
        if (index != lastIndex)
        {
            activeNarrowEscape[index] = activeNarrowEscape[lastIndex];
        }
        activeNarrowEscape.RemoveAt(lastIndex);
        ReleaseNarrowEscape(removed);
    }

    private static void ReleaseNarrowEscape(NarrowEscapeEntry entry)
    {
        entry.Reset();
        if (narrowEscapePool.Count < MaxPooledEntries)
        {
            narrowEscapePool.Push(entry);
        }
    }

    private static bool HasFractureImmunity(Character character)
    {
        for (int i = 0; i < activeNarrowEscape.Count; i++)
        {
            NarrowEscapeEntry entry = activeNarrowEscape[i];
            if (entry.Healed && entry.FractureImmunityRemaining > 0f && entry.Character == character)
            {
                return true;
            }
        }
        return false;
    }

    private static void ApplyNarrowEscapeHeal(CharacterHealth health)
    {
        health.ReduceAfflictionOnAllLimbs(DeepGunwoundId, 100f);
        health.ReduceAfflictionOnAllLimbs(DamageId, 100f);
        health.ReduceAfflictionOnAllLimbs(BurnId, 100f);
        health.ReduceAfflictionOnAllLimbs(BloodlossId, 100f);
        health.ReduceAfflictionOnAllLimbs(BleedingId, 1000f);
        health.ReduceAfflictionOnAllLimbs(OxygenLowId, 1000f);
        health.ReduceAfflictionOnAllLimbs(StunId, 1000f);
    }

    private static void PostfixGetStatValue(CharacterHealth __instance, StatTypes statType, ref float __result)
    {
        if (!_anyStatActive) { return; }

        float delta;
        switch (statType)
        {
            case StatTypes.MaximumHealthMultiplier:
                if (!_strongBodyActive) { return; }
                delta = StrongBodyMaxHealthBonus;
                break;
            case StatTypes.MovementSpeed:
                if (!_raidCommandActive) { return; }
                delta = RaidCommandMovementSpeedBonus;
                break;
            case StatTypes.RangedSpreadReduction:
                if (!_precisionShootingActive) { return; }
                delta = PrecisionShootingSpreadReductionBonus;
                break;
            case StatTypes.RangedAttackMultiplier:
                if (!_weaponModificationActive) { return; }
                delta = WeaponModRangedDamageBonus;
                break;
            case StatTypes.RangedAttackSpeed:
                if (!_weaponModificationActive) { return; }
                delta = WeaponModRangedSpeedBonus;
                break;
            case StatTypes.ExplosionDamageMultiplier:
                if (!_demolitionExpertActive) { return; }
                delta = DemolitionExplosionDamageBonus;
                break;
            case StatTypes.ExplosionRadiusMultiplier:
                if (!_demolitionExpertActive) { return; }
                delta = DemolitionExplosionRadiusBonus;
                break;
            case StatTypes.AttackMultiplier:
                if (!_theBravestActive || __instance.Vitality <= __instance.MaxVitality * 0.5f) { return; }
                delta = TheBravestHighHpAttackBonus;
                break;
            default:
                return;
        }

        if (!IsDeepEnemy(__instance.Character)) { return; }
        __result += delta;
    }

    private static void PostfixHasFlag(CharacterHealth __instance, AbilityFlags flagType, ref bool __result)
    {
        if (!_neverEndingBattleActive || __result || flagType != AbilityFlags.AlwaysStayConscious) { return; }
        if (!IsDeepEnemy(__instance.Character)) { return; }
        __result = true;
    }

    private static void PostfixGetAbilityResistance(Character __instance, AfflictionPrefab? affliction, ref float __result)
    {
        if (_neverEndingBattleActive || affliction is null) { return; }
        if (affliction.Identifier != DamageId && affliction.AfflictionType != DamageId &&
            affliction.Identifier != ShrapnelResidueId && affliction.AfflictionType != ShrapnelResidueId)
        {
            return;
        }
        if (__instance.CharacterHealth is not { Vitality: <= 0f } || !IsDeepEnemy(__instance)) { return; }
        __result *= DownedDamageMultiplier;
    }

    private static void PostfixGetResistance(CharacterHealth __instance, AfflictionPrefab? afflictionPrefab, ref float __result)
    {
        if (!_anyResistanceActive && activeNarrowEscape.Count == 0) { return; }
        if (afflictionPrefab is null) { return; }
        Character? character = __instance.Character;
        if (!IsDeepEnemy(character)) { return; }

        Identifier id = afflictionPrefab.Identifier;
        Identifier type = afflictionPrefab.AfflictionType;
        float delta = 0f;

        if (_neverEndingBattleActive && (id == BleedingId || type == BleedingId))
        {
            delta += NeverEndingBleedResistanceBonus;
        }

        if (_theBravestActive && __instance.Vitality <= __instance.MaxVitality * 0.5f &&
            (id == DamageId || type == DamageId || id == DeepGunwoundId || type == DeepGunwoundId))
        {
            delta += TheBravestLowHpResistanceBonus;
        }

        if (_exquisiteArmorActive &&
            (id == DeepBulletInjuryId || id == DeepBulletInjuryArmId || id == DeepBulletInjuryGroinId))
        {
            delta += ExquisiteArmorResistanceBonus;
        }

        if (activeNarrowEscape.Count > 0 && (id == FracturesId || type == FracturesId) && HasFractureImmunity(character!))
        {
            delta += NarrowEscapeFractureResistanceBonus;
        }

        if (delta == 0f) { return; }
        // Exact equivalent of vanilla GetResistance: 1 - (1 - (r + delta)) * m == (1 - (1 - r) * m) + delta * m.
        float abilityMultiplier = character!.GetAbilityResistance(afflictionPrefab);
        if (float.IsFinite(abilityMultiplier))
        {
            __result += delta * abilityMultiplier;
        }
    }

    private static void PrefixApplyDamage(AttackResult attackResult)
    {
        if (!_marksmanActive || attackResult.Afflictions is null) { return; }

        for (int i = 0; i < attackResult.Afflictions.Count; i++)
        {
            Affliction affliction = attackResult.Afflictions[i];
            if (affliction.Source is not { } source || !IsDeepEnemy(source)) { continue; }

            Identifier id = affliction.Prefab.Identifier;
            if (id == GunshotWoundId)
            {
                affliction.SetStrength(affliction.Strength * MarksmanGunshotMultiplier);
            }
            else if (id == DeepHeadshotDeadlyId || id == DeepHeadshotDeadlyIrresistibleId)
            {
                affliction.SetStrength(affliction.Strength * MarksmanHeadshotMultiplier);
            }
        }
    }

    private static void PrefixThrowableUpdate(Throwable __instance, out (bool Active, float OriginalForce) __state)
    {
        if (!_demolitionExpertActive || __instance.Item?.ParentInventory?.Owner is not Character c || !IsDeepEnemy(c))
        {
            __state = default;
            return;
        }
        float original = __instance.ThrowForce;
        __state = (true, original);
        __instance.ThrowForce = original * DemolitionThrowForceMultiplier;
    }

    private static Exception? FinalizerThrowableUpdate(Throwable __instance, (bool Active, float OriginalForce) __state, Exception? __exception)
    {
        if (__state.Active)
        {
            __instance.ThrowForce = __state.OriginalForce;
        }
        return __exception;
    }

    private static void PostfixRecalculateVitality(CharacterHealth __instance)
    {
        if (!_narrowEscapeActive || !IsAuthoritySide() || __instance.Vitality > 0f) { return; }
        Character? character = __instance.Character;
        if (character is null || character.Removed || character.IsDead || !IsDeepEnemy(character)) { return; }

        for (int i = 0; i < activeNarrowEscape.Count; i++)
        {
            NarrowEscapeEntry existing = activeNarrowEscape[i];
            if (!existing.Healed && existing.Character == character) { return; }
        }

        NarrowEscapeEntry entry = narrowEscapePool.Count > 0 ? narrowEscapePool.Pop() : new NarrowEscapeEntry();
        entry.Character = character;
        entry.DelayRemaining = NarrowEscapeDelaySeconds;
        entry.FractureImmunityRemaining = 0f;
        entry.Healed = false;
        activeNarrowEscape.Add(entry);
    }
}
