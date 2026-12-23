using Barotrauma.Items.Components;

namespace TalentsEnemy;

/// <summary>
/// Direct C# executor for <see cref="EnemyNpcProfile"/> declarations on <c>&lt;npc&gt;</c> prefabs.
/// Zero background polling loops, zero <c>CharacterTalent</c> allocations, zero dummy talent items.
/// Nearby-enemy conditions are evaluated lazily only when a relevant stat/flag/resistance/attack is
/// queried, and cached per <c>(Character, distanceSq)</c> slot.
/// </summary>
internal static class EnemyNpcAbilityPatch
{
    private const string LogPrefix = "[EnemyNpcAbilities] ";
    private const int MaxCacheSlots = 4;

    private struct NearbySlot
    {
        internal float DistanceSq;
        internal double ExpiresAt;
        internal int Count;
    }

    private sealed class NearbyCache
    {
        internal readonly NearbySlot[] Slots = new NearbySlot[MaxCacheSlots];
        internal int NextSlot;
    }

    private sealed class OriginalAlphaBox
    {
        internal readonly byte Alpha;
        internal OriginalAlphaBox(byte alpha) => Alpha = alpha;
    }

    private const InvSlotType IgnoredHideSlots =
        InvSlotType.None | InvSlotType.Any | InvSlotType.RightHand | InvSlotType.LeftHand |
        InvSlotType.Card | InvSlotType.HealthInterface;

    private readonly record struct AttackRestoreState(bool Active, Attack? Attack, float OriginalMultiplier, float OriginalInitial);

    private static readonly ConditionalWeakTable<Character, NearbyCache> NearbyCaches = new();
    private static readonly ConditionalWeakTable<Item, OriginalAlphaBox> OriginalItemAlphas = new();
    private static readonly HashSet<Character> ActiveAuraOwners = new();
    private static readonly List<Character> StaleAuraOwners = new();
    private static double _nextAuraTick;
    private static readonly FieldInfo? InitialDamageMultiplierField =
        AccessTools.Field(typeof(Attack), "initialDamageMultiplier");
    private static bool _installed;

    private static bool IsAuthoritative =>
#if SERVER
        true;
#else
        !GameMain.IsMultiplayer;
#endif

    internal static void Install(Harmony harmony)
    {
        if (_installed) { return; }

        int patched = 0;

        MethodInfo? getStat = AccessTools.DeclaredMethod(typeof(CharacterHealth), nameof(CharacterHealth.GetStatValue), [typeof(StatTypes)]);
        if (getStat is null) { DebugConsole.ThrowError(LogPrefix + "CharacterHealth.GetStatValue not found."); }
        else
        {
            harmony.Patch(getStat, postfix: new HarmonyMethod(typeof(EnemyNpcAbilityPatch), nameof(PostfixGetStatValue)));
            patched++;
        }

        MethodInfo? hasFlag = AccessTools.DeclaredMethod(typeof(CharacterHealth), nameof(CharacterHealth.HasFlag), [typeof(AbilityFlags)]);
        if (hasFlag is null) { DebugConsole.ThrowError(LogPrefix + "CharacterHealth.HasFlag not found."); }
        else
        {
            harmony.Patch(hasFlag, postfix: new HarmonyMethod(typeof(EnemyNpcAbilityPatch), nameof(PostfixHasFlag)));
            patched++;
        }

        MethodInfo? getAbilityRes = AccessTools.DeclaredMethod(typeof(Character), nameof(Character.GetAbilityResistance), [typeof(AfflictionPrefab)]);
        if (getAbilityRes is null) { DebugConsole.ThrowError(LogPrefix + "Character.GetAbilityResistance not found."); }
        else
        {
            harmony.Patch(getAbilityRes, postfix: new HarmonyMethod(typeof(EnemyNpcAbilityPatch), nameof(PostfixGetAbilityResistance)));
            patched++;
        }

        MethodInfo? applyAttack = AccessTools.DeclaredMethod(typeof(Character), nameof(Character.ApplyAttack),
            [typeof(Character), typeof(Vector2), typeof(Attack), typeof(float), typeof(Vector2), typeof(bool), typeof(Limb), typeof(float)]);
        if (applyAttack is null) { DebugConsole.ThrowError(LogPrefix + "Character.ApplyAttack not found."); }
        else
        {
            harmony.Patch(applyAttack,
                prefix: new HarmonyMethod(typeof(EnemyNpcAbilityPatch), nameof(PrefixApplyAttack)),
                finalizer: new HarmonyMethod(typeof(EnemyNpcAbilityPatch), nameof(FinalizerApplyAttack)));
            patched++;
        }

        MethodInfo? giveItems = AccessTools.DeclaredMethod(typeof(HumanPrefab), nameof(HumanPrefab.GiveItems),
            [typeof(Character), typeof(Submarine), typeof(WayPoint), typeof(Rand.RandSync), typeof(bool)]);
        if (giveItems is null) { DebugConsole.ThrowError(LogPrefix + "HumanPrefab.GiveItems not found; SpawnAffliction/AllyAura disabled."); }
        else
        {
            harmony.Patch(giveItems, postfix: new HarmonyMethod(typeof(EnemyNpcAbilityPatch), nameof(PostfixGiveItems)));
            patched++;
        }

        MethodInfo? kill = AccessTools.DeclaredMethod(typeof(Character), nameof(Character.Kill),
            [typeof(CauseOfDeathType), typeof(Affliction), typeof(bool), typeof(bool)]);
        if (kill is null) { DebugConsole.ThrowError(LogPrefix + "Character.Kill not found; OnDeathAllyAffliction disabled."); }
        else
        {
            harmony.Patch(kill,
                prefix: new HarmonyMethod(typeof(EnemyNpcAbilityPatch), nameof(PrefixKill)),
                finalizer: new HarmonyMethod(typeof(EnemyNpcAbilityPatch), nameof(FinalizerKill)));
            patched++;
        }

        MethodInfo? putItem = AccessTools.DeclaredMethod(typeof(CharacterInventory), "PutItem",
            [typeof(Item), typeof(int), typeof(Character), typeof(bool), typeof(bool), typeof(bool)]);
        if (putItem is null) { DebugConsole.ThrowError(LogPrefix + "CharacterInventory.PutItem not found; HideWornItems equip tracking disabled."); }
        else
        {
            harmony.Patch(putItem, postfix: new HarmonyMethod(typeof(EnemyNpcAbilityPatch), nameof(PostfixPutItem)));
            patched++;
        }

        MethodInfo? removeItem = AccessTools.DeclaredMethod(typeof(CharacterInventory), "RemoveItem",
            [typeof(Item), typeof(bool)]);
        if (removeItem is null) { DebugConsole.ThrowError(LogPrefix + "CharacterInventory.RemoveItem(Item, bool) not found; HideWornItems restore disabled."); }
        else
        {
            harmony.Patch(removeItem, postfix: new HarmonyMethod(typeof(EnemyNpcAbilityPatch), nameof(PostfixRemoveItem)));
            patched++;
        }

        if (patched == 0) { return; }
        _installed = true;
        DebugConsole.NewMessage(LogPrefix + "direct <DeepNpcAbility> hooks installed (zero polling, lazy nearby cache).");
    }

    internal static void OnRoundStarted()
    {
        ActiveAuraOwners.Clear();
        StaleAuraOwners.Clear();
        _nextAuraTick = 0.0;
        bool trackAuras = IsAuthoritative && EnemyNpcAbilityRules.HasAnySpawnEffects;
        bool applyHide = EnemyNpcAbilityRules.HasAnyHideWornItems;
        if (!trackAuras && !applyHide) { return; }

        foreach (Character c in Character.CharacterList)
        {
            if (c is null || c.Removed || c.DisabledByEvent) { continue; }
            if (!EnemyNpcAbilityRules.TryGetProfile(c, out EnemyNpcProfile profile)) { continue; }
            if (trackAuras && !c.IsDead && profile.AllyAuras.Length > 0)
            {
                ActiveAuraOwners.Add(c);
            }
            if (applyHide && profile.HideWornItems is { } hideRule)
            {
                ApplyHideWornItems(c, hideRule);
            }
        }
    }

    internal static void Update(float deltaTime)
    {
        if (!IsAuthoritative || ActiveAuraOwners.Count == 0 || GameMain.GameSession is not { IsRunning: true }) { return; }
        double now = Timing.TotalTime;
        if (now < _nextAuraTick) { return; }

        float minInterval = 1f;
        try
        {
            StaleAuraOwners.Clear();
            foreach (Character owner in ActiveAuraOwners)
            {
                if (owner is null || owner.Removed || owner.IsDead ||
                    !EnemyNpcAbilityRules.TryGetProfile(owner, out EnemyNpcProfile profile) ||
                    profile.AllyAuras.Length == 0)
                {
                    StaleAuraOwners.Add(owner!);
                    continue;
                }
                // 休眠预生成角色暂停光环散发，但不移出集合，等待激活后恢复。
                if (owner.DisabledByEvent) { continue; }

                for (int i = 0; i < profile.AllyAuras.Length; i++)
                {
                    NpcAllyAura aura = profile.AllyAuras[i];
                    if (aura.Interval < minInterval) { minInterval = aura.Interval; }
                    ApplyAfflictionToAllies(owner, aura.AfflictionId, aura.Amount, aura.AllowSelf, requiresAlive: true);
                }
            }
            for (int i = 0; i < StaleAuraOwners.Count; i++)
            {
                ActiveAuraOwners.Remove(StaleAuraOwners[i]);
            }
        }
        finally
        {
            StaleAuraOwners.Clear();
        }
        _nextAuraTick = now + Math.Max(0.25f, minInterval);
    }

    internal static void ClearRound()
    {
        NearbyCaches.Clear();
        OriginalItemAlphas.Clear();
        ActiveAuraOwners.Clear();
        StaleAuraOwners.Clear();
        _nextAuraTick = 0.0;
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

    private static int GetNearbyEnemyCount(Character self, float distanceSq, int stopAt, double cacheInterval)
    {
        NearbyCache cache = NearbyCaches.GetOrCreateValue(self);
        double now = Timing.TotalTime;

        int slotIndex = -1;
        for (int i = 0; i < MaxCacheSlots; i++)
        {
            if (cache.Slots[i].DistanceSq == distanceSq)
            {
                if (now < cache.Slots[i].ExpiresAt)
                {
                    return cache.Slots[i].Count;
                }
                slotIndex = i;
                break;
            }
        }

        if (slotIndex < 0)
        {
            slotIndex = cache.NextSlot;
            cache.NextSlot = (cache.NextSlot + 1) % MaxCacheSlots;
        }

        int cap = stopAt > 4 ? stopAt : 4;
        int count = 0;
        Vector2 origin = self.WorldPosition;
        Submarine? sub = self.Submarine;
        foreach (Character other in Character.CharacterList)
        {
            if (other is null || other == self || other.Removed || other.IsDead || other.Submarine != sub) { continue; }
            if (IsFriendly(self, other)) { continue; }
            if (Vector2.DistanceSquared(origin, other.WorldPosition) > distanceSq) { continue; }
            count++;
            if (count >= cap) { break; }
        }

        cache.Slots[slotIndex].DistanceSq = distanceSq;
        cache.Slots[slotIndex].Count = count;
        cache.Slots[slotIndex].ExpiresAt = now + cacheInterval;
        return count;
    }

    private static void PostfixGetStatValue(CharacterHealth __instance, StatTypes statType, ref float __result)
    {
        if (!EnemyNpcAbilityRules.HasAnyStat || !EnemyNpcAbilityRules.HasStatType(statType)) { return; }
        Character? character = __instance.Character;
        if (!EnemyNpcAbilityRules.TryGetProfile(character, out EnemyNpcProfile profile) || !profile.HasAnyStat) { return; }

        float delta = profile.GetBaseStatDelta(statType);
        NpcNearbyBlock[] blocks = profile.NearbyBlocks;
        for (int i = 0; i < blocks.Length; i++)
        {
            NpcNearbyBlock block = blocks[i];
            if (!block.HasStat(statType)) { continue; }
            if (GetNearbyEnemyCount(character!, block.DistanceSq, block.MinCount, block.CacheInterval) < block.MinCount) { continue; }
            for (int j = 0; j < block.Stats.Length; j++)
            {
                if (block.Stats[j].StatType == statType) { delta += block.Stats[j].Value; }
            }
        }

        if (delta != 0f) { __result += delta; }
    }

    private static void PostfixHasFlag(CharacterHealth __instance, AbilityFlags flagType, ref bool __result)
    {
        if (__result || !EnemyNpcAbilityRules.HasAnyFlag) { return; }
        Character? character = __instance.Character;
        if (!EnemyNpcAbilityRules.TryGetProfile(character, out EnemyNpcProfile profile) || !profile.HasAnyFlag) { return; }

        if (profile.HasBaseFlag(flagType))
        {
            __result = true;
            return;
        }

        NpcNearbyBlock[] blocks = profile.NearbyBlocks;
        for (int i = 0; i < blocks.Length; i++)
        {
            NpcNearbyBlock block = blocks[i];
            if (!block.HasFlag(flagType)) { continue; }
            if (GetNearbyEnemyCount(character!, block.DistanceSq, block.MinCount, block.CacheInterval) >= block.MinCount)
            {
                __result = true;
                return;
            }
        }
    }

    private static void PostfixGetAbilityResistance(Character __instance, AfflictionPrefab? affliction, ref float __result)
    {
        if (!EnemyNpcAbilityRules.HasAnyAbilityRes || affliction is null) { return; }
        if (!EnemyNpcAbilityRules.TryGetProfile(__instance, out EnemyNpcProfile profile) || !profile.HasAnyAbilityRes) { return; }

        Identifier id = affliction.Identifier;
        Identifier type = affliction.AfflictionType;
        float result = profile.ApplyBaseAbilityRes(id, type, __result);
        if (result == 0f)
        {
            __result = 0f;
            return;
        }

        NpcNearbyBlock[] blocks = profile.NearbyBlocks;
        for (int i = 0; i < blocks.Length; i++)
        {
            NpcNearbyBlock block = blocks[i];
            if (!block.MatchesAbilityRes(id, type)) { continue; }
            if (GetNearbyEnemyCount(__instance, block.DistanceSq, block.MinCount, block.CacheInterval) < block.MinCount) { continue; }
            for (int j = 0; j < block.AbilityResistances.Length; j++)
            {
                if (!block.AbilityResistances[j].Matches(id, type)) { continue; }
                float mult = block.AbilityResistances[j].Multiplier;
                if (mult == 0f)
                {
                    __result = 0f;
                    return;
                }
                result *= mult;
            }
        }

        __result = result;
    }

    private static void PrefixApplyAttack(Character __instance, Character? attacker, Attack? attack, out AttackRestoreState __state)
    {
        __state = default;
        if (!EnemyNpcAbilityRules.HasAnyAttackBonus || attacker is null || attack is null || __instance is null) { return; }
        if (!EnemyNpcAbilityRules.TryGetProfile(attacker, out EnemyNpcProfile profile) || !profile.HasAttackBonuses) { return; }

        float added = 0f;
        NpcAttackBonus[] bonuses = profile.AttackBonuses;
        Item? sourceItem = attack.SourceItem;
        bool fullHealthEvaluated = false;
        bool targetFullHealth = false;

        for (int i = 0; i < bonuses.Length; i++)
        {
            NpcAttackBonus b = bonuses[i];
            if (b.TargetFullHealth)
            {
                if (!fullHealthEvaluated)
                {
                    targetFullHealth = __instance.WasFullHealth;
                    fullHealthEvaluated = true;
                }
                if (!targetFullHealth) { continue; }
            }
            if (b.ExcludeTurret && IsTurret(sourceItem)) { continue; }
            if (b.WeaponType != AttackWeaponFilter.Any && !MatchesWeaponType(sourceItem, b.WeaponType)) { continue; }
            if (b.DistanceSq > 0f && b.MinCount > 0)
            {
                if (GetNearbyEnemyCount(attacker, b.DistanceSq, b.MinCount, b.CacheInterval) < b.MinCount) { continue; }
            }
            added += b.AddedDamageMultiplier;
        }

        if (added == 0f) { return; }

        float original = attack.DamageMultiplier;
        float originalInitial = InitialDamageMultiplierField?.GetValue(attack) is float init ? init : original;
        float scaled = original * MathF.Max(0f, 1f + added);
        attack.DamageMultiplier = scaled;
        __state = new AttackRestoreState(true, attack, original, originalInitial);
    }

    private static Exception? FinalizerApplyAttack(AttackRestoreState __state, Exception? __exception)
    {
        if (__state.Active && __state.Attack is { } attack)
        {
            attack.DamageMultiplier = __state.OriginalMultiplier;
            attack.SetInitialDamageMultiplier(__state.OriginalInitial);
        }
        return __exception;
    }

    private static void PostfixGiveItems(Character? character)
    {
        if (character is null || character.Removed) { return; }
        if (!EnemyNpcAbilityRules.HasAnySpawnEffects && !EnemyNpcAbilityRules.HasAnyHideWornItems) { return; }
        if (!EnemyNpcAbilityRules.TryGetProfile(character, out EnemyNpcProfile profile)) { return; }

        if (IsAuthoritative && profile.HasSpawnEffects)
        {
            if (profile.SpawnAfflictions.Length > 0 && character.CharacterHealth is { } health)
            {
                for (int i = 0; i < profile.SpawnAfflictions.Length; i++)
                {
                    NpcAfflictionGrant grant = profile.SpawnAfflictions[i];
                    if (AfflictionPrefab.Prefabs.TryGet(grant.AfflictionId, out AfflictionPrefab? prefab) && prefab is not null)
                    {
                        health.ApplyAffliction(null, prefab.Instantiate(grant.Strength, character));
                    }
                }
            }

            if (profile.AllyAuras.Length > 0 && !character.IsDead)
            {
                ActiveAuraOwners.Add(character);
            }
        }

        if (profile.HideWornItems is { } hideRule)
        {
            ApplyHideWornItems(character, hideRule);
        }
    }

    private static void PostfixPutItem(CharacterInventory __instance, Item? item)
    {
        if (!EnemyNpcAbilityRules.HasAnyHideWornItems || item is null || item.Removed) { return; }
        if (__instance?.Owner is not Character owner ||
            !EnemyNpcAbilityRules.TryGetProfile(owner, out EnemyNpcProfile profile) ||
            profile.HideWornItems is not { } hideRule)
        {
            RestoreOriginalAlpha(item);
            return;
        }
        UpdateItemAlpha(__instance, item, hideRule);
    }

    private static void PostfixRemoveItem(Item? item)
    {
        if (!EnemyNpcAbilityRules.HasAnyHideWornItems || item is null) { return; }
        RestoreOriginalAlpha(item);
    }

    private static void ApplyHideWornItems(Character character, NpcHideWornItems rule)
    {
        if (character.Inventory is not { } inv) { return; }
        Item? lastItem = null;
        int capacity = inv.Capacity;
        for (int i = 0; i < capacity; i++)
        {
            Item? item = inv.GetItemAt(i);
            if (item is null || item == lastItem || item.Removed) { continue; }
            lastItem = item;
            UpdateItemAlpha(inv, item, rule);
        }
    }

    private static void UpdateItemAlpha(CharacterInventory inv, Item item, NpcHideWornItems rule)
    {
        InvSlotType occupied = InvSlotType.None;
        InvSlotType[] slotTypes = inv.SlotTypes;
        int capacity = Math.Min(inv.Capacity, slotTypes.Length);
        for (int i = 0; i < capacity; i++)
        {
            if (inv.GetItemAt(i) == item)
            {
                occupied |= slotTypes[i];
            }
        }

        if ((occupied & ~IgnoredHideSlots) == InvSlotType.None)
        {
            RestoreOriginalAlpha(item);
            return;
        }

        if (rule.TryGetTargetAlpha(item.Prefab.Identifier, occupied, out byte targetAlpha))
        {
            SetItemAlpha(item, targetAlpha);
        }
        else
        {
            RestoreOriginalAlpha(item);
        }
    }

    private static void SetItemAlpha(Item item, byte targetAlpha)
    {
        Color c = item.SpriteColor;
        if (c.A == targetAlpha) { return; }
        if (!OriginalItemAlphas.TryGetValue(item, out _))
        {
            OriginalItemAlphas.Add(item, new OriginalAlphaBox(c.A));
        }
        item.SpriteColor = new Color(c.R, c.G, c.B, targetAlpha);
    }

    private static void RestoreOriginalAlpha(Item item)
    {
        if (!OriginalItemAlphas.TryGetValue(item, out OriginalAlphaBox? box)) { return; }
        if (!item.Removed)
        {
            Color c = item.SpriteColor;
            if (c.A != box.Alpha)
            {
                item.SpriteColor = new Color(c.R, c.G, c.B, box.Alpha);
            }
        }
        OriginalItemAlphas.Remove(item);
    }

    private static void PrefixKill(Character __instance, out bool __state)
    {
        __state = IsAuthoritative && EnemyNpcAbilityRules.HasAnyOnDeathEffects &&
                  __instance is { IsDead: false, Removed: false };
    }

    private static Exception? FinalizerKill(Character __instance, bool __state, Exception? __exception)
    {
        if (!__state || __instance is null || !__instance.IsDead || __instance.Removed) { return __exception; }
        ActiveAuraOwners.Remove(__instance);
        if (!EnemyNpcAbilityRules.TryGetProfile(__instance, out EnemyNpcProfile profile) ||
            profile.OnDeathAllyAfflictions.Length == 0)
        {
            return __exception;
        }

        for (int i = 0; i < profile.OnDeathAllyAfflictions.Length; i++)
        {
            NpcAfflictionGrant grant = profile.OnDeathAllyAfflictions[i];
            ApplyAfflictionToAllies(__instance, grant.AfflictionId, grant.Strength, allowSelf: false, requiresAlive: false);
        }
        return __exception;
    }

    private static void ApplyAfflictionToAllies(Character owner, Identifier afflictionId, float amount, bool allowSelf, bool requiresAlive)
    {
        if (!AfflictionPrefab.Prefabs.TryGet(afflictionId, out AfflictionPrefab? prefab) || prefab is null) { return; }
        if (requiresAlive && (owner.IsDead || owner.Removed)) { return; }

        CharacterTeamType team = owner.TeamID;
        foreach (Character other in Character.CharacterList)
        {
            if (other is null || other.Removed || other.IsDead) { continue; }
            if (!allowSelf && other == owner) { continue; }
            if (other.TeamID != team) { continue; }
            if (other.CharacterHealth is { } health)
            {
                health.ApplyAffliction(null, prefab.Instantiate(amount, owner));
            }
        }
    }

    private static bool IsTurret(Item? item)
        => item?.GetComponent<Projectile>()?.Launcher?.GetComponent<Turret>() is not null;

    private static bool MatchesWeaponType(Item? item, AttackWeaponFilter filter) => filter switch
    {
        AttackWeaponFilter.Melee =>
            item is not null &&
            item.GetComponent<Projectile>() is not { IsActive: true } &&
            item.GetComponent<MeleeWeapon>() is not null,

        AttackWeaponFilter.Ranged =>
            item is not null &&
            item.GetComponent<MeleeWeapon>() is not { Hitting: true } &&
            item.GetComponent<Projectile>() is not null,

        AttackWeaponFilter.HandheldRanged =>
            item?.GetComponent<Projectile>()?.Launcher?.GetComponent<Holdable>() is not null,

        AttackWeaponFilter.Turret => IsTurret(item),

        AttackWeaponFilter.NoWeapon => item is null,

        _ => true
    };
}
