using System.Runtime.CompilerServices;
using Barotrauma.Items.Components;

namespace AdjustEquipmentStat;

/// <summary>
/// Applies the <c>&lt;DeepEquipEffects&gt;</c> elements parsed by <see cref="AdjustEquipmentStatRules"/>,
/// along with full compatibility for the retired Lua <c>AdjustEquipmentStatvalue.lua</c>:
///   - every source (worn item, item inside a worn container, held weapon, weapon accessory) is
///     collected from equipment/hand slots (including DeepSlotExpanded custom slots) and
///     deduplicated per item instance (so two-handed weapons occupying both hand slots are counted
///     once);
///   - the active effect set is recomputed and diffed against the currently applied state, so
///     unchanged dynamic ticks perform zero writes, float stats never drift, and unequipped or
///     dropped items can never leave stale stats behind;
///   - dynamic effects re-evaluate on each rule's <c>interval</c> (clamped to a minimum cadence of
///     0.25 s) driven by <c>Character.Update</c>, and only for characters with an active dynamic
///     source;
///   - characters with <c>TeamID == CharacterTeamType.None</c> bypass custom effects and instead
///     receive negated native <c>Wearable</c>/<c>Holdable</c> stats for equipped DDA items;
///   - the 115 legacy Affliction identifiers are intercepted on <c>CharacterHealth.AddLimbAffliction</c>
///     on the authoritative side, synced over the plugin network in multiplayer, and expired after
///     1.25 s of inactivity;
///   - on the client, equipping a DDA gun or gunsmith item without VCE / GunsmithFramework displays
///     a non-stacking warning dialog.
/// </summary>
internal static class AdjustEquipmentStatPatch
{
    private const string LogPrefix = "[AdjustEquipmentStat] ";

    /// <summary>Minimum cadence of dynamic checks, matching the Lua DYNAMIC_SWEEP_INTERVAL.</summary>
    private const float DynamicCheckInterval = 0.25f;

    /// <summary>Inactivity timeout for legacy Affliction triggers, matching Lua LEGACY_AFFLICTION_TIMEOUT.</summary>
    private const double LegacyAfflictionTimeout = 1.25;

    /// <summary>Threshold below which a floating-point stat/affliction delta is treated as unchanged.</summary>
    private const float FloatEpsilon = 1e-6f;

    private const string DdaPackageName = "Deep-Diving-Armory";
    private const string SupporterPackageName = "Deep-Diving-Armory-Supporter-Pack";

    /// <summary>
    /// <c>deep_blockedbydeepenemy</c> only applies to the two deep enemy jobs. They are the only jobs
    /// whose talents grant <c>deep_enemy_affliction_resistance</c>, so the job check replaces the old
    /// affliction-strength read and stays correct even before the talent's first interval tick.
    /// </summary>
    private static readonly Identifier MedicalDoctorEnemyJob = new("deep_medicaldoctor_enemy");
    private static readonly Identifier SecurityOfficerEnemyJob = new("deep_securityofficer_enemy");
    private static readonly Identifier FireModePropertyId = new("currentFireModeSelected");
    private static readonly Identifier ProjectilePropertyId = new("currentProjectileSelected");
#if CLIENT
    private static readonly Identifier GunTag = new("gun");
    private static readonly Identifier DeepGunsmithTag = new("deep_gunsmith");
#endif

    private static readonly Dictionary<Identifier, StatTypes> SkillToStatType = new()
    {
        [new Identifier("electrical")] = StatTypes.ElectricalSkillBonus,
        [new Identifier("helm")] = StatTypes.HelmSkillBonus,
        [new Identifier("mechanical")] = StatTypes.MechanicalSkillBonus,
        [new Identifier("medical")] = StatTypes.MedicalSkillBonus,
        [new Identifier("weapons")] = StatTypes.WeaponsSkillBonus,
    };

    private static readonly ConditionalWeakTable<Character, CharacterState> States = new();

    // Reused main-thread scratch buffers, always cleared in finally blocks so no Item or Identifier
    // references remain rooted between ticks.
    private static readonly HashSet<Item> SeenItems = new();
    private static readonly List<ActiveEffect> ActiveEffects = new();
    private static readonly List<ActiveEffect> QualifiedEffects = new();
    private static readonly HashSet<string> BlockedGroups = new(StringComparer.OrdinalIgnoreCase);
    private static readonly HashSet<string> StatsKeys = new(StringComparer.OrdinalIgnoreCase);
    private static readonly List<Identifier> ExpiredLegacyIds = new();

    private static readonly Dictionary<StatTypes, float> DesiredStats = new();
    private static readonly HashSet<AbilityFlags> DesiredFlags = new();
    private static readonly HashSet<Identifier> DesiredMarkers = new();
    private static readonly Dictionary<TalentResistanceIdentifier, float> DesiredResistances = new();
    private static readonly Dictionary<Identifier, float> DesiredAfflictions = new();

    /// <summary>Re-entrancy guard preventing our own ApplyAffliction calls from tripping the legacy hook.</summary>
    private static bool _applyingInternalAffliction;

#if CLIENT
    private static readonly Dictionary<ushort, Dictionary<Identifier, bool>> PendingLegacySync = new();
    private static GUIMessageBox? _vceWarningBox;
    private static GUIMessageBox? _gunsmithWarningBox;
#endif

    private static bool IsAuthoritative =>
#if SERVER
        true;
#else
        !GameMain.IsMultiplayer;
#endif

    [NetworkSerialize]
    internal readonly record struct LegacyEffectPacket(ushort CharacterId, string AfflictionId, bool Active) : INetSerializableStruct;

    private readonly struct ActiveEffect
    {
        internal readonly EffectRule Rule;
        internal readonly Item? Host;
        internal readonly Item? Source;

        internal ActiveEffect(EffectRule rule, Item? host, Item? source)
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
        internal double NextLegacyExpiry = double.PositiveInfinity;

        internal readonly Dictionary<StatTypes, float> Stats = new();
        internal readonly HashSet<AbilityFlags> Flags = new();
        internal readonly HashSet<Identifier> Markers = new();
        internal readonly Dictionary<TalentResistanceIdentifier, float> Resistances = new();
        internal readonly Dictionary<Identifier, float> Afflictions = new();
        internal readonly Dictionary<Identifier, double> LegacyDeadlines = new();

        internal bool IsEmpty =>
            Stats.Count == 0 && Flags.Count == 0 && Markers.Count == 0 &&
            Resistances.Count == 0 && Afflictions.Count == 0;

        internal void ClearApplied()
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
        MethodInfo? setTeamId = AccessTools.PropertySetter(typeof(Character), nameof(Character.TeamID));
        MethodInfo? addLimbAffliction = FindAddLimbAfflictionMethod();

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

        if (setTeamId is not null)
        {
            harmony.Patch(setTeamId, postfix: new HarmonyMethod(typeof(AdjustEquipmentStatPatch), nameof(OnTeamChanged)));
        }
        else
        {
            DebugConsole.ThrowError(LogPrefix + "Character.set_TeamID not found; TeamID change refreshes are disabled.");
        }

        if (addLimbAffliction is not null)
        {
            harmony.Patch(addLimbAffliction, postfix: new HarmonyMethod(typeof(AdjustEquipmentStatPatch), nameof(OnAfflictionApplied)));
        }
        else
        {
            DebugConsole.ThrowError(LogPrefix + "CharacterHealth.AddLimbAffliction not found; legacy affliction compatibility is disabled.");
        }

        DebugConsole.NewMessage(LogPrefix + "item <DeepEquipEffects> elements, none-team compensation, and legacy afflictions are active.");
    }

#if CLIENT
    internal static void RegisterNetwork()
    {
        DeepDivingArmory.Plugin.Network.RegisterHandler<DeepDivingArmory.NetworkHeader, LegacyEffectPacket>(
            DeepDivingArmory.NetworkHeader.LegacyEquipEffect,
            packet =>
            {
                if (string.IsNullOrEmpty(packet.AfflictionId)) { return; }
                Identifier id = new(packet.AfflictionId);
                if (Entity.FindEntityByID(packet.CharacterId) is Character character && !character.Removed)
                {
                    ApplyClientLegacySync(character, id, packet.Active);
                }
                else
                {
                    if (!PendingLegacySync.TryGetValue(packet.CharacterId, out Dictionary<Identifier, bool>? map))
                    {
                        map = new Dictionary<Identifier, bool>();
                        PendingLegacySync[packet.CharacterId] = map;
                    }
                    map[id] = packet.Active;
                }
            });
    }

    private static void ApplyClientLegacySync(Character character, Identifier id, bool active)
    {
        if (character.Inventory is null) { return; }
        CharacterState state = States.GetOrCreateValue(character);
        bool changed = active
            ? state.LegacyDeadlines.TryAdd(id, double.PositiveInfinity)
            : state.LegacyDeadlines.Remove(id);
        if (changed) { state.Dirty = true; }
    }
#endif

#if SERVER
    internal static void SyncLegacyToClient(Client client)
    {
        foreach (Character character in Character.CharacterList)
        {
            if (character.Removed || character.IsDead) { continue; }
            if (!States.TryGetValue(character, out CharacterState? state) || state.LegacyDeadlines.Count == 0) { continue; }
            foreach (Identifier id in state.LegacyDeadlines.Keys)
            {
                DeepDivingArmory.Plugin.Network.SendToClient(
                    client,
                    DeepDivingArmory.NetworkHeader.LegacyEquipEffect,
                    new LegacyEffectPacket(character.ID, id.Value, true));
            }
        }
    }
#endif

    /// <summary>Clears cached character states, UI references, and scratch buffers on round end / plugin unload.</summary>
    internal static void Clear()
    {
        States.Clear();
        ClearScratch();
        ExpiredLegacyIds.Clear();
        _applyingInternalAffliction = false;
#if CLIENT
        PendingLegacySync.Clear();
        _vceWarningBox = null;
        _gunsmithWarningBox = null;
#endif
    }

    private static MethodInfo? FindAddLimbAfflictionMethod()
    {
        // Both ApplyAffliction (limb-specific and non-limb-specific via AddAffliction) and ApplyDamage
        // converge on the 5-parameter private overload AddLimbAffliction(LimbHealth, Limb, Affliction, bool, bool).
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

    private static void OnEquipped(Item __instance, Character character)
    {
        MarkDirty(character);
#if CLIENT
        CheckMissingDependencies(character, __instance);
#endif
    }

    private static void OnUnequipped(Character character) => MarkDirty(character);

    private static void OnPutItem(CharacterInventory __instance, Item item, int i)
    {
        // Placing an item directly into a limb/equipment slot (drag, swap, network sync) may bypass
        // Item.Equip; ignore Any/hotbar slots so routine looting does not trigger recomputes.
        if (i < 0 || i >= __instance.SlotTypes.Length) { return; }
        InvSlotType slot = __instance.SlotTypes[i];
        if (slot == InvSlotType.Any) { return; }
        Character? owner = __instance.Owner as Character;
        MarkDirty(owner);
#if CLIENT
        if ((slot & (InvSlotType.LeftHand | InvSlotType.RightHand)) != 0)
        {
            CheckMissingDependencies(owner, item);
        }
#endif
    }

    private static void OnRemovedFromInventory(CharacterInventory __instance)
    {
        // Dropping, deleting, or dragging an equipped item out of a character inventory goes through
        // RemoveItem without calling Item.Unequip.
        MarkDirty(__instance.Owner as Character);
    }

    private static void OnItemContained(ItemContainer __instance) => MarkDirty(FindCharacter(__instance.Item));

    private static void OnItemRemoved(ItemContainer __instance) => MarkDirty(FindCharacter(__instance.Item));

    private static void OnTeamChanged(Character __instance) => MarkDirty(__instance);

    private static void OnAfflictionApplied(CharacterHealth __instance, Affliction newAffliction)
    {
        if (_applyingInternalAffliction || !IsAuthoritative || !AdjustEquipmentStatRules.HasLegacyRules) { return; }
        if (newAffliction is null || newAffliction.Strength <= 0f) { return; }
        Character? character = __instance?.Character;
        if (character is null || character.Removed || character.IsDead || character.Inventory is null) { return; }

        Identifier id = newAffliction.Prefab.Identifier;
        if (!AdjustEquipmentStatRules.TryGetLegacy(id, out _)) { return; }

        CharacterState state = States.GetOrCreateValue(character);
        double deadline = Timing.TotalTime + LegacyAfflictionTimeout;
        bool wasActive = state.LegacyDeadlines.ContainsKey(id);
        state.LegacyDeadlines[id] = deadline;
        if (deadline < state.NextLegacyExpiry) { state.NextLegacyExpiry = deadline; }

        if (!wasActive)
        {
            state.Dirty = true;
            BroadcastLegacyState(character.ID, id, true);
        }
    }

    private static void OnCharacterUpdate(Character __instance)
    {
        if (__instance.Removed || __instance.Inventory is null) { return; }

        if (__instance.IsDead)
        {
            if (States.TryGetValue(__instance, out CharacterState? deadState) && !deadState.WasDead)
            {
                if (!deadState.IsEmpty) { Revert(__instance, deadState); }
                if (deadState.LegacyDeadlines.Count > 0)
                {
                    if (IsAuthoritative)
                    {
                        foreach (Identifier id in deadState.LegacyDeadlines.Keys)
                        {
                            BroadcastLegacyState(__instance.ID, id, false);
                        }
                    }
                    deadState.LegacyDeadlines.Clear();
                    deadState.NextLegacyExpiry = double.PositiveInfinity;
                }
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

#if CLIENT
        if (PendingLegacySync.Remove(__instance.ID, out Dictionary<Identifier, bool>? pending))
        {
            foreach (KeyValuePair<Identifier, bool> entry in pending)
            {
                bool changed = entry.Value
                    ? state.LegacyDeadlines.TryAdd(entry.Key, double.PositiveInfinity)
                    : state.LegacyDeadlines.Remove(entry.Key);
                if (changed) { state.Dirty = true; }
            }
        }
#endif

        double now = Timing.TotalTime;
        if (IsAuthoritative && state.LegacyDeadlines.Count > 0 && now >= state.NextLegacyExpiry)
        {
            ExpireLegacyDeadlines(__instance, state, now);
        }

        if (state.Dirty)
        {
            Recompute(__instance, state);
            return;
        }
        if (!state.HasDynamic) { return; }
        if (now < state.NextCheck) { return; }
        Recompute(__instance, state);
    }

    private static void ExpireLegacyDeadlines(Character character, CharacterState state, double now)
    {
        double nextExpiry = double.PositiveInfinity;
        try
        {
            ExpiredLegacyIds.Clear();
            foreach (KeyValuePair<Identifier, double> entry in state.LegacyDeadlines)
            {
                if (now >= entry.Value)
                {
                    ExpiredLegacyIds.Add(entry.Key);
                }
                else if (entry.Value < nextExpiry)
                {
                    nextExpiry = entry.Value;
                }
            }
            for (int i = 0; i < ExpiredLegacyIds.Count; i++)
            {
                Identifier id = ExpiredLegacyIds[i];
                state.LegacyDeadlines.Remove(id);
                BroadcastLegacyState(character.ID, id, false);
                state.Dirty = true;
            }
            state.NextLegacyExpiry = nextExpiry;
        }
        finally
        {
            ExpiredLegacyIds.Clear();
        }
    }

    private static void BroadcastLegacyState(ushort characterId, Identifier afflictionId, bool active)
    {
#if SERVER
        DeepDivingArmory.Plugin.Network.Broadcast(
            DeepDivingArmory.NetworkHeader.LegacyEquipEffect,
            new LegacyEffectPacket(characterId, afflictionId.Value, active));
#endif
    }

    private static void MarkDirty(Character? character)
    {
        if (character is null || character.Removed || character.Inventory is null) { return; }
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

    private static bool IsNoneTeam(Character character) =>
        character.TeamID == CharacterTeamType.None ||
        (character.Info is { } info && info.TeamID == CharacterTeamType.None);

    private static bool IsDdaItem(Item item)
    {
        ContentPackage? package = item.Prefab.ContentPackage;
        if (package is null) { return false; }
        if (ReferenceEquals(package, DeepDivingArmory.Plugin.Package)) { return true; }
        string? name = package.Name;
        return string.Equals(name, DdaPackageName, StringComparison.OrdinalIgnoreCase) ||
               string.Equals(name, SupporterPackageName, StringComparison.OrdinalIgnoreCase);
    }

    private static void Recompute(Character character, CharacterState state)
    {
        state.Dirty = false;
        state.HasDynamic = false;

        try
        {
            ClearScratch();

            // TeamID == None characters bypass custom equipment/legacy effects and instead negate
            // native Wearable/Holdable stat bonuses from equipped DDA items.
            if (IsNoneTeam(character))
            {
                CollectNativeCompensation(character);
                if (DesiredStats.Count == 0 && state.IsEmpty) { return; }
                ApplyDiff(character, state);
                return;
            }

            if (AdjustEquipmentStatRules.HasAny)
            {
                CollectSources(character);
            }
            if (state.LegacyDeadlines.Count > 0)
            {
                CollectLegacySources(state);
            }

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
                    // Same deep_statskey means the same original affliction: only the first active source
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

    private static void CollectNativeCompensation(Character character)
    {
        CharacterInventory? inventory = character.Inventory;
        if (inventory is null) { return; }

        // Keep vanilla wearable stat caches synchronized before computing our exact negation.
        character.OnWearablesChanged();

        InvSlotType[] slotTypes = inventory.SlotTypes;
        for (int i = 0; i < slotTypes.Length; i++)
        {
            InvSlotType slot = slotTypes[i];
            if (slot is InvSlotType.Any or InvSlotType.None or InvSlotType.HealthInterface) { continue; }

            Item? item = inventory.GetItemAt(i);
            if (item is null || item.Removed || !IsDdaItem(item)) { continue; }
            if (!SeenItems.Add(item)) { continue; }

            bool isHandSlot = (slot & (InvSlotType.LeftHand | InvSlotType.RightHand)) != 0;
            if (isHandSlot)
            {
                if (item.GetComponent<Holdable>() is { } holdable)
                {
                    foreach (KeyValuePair<StatTypes, float> pair in holdable.HoldableStatValues)
                    {
                        if (MathF.Abs(pair.Value) <= FloatEpsilon) { continue; }
                        DesiredStats.TryGetValue(pair.Key, out float existing);
                        DesiredStats[pair.Key] = existing - pair.Value;
                    }
                }
                continue;
            }

            if (item.GetComponent<Wearable>() is { } wearable &&
                wearable.HasRequiredContainedItems(character, addMessage: false))
            {
                foreach (KeyValuePair<StatTypes, float> pair in wearable.WearableStatValues)
                {
                    if (MathF.Abs(pair.Value) <= FloatEpsilon) { continue; }
                    DesiredStats.TryGetValue(pair.Key, out float existing);
                    DesiredStats[pair.Key] = existing - pair.Value;
                }
                foreach (KeyValuePair<Identifier, float> pair in wearable.SkillModifiers)
                {
                    if (MathF.Abs(pair.Value) <= FloatEpsilon) { continue; }
                    if (!SkillToStatType.TryGetValue(pair.Key, out StatTypes statType)) { continue; }
                    DesiredStats.TryGetValue(statType, out float existing);
                    DesiredStats[statType] = existing - pair.Value;
                }
            }
        }
    }

    private static void CollectLegacySources(CharacterState state)
    {
        foreach (Identifier id in state.LegacyDeadlines.Keys)
        {
            if (!AdjustEquipmentStatRules.TryGetLegacy(id, out EffectRule[]? rules) || rules is null) { continue; }
            for (int i = 0; i < rules.Length; i++)
            {
                ActiveEffects.Add(new ActiveEffect(rules[i], host: null, source: null));
            }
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
        state.ClearApplied();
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

    private static bool Evaluate(EffectRule rule, Character character, Item? host, Item? source)
    {
        ConditionTerm[] conditions = rule.Conditions;
        for (int i = 0; i < conditions.Length; i++)
        {
            if (!EvaluateTerm(conditions[i], character, host, source)) { return false; }
        }
        return true;
    }

    private static bool EvaluateTerm(in ConditionTerm term, Character character, Item? host, Item? source)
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
                return host is not null && host.Speed >= term.FloatValue;
            case EffectConditionKind.SpeedBelow:
                return host is not null && host.Speed < term.FloatValue;
            case EffectConditionKind.HostConditionBelow:
                return host is not null && host.Condition < term.FloatValue;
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
                return source?.OwnInventory?.FindItemByTag(term.Identifier, recursive: false) is not null;
            case EffectConditionKind.HostTag:
                return host is not null && host.HasTag(term.Identifier);
            case EffectConditionKind.FireMode:
                return host is not null && MatchesRangedWeaponIntProperty(host, FireModePropertyId, term.IntValue);
            case EffectConditionKind.Projectile:
                return host is not null && MatchesRangedWeaponIntProperty(host, ProjectilePropertyId, term.IntValue);
            case EffectConditionKind.HostSlotItem:
                Item? slotItem = host?.OwnInventory?.GetItemAt(term.IntValue);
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
        _applyingInternalAffliction = true;
        try
        {
            health.ApplyAffliction(targetLimb, new Affliction(prefab, strength));
        }
        finally
        {
            _applyingInternalAffliction = false;
        }
    }

#if CLIENT
    private static void CheckMissingDependencies(Character? character, Item? item)
    {
        if (character is null || character != Character.Controlled || item is null || item.Removed) { return; }
        if (!IsDdaItem(item)) { return; }

        if (item.HasTag(GunTag) &&
            item.GetComponent<RangedWeapon>() is null &&
            !HasComponentTypeName(item, "SwitchableRangedWeapon"))
        {
            if (_vceWarningBox is null || _vceWarningBox.Closed)
            {
                _vceWarningBox = new GUIMessageBox(
                    "Deep-Diving-Armory",
                    "未检测到 VCE（Vanilla Components Expanded），请安装并启用，否则 DDA 枪械无法正常使用。\n" +
                    "VCE (Vanilla Components Expanded) was not detected; install and enable it to use DDA firearms.");
            }
        }

        if (item.HasTag(DeepGunsmithTag) && !HasComponentTypeName(item, "GunsmithData"))
        {
            if (_gunsmithWarningBox is null || _gunsmithWarningBox.Closed)
            {
                _gunsmithWarningBox = new GUIMessageBox(
                    "Deep-Diving-Armory",
                    "未检测到 GunsmithFramework，请安装并启用，否则 DDA 枪匠武器无法正常使用。\n" +
                    "GunsmithFramework was not detected; install and enable it to use DDA Gunsmith weapons.");
            }
        }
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
#endif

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
