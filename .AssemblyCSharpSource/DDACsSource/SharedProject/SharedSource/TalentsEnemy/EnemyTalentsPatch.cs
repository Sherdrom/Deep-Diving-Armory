namespace TalentsEnemy;

/// <summary>
/// Direct C# replacements for the retired XML talent files <c>talent_common_enemy.xml</c>
/// (<c>deep_talent_common_enemy</c>) and <c>talent_elite_enemy.xml</c> (<c>deep_talent_elite_enemy</c>).
///
/// Enemy tiers are identified directly in O(1) by <see cref="Character.JobIdentifier"/>:
/// - Common: <c>deep_securityofficer_enemy</c>, <c>deep_medicaldoctor_enemy</c>
/// - Elite:  <c>deep_securityofficer_enemy_elite</c>, <c>deep_medicaldoctor_enemy_elite</c>
///
/// Hot path guarantees:
/// - Zero background polling loops, zero status afflictions, zero dictionary warm-up caches.
/// - Elite nearby-enemy resistance is evaluated lazily only when an elite enemy takes a resistance
///   lookup for <c>damage</c>, <c>deep_bullet_injury_head</c>, or <c>Shrapnel_residue</c>, and is
///   cached per character for 0.9s (cleared on <see cref="ClearRound"/> / <see cref="Dispose"/>).
/// - Limb damage reduction and stun suppression read <see cref="Affliction.Source"/> inside
///   <c>CharacterHealth.ApplyDamage</c> without polluting victim characters with 1s buffs or
///   consuming any attack-window token.
/// </summary>
internal static class EnemyTalentsPatch
{
    private const string LogPrefix = "[EnemyTalents] ";

    private enum EnemyTier : byte
    {
        None = 0,
        Common = 1,
        Elite = 2
    }

    private sealed class NearbyCache
    {
        internal double ExpiresAt;
        internal int Count;
    }

    private readonly record struct MonsterBypassState(bool Active, Character? PreviousAttacker);

    internal static readonly Identifier CommonSecurityJobId = "deep_securityofficer_enemy".ToIdentifier();
    internal static readonly Identifier CommonMedicalJobId = "deep_medicaldoctor_enemy".ToIdentifier();
    internal static readonly Identifier EliteSecurityJobId = "deep_securityofficer_enemy_elite".ToIdentifier();
    internal static readonly Identifier EliteMedicalJobId = "deep_medicaldoctor_enemy_elite".ToIdentifier();

    private static readonly Identifier AlienInfectionId = "alieninfection".ToIdentifier();
    private static readonly Identifier PoisonId = "poison".ToIdentifier();
    private static readonly Identifier BluntTraumaId = "blunttrauma".ToIdentifier();
    private static readonly Identifier FracturesId = "fractures".ToIdentifier();
    private static readonly Identifier AmputationId = "t_amputation".ToIdentifier();
    private static readonly Identifier ArterialCutId = "arterialcut".ToIdentifier();
    private static readonly Identifier DamageId = AfflictionPrefab.DamageType;
    private static readonly Identifier ShrapnelResidueId = "Shrapnel_residue".ToIdentifier();
    private static readonly Identifier BulletInjuryHeadId = "deep_bullet_injury_head".ToIdentifier();
    private static readonly Identifier GunshotWoundId = "gunshotwound".ToIdentifier();
    private static readonly Identifier StunId = AfflictionPrefab.StunType;
    private static readonly Identifier IncrementalStunId = "incrementalstun".ToIdentifier();
    private static readonly Identifier ProgressiveStunId = "progressivestun".ToIdentifier();

    private const float SpreadReductionBonus = 10f;
    private const float MonsterTeamAttackBonus = 1f;
    private const float DownedEliteResistanceDelta = -1f;
    private const float UpperLimbGunshotMultiplier = 0.5f;
    private const float LowerLimbGunshotMultiplier = 0.3f;
    private const float NearbyEnemyRangeSq = 2000f * 2000f;
    private const double NearbyCacheTtl = 0.9;

    private static readonly ConditionalWeakTable<Character, NearbyCache> NearbyCaches = new();

    [ThreadStatic]
    private static Character? _monsterFriendlyFireAttacker;

    private static bool _installed;

    internal static bool IsCommon(Character? character) => GetEnemyTier(character) == EnemyTier.Common;
    internal static bool IsElite(Character? character) => GetEnemyTier(character) == EnemyTier.Elite;
    internal static bool IsAnyDeepEnemy(Character? character) => GetEnemyTier(character) != EnemyTier.None;

    internal static void Install(Harmony harmony)
    {
        if (_installed) { return; }

        int patched = 0;

        MethodInfo? getStatTarget = AccessTools.DeclaredMethod(typeof(CharacterHealth), nameof(CharacterHealth.GetStatValue), [typeof(StatTypes)]);
        if (getStatTarget is null)
        {
            DebugConsole.ThrowError(LogPrefix + "CharacterHealth.GetStatValue not found; enemy spread and monster damage overrides disabled.");
        }
        else
        {
            harmony.Patch(getStatTarget, postfix: new HarmonyMethod(typeof(EnemyTalentsPatch), nameof(PostfixGetStatValue)));
            patched++;
        }

        MethodInfo? getAbilityResTarget = AccessTools.DeclaredMethod(typeof(Character), nameof(Character.GetAbilityResistance), [typeof(AfflictionPrefab)]);
        if (getAbilityResTarget is null)
        {
            DebugConsole.ThrowError(LogPrefix + "Character.GetAbilityResistance not found; enemy immunities disabled.");
        }
        else
        {
            harmony.Patch(getAbilityResTarget, postfix: new HarmonyMethod(typeof(EnemyTalentsPatch), nameof(PostfixGetAbilityResistance)));
            patched++;
        }

        MethodInfo? getResistanceTarget = AccessTools.DeclaredMethod(typeof(CharacterHealth), nameof(CharacterHealth.GetResistance),
            [typeof(AfflictionPrefab), typeof(LimbType)]);
        if (getResistanceTarget is null)
        {
            DebugConsole.ThrowError(LogPrefix + "CharacterHealth.GetResistance not found; elite downed/dynamic resistances disabled.");
        }
        else
        {
            var postfix = new HarmonyMethod(typeof(EnemyTalentsPatch), nameof(PostfixGetResistance))
            {
                priority = Priority.High
            };
            harmony.Patch(getResistanceTarget, postfix: postfix);
            patched++;
        }

        MethodInfo? applyAttackTarget = AccessTools.DeclaredMethod(typeof(Character), nameof(Character.ApplyAttack),
            [typeof(Character), typeof(Vector2), typeof(Attack), typeof(float), typeof(Vector2), typeof(bool), typeof(Limb), typeof(float)]);
        if (applyAttackTarget is null)
        {
            DebugConsole.ThrowError(LogPrefix + "Character.ApplyAttack not found; enemy-vs-monster damage override disabled.");
        }
        else
        {
            harmony.Patch(applyAttackTarget,
                prefix: new HarmonyMethod(typeof(EnemyTalentsPatch), nameof(PrefixApplyAttack)),
                finalizer: new HarmonyMethod(typeof(EnemyTalentsPatch), nameof(FinalizerApplyAttack)));
            patched++;
        }

        MethodInfo? applyDamageTarget = AccessTools.DeclaredMethod(typeof(CharacterHealth), "ApplyDamage",
            [typeof(Limb), typeof(AttackResult), typeof(bool), typeof(bool)]);
        if (applyDamageTarget is null)
        {
            DebugConsole.ThrowError(LogPrefix + "CharacterHealth.ApplyDamage not found; enemy limb balance and stun suppression disabled.");
        }
        else
        {
            harmony.Patch(applyDamageTarget, prefix: new HarmonyMethod(typeof(EnemyTalentsPatch), nameof(PrefixApplyDamage)));
            patched++;
        }

        if (patched == 0) { return; }

        _installed = true;
        DebugConsole.NewMessage(LogPrefix + "direct common/elite enemy effects installed (job-based O(1) lookup).");
    }

    internal static void ClearRound()
    {
        NearbyCaches.Clear();
        _monsterFriendlyFireAttacker = null;
    }

    internal static void Dispose() => ClearRound();

    private static EnemyTier GetEnemyTier(Character? character)
    {
        if (character is null || character.Removed) { return EnemyTier.None; }
        Identifier job = character.JobIdentifier;
        if (job == EliteSecurityJobId || job == EliteMedicalJobId) { return EnemyTier.Elite; }
        if (job == CommonSecurityJobId || job == CommonMedicalJobId) { return EnemyTier.Common; }
        return EnemyTier.None;
    }

    private static bool IsFriendly(Character self, Character other)
    {
        if (self.AIController is HumanAIController humanAI)
        {
            return humanAI.IsFriendly(other);
        }
        return self.TeamID == other.TeamID;
    }

    private static int GetNearbyEnemyCount(Character elite)
    {
        NearbyCache cache = NearbyCaches.GetOrCreateValue(elite);
        double now = Timing.TotalTime;
        if (now < cache.ExpiresAt) { return cache.Count; }

        int count = 0;
        Vector2 origin = elite.WorldPosition;
        Submarine? sub = elite.Submarine;
        foreach (Character other in Character.CharacterList)
        {
            if (other is null || other == elite || other.Removed || other.IsDead || other.Submarine != sub) { continue; }
            if (IsFriendly(elite, other)) { continue; }
            if (Vector2.DistanceSquared(origin, other.WorldPosition) >= NearbyEnemyRangeSq) { continue; }
            count++;
            if (count >= 5) { break; }
        }

        cache.Count = count;
        cache.ExpiresAt = now + NearbyCacheTtl;
        return count;
    }

    private static void PostfixGetStatValue(CharacterHealth __instance, StatTypes statType, ref float __result)
    {
        if (statType == StatTypes.RangedSpreadReduction)
        {
            if (GetEnemyTier(__instance.Character) != EnemyTier.None)
            {
                __result += SpreadReductionBonus;
            }
            return;
        }

        if (statType == StatTypes.TeamAttackMultiplier &&
            _monsterFriendlyFireAttacker is { } active &&
            active == __instance.Character)
        {
            __result += MonsterTeamAttackBonus;
        }
    }

    private static void PostfixGetAbilityResistance(Character __instance, AfflictionPrefab? affliction, ref float __result)
    {
        if (affliction is null) { return; }
        EnemyTier tier = GetEnemyTier(__instance);
        if (tier == EnemyTier.None) { return; }

        Identifier id = affliction.Identifier;
        Identifier type = affliction.AfflictionType;

        if (id == AlienInfectionId || type == AlienInfectionId ||
            id == PoisonId || type == PoisonId ||
            id == BluntTraumaId || type == BluntTraumaId)
        {
            __result = 0f;
            return;
        }

        if (tier != EnemyTier.Elite) { return; }

        if (id == FracturesId || type == FracturesId ||
            id == AmputationId || type == AmputationId ||
            id == ArterialCutId || type == ArterialCutId)
        {
            __result = 0f;
        }
    }

    private static void PostfixGetResistance(CharacterHealth __instance, AfflictionPrefab? afflictionPrefab, ref float __result)
    {
        if (afflictionPrefab is null) { return; }
        Character? character = __instance.Character;
        if (GetEnemyTier(character) != EnemyTier.Elite) { return; }

        Identifier id = afflictionPrefab.Identifier;
        Identifier type = afflictionPrefab.AfflictionType;
        bool isDamage = id == DamageId || type == DamageId;
        bool isShrapnel = id == ShrapnelResidueId || type == ShrapnelResidueId;
        bool isHeadBullet = id == BulletInjuryHeadId;

        if (!isDamage && !isShrapnel && !isHeadBullet) { return; }

        float delta = 0f;

        if (__instance.Vitality <= 0f && (isDamage || isShrapnel))
        {
            delta += DownedEliteResistanceDelta;
        }

        int nearby = GetNearbyEnemyCount(character!);
        if (nearby >= 2)
        {
            if (isDamage)
            {
                delta += nearby switch
                {
                    2 => 0.2f,
                    3 => 0.4f,
                    4 => 0.6f,
                    _ => 0.7f
                };
            }
            if (isHeadBullet)
            {
                delta += nearby switch
                {
                    2 => 0.2f,
                    3 => 0.4f,
                    4 => 0.5f,
                    _ => 0.6f
                };
            }
            if (isShrapnel && nearby >= 3)
            {
                delta += nearby switch
                {
                    3 => 0.2f,
                    4 => 0.3f,
                    _ => 0.4f
                };
            }
        }

        if (delta == 0f) { return; }
        float abilityMultiplier = character!.GetAbilityResistance(afflictionPrefab);
        if (float.IsFinite(abilityMultiplier))
        {
            __result += delta * abilityMultiplier;
        }
    }

    private static void PrefixApplyAttack(Character __instance, Character? attacker, out MonsterBypassState __state)
    {
        if (attacker is null || __instance is null || __instance.IsHuman || __instance.IsPet ||
            attacker.TeamID != __instance.TeamID || GetEnemyTier(attacker) == EnemyTier.None)
        {
            __state = default;
            return;
        }

        __state = new MonsterBypassState(true, _monsterFriendlyFireAttacker);
        _monsterFriendlyFireAttacker = attacker;
    }

    private static Exception? FinalizerApplyAttack(MonsterBypassState __state, Exception? __exception)
    {
        if (__state.Active)
        {
            _monsterFriendlyFireAttacker = __state.PreviousAttacker;
        }
        return __exception;
    }

    private static void PrefixApplyDamage(CharacterHealth __instance, Limb? hitLimb, AttackResult attackResult)
    {
        if (attackResult.Afflictions is null || attackResult.Afflictions.Count == 0) { return; }
        Character? victim = __instance.Character;

        for (int i = 0; i < attackResult.Afflictions.Count; i++)
        {
            Affliction affliction = attackResult.Afflictions[i];
            if (affliction.Source is not { } source || GetEnemyTier(source) == EnemyTier.None) { continue; }

            Identifier id = affliction.Prefab.Identifier;
            if (id == GunshotWoundId && hitLimb is not null)
            {
                float limbMult = GetLimbGunshotMultiplier(hitLimb.type);
                if (limbMult < 1f)
                {
                    affliction.SetStrength(affliction.Strength * limbMult);
                }
            }
            else if ((id == StunId || id == IncrementalStunId || id == ProgressiveStunId) &&
                     victim is not null && !IsFriendly(source, victim))
            {
                affliction.SetStrength(0f);
            }
        }
    }

    private static float GetLimbGunshotMultiplier(LimbType limbType) => limbType switch
    {
        LimbType.LeftArm or LimbType.RightArm or LimbType.LeftHand or LimbType.RightHand or
        LimbType.LeftForearm or LimbType.RightForearm => UpperLimbGunshotMultiplier,

        LimbType.Waist or LimbType.LeftThigh or LimbType.RightThigh or LimbType.LeftLeg or
        LimbType.RightLeg or LimbType.LeftFoot or LimbType.RightFoot => LowerLimbGunshotMultiplier,

        _ => 1f
    };
}
