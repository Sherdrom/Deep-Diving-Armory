using System.Runtime.CompilerServices;
using Barotrauma.Items.Components;

using DeepDivingArmory.Quests;

namespace EnemyBattleBehavior;

/// <summary>
/// Authority-side enemy AI combat behavior suite replacing
/// Lua/Scripts/PeachTechnology/EnemyBattleBehavior.lua (including HumanAiFleeGrenade,
/// HumanAiVision, and AIRandomWeapon).
///
/// Key architectural improvements over the retired Lua script:
///   - eliminates all periodic full-map CharacterList think loops:
///       * ForceOffensive is applied on demand via Character.get_ForceOffensiveCombatBehavior;
///       * order afflictions (deep_aiorder) are triggered reactively via AddLimbAffliction and only
///         track the tiny active set until those afflictions decay;
///   - merges overlapping hooks (SpotEnemies throttle + vision context with exception-safe
///     finalizer; UseWeapon distance limit + flee fire suppression; HumanAIController.Update
///     no-crouch + grenade flee with zero-allocation fast exit when no threats exist);
///   - replaces reflection/string lookups with O(1) UintIdentifier tables, typed GetComponent,
///     and ConditionalWeakTable per-character states cleared on round end / Dispose.
/// </summary>
internal static class EnemyBattleBehaviorPatch
{
    private const string LogPrefix = "[EnemyBattleBehavior] ";

    private const float GrenadeRefreshInterval = 0.2f;
    private const float GrenadeRecheckInterval = 0.2f;
    private const float OrderRecheckInterval = 1.0f;
    private const double CounterAttackBypassSeconds = 1.0;

    private const int RandomWeaponMinCount = 2;
    private const float RandomWeaponMinPriority = 30f;
    private const float RandomWeaponPriorityLockThreshold = 1000f;

    // Per-character runtime states (ConditionalWeakTable auto-cleans GC'd characters and is
    // explicitly cleared on ClearRound / Dispose to avoid ALC unload leaks).
    private static readonly ConditionalWeakTable<Character, AiState> States = new();

    // Incremental grenade tracking (only populated when flee-threat items exist).
    private static readonly HashSet<Item> TrackedGrenades = new();
    private static readonly List<Item> StaleGrenades = new();
    private static readonly List<ActiveThreat> ActiveThreats = new();
    private static double _nextGrenadeRefresh;
    private static int _activeFleeingCount;

    // Reactive order-affliction tracking (empty most of the time -> zero CPU).
    private static readonly HashSet<Character> ActiveOrderCharacters = new();
    private static readonly List<Character> StaleOrderCharacters = new();
    private static double _nextOrderCheck;

    // SpotEnemies body-FOV context (protected by Harmony finalizer).
    private static Character? _spotSeer;
    private static int _spotDepth;

    // Cached AddCombatObjective handle (handles optional parameter additions across game patches safely).
    private static MethodInfo? _addCombatObjectiveMethod;
    private static int _addCombatObjectiveParamCount;

    // Reused weapon collection scratch buffers (cleared in finally).
    private static readonly List<WeaponCandidate> WeaponBuffer = new();
    private static readonly List<WeaponCandidate> CandidateBuffer = new();

    private static bool IsAuthoritative =>
#if SERVER
        true;
#else
        !GameMain.IsMultiplayer;
#endif

    private sealed class AiState
    {
        internal double LastSpotTime = double.NegativeInfinity;
        internal double LastAttackedTime = double.NegativeInfinity;

        internal bool Fleeing;
        internal float FleeX;
        internal float FleeY;
        internal double NextFleeRecheck;

        internal double LastWeaponSwitchTime = double.NegativeInfinity;
        internal Item? ChosenWeapon;
    }

    private readonly struct ActiveThreat
    {
        internal readonly float X;
        internal readonly float Y;
        internal readonly float Range;
        internal readonly float RangeSqr;
        internal readonly Character? Holder;

        internal ActiveThreat(float x, float y, float range, float rangeSqr, Character? holder)
        {
            X = x;
            Y = y;
            Range = range;
            RangeSqr = rangeSqr;
            Holder = holder;
        }
    }

    private readonly struct SpotScope
    {
        internal readonly bool Entered;
        internal readonly Character? PreviousSeer;

        internal SpotScope(bool entered, Character? previousSeer)
        {
            Entered = entered;
            PreviousSeer = previousSeer;
        }
    }

    private readonly struct WeaponCandidate
    {
        internal readonly Item Item;
        internal readonly float Priority;

        internal WeaponCandidate(Item item, float priority)
        {
            Item = item;
            Priority = priority;
        }
    }

    internal static void Install(Harmony harmony)
    {
        MethodInfo? humanUpdate = AccessTools.DeclaredMethod(typeof(HumanAIController), nameof(HumanAIController.Update), [typeof(float)]);
        MethodInfo? spotEnemies = AccessTools.DeclaredMethod(typeof(HumanAIController), "SpotEnemies", Type.EmptyTypes);
        MethodInfo? respondToAttack = AccessTools.DeclaredMethod(typeof(HumanAIController), "RespondToAttack",
            [typeof(Character), typeof(AttackResult), typeof(AttackResult?)]);
        MethodInfo? canSeeTarget = AccessTools.DeclaredMethod(typeof(Character), nameof(Character.CanSeeTarget),
            [typeof(ISpatialEntity), typeof(ISpatialEntity), typeof(bool), typeof(bool)]);
        MethodInfo? getForceOffensive = AccessTools.PropertyGetter(typeof(Character), nameof(Character.ForceOffensiveCombatBehavior));

        MethodInfo? attack = AccessTools.DeclaredMethod(typeof(AIObjectiveCombat), "Attack", [typeof(float)]);
        MethodInfo? useWeapon = AccessTools.DeclaredMethod(typeof(AIObjectiveCombat), "UseWeapon", [typeof(float)]);
        MethodInfo? checkState = AccessTools.DeclaredMethod(typeof(AIObjectiveCombat), "CheckObjectiveState", Type.EmptyTypes);
        MethodInfo? getPriority = AccessTools.DeclaredMethod(typeof(AIObjectiveCombat), "GetPriority", Type.EmptyTypes);
        MethodInfo? tryArm = AccessTools.DeclaredMethod(typeof(AIObjectiveCombat), "TryArm", Type.EmptyTypes);

        MethodInfo? targetUpdateMult = AccessTools.PropertyGetter(typeof(AIObjectiveFightIntruders), "TargetUpdateTimeMultiplier");
        MethodInfo? isValidTarget = AccessTools.DeclaredMethod(typeof(AIObjectiveFightIntruders), nameof(AIObjectiveFightIntruders.IsValidTarget),
            [typeof(Character), typeof(Character), typeof(bool)]);

        ConstructorInfo? itemCtor = AccessTools.DeclaredConstructor(typeof(Item),
            [typeof(Rectangle), typeof(ItemPrefab), typeof(Submarine), typeof(bool), typeof(ushort)]);
        MethodInfo? itemRemove = AccessTools.DeclaredMethod(typeof(Item), nameof(Item.Remove), Type.EmptyTypes);
        MethodInfo? addLimbAffliction = FindAddLimbAfflictionMethod();
        CacheAddCombatObjectiveMethod();

        int installed = 0;

        if (humanUpdate is not null)
        {
            harmony.Patch(humanUpdate, postfix: new HarmonyMethod(typeof(EnemyBattleBehaviorPatch), nameof(OnHumanAIUpdate)));
            installed++;
        }
        else { DebugConsole.ThrowError(LogPrefix + "HumanAIController.Update not found."); }

        if (spotEnemies is not null)
        {
            harmony.Patch(spotEnemies,
                prefix: new HarmonyMethod(typeof(EnemyBattleBehaviorPatch), nameof(OnSpotEnemiesPrefix)),
                finalizer: new HarmonyMethod(typeof(EnemyBattleBehaviorPatch), nameof(OnSpotEnemiesFinalizer)));
            installed++;
        }
        else { DebugConsole.ThrowError(LogPrefix + "HumanAIController.SpotEnemies not found."); }

        if (respondToAttack is not null)
        {
            harmony.Patch(respondToAttack, prefix: new HarmonyMethod(typeof(EnemyBattleBehaviorPatch), nameof(OnRespondToAttackPrefix)));
            installed++;
        }
        else { DebugConsole.ThrowError(LogPrefix + "HumanAIController.RespondToAttack not found."); }

        if (canSeeTarget is not null)
        {
            harmony.Patch(canSeeTarget, postfix: new HarmonyMethod(typeof(EnemyBattleBehaviorPatch), nameof(OnCanSeeTargetPostfix)));
            installed++;
        }
        else { DebugConsole.ThrowError(LogPrefix + "Character.CanSeeTarget not found."); }

        if (getForceOffensive is not null)
        {
            harmony.Patch(getForceOffensive, postfix: new HarmonyMethod(typeof(EnemyBattleBehaviorPatch), nameof(OnGetForceOffensivePostfix)));
            installed++;
        }
        else { DebugConsole.ThrowError(LogPrefix + "Character.get_ForceOffensiveCombatBehavior not found."); }

        if (attack is not null)
        {
            harmony.Patch(attack, postfix: new HarmonyMethod(typeof(EnemyBattleBehaviorPatch), nameof(OnCombatAttackPostfix)));
            installed++;
        }
        else { DebugConsole.ThrowError(LogPrefix + "AIObjectiveCombat.Attack not found."); }

        if (useWeapon is not null)
        {
            harmony.Patch(useWeapon, prefix: new HarmonyMethod(typeof(EnemyBattleBehaviorPatch), nameof(OnUseWeaponPrefix)));
            installed++;
        }
        else { DebugConsole.ThrowError(LogPrefix + "AIObjectiveCombat.UseWeapon not found."); }

        if (checkState is not null)
        {
            harmony.Patch(checkState, prefix: new HarmonyMethod(typeof(EnemyBattleBehaviorPatch), nameof(OnCheckObjectiveStatePrefix)));
            installed++;
        }
        else { DebugConsole.ThrowError(LogPrefix + "AIObjectiveCombat.CheckObjectiveState not found."); }

        if (getPriority is not null)
        {
            harmony.Patch(getPriority, postfix: new HarmonyMethod(typeof(EnemyBattleBehaviorPatch), nameof(OnGetPriorityPostfix)));
            installed++;
        }
        else { DebugConsole.ThrowError(LogPrefix + "AIObjectiveCombat.GetPriority not found."); }

        if (tryArm is not null)
        {
            harmony.Patch(tryArm, postfix: new HarmonyMethod(typeof(EnemyBattleBehaviorPatch), nameof(OnTryArmPostfix)));
            installed++;
        }
        else { DebugConsole.ThrowError(LogPrefix + "AIObjectiveCombat.TryArm not found."); }

        if (targetUpdateMult is not null)
        {
            harmony.Patch(targetUpdateMult, postfix: new HarmonyMethod(typeof(EnemyBattleBehaviorPatch), nameof(OnGetTargetUpdateMultiplierPostfix)));
            installed++;
        }
        else { DebugConsole.ThrowError(LogPrefix + "AIObjectiveFightIntruders.get_TargetUpdateTimeMultiplier not found."); }

        if (isValidTarget is not null)
        {
            harmony.Patch(isValidTarget, prefix: new HarmonyMethod(typeof(EnemyBattleBehaviorPatch), nameof(OnIsValidTargetPrefix)));
            installed++;
        }
        else { DebugConsole.ThrowError(LogPrefix + "AIObjectiveFightIntruders.IsValidTarget not found."); }

        if (itemCtor is not null && itemRemove is not null)
        {
            harmony.Patch(itemCtor, postfix: new HarmonyMethod(typeof(EnemyBattleBehaviorPatch), nameof(OnItemCreated)));
            harmony.Patch(itemRemove, postfix: new HarmonyMethod(typeof(EnemyBattleBehaviorPatch), nameof(OnItemRemoved)));
            installed += 2;
        }
        else { DebugConsole.ThrowError(LogPrefix + "Item constructor or Remove not found; grenade fleeing is disabled."); }

        if (addLimbAffliction is not null)
        {
            harmony.Patch(addLimbAffliction, postfix: new HarmonyMethod(typeof(EnemyBattleBehaviorPatch), nameof(OnAfflictionApplied)));
            installed++;
        }
        else { DebugConsole.ThrowError(LogPrefix + "CharacterHealth.AddLimbAffliction not found; deep_aiorder afflictions are disabled."); }

        DebugConsole.NewMessage($"{LogPrefix}installed {installed} hook(s) (job combat rules, grenade flee, body FOV, random weapon switch, order afflictions).");
    }

    internal static void OnRoundStarted()
    {
        ClearRuntime();
        if (!IsAuthoritative || !EnemyBattleBehaviorRules.HasFleeItems) { return; }

        foreach (Item item in Item.ItemList)
        {
            if (item is null || item.Removed) { continue; }
            if (EnemyBattleBehaviorRules.TryGetFleeItem(item.Prefab.UintIdentifier, out _))
            {
                TrackedGrenades.Add(item);
            }
        }
    }

    internal static void Update(float deltaTime)
    {
        if (!IsAuthoritative || ActiveOrderCharacters.Count == 0 || !EnemyBattleBehaviorRules.HasOrderRules) { return; }
        if (GameMain.GameSession is null) { return; }

        double now = Timing.TotalTime;
        if (now < _nextOrderCheck) { return; }
        _nextOrderCheck = now + OrderRecheckInterval;

        try
        {
            StaleOrderCharacters.Clear();
            foreach (Character character in ActiveOrderCharacters)
            {
                if (character.Removed || character.IsDead || !character.IsHuman || character.CharacterHealth is not { } health)
                {
                    StaleOrderCharacters.Add(character);
                    continue;
                }

                if (!ApplyMatchingOrders(character, health))
                {
                    StaleOrderCharacters.Add(character);
                }
            }
            for (int i = 0; i < StaleOrderCharacters.Count; i++)
            {
                ActiveOrderCharacters.Remove(StaleOrderCharacters[i]);
            }
        }
        finally
        {
            StaleOrderCharacters.Clear();
        }
    }

    internal static void Clear()
    {
        ClearRuntime();
    }

    private static void ClearRuntime()
    {
        States.Clear();
        TrackedGrenades.Clear();
        StaleGrenades.Clear();
        ActiveThreats.Clear();
        ActiveOrderCharacters.Clear();
        StaleOrderCharacters.Clear();
        WeaponBuffer.Clear();
        CandidateBuffer.Clear();
        _nextGrenadeRefresh = 0.0;
        _nextOrderCheck = 0.0;
        _activeFleeingCount = 0;
        _spotSeer = null;
        _spotDepth = 0;
    }

    // ------------------------------------------------------------
    // 1. ForceOffensiveCombatBehavior (zero-polling on-demand getter)
    // ------------------------------------------------------------
    private static void OnGetForceOffensivePostfix(Character __instance, ref bool __result)
    {
        if (__result || !IsAuthoritative || __instance is null || !__instance.IsHuman) { return; }
        if (TryGetJobRule(__instance, out EnemyJobRule rule) && rule.ForceOffensive)
        {
            __result = true;
        }
    }

    // ------------------------------------------------------------
    // 2. HumanAIController.Update: NoCrouch + Grenade Flee
    // ------------------------------------------------------------
    private static void OnHumanAIUpdate(HumanAIController __instance)
    {
        if (!IsAuthoritative || HumanAIController.DisableCrewAI) { return; }
        Character? character = __instance?.Character;
        if (character is null || character.Removed || character.IsDead || character.IsIncapacitated) { return; }

        // 2a. Prevent crouching for jobs with deep_nocrouch="true" (and deep enemy jobs).
        AnimController? anim = character.AnimController;
        if (anim is HumanoidAnimController { Crouching: true } humanAnim)
        {
            if ((TryGetJobRule(character, out EnemyJobRule jobRule) && jobRule.NoCrouch) ||
                ContractEnemyEffects.IsDeepEnemy(character))
            {
                humanAnim.Crouching = false;
            }
        }

        // 2b. Grenade flee: O(1) zero-allocation exit when no threat items exist and nobody is fleeing.
        if (TrackedGrenades.Count == 0 && _activeFleeingCount <= 0) { return; }

        double now = Timing.TotalTime;
        if (now >= _nextGrenadeRefresh)
        {
            _nextGrenadeRefresh = now + GrenadeRefreshInterval;
            RefreshActiveThreats();
        }

        if (ActiveThreats.Count == 0 && _activeFleeingCount <= 0) { return; }

        AiState? state;
        if (ActiveThreats.Count == 0)
        {
            if (!States.TryGetValue(character, out state) || !state.Fleeing) { return; }
            state.Fleeing = false;
            if (_activeFleeingCount > 0) { _activeFleeingCount--; }
            return;
        }

        state = States.GetOrCreateValue(character);
        if (now >= state.NextFleeRecheck)
        {
            state.NextFleeRecheck = now + GrenadeRecheckInterval;
            RecheckFlee(character, state);
        }

        if (state.Fleeing && anim is not null)
        {
            anim.TargetMovement = new Vector2(state.FleeX, state.FleeY);
            anim.TargetDir = state.FleeX < 0f ? Direction.Right : Direction.Left;
        }
    }

    private static void RefreshActiveThreats()
    {
        ActiveThreats.Clear();
        if (TrackedGrenades.Count == 0) { return; }

        try
        {
            StaleGrenades.Clear();
            foreach (Item item in TrackedGrenades)
            {
                if (item.Removed)
                {
                    StaleGrenades.Add(item);
                    continue;
                }
                if (!EnemyBattleBehaviorRules.TryGetFleeItem(item.Prefab.UintIdentifier, out FleeItemRule rule))
                {
                    StaleGrenades.Add(item);
                    continue;
                }
                if (item.Condition < rule.ActiveThreshold)
                {
                    ResolveThreatPosition(item, out float x, out float y, out Character? holder);
                    ActiveThreats.Add(new ActiveThreat(x, y, rule.Range, rule.RangeSqr, holder));
                }
            }
            for (int i = 0; i < StaleGrenades.Count; i++)
            {
                TrackedGrenades.Remove(StaleGrenades[i]);
            }
        }
        finally
        {
            StaleGrenades.Clear();
        }
    }

    private static void ResolveThreatPosition(Item item, out float x, out float y, out Character? holder)
    {
        Item current = item;
        while (current.ParentInventory is { } parentInv)
        {
            Entity? owner = parentInv.Owner;
            if (owner is null) { break; }
            if (owner is Character character)
            {
                Vector2 cpos = character.WorldPosition;
                x = cpos.X;
                y = cpos.Y;
                holder = character;
                return;
            }
            if (owner is Item parentItem)
            {
                current = parentItem;
                continue;
            }
            break;
        }
        Vector2 pos = current.WorldPosition;
        x = pos.X;
        y = pos.Y;
        holder = null;
    }

    private static void RecheckFlee(Character character, AiState state)
    {
        Vector2 pos = character.WorldPosition;
        float px = pos.X;
        float py = pos.Y;
        float dirX = 0f;
        float dirY = 0f;
        bool threat = false;

        for (int i = 0; i < ActiveThreats.Count; i++)
        {
            ActiveThreat entry = ActiveThreats[i];
            if (ReferenceEquals(entry.Holder, character)) { continue; }

            float dx = px - entry.X;
            float dy = py - entry.Y;
            float distSq = dx * dx + dy * dy;
            if (distSq <= entry.RangeSqr)
            {
                threat = true;
                float dist = MathF.Sqrt(distSq);
                if (dist > 0.001f)
                {
                    float weight = 1f - dist / entry.Range;
                    dirX += (dx / dist) * weight;
                    dirY += (dy / dist) * weight;
                }
            }
        }

        if (!threat)
        {
            if (state.Fleeing)
            {
                state.Fleeing = false;
                if (_activeFleeingCount > 0) { _activeFleeingCount--; }
            }
            return;
        }

        float lenSq = dirX * dirX + dirY * dirY;
        if (lenSq < 1e-6f) { return; }

        float invLen = 1f / MathF.Sqrt(lenSq);
        float speed = character.AnimController?.GetCurrentSpeed(true) ?? 0f;
        state.FleeX = dirX * invLen * speed;
        state.FleeY = dirY * invLen * speed;
        if (!state.Fleeing)
        {
            state.Fleeing = true;
            _activeFleeingCount++;
        }
    }

    private static void OnItemCreated(Item __instance)
    {
        if (!IsAuthoritative || !EnemyBattleBehaviorRules.HasFleeItems || __instance is null || __instance.Removed) { return; }
        if (EnemyBattleBehaviorRules.TryGetFleeItem(__instance.Prefab.UintIdentifier, out _))
        {
            TrackedGrenades.Add(__instance);
        }
    }

    private static void OnItemRemoved(Item __instance)
    {
        if (__instance is null || TrackedGrenades.Count == 0) { return; }
        TrackedGrenades.Remove(__instance);
    }

    // ------------------------------------------------------------
    // 3. SpotEnemies: Job Throttle + Body-FOV Context (with Finalizer)
    // ------------------------------------------------------------
    private static bool OnSpotEnemiesPrefix(HumanAIController __instance, out SpotScope __state)
    {
        __state = default;
        if (!IsAuthoritative) { return true; }
        Character? character = __instance?.Character;
        if (character is null) { return true; }

        if (TryGetJobRule(character, out EnemyJobRule rule) && rule.SpotEnemiesInterval > 0f)
        {
            AiState state = States.GetOrCreateValue(character);
            double now = Timing.TotalTime;
            if (now - state.LastSpotTime < rule.SpotEnemiesInterval)
            {
                return false;
            }
            state.LastSpotTime = now;
        }

        __state = new SpotScope(entered: true, previousSeer: _spotSeer);
        _spotSeer = character;
        _spotDepth++;
        return true;
    }

    private static void OnSpotEnemiesFinalizer(SpotScope __state)
    {
        if (!__state.Entered) { return; }
        _spotDepth--;
        _spotSeer = _spotDepth <= 0 ? null : __state.PreviousSeer;
        if (_spotDepth < 0) { _spotDepth = 0; }
    }

    private static void OnCanSeeTargetPostfix(ISpatialEntity target, ref bool __result)
    {
        if (!__result || _spotDepth <= 0 || _spotSeer is null || target is not Character targetChar) { return; }
        if (!IsVisionScopedPair(_spotSeer, targetChar, out float cosHalfSq)) { return; }
        if (!IsInBodyFov(_spotSeer, targetChar, cosHalfSq))
        {
            __result = false;
        }
    }

    private static bool OnIsValidTargetPrefix(Character target, Character character, ref bool __result)
    {
        if (!IsAuthoritative || target is null || character is null) { return true; }
        if (!IsVisionScopedPair(character, target, out float cosHalfSq)) { return true; }
        if (IsInBodyFov(character, target, cosHalfSq)) { return true; }

        __result = false;
        return false;
    }

    private static bool IsVisionScopedPair(Character seer, Character target, out float cosHalfSq)
    {
        cosHalfSq = EnemyBattleBehaviorRules.DefaultVisionCosHalfSq;
        if (!seer.IsHuman || !target.IsHuman) { return false; }
        if (!target.IsOnPlayerTeam || seer.IsOnPlayerTeam) { return false; }
        if (seer.AIController is HumanAIController seerAi ? seerAi.IsFriendly(target) : seer.IsFriendly(target)) { return false; }

        if (TryGetJobRule(seer, out EnemyJobRule rule))
        {
            if (rule.VisionDisabled) { return false; }
            if (!float.IsNaN(rule.VisionCosHalfSq)) { cosHalfSq = rule.VisionCosHalfSq; }
        }
        return true;
    }

    private static bool IsInBodyFov(Character seer, Character target, float cosHalfSq)
    {
        AnimController? anim = seer.AnimController;
        if (anim is null) { return true; }

        Vector2 seerPos = seer.WorldPosition;
        Vector2 targetPos = target.WorldPosition;
        float dx = targetPos.X - seerPos.X;
        float dy = targetPos.Y - seerPos.Y;
        float forwardDot = dx * anim.Dir;
        if (forwardDot <= 0f) { return false; }
        return forwardDot * forwardDot >= cosHalfSq * (dx * dx + dy * dy);
    }

    // ------------------------------------------------------------
    // 4. AIObjectiveFightIntruders.TargetUpdateTimeMultiplier
    // ------------------------------------------------------------
    private static void OnGetTargetUpdateMultiplierPostfix(AIObjectiveFightIntruders __instance, ref float __result)
    {
        if (!IsAuthoritative || __instance?.character is not { } character) { return; }
        if (TryGetJobRule(character, out EnemyJobRule rule) && rule.TargetUpdateTimeMultiplier > 0f)
        {
            __result = rule.TargetUpdateTimeMultiplier;
        }
    }

    // ------------------------------------------------------------
    // 5. RespondToAttack: Disable Reporting + Immediate Counterattack
    // ------------------------------------------------------------
    private static bool OnRespondToAttackPrefix(HumanAIController __instance, Character attacker)
    {
        if (!IsAuthoritative || __instance?.Character is not { } character) { return true; }
        if (!TryGetJobRule(character, out EnemyJobRule rule) || rule.CanReport) { return true; }
        if (attacker is not null && __instance.IsFriendly(attacker)) { return true; }

        if (attacker is not null)
        {
            States.GetOrCreateValue(character).LastAttackedTime = Timing.TotalTime;
            if (character.IsBot)
            {
                InvokeAddCombatObjective(__instance, AIObjectiveCombat.CombatMode.Offensive, attacker);
            }
        }
        return false;
    }

    // ------------------------------------------------------------
    // 6. UseWeapon: Grenade Flee Fire Suppression + Ranged Distance Limit
    // ------------------------------------------------------------
    private static bool OnUseWeaponPrefix(AIObjectiveCombat __instance)
    {
        if (!IsAuthoritative || __instance?.character is not { } character) { return true; }

        // Suppress firing while actively fleeing a grenade.
        if (_activeFleeingCount > 0 && States.TryGetValue(character, out AiState? state) && state.Fleeing)
        {
            return false;
        }

        // Job-based ranged weapon distance limit (NFF-compatible).
        if (!TryGetJobRule(character, out EnemyJobRule rule) || rule.AttackDistanceLimitSqr <= 0f) { return true; }

        // Being attacked lifts the distance limit for 1s so enemies can return fire immediately
        // without the retired deep_enemy_attacked_result affliction.
        if (States.TryGetValue(character, out AiState? attackedState) &&
            Timing.TotalTime - attackedState.LastAttackedTime <= CounterAttackBypassSeconds)
        {
            return true;
        }

        if (!rule.BypassAffliction.IsEmpty &&
            character.CharacterHealth is { } health &&
            health.GetAfflictionStrengthByIdentifier(rule.BypassAffliction) > 0.1f)
        {
            return true;
        }

        Character? enemy = __instance.Enemy;
        Item? weapon = __instance.Weapon;
        if (enemy is null || enemy.Removed || weapon is null) { return true; }

        if (weapon.GetComponent<RangedWeapon>() is null && !HasComponentTypeName(weapon, "SwitchableRangedWeapon"))
        {
            return true;
        }

        Vector2 cPos = character.WorldPosition;
        Vector2 ePos = enemy.WorldPosition;
        float dx = cPos.X - ePos.X;
        float dy = cPos.Y - ePos.Y;
        return dx * dx + dy * dy <= rule.AttackDistanceLimitSqr;
    }

    // ------------------------------------------------------------
    // 7. Attack: Aim Limb Override (default Torso, or XML deep_aimlimb affliction)
    // ------------------------------------------------------------
    private static void OnCombatAttackPostfix(AIObjectiveCombat __instance)
    {
        if (!IsAuthoritative || __instance is null) { return; }
        Character? enemy = __instance.Enemy;
        Character? attacker = __instance.character;
        if (enemy is null || attacker is null) { return; }

        AnimController? enemyAnim = enemy.AnimController;
        if (enemyAnim is null) { return; }

        AimLimbKind desired = AimLimbKind.Torso;
        if (EnemyBattleBehaviorRules.HasAimLimbRules && attacker.CharacterHealth is { } health)
        {
            AimLimbRule[] aimRules = EnemyBattleBehaviorRules.AimLimbRules;
            for (int i = 0; i < aimRules.Length; i++)
            {
                if (health.GetAfflictionStrengthByIdentifier(aimRules[i].AfflictionId) > 0.1f)
                {
                    desired = aimRules[i].Limb;
                    break;
                }
            }
        }

        Limb? targetLimb = ResolveTargetLimb(enemyAnim, desired);
        if (targetLimb is null) { return; }

        Vector2 cursor = targetLimb.WorldPosition;
        if (attacker.Submarine is { } sub)
        {
            cursor -= sub.Position;
        }
        attacker.CursorPosition = cursor;
    }

    private static Limb? ResolveTargetLimb(AnimController anim, AimLimbKind kind) => kind switch
    {
        AimLimbKind.Head => anim.GetLimb(LimbType.Head),
        AimLimbKind.Thigh => anim.GetLimb(LimbType.RightThigh) ?? anim.GetLimb(LimbType.LeftThigh) ?? anim.GetLimb(LimbType.Legs),
        AimLimbKind.Legs => anim.GetLimb(LimbType.RightLeg) ?? anim.GetLimb(LimbType.LeftLeg) ?? anim.GetLimb(LimbType.Legs),
        _ => anim.GetLimb(LimbType.Torso),
    };

    // ------------------------------------------------------------
    // 8. Execute Downed Players (CheckObjectiveState + GetPriority)
    // ------------------------------------------------------------
    private static bool OnCheckObjectiveStatePrefix(AIObjectiveCombat __instance, ref bool __result)
    {
        if (!IsAuthoritative || !EnemyBattleBehaviorRules.HasExecuteRules) { return true; }
        if (!ShouldExecutePlayer(__instance)) { return true; }

        __result = false;
        return false;
    }

    private static void OnGetPriorityPostfix(AIObjectiveCombat __instance, ref float __result)
    {
        if (!IsAuthoritative || !EnemyBattleBehaviorRules.HasExecuteRules || __result > 0f) { return; }
        if (!ShouldExecutePlayer(__instance)) { return; }

        __instance.Priority = 91f;
        __result = 91f;
    }

    private static bool ShouldExecutePlayer(AIObjectiveCombat? objective)
    {
        if (objective is null) { return false; }
        Character? enemy = objective.Enemy;
        if (enemy is null || !enemy.IsPlayer || enemy.IsDead) { return false; }
        CharacterHealth? health = objective.character?.CharacterHealth;
        if (health is null) { return false; }

        Identifier[] ids = EnemyBattleBehaviorRules.ExecuteAfflictions;
        for (int i = 0; i < ids.Length; i++)
        {
            if (health.GetAfflictionStrengthByIdentifier(ids[i]) > 0f) { return true; }
        }
        return false;
    }

    // ------------------------------------------------------------
    // 9. AIRandomWeapon: Periodic Combat Weapon Switch (TryArm Postfix)
    // ------------------------------------------------------------
    private static void OnTryArmPostfix(AIObjectiveCombat __instance, bool __result)
    {
        if (!IsAuthoritative || __instance?.character is not { } character) { return; }
        if (!character.IsHuman || !character.IsBot || character.IsDead || character.Removed) { return; }

        float switchInterval = EnemyBattleBehaviorRules.DefaultWeaponSwitchInterval;
        if (TryGetJobRule(character, out EnemyJobRule jobRule))
        {
            if (!jobRule.RandomWeaponSwitch) { return; }
            switchInterval = jobRule.WeaponSwitchInterval;
        }

        if (!__result)
        {
            if (States.TryGetValue(character, out AiState? failedState))
            {
                failedState.ChosenWeapon = null;
            }
            return;
        }

        AiState state = States.GetOrCreateValue(character);
        CharacterInventory? inventory = character.Inventory;
        if (inventory is null) { return; }

        Item? previousChoice = state.ChosenWeapon;
        if (previousChoice is not null && (previousChoice.Removed || !inventory.Contains(previousChoice)))
        {
            state.ChosenWeapon = null;
            previousChoice = null;
        }

        double now = Timing.TotalTime;
        if (now - state.LastWeaponSwitchTime < switchInterval)
        {
            if (previousChoice is not null) { __instance.Weapon = previousChoice; }
            return;
        }

        try
        {
            WeaponBuffer.Clear();
            CandidateBuffer.Clear();

            foreach (Item item in inventory.AllItems)
            {
                if (item is null || item.Removed) { continue; }
                float priority = GetWeaponCombatPriority(item);
                if (priority >= RandomWeaponMinPriority)
                {
                    WeaponBuffer.Add(new WeaponCandidate(item, priority));
                }
            }

            if (WeaponBuffer.Count < RandomWeaponMinCount)
            {
                if (previousChoice is not null) { __instance.Weapon = previousChoice; }
                return;
            }

            Item? currentWeapon = previousChoice ?? __instance.Weapon;

            // Priority weapon lock (> 1000).
            for (int i = 0; i < WeaponBuffer.Count; i++)
            {
                if (WeaponBuffer[i].Priority > RandomWeaponPriorityLockThreshold)
                {
                    Item priorityItem = WeaponBuffer[i].Item;
                    __instance.Weapon = priorityItem;
                    if (!ReferenceEquals(currentWeapon, priorityItem))
                    {
                        state.ChosenWeapon = null;
                    }
                    return;
                }
            }

            for (int i = 0; i < WeaponBuffer.Count; i++)
            {
                if (currentWeapon is null || !ReferenceEquals(WeaponBuffer[i].Item, currentWeapon))
                {
                    CandidateBuffer.Add(WeaponBuffer[i]);
                }
            }

            if (CandidateBuffer.Count == 0)
            {
                if (previousChoice is not null) { __instance.Weapon = previousChoice; }
                return;
            }

            int pick = Rand.Range(0, CandidateBuffer.Count, Rand.RandSync.Unsynced);
            Item selected = CandidateBuffer[pick].Item;
            __instance.Weapon = selected;
            state.LastWeaponSwitchTime = now;
            state.ChosenWeapon = selected;
        }
        finally
        {
            WeaponBuffer.Clear();
            CandidateBuffer.Clear();
        }
    }

    private static float GetWeaponCombatPriority(Item item)
    {
        ItemComponent? comp =
            (ItemComponent?)item.GetComponent<RangedWeapon>() ??
            (ItemComponent?)item.GetComponent<MeleeWeapon>() ??
            (ItemComponent?)item.GetComponent<RepairTool>() ??
            item.GetComponent<Holdable>();
        return comp?.CombatPriority ?? 0f;
    }

    // ------------------------------------------------------------
    // 10. Reactive Order Afflictions (dismiss / fightintruders)
    // ------------------------------------------------------------
    private static void OnAfflictionApplied(CharacterHealth __instance, Affliction newAffliction)
    {
        if (!IsAuthoritative || !EnemyBattleBehaviorRules.HasOrderRules) { return; }
        if (newAffliction is null || newAffliction.Strength <= 0.5f) { return; }
        Character? character = __instance?.Character;
        if (character is null || character.Removed || character.IsDead || !character.IsHuman) { return; }

        if (!EnemyBattleBehaviorRules.TryGetOrderRule(newAffliction.Prefab.UintIdentifier, out OrderAfflictionRule rule))
        {
            return;
        }

        // Apply immediately on every matching affliction application, and keep in the tiny active
        // set so periodic rechecks continue until the affliction fades below 0.5.
        bool wasEmpty = ActiveOrderCharacters.Count == 0;
        if (ActiveOrderCharacters.Add(character) && wasEmpty)
        {
            _nextOrderCheck = Timing.TotalTime + OrderRecheckInterval;
        }
        ApplySingleOrder(character, rule);
    }

    private static bool ApplyMatchingOrders(Character character, CharacterHealth health)
    {
        OrderAfflictionRule[] rules = EnemyBattleBehaviorRules.OrderRules;
        bool anyActive = false;
        for (int i = 0; i < rules.Length; i++)
        {
            if (health.GetAfflictionStrengthByIdentifier(rules[i].AfflictionId) > 0.5f)
            {
                anyActive = true;
                ApplySingleOrder(character, rules[i]);
            }
        }
        return anyActive;
    }

    private static void ApplySingleOrder(Character character, in OrderAfflictionRule rule)
    {
        if (rule.IsDismiss)
        {
            Order dismissal = OrderPrefab.Dismissal.CreateInstance(OrderPrefab.OrderTargetType.Entity, character);
            character.SetOrder(dismissal, isNewOrder: true, speak: false, force: rule.ForceOrder);
            return;
        }

        if (!OrderPrefab.Prefabs.TryGet(rule.OrderIdentifier, out OrderPrefab? prefab) || prefab is null) { return; }
        Order order = prefab.CreateInstance(OrderPrefab.OrderTargetType.Entity, character);
        character.SetOrder(order, isNewOrder: true, speak: false, force: rule.ForceOrder);
        if (rule.ForceOrder && character.AIController is HumanAIController humanAi)
        {
            humanAi.SetForcedOrder(order);
        }
    }

    // ------------------------------------------------------------
    // Helpers
    // ------------------------------------------------------------
    private static bool TryGetJobRule(Character character, out EnemyJobRule rule)
    {
        JobPrefab? jobPrefab = character.Info?.Job?.Prefab;
        if (jobPrefab is null)
        {
            rule = null!;
            return false;
        }
        return EnemyBattleBehaviorRules.TryGetJobRule(jobPrefab.UintIdentifier, out rule);
    }

    private static bool HasComponentTypeName(Item item, string typeName)
    {
        foreach (ItemComponent component in item.Components)
        {
            if (string.Equals(component.GetType().Name, typeName, StringComparison.Ordinal))
            {
                return true;
            }
        }
        return false;
    }

    private static void CacheAddCombatObjectiveMethod()
    {
        foreach (MethodInfo method in AccessTools.GetDeclaredMethods(typeof(HumanAIController)))
        {
            if (!string.Equals(method.Name, "AddCombatObjective", StringComparison.Ordinal)) { continue; }
            ParameterInfo[] p = method.GetParameters();
            if (p.Length >= 3 &&
                p[0].ParameterType == typeof(AIObjectiveCombat.CombatMode) &&
                p[1].ParameterType == typeof(Character) &&
                p[2].ParameterType == typeof(float))
            {
                _addCombatObjectiveMethod = method;
                _addCombatObjectiveParamCount = p.Length;
                return;
            }
        }
    }

    private static void InvokeAddCombatObjective(HumanAIController controller, AIObjectiveCombat.CombatMode mode, Character target)
    {
        if (_addCombatObjectiveMethod is null) { return; }
        object?[] args = new object?[_addCombatObjectiveParamCount];
        args[0] = mode;
        args[1] = target;
        args[2] = 0f;
        ParameterInfo[] parameters = _addCombatObjectiveMethod.GetParameters();
        for (int i = 3; i < parameters.Length; i++)
        {
            args[i] = parameters[i].HasDefaultValue ? parameters[i].DefaultValue : null;
        }
        _addCombatObjectiveMethod.Invoke(controller, args);
    }

    private static MethodInfo? FindAddLimbAfflictionMethod()
    {
        MethodInfo? fallback = null;
        foreach (MethodInfo method in AccessTools.GetDeclaredMethods(typeof(CharacterHealth)))
        {
            if (!string.Equals(method.Name, "AddLimbAffliction", StringComparison.Ordinal)) { continue; }
            ParameterInfo[] parameters = method.GetParameters();
            bool hasAffliction = false;
            for (int i = 0; i < parameters.Length; i++)
            {
                if (parameters[i].ParameterType == typeof(Affliction))
                {
                    hasAffliction = true;
                    break;
                }
            }
            if (!hasAffliction) { continue; }
            if (parameters.Length == 5) { return method; }
            fallback ??= method;
        }
        return fallback;
    }
}
