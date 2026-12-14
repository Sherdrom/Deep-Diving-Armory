using System.Runtime.CompilerServices;
using Barotrauma.Items.Components;

namespace AdjustEquipmentStat;

/// <summary>
/// Applies the <c>&lt;EquipEffects&gt;</c> elements parsed by <see cref="AdjustEquipmentStatRules"/>.
/// Replaces the weapon-chip half of Lua/Scripts/PeachTechnology/AdjustStatvalue; the remaining
/// categories stay in Lua until they migrate, and the two halves never touch the same item because a
/// migrated item is removed from the Lua config in the same change.
///
/// Replaces the event web of Lua/Scripts/PeachTechnology/AdjustStatvalue with one model:
///   - every source (worn item, item inside a worn container, held weapon, weapon accessory) is
///     collected from the eight relevant slots and deduplicated per item instance (so two-handed
///     weapons occupying both hand slots are counted once);
///   - the active effect set is recomputed and diffed against the currently applied state, so
///     unchanged dynamic ticks perform zero writes, float stats never drift, and unequipped or
///     dropped items can never leave stale stats behind;
///   - dynamic effects re-evaluate on each rule's <c>interval</c> (clamped to a minimum cadence of
///     0.25 s) driven by Character.Update, and only for characters that own at least one active
///     dynamic source.
/// </summary>
internal static class AdjustEquipmentStatPatch
{
    private const string LogPrefix = "[AdjustEquipmentStat] ";

    /// <summary>Minimum cadence of dynamic checks, matching the Lua DYNAMIC_SWEEP_INTERVAL.</summary>
    private const float DynamicCheckInterval = 0.25f;

    /// <summary>Threshold below which a floating-point stat/affliction delta is treated as unchanged.</summary>
    private const float FloatEpsilon = 1e-6f;

    /// <summary>
    /// <c>blockedbydeepenemy</c> only applies to the two deep enemy jobs. They are the only jobs
    /// whose talents grant <c>deep_enemy_affliction_resistance</c>, so the job check replaces the old
    /// affliction-strength read and stays correct even before the talent's first interval tick.
    /// </summary>
    private static readonly Identifier MedicalDoctorEnemyJob = new("deep_medicaldoctor_enemy");
    private static readonly Identifier SecurityOfficerEnemyJob = new("deep_securityofficer_enemy");
    private static readonly Identifier FireModePropertyId = new("currentFireModeSelected");
    private static readonly Identifier ProjectilePropertyId = new("currentProjectileSelected");

    private static readonly ConditionalWeakTable<Character, CharacterState> States = new();

    // Reused main-thread scratch buffers, always cleared in Recompute's finally block so no Item
    // references remain rooted between ticks.
    private static readonly HashSet<Item> SeenItems = new();
    private static readonly List<ActiveEffect> ActiveEffects = new();
    private static readonly List<ActiveEffect> QualifiedEffects = new();
    private static readonly HashSet<string> BlockedGroups = new(StringComparer.OrdinalIgnoreCase);
    private static readonly HashSet<string> StatsKeys = new(StringComparer.OrdinalIgnoreCase);

    private static readonly Dictionary<StatTypes, float> DesiredStats = new();
    private static readonly HashSet<AbilityFlags> DesiredFlags = new();
    private static readonly HashSet<Identifier> DesiredMarkers = new();
    private static readonly Dictionary<TalentResistanceIdentifier, float> DesiredResistances = new();
    private static readonly Dictionary<Identifier, float> DesiredAfflictions = new();

    private readonly struct ActiveEffect
    {
        internal readonly EffectRule Rule;
        internal readonly Item Host;
        internal readonly Item Source;

        internal ActiveEffect(EffectRule rule, Item host, Item source)
        {
            Rule = rule;
            Host = host;
            Source = source;
        }
    }

    private sealed class CharacterState
    {
        internal bool Dirty = true;
        internal bool WasDead;
        internal bool HasDynamic;
        internal double NextCheck;

        internal readonly Dictionary<StatTypes, float> Stats = new();
        internal readonly HashSet<AbilityFlags> Flags = new();
        internal readonly HashSet<Identifier> Markers = new();
        internal readonly Dictionary<TalentResistanceIdentifier, float> Resistances = new();
        internal readonly Dictionary<Identifier, float> Afflictions = new();

        internal bool IsEmpty =>
            Stats.Count == 0 && Flags.Count == 0 && Markers.Count == 0 &&
            Resistances.Count == 0 && Afflictions.Count == 0;

        internal void Clear()
        {
            Stats.Clear();
            Flags.Clear();
            Markers.Clear();
            Resistances.Clear();
            Afflictions.Clear();
        }
    }

    internal static void Install(Harmony harmony)
    {
        MethodInfo? equip = AccessTools.DeclaredMethod(typeof(Item), "Equip", [typeof(Character), typeof(bool)]);
        MethodInfo? unequip = AccessTools.DeclaredMethod(typeof(Item), "Unequip", [typeof(Character)]);
        MethodInfo? putItem = AccessTools.DeclaredMethod(typeof(CharacterInventory), "PutItem",
            [typeof(Item), typeof(int), typeof(Character), typeof(bool), typeof(bool), typeof(bool)]);
        MethodInfo? removeItem = AccessTools.DeclaredMethod(typeof(CharacterInventory), "RemoveItem",
            [typeof(Item), typeof(bool)]);
        MethodInfo? contained = AccessTools.DeclaredMethod(typeof(ItemContainer), "OnItemContained", [typeof(Item), typeof(bool)]);
        MethodInfo? removed = AccessTools.DeclaredMethod(typeof(ItemContainer), "OnItemRemoved", [typeof(Item)]);
        MethodInfo? update = AccessTools.DeclaredMethod(typeof(Character), "Update", [typeof(float), typeof(Camera)]);

        if (equip is null || unequip is null || putItem is null || removeItem is null ||
            contained is null || removed is null || update is null)
        {
            DebugConsole.ThrowError(LogPrefix + "hook target missing; equipment stat adjustments are disabled.");
            return;
        }

        harmony.Patch(equip, postfix: new HarmonyMethod(typeof(AdjustEquipmentStatPatch), nameof(OnEquipped)));
        harmony.Patch(unequip, postfix: new HarmonyMethod(typeof(AdjustEquipmentStatPatch), nameof(OnUnequipped)));
        harmony.Patch(putItem, postfix: new HarmonyMethod(typeof(AdjustEquipmentStatPatch), nameof(OnPutItem)));
        harmony.Patch(removeItem, postfix: new HarmonyMethod(typeof(AdjustEquipmentStatPatch), nameof(OnRemovedFromInventory)));
        harmony.Patch(contained, postfix: new HarmonyMethod(typeof(AdjustEquipmentStatPatch), nameof(OnItemContained)));
        harmony.Patch(removed, postfix: new HarmonyMethod(typeof(AdjustEquipmentStatPatch), nameof(OnItemRemoved)));
        harmony.Patch(update, postfix: new HarmonyMethod(typeof(AdjustEquipmentStatPatch), nameof(OnCharacterUpdate)));

        DebugConsole.NewMessage(LogPrefix + "item <EquipEffects> elements are applied while worn or held.");
    }

    /// <summary>Clears cached character states and scratch buffers on round end / plugin unload.</summary>
    internal static void Clear()
    {
        States.Clear();
        ClearScratch();
    }

    private static void OnEquipped(Character character) => MarkDirty(character);

    private static void OnUnequipped(Character character) => MarkDirty(character);

    private static void OnPutItem(CharacterInventory __instance, int i)
    {
        // Placing an item directly into a limb/equipment slot (drag, swap, network sync) may bypass
        // Item.Equip; ignore Any/hotbar slots so routine looting does not trigger recomputes.
        if (i < 0 || i >= __instance.SlotTypes.Length || __instance.SlotTypes[i] == InvSlotType.Any) { return; }
        MarkDirty(__instance.Owner as Character);
    }

    private static void OnRemovedFromInventory(CharacterInventory __instance)
    {
        // Dropping, deleting, or dragging an equipped item out of a character inventory goes through
        // RemoveItem without calling Item.Unequip.
        MarkDirty(__instance.Owner as Character);
    }

    private static void OnItemContained(ItemContainer __instance) => MarkDirty(FindCharacter(__instance.Item));

    private static void OnItemRemoved(ItemContainer __instance) => MarkDirty(FindCharacter(__instance.Item));

    private static void OnCharacterUpdate(Character __instance)
    {
        if (!AdjustEquipmentStatRules.HasAny || __instance.Removed) { return; }
        if (__instance.Inventory is null) { return; }

        if (__instance.IsDead)
        {
            if (States.TryGetValue(__instance, out CharacterState? deadState) && !deadState.WasDead)
            {
                if (!deadState.IsEmpty) { Revert(__instance, deadState); }
                deadState.WasDead = true;
                deadState.Dirty = false;
                deadState.HasDynamic = false;
            }
            return;
        }

        if (!States.TryGetValue(__instance, out CharacterState? state))
        {
            state = States.GetOrCreateValue(__instance);
            state.Dirty = true;
        }
        else if (state.WasDead)
        {
            state.WasDead = false;
            state.Dirty = true;
        }

        if (state.Dirty)
        {
            Recompute(__instance, state);
            return;
        }
        if (!state.HasDynamic) { return; }

        double now = Timing.TotalTime;
        if (now < state.NextCheck) { return; }
        Recompute(__instance, state);
    }

    private static void MarkDirty(Character? character)
    {
        if (!AdjustEquipmentStatRules.HasAny || character is null || character.Removed || character.Inventory is null) { return; }
        States.GetOrCreateValue(character).Dirty = true;
    }

    /// <summary>Walks parent inventories until a character owns the chain.</summary>
    private static Character? FindCharacter(Item? item)
    {
        Inventory? inventory = item?.ParentInventory;
        while (inventory is not null)
        {
            if (inventory.Owner is Character character) { return character; }
            if (inventory is ItemInventory itemInventory)
            {
                inventory = itemInventory.Container.Item?.ParentInventory;
                continue;
            }
            return null;
        }
        return null;
    }

    private static void Recompute(Character character, CharacterState state)
    {
        state.Dirty = false;
        state.HasDynamic = false;

        try
        {
            ClearScratch();
            CollectSources(character);

            float nextInterval = float.PositiveInfinity;
            bool isEnemyJob = false;
            bool enemyJobChecked = false;

            // Phase 1: filter by job gate and dynamic predicates BEFORE collecting BlockedGroups, so
            // an inactive conditional effect or enemy-blocked effect cannot suppress other groups.
            for (int i = 0; i < ActiveEffects.Count; i++)
            {
                ActiveEffect active = ActiveEffects[i];
                EffectRule rule = active.Rule;

                if (rule.BlockedByDeepEnemy)
                {
                    if (!enemyJobChecked)
                    {
                        isEnemyJob = IsEnemySpecialJob(character);
                        enemyJobChecked = true;
                    }
                    if (isEnemyJob) { continue; }
                }

                if (rule.IsDynamic)
                {
                    state.HasDynamic = true;
                    float cadence = MathF.Max(DynamicCheckInterval, rule.Interval);
                    if (cadence < nextInterval) { nextInterval = cadence; }
                    if (!Evaluate(rule, character, active.Host, active.Source)) { continue; }
                }

                QualifiedEffects.Add(active);
                for (int g = 0; g < rule.BlockedGroups.Length; g++)
                {
                    BlockedGroups.Add(rule.BlockedGroups[g]);
                }
            }

            state.NextCheck = Timing.TotalTime + (float.IsFinite(nextInterval) ? nextInterval : DynamicCheckInterval);

            if (QualifiedEffects.Count == 0 && state.IsEmpty) { return; }

            // Phase 2: aggregate desired contributions from every active, unblocked effect.
            for (int i = 0; i < QualifiedEffects.Count; i++)
            {
                EffectRule rule = QualifiedEffects[i].Rule;

                if (rule.StatGroup is null || !BlockedGroups.Contains(rule.StatGroup))
                {
                    // Same statskey means the same original affliction: only the first active source
                    // contributes its stats, mirroring the Lua reference count.
                    if (rule.StatsKey is null || StatsKeys.Add(rule.StatsKey))
                    {
                        for (int s = 0; s < rule.Stats.Length; s++)
                        {
                            StatDelta delta = rule.Stats[s];
                            DesiredStats.TryGetValue(delta.Stat, out float existing);
                            DesiredStats[delta.Stat] = existing + delta.Value;
                        }
                    }
                }

                for (int f = 0; f < rule.Flags.Length; f++)
                {
                    DesiredFlags.Add(rule.Flags[f]);
                }

                for (int m = 0; m < rule.TalentMarkers.Length; m++)
                {
                    DesiredMarkers.Add(rule.TalentMarkers[m]);
                }

                for (int r = 0; r < rule.Resistances.Length; r++)
                {
                    ResistanceDelta resistance = rule.Resistances[r];
                    DesiredResistances.TryAdd(resistance.Identifier, resistance.Multiplier);
                }

                for (int a = 0; a < rule.Afflictions.Length; a++)
                {
                    AfflictionDelta affliction = rule.Afflictions[a];
                    DesiredAfflictions.TryGetValue(affliction.Identifier, out float existing);
                    DesiredAfflictions[affliction.Identifier] = existing + affliction.Strength;
                }
            }

            // Phase 3: apply only the exact diff against the currently applied state.
            ApplyDiff(character, state);
        }
        finally
        {
            ClearScratch();
        }
    }

    private static void ApplyDiff(Character character, CharacterState state)
    {
        // Stats: apply only net deltas (zero drift and zero calls when unchanged).
        foreach (KeyValuePair<StatTypes, float> prev in state.Stats)
        {
            if (!DesiredStats.ContainsKey(prev.Key))
            {
                character.ChangeStat(prev.Key, -prev.Value);
            }
        }
        foreach (KeyValuePair<StatTypes, float> next in DesiredStats)
        {
            state.Stats.TryGetValue(next.Key, out float prevValue);
            float delta = next.Value - prevValue;
            if (MathF.Abs(delta) > FloatEpsilon)
            {
                character.ChangeStat(next.Key, delta);
            }
        }
        state.Stats.Clear();
        foreach (KeyValuePair<StatTypes, float> next in DesiredStats)
        {
            if (MathF.Abs(next.Value) > FloatEpsilon) { state.Stats[next.Key] = next.Value; }
        }

        // AbilityFlags: remove dropped flags, add newly active flags.
        foreach (AbilityFlags prev in state.Flags)
        {
            if (!DesiredFlags.Contains(prev)) { character.RemoveAbilityFlag(prev); }
        }
        foreach (AbilityFlags next in DesiredFlags)
        {
            if (!state.Flags.Contains(next)) { character.AddAbilityFlag(next); }
        }
        state.Flags.Clear();
        foreach (AbilityFlags next in DesiredFlags) { state.Flags.Add(next); }

        // TalentMarkers (null-safe on Character.Info).
        if (character.Info is { } info)
        {
            foreach (Identifier prev in state.Markers)
            {
                if (!DesiredMarkers.Contains(prev))
                {
                    info.ChangeSavedStatValue(StatTypes.None, 0f, prev, true, 1f, true);
                }
            }
            foreach (Identifier next in DesiredMarkers)
            {
                if (!state.Markers.Contains(next))
                {
                    info.ChangeSavedStatValue(StatTypes.None, 1f, next, true, 1f, true);
                }
            }
            state.Markers.Clear();
            foreach (Identifier next in DesiredMarkers) { state.Markers.Add(next); }
        }
        else
        {
            state.Markers.Clear();
        }

        // AbilityResistances: remove dropped entries, update added or changed multipliers.
        foreach (KeyValuePair<TalentResistanceIdentifier, float> prev in state.Resistances)
        {
            if (!DesiredResistances.ContainsKey(prev.Key))
            {
                character.RemoveAbilityResistance(prev.Key);
            }
        }
        foreach (KeyValuePair<TalentResistanceIdentifier, float> next in DesiredResistances)
        {
            if (!state.Resistances.TryGetValue(next.Key, out float prevMult) ||
                MathF.Abs(next.Value - prevMult) > FloatEpsilon)
            {
                character.ChangeAbilityResistance(next.Key, next.Value);
            }
        }
        state.Resistances.Clear();
        foreach (KeyValuePair<TalentResistanceIdentifier, float> next in DesiredResistances)
        {
            state.Resistances[next.Key] = next.Value;
        }

        // Afflictions (null-safe on CharacterHealth): only touch health when strength actually changes.
        if (character.CharacterHealth is { } health)
        {
            foreach (KeyValuePair<Identifier, float> prev in state.Afflictions)
            {
                if (!DesiredAfflictions.TryGetValue(prev.Key, out float nextStrength))
                {
                    health.ReduceAfflictionOnAllLimbs(prev.Key, prev.Value);
                }
                else if (prev.Value - nextStrength > FloatEpsilon)
                {
                    health.ReduceAfflictionOnAllLimbs(prev.Key, prev.Value - nextStrength);
                }
            }
            foreach (KeyValuePair<Identifier, float> next in DesiredAfflictions)
            {
                state.Afflictions.TryGetValue(next.Key, out float prevStrength);
                float delta = next.Value - prevStrength;
                if (delta > FloatEpsilon)
                {
                    ApplyAffliction(character, health, next.Key, delta);
                }
            }
            state.Afflictions.Clear();
            foreach (KeyValuePair<Identifier, float> next in DesiredAfflictions)
            {
                if (next.Value > FloatEpsilon) { state.Afflictions[next.Key] = next.Value; }
            }
        }
        else
        {
            state.Afflictions.Clear();
        }
    }

    private static void Revert(Character character, CharacterState state)
    {
        foreach (KeyValuePair<StatTypes, float> stat in state.Stats)
        {
            character.ChangeStat(stat.Key, -stat.Value);
        }
        foreach (AbilityFlags flag in state.Flags)
        {
            character.RemoveAbilityFlag(flag);
        }
        if (character.Info is { } info)
        {
            foreach (Identifier marker in state.Markers)
            {
                info.ChangeSavedStatValue(StatTypes.None, 0f, marker, true, 1f, true);
            }
        }
        foreach (KeyValuePair<TalentResistanceIdentifier, float> resistance in state.Resistances)
        {
            character.RemoveAbilityResistance(resistance.Key);
        }
        if (character.CharacterHealth is { } health)
        {
            foreach (KeyValuePair<Identifier, float> affliction in state.Afflictions)
            {
                health.ReduceAfflictionOnAllLimbs(affliction.Key, affliction.Value);
            }
        }
        state.Clear();
    }

    private static void CollectSources(Character character)
    {
        CharacterInventory? inventory = character.Inventory;
        if (inventory is null) { return; }

        InvSlotType[] slotTypes = inventory.SlotTypes;
        for (int i = 0; i < slotTypes.Length; i++)
        {
            InvSlotType slot = slotTypes[i];
            if (slot is InvSlotType.Any or InvSlotType.None or InvSlotType.HealthInterface) { continue; }

            Item? item = inventory.GetItemAt(i);
            if (item is null || item.Removed) { continue; }
            // Two-handed weapons occupy both LeftHand and RightHand (and some wearables span
            // multiple slots); deduplicate per item instance so effects are never applied twice.
            if (!SeenItems.Add(item)) { continue; }

            bool isHandSlot = (slot & (InvSlotType.LeftHand | InvSlotType.RightHand)) != 0;
            AddSelfSource(item, isHandSlot ? EffectSource.Held : EffectSource.Worn);

            ItemInventory? own = item.OwnInventory;
            if (own is null) { continue; }

            // Accessories only count inside a held weapon; sub-items count inside any worn non-bag
            // equipment (including DeepSlotExpanded chest rigs, goggles and masks).
            if (slot == InvSlotType.Bag) { continue; }

            EffectSource context = isHandSlot ? EffectSource.Weapon : EffectSource.Wearable;
            foreach (Item contained in own.AllItems)
            {
                if (contained is null || contained.Removed) { continue; }
                AddContainedSource(contained, item, context);
            }
        }
    }

    private static void AddSelfSource(Item item, EffectSource selfContext)
    {
        EffectRule[]? rules = AdjustEquipmentStatRules.Get(item.Prefab.UintIdentifier);
        if (rules is null) { return; }
        for (int i = 0; i < rules.Length; i++)
        {
            EffectSource expected = rules[i].Source;
            if (expected != EffectSource.None && expected != selfContext) { continue; }
            ActiveEffects.Add(new ActiveEffect(rules[i], item, item));
        }
    }

    private static void AddContainedSource(Item item, Item host, EffectSource context)
    {
        EffectRule[]? rules = AdjustEquipmentStatRules.Get(item.Prefab.UintIdentifier);
        if (rules is null) { return; }
        for (int i = 0; i < rules.Length; i++)
        {
            if (rules[i].Source != context) { continue; }
            ActiveEffects.Add(new ActiveEffect(rules[i], host, item));
        }
    }

    private static bool Evaluate(EffectRule rule, Character character, Item host, Item source)
    {
        ConditionTerm[] conditions = rule.Conditions;
        for (int i = 0; i < conditions.Length; i++)
        {
            if (!EvaluateTerm(conditions[i], character, host, source)) { return false; }
        }
        return true;
    }

    private static bool EvaluateTerm(in ConditionTerm term, Character character, Item host, Item source)
    {
        switch (term.Kind)
        {
            case EffectConditionKind.Crouched:
                return character.AnimController is HumanoidAnimController { Crouching: true };
            case EffectConditionKind.Inside:
                return character.CurrentHull is not null;
            case EffectConditionKind.VitalityAtMost:
                return character.Vitality <= term.FloatValue;
            case EffectConditionKind.VitalityRatioAtMost:
                return character.MaxVitality > 0f && character.Vitality / character.MaxVitality <= term.FloatValue;
            case EffectConditionKind.SpeedAtLeast:
                return host.Speed >= term.FloatValue;
            case EffectConditionKind.SpeedBelow:
                return host.Speed < term.FloatValue;
            case EffectConditionKind.HostConditionBelow:
                return host.Condition < term.FloatValue;
            case EffectConditionKind.HasTalent:
                if (term.Identifiers is null) { return false; }
                for (int i = 0; i < term.Identifiers.Length; i++)
                {
                    if (character.HasTalent(term.Identifiers[i])) { return true; }
                }
                return false;
            case EffectConditionKind.HasAffliction:
                return character.CharacterHealth is { } health &&
                    health.GetAfflictionStrengthByIdentifier(term.Identifier) > 0f;
            case EffectConditionKind.HasItemTag:
                return source.OwnInventory?.FindItemByTag(term.Identifier, recursive: false) is not null;
            case EffectConditionKind.HostTag:
                return host.HasTag(term.Identifier);
            case EffectConditionKind.FireMode:
                return MatchesRangedWeaponIntProperty(host, FireModePropertyId, term.IntValue);
            case EffectConditionKind.Projectile:
                return MatchesRangedWeaponIntProperty(host, ProjectilePropertyId, term.IntValue);
            case EffectConditionKind.HostSlotItem:
                Item? slotItem = host.OwnInventory?.GetItemAt(term.IntValue);
                return slotItem is not null && !slotItem.Removed && slotItem.Prefab.Identifier == term.Identifier;
            default:
                return true;
        }
    }

    private static bool MatchesRangedWeaponIntProperty(Item host, Identifier propertyId, int expected)
    {
        RangedWeapon? weapon = host.GetComponent<RangedWeapon>();
        if (weapon?.SerializableProperties is null) { return false; }
        if (!weapon.SerializableProperties.TryGetValue(propertyId, out SerializableProperty? property)) { return false; }
        object? raw = property.GetValue(weapon);
        return raw switch
        {
            int i => i == expected,
            float f => (int)f == expected,
            byte b => b == expected,
            short s => s == expected,
            long l => l == expected,
            Enum e => Convert.ToInt32(e) == expected,
            string str => int.TryParse(str, System.Globalization.NumberStyles.Integer,
                System.Globalization.CultureInfo.InvariantCulture, out int parsed) && parsed == expected,
            _ => false,
        };
    }

    private static bool IsEnemySpecialJob(Character character)
    {
        Job? job = character.Info?.Job;
        if (job is null) { return false; }
        Identifier identifier = job.Prefab.Identifier;
        return identifier == MedicalDoctorEnemyJob || identifier == SecurityOfficerEnemyJob;
    }

    private static void ApplyAffliction(Character character, CharacterHealth health, Identifier identifier, float strength)
    {
        if (!AfflictionPrefab.Prefabs.TryGet(identifier, out AfflictionPrefab? prefab) || prefab is null) { return; }
        Limb? targetLimb = character.AnimController?.GetLimb(LimbType.Head);
        if (targetLimb is null && prefab.LimbSpecific)
        {
            targetLimb = character.AnimController?.MainLimb;
            if (targetLimb is null) { return; }
        }
        health.ApplyAffliction(targetLimb, new Affliction(prefab, strength));
    }

    private static void ClearScratch()
    {
        SeenItems.Clear();
        ActiveEffects.Clear();
        QualifiedEffects.Clear();
        BlockedGroups.Clear();
        StatsKeys.Clear();
        DesiredStats.Clear();
        DesiredFlags.Clear();
        DesiredMarkers.Clear();
        DesiredResistances.Clear();
        DesiredAfflictions.Clear();
    }
}
