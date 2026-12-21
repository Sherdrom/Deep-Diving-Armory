namespace TalentsEnemy;

/// <summary>
/// XML-driven runtime executor for enemy job profiles parsed by <see cref="EnemyJobProfileRules"/>.
/// Replaces the retired XML talent files (<c>talent_common_enemy.xml</c>, <c>talent_elite_enemy.xml</c>)
/// and hardcoded job ID / stat tables so tuning or adding enemy jobs only requires editing <c>&lt;Job&gt;</c> XML.
///
/// Hot path guarantees:
/// - Zero background polling loops, zero status afflictions.
/// - O(1) <c>uint</c> lookup by <c>JobPrefab.UintIdentifier</c> with module-level boolean short-circuits.
/// - Nearby-enemy resistance is evaluated lazily only when a matching curve affliction is queried,
///   cached per character for the configured <c>deep_cacheinterval</c>, and cleared on
///   <see cref="ClearRound"/> / <see cref="Dispose"/>.
/// - Limb damage scaling and stun suppression read <see cref="Affliction.Source"/> inside
///   <c>CharacterHealth.ApplyDamage</c> without consuming any attack-window token.
/// </summary>
internal static class EnemyTalentsPatch
{
    private const string LogPrefix = "[EnemyTalents] ";

    private sealed class NearbyCache
    {
        internal double ExpiresAt;
        internal int Count;
    }

    private readonly record struct MonsterBypassState(bool Active, Character? PreviousAttacker);

    private static readonly Identifier GunshotWoundId = "gunshotwound".ToIdentifier();
    private static readonly Identifier StunId = AfflictionPrefab.StunType;
    private static readonly Identifier IncrementalStunId = "incrementalstun".ToIdentifier();
    private static readonly Identifier ProgressiveStunId = "progressivestun".ToIdentifier();

    private static readonly ConditionalWeakTable<Character, NearbyCache> NearbyCaches = new();

    [ThreadStatic]
    private static Character? _monsterFriendlyFireAttacker;

    [ThreadStatic]
    private static float _monsterFriendlyFireBonus;

    private static bool _installed;

    internal static bool IsCommon(Character? character)
        => EnemyJobProfileRules.TryGetProfile(character, out EnemyJobProfile profile) && profile.Tier == EnemyTier.Common;

    internal static bool IsElite(Character? character)
        => EnemyJobProfileRules.TryGetProfile(character, out EnemyJobProfile profile) && profile.Tier == EnemyTier.Elite;

    internal static bool IsAnyDeepEnemy(Character? character)
        => EnemyJobProfileRules.TryGetProfile(character, out EnemyJobProfile profile) && profile.Tier != EnemyTier.None;

    internal static bool IgnoreNoFriendlyFire(Character? character)
        => EnemyJobProfileRules.TryGetProfile(character, out EnemyJobProfile profile) && profile.IgnoreNoFriendlyFire;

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
            DebugConsole.ThrowError(LogPrefix + "CharacterHealth.GetResistance not found; enemy downed/dynamic resistances disabled.");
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
        DebugConsole.NewMessage(LogPrefix + "XML-driven enemy job profile hooks installed (O(1) uint lookup).");
    }

    internal static void ClearRound()
    {
        NearbyCaches.Clear();
        _monsterFriendlyFireAttacker = null;
        _monsterFriendlyFireBonus = 0f;
    }

    internal static void Dispose() => ClearRound();

    private static bool IsFriendly(Character self, Character other)
    {
        if (self.AIController is HumanAIController humanAI)
        {
            return humanAI.IsFriendly(other);
        }
        return self.TeamID == other.TeamID;
    }

    private static int GetNearbyEnemyCount(Character character, EnemyJobProfile profile)
    {
        NearbyCache cache = NearbyCaches.GetOrCreateValue(character);
        double now = Timing.TotalTime;
        if (now < cache.ExpiresAt) { return cache.Count; }

        int count = 0;
        int maxCount = profile.NearbyMaxCount;
        float rangeSq = profile.NearbyRangeSq;
        Vector2 origin = character.WorldPosition;
        Submarine? sub = character.Submarine;
        foreach (Character other in Character.CharacterList)
        {
            if (other is null || other == character || other.Removed || other.IsDead || other.Submarine != sub) { continue; }
            if (IsFriendly(character, other)) { continue; }
            if (Vector2.DistanceSquared(origin, other.WorldPosition) >= rangeSq) { continue; }
            count++;
            if (count >= maxCount) { break; }
        }

        cache.Count = count;
        cache.ExpiresAt = now + profile.NearbyCacheInterval;
        return count;
    }

    private static void PostfixGetStatValue(CharacterHealth __instance, StatTypes statType, ref float __result)
    {
        if (EnemyJobProfileRules.HasAnyStatModifiers && EnemyJobProfileRules.HasStatType(statType))
        {
            if (EnemyJobProfileRules.TryGetProfile(__instance.Character, out EnemyJobProfile profile) &&
                profile.StatModifiers.Length > 0)
            {
                __result += profile.GetStatDelta(statType);
            }
        }

        if (statType == StatTypes.TeamAttackMultiplier &&
            _monsterFriendlyFireAttacker is { } active &&
            active == __instance.Character)
        {
            __result += _monsterFriendlyFireBonus;
        }
    }

    private static void PostfixGetAbilityResistance(Character __instance, AfflictionPrefab? affliction, ref float __result)
    {
        if (!EnemyJobProfileRules.HasAnyAbilityResistances || affliction is null) { return; }
        if (!EnemyJobProfileRules.TryGetProfile(__instance, out EnemyJobProfile profile) ||
            profile.AbilityResistances.Length == 0)
        {
            return;
        }

        __result = profile.ApplyAbilityResistances(affliction.Identifier, affliction.AfflictionType, __result);
    }

    private static void PostfixGetResistance(CharacterHealth __instance, AfflictionPrefab? afflictionPrefab, ref float __result)
    {
        if (!EnemyJobProfileRules.HasAnyResistanceRules || afflictionPrefab is null) { return; }
        Character? character = __instance.Character;
        if (!EnemyJobProfileRules.TryGetProfile(character, out EnemyJobProfile profile)) { return; }
        if (!profile.HasDownedResistances && !profile.HasNearbyCurves) { return; }

        Identifier id = afflictionPrefab.Identifier;
        Identifier type = afflictionPrefab.AfflictionType;
        float delta = 0f;

        if (profile.HasDownedResistances && __instance.Vitality <= 0f)
        {
            delta += profile.GetDownedResistanceDelta(id, type);
        }

        if (profile.HasNearbyCurves && profile.MatchesAnyNearbyCurve(id, type))
        {
            int nearby = GetNearbyEnemyCount(character!, profile);
            if (nearby > 0)
            {
                delta += profile.GetNearbyResistanceDelta(id, type, nearby);
            }
        }

        if (delta == 0f) { return; }
        float abilityMultiplier = character!.GetAbilityResistance(afflictionPrefab);
        if (float.IsFinite(abilityMultiplier))
        {
            __result += delta * abilityMultiplier;
        }
    }

    private static void PrefixApplyAttack(Character __instance, Character? attacker, out (MonsterBypassState State, float PreviousBonus) __state)
    {
        if (!EnemyJobProfileRules.HasAnyMonsterBonus ||
            attacker is null || __instance is null || __instance.IsHuman || __instance.IsPet ||
            attacker.TeamID != __instance.TeamID ||
            !EnemyJobProfileRules.TryGetProfile(attacker, out EnemyJobProfile profile) ||
            profile.MonsterAttackBonus == 0f)
        {
            __state = default;
            return;
        }

        __state = (new MonsterBypassState(true, _monsterFriendlyFireAttacker), _monsterFriendlyFireBonus);
        _monsterFriendlyFireAttacker = attacker;
        _monsterFriendlyFireBonus = profile.MonsterAttackBonus;
    }

    private static Exception? FinalizerApplyAttack((MonsterBypassState State, float PreviousBonus) __state, Exception? __exception)
    {
        if (__state.State.Active)
        {
            _monsterFriendlyFireAttacker = __state.State.PreviousAttacker;
            _monsterFriendlyFireBonus = __state.PreviousBonus;
        }
        return __exception;
    }

    private static void PrefixApplyDamage(CharacterHealth __instance, Limb? hitLimb, AttackResult attackResult)
    {
        if (!EnemyJobProfileRules.HasAnyLimbOrStunRule ||
            attackResult.Afflictions is null || attackResult.Afflictions.Count == 0)
        {
            return;
        }

        Character? victim = __instance.Character;

        for (int i = 0; i < attackResult.Afflictions.Count; i++)
        {
            Affliction affliction = attackResult.Afflictions[i];
            if (affliction.Source is not { } source ||
                !EnemyJobProfileRules.TryGetProfile(source, out EnemyJobProfile profile) ||
                !profile.HasLimbOrStunRule)
            {
                continue;
            }

            Identifier id = affliction.Prefab.Identifier;
            if (id == GunshotWoundId && hitLimb is not null)
            {
                float limbMult = GetLimbGunshotMultiplier(hitLimb.type, profile);
                if (limbMult != 1f)
                {
                    affliction.SetStrength(affliction.Strength * limbMult);
                }
            }
            else if (profile.SuppressStun &&
                     (id == StunId || id == IncrementalStunId || id == ProgressiveStunId) &&
                     victim is not null && !IsFriendly(source, victim))
            {
                affliction.SetStrength(0f);
            }
        }
    }

    private static float GetLimbGunshotMultiplier(LimbType limbType, EnemyJobProfile profile) => limbType switch
    {
        LimbType.LeftArm or LimbType.RightArm or LimbType.LeftHand or LimbType.RightHand or
        LimbType.LeftForearm or LimbType.RightForearm => profile.UpperLimbGunshotMultiplier,

        LimbType.Waist or LimbType.LeftThigh or LimbType.RightThigh or LimbType.LeftLeg or
        LimbType.RightLeg or LimbType.LeftFoot or LimbType.RightFoot => profile.LowerLimbGunshotMultiplier,

        _ => 1f
    };
}
