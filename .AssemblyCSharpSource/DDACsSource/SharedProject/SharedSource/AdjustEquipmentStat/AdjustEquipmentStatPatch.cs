using System.Runtime.CompilerServices;
using Barotrauma.Abilities;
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
///   - the legacy Affliction identifiers are intercepted on <c>CharacterHealth.AddLimbAffliction</c>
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

    // Timing copied from the retired emergency defibrillation talent: 0.5 s checks, 1 s sustained unconsciousness, once per round.
    private const float DefibrillationCheckInterval = 0.5f;
    private const float DefibrillationDelay = 1f;
    private const int DefibrillationMaxTriggers = 1;

    private const string DdaPackageName = "Deep-Diving-Armory";
    private const string SupporterPackageName = "Deep-Diving-Armory-Supporter-Pack";

    /// <summary>
    /// <c>deep_blockedbydeepenemy</c> only applies to the four deep enemy jobs (common and elite).
    /// </summary>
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

    private static readonly Identifier DeepHelmetTag = new("deep_helmet");
    private static readonly Identifier DeepHeadChipTag = new("deep_head_chip");
    private static readonly Identifier DeepChipHeadsetTag = new("deep_chip_headset");
    private static readonly Identifier DeepChipArmorTag = new("deep_chip_armor");

    private static readonly ConditionalWeakTable<Character, CharacterState> States = new();

    // Reused main-thread scratch buffers, always cleared in finally blocks so no Item or Identifier
    // references remain rooted between ticks.
    private static readonly HashSet<Item> SeenItems = new();
    private static readonly List<ActiveEffect> ActiveEffects = new();
    private static readonly List<ActiveEffect> QualifiedEffects = new();
    private static readonly HashSet<string> BlockedGroups = new(StringComparer.OrdinalIgnoreCase);
    private static readonly HashSet<string> StatsKeys = new(StringComparer.OrdinalIgnoreCase);
    private static readonly HashSet<int> RuleIds = new();
    private static readonly List<Identifier> ExpiredLegacyIds = new();

    // Per-recompute cache of the last CountLivingEnemiesWithin query (cleared in ClearScratch so it
    // never keeps a Character rooted between ticks).
    private static Character? EnemyScanCharacter;
    private static float EnemyScanRadius;
    private static int EnemyScanCount;

    private static readonly Dictionary<string, UniqueWinner> UniqueWinners = new(StringComparer.OrdinalIgnoreCase);
    private static readonly HashSet<Character> UniqueParticipants = new();
    private static readonly HashSet<EffectRule> AppliedUniqueRules = new();
    private static bool _reconcilingUniqueGroups;

    private static readonly Dictionary<StatTypes, float> DesiredStats = new();
    private static readonly HashSet<AbilityFlags> DesiredFlags = new();
    private static readonly HashSet<Identifier> DesiredMarkers = new();
    private static readonly Dictionary<TalentResistanceIdentifier, float> DesiredResistances = new();
    private static readonly Dictionary<Identifier, float> DesiredAfflictions = new();

    /// <summary>Re-entrancy guard preventing our own ApplyAffliction calls from tripping the legacy hook.</summary>
    private static bool _applyingInternalAffliction;

    private static PropertyInfo? _fabricationItemsProperty;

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

    private readonly struct UniqueWinner
    {
        internal readonly Character Character;
        internal readonly float Priority;

        internal UniqueWinner(Character character, float priority)
        {
            Character = character;
            Priority = priority;
        }
    }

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
        internal bool SourcesDirty = true;
        internal bool WasDead;
        internal bool HasDynamic;
        internal bool HasUniqueCandidate;
        internal float FabricationRefundChance;
        internal Identifier[] FabricationRefundTags = Array.Empty<Identifier>();
        internal double NextCheck;
        internal double NextLegacyExpiry = double.PositiveInfinity;

        internal readonly Dictionary<StatTypes, float> Stats = new();
        internal readonly HashSet<AbilityFlags> Flags = new();
        internal readonly HashSet<Identifier> Markers = new();
        internal readonly Dictionary<TalentResistanceIdentifier, float> Resistances = new();
        internal readonly Dictionary<Identifier, float> Afflictions = new();
        internal readonly Dictionary<Identifier, double> LegacyDeadlines = new();

        /// <summary>Equipped/legacy rules that declare outgoing affliction modifiers; conditions are evaluated live at hit time.</summary>
        internal readonly List<ActiveEffect> ModifierCandidates = new();

        /// <summary>Equipped rules that declare on-hit afflictions applied to the victim; conditions evaluated live at hit time.</summary>
        internal readonly List<ActiveEffect> OnHitCandidates = new();

        /// <summary>Equipped rules that arm the once-per-round emergency defibrillation trigger.</summary>
        internal readonly List<ActiveEffect> DefibrillatorCandidates = new();
        internal float DefibrillationCheckTimer;
        internal float DefibrillationDelayTimer;
        internal int DefibrillationTriggersUsed;

        /// <summary>Last CollectSources output; reused by periodic dynamic ticks until equipment changes.</summary>
        internal readonly List<ActiveEffect> CachedEffects = new();
        internal int CachedRulesVersion = -1;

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
            FabricationRefundChance = 0f;
            FabricationRefundTags = Array.Empty<Identifier>();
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

        MethodInfo? checkTalents = AccessTools.DeclaredMethod(typeof(Character), nameof(Character.CheckTalents),
            [typeof(AbilityEffectType), typeof(AbilityObject)]);
        if (checkTalents is not null)
        {
            harmony.Patch(checkTalents, postfix: new HarmonyMethod(typeof(AdjustEquipmentStatPatch), nameof(OnFabricationIngredientsChecked)));
        }
        else
        {
            DebugConsole.ThrowError(LogPrefix + "Character.CheckTalents not found; fabrication refunds are disabled.");
        }

        MethodInfo? limbAddDamage = AccessTools.DeclaredMethod(typeof(Limb), "AddDamage",
            [typeof(Vector2), typeof(IEnumerable<Affliction>), typeof(bool), typeof(float), typeof(float), typeof(Character)]);
        if (limbAddDamage is not null)
        {
            harmony.Patch(limbAddDamage,
                prefix: new HarmonyMethod(typeof(AdjustEquipmentStatPatch), nameof(ApplyOutgoingAfflictionModifiers)));
            harmony.Patch(limbAddDamage,
                prefix: new HarmonyMethod(typeof(AdjustEquipmentStatPatch), nameof(ApplyOnHitAfflictions)));
        }
        else
        {
            DebugConsole.ThrowError(LogPrefix + "Limb.AddDamage not found; outgoing affliction modifiers are disabled.");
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
        UniqueWinners.Clear();
        UniqueParticipants.Clear();
        AppliedUniqueRules.Clear();
        _reconcilingUniqueGroups = false;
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

    private static void OnCharacterUpdate(Character __instance, float deltaTime)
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
                deadState.SourcesDirty = true;
                deadState.HasDynamic = false;
                deadState.HasUniqueCandidate = false;
                deadState.FabricationRefundChance = 0f;
                deadState.FabricationRefundTags = Array.Empty<Identifier>();
                deadState.CachedEffects.Clear();
                deadState.ModifierCandidates.Clear();
                deadState.OnHitCandidates.Clear();
                deadState.DefibrillatorCandidates.Clear();
                deadState.DefibrillationCheckTimer = 0f;
                deadState.DefibrillationDelayTimer = 0f;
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
        }
        else if (state.HasDynamic && now >= state.NextCheck)
        {
            Recompute(__instance, state);
        }
        UpdateEmergencyDefibrillation(__instance, state, deltaTime);
    }

    /// <summary>
    /// Runs the emergency defibrillation attribute directly on the authoritative side. Checks every 0.5 s;
    /// a candidate must stay below or at zero vitality ratio for a full second before it fires. The
    /// trigger is consumed only when it actually applies the affliction, once per character per round,
    /// and never while the character is already dead. Removing the chip or reviving restarts the delay.
    /// </summary>
    private static void UpdateEmergencyDefibrillation(Character character, CharacterState state, float deltaTime)
    {
        if (!IsAuthoritative || !character.Enabled) { return; }
        if (state.DefibrillationTriggersUsed >= DefibrillationMaxTriggers) { return; }
        if (state.DefibrillatorCandidates.Count == 0)
        {
            state.DefibrillationCheckTimer = 0f;
            state.DefibrillationDelayTimer = 0f;
            return;
        }
        if (!(deltaTime > 0f) || !float.IsFinite(deltaTime)) { return; }

        state.DefibrillationCheckTimer += deltaTime;
        if (state.DefibrillationCheckTimer < DefibrillationCheckInterval) { return; }
        float elapsed = state.DefibrillationCheckTimer;
        state.DefibrillationCheckTimer = 0f;

        bool candidateActive = false;
        for (int i = 0; i < state.DefibrillatorCandidates.Count; i++)
        {
            ActiveEffect candidate = state.DefibrillatorCandidates[i];
            EffectRule rule = candidate.Rule;
            if (rule.BlockedByDeepEnemy && IsEnemySpecialJob(character)) { continue; }
            if (rule.IsDynamic && !Evaluate(rule, character, candidate.Host, candidate.Source)) { continue; }
            candidateActive = true;
            break;
        }
        if (!candidateActive)
        {
            state.DefibrillationDelayTimer = 0f;
            return;
        }

        float maxVitality = character.MaxVitality;
        if (!(maxVitality > 0f) || character.Vitality / maxVitality > 0f)
        {
            state.DefibrillationDelayTimer = 0f;
            return;
        }

        state.DefibrillationDelayTimer += elapsed;
        if (state.DefibrillationDelayTimer < DefibrillationDelay) { return; }
        state.DefibrillationDelayTimer = 0f;

        CharacterHealth? health = character.CharacterHealth;
        if (health is null) { return; }
        if (ApplyEmergencyDefibrillation(character, health))
        {
            state.DefibrillationTriggersUsed++;
        }
    }

    private static bool ApplyEmergencyDefibrillation(Character character, CharacterHealth health)
    {
        if (!AfflictionPrefab.Prefabs.TryGet(AdjustEquipmentStatRules.EmergencyDefibAfflictionId, out AfflictionPrefab? prefab) || prefab is null)
        {
            return false;
        }
        float maxVitality = character.MaxVitality;
        if (!(maxVitality > 0f)) { return false; }

        float before = health.GetAfflictionStrengthByIdentifier(AdjustEquipmentStatRules.EmergencyDefibAfflictionId);
        // Mirrors the retired talent's multiplyafflictionsbymaxvitality + amount=1.0: AddLimbAffliction scales
        // incoming strength by 100/MaxVitality, so pre-scaling by MaxVitality/100 lands on the full 1.0 buff.
        _applyingInternalAffliction = true;
        try
        {
            health.ApplyAffliction(null, new Affliction(prefab, maxVitality / 100f));
        }
        finally
        {
            _applyingInternalAffliction = false;
        }
        // ApplyAffliction returns void and can decline via GodMode, immunity or resistances: only consume the
        // once-per-round charge if the buff was actually added/increased (or was already at full strength).
        float after = health.GetAfflictionStrengthByIdentifier(AdjustEquipmentStatRules.EmergencyDefibAfflictionId);
        return after > before + FloatEpsilon || (after >= prefab.MaxStrength - FloatEpsilon && before >= prefab.MaxStrength - FloatEpsilon);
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
        CharacterState state = States.GetOrCreateValue(character);
        state.Dirty = true;
        state.SourcesDirty = true;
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
        if (!_reconcilingUniqueGroups && AdjustEquipmentStatRules.HasUniqueGroupRules)
        {
            _reconcilingUniqueGroups = true;
            try
            {
                ReconcileUniqueGroups(character, state);
            }
            finally
            {
                _reconcilingUniqueGroups = false;
                UniqueWinners.Clear();
                UniqueParticipants.Clear();
                AppliedUniqueRules.Clear();
                ClearScratch();
            }
            return;
        }
        RecomputeCore(character, state);
    }

    private static bool IsUniqueTeamMember(Character character) =>
        character is not null && !character.Removed && !character.IsDead &&
        character.Inventory is not null && character.TeamID == CharacterTeamType.Team1;

    /// <summary>
    /// Elects one winner per <c>deep_uniquegroup</c> among living Team1 wearers: highest
    /// <c>deep_uniquepriority</c> wins, ties go to the lowest <c>Character.ID</c>. All existing
    /// states that participate (or previously applied a unique rule) are recomputed synchronously so
    /// a demoted holder loses its temporary stats before another holder can keep them.
    /// </summary>
    private static void ReconcileUniqueGroups(Character current, CharacterState currentState)
    {
        UniqueWinners.Clear();
        UniqueParticipants.Clear();
        try
        {
            foreach (Character candidate in Character.CharacterList)
            {
                if (!IsUniqueTeamMember(candidate)) { continue; }

                List<ActiveEffect> candidateEffects;
                if (States.TryGetValue(candidate, out CharacterState? candidateState))
                {
                    int rulesVersion = AdjustEquipmentStatRules.Version;
                    if (candidateState.SourcesDirty || candidateState.CachedRulesVersion != rulesVersion)
                    {
                        ClearScratch();
                        CollectSources(candidate);
                        candidateState.CachedEffects.Clear();
                        candidateState.CachedEffects.AddRange(ActiveEffects);
                        candidateState.SourcesDirty = false;
                        candidateState.CachedRulesVersion = rulesVersion;
                    }
                    candidateEffects = candidateState.CachedEffects;
                }
                else
                {
                    ClearScratch();
                    CollectSources(candidate);
                    candidateEffects = ActiveEffects;
                }

                for (int i = 0; i < candidateEffects.Count; i++)
                {
                    ActiveEffect active = candidateEffects[i];
                    EffectRule rule = active.Rule;
                    if (!rule.HasUniqueGroup) { continue; }
                    if (rule.BlockedByDeepEnemy && IsEnemySpecialJob(candidate)) { continue; }
                    if (rule.IsDynamic && !Evaluate(rule, candidate, active.Host, active.Source)) { continue; }
                    UniqueParticipants.Add(candidate);
                    if (!UniqueWinners.TryGetValue(rule.UniqueGroup, out UniqueWinner winner) ||
                        rule.UniquePriority > winner.Priority ||
                        (rule.UniquePriority == winner.Priority && candidate.ID < winner.Character.ID))
                    {
                        UniqueWinners[rule.UniqueGroup] = new UniqueWinner(candidate, rule.UniquePriority);
                    }
                }
            }

            bool currentProcessed = false;
            foreach (Character candidate in Character.CharacterList)
            {
                if (!States.TryGetValue(candidate, out CharacterState? state)) { continue; }
                if (!UniqueParticipants.Contains(candidate) && !state.HasUniqueCandidate && !ReferenceEquals(candidate, current))
                {
                    continue;
                }
                RecomputeCore(candidate, state);
                if (ReferenceEquals(candidate, current)) { currentProcessed = true; }
            }
            if (!currentProcessed) { RecomputeCore(current, currentState); }
        }
        finally
        {
            UniqueParticipants.Clear();
            ClearScratch();
        }
    }

    private static bool IsUniqueRuleAllowed(Character character, EffectRule rule)
    {
        if (character.TeamID != CharacterTeamType.Team1) { return true; }
        return UniqueWinners.TryGetValue(rule.UniqueGroup, out UniqueWinner winner) &&
            ReferenceEquals(winner.Character, character) &&
            rule.UniquePriority == winner.Priority;
    }

    private static void RecomputeCore(Character character, CharacterState state)
    {
        state.Dirty = false;
        state.HasDynamic = false;
        state.HasUniqueCandidate = false;
        state.FabricationRefundChance = 0f;
        state.FabricationRefundTags = Array.Empty<Identifier>();
        state.ModifierCandidates.Clear();
        state.OnHitCandidates.Clear();
        state.DefibrillatorCandidates.Clear();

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
                int rulesVersion = AdjustEquipmentStatRules.Version;
                if (state.SourcesDirty || state.CachedRulesVersion != rulesVersion)
                {
                    CollectSources(character);
                    state.CachedEffects.Clear();
                    state.CachedEffects.AddRange(ActiveEffects);
                    state.SourcesDirty = false;
                    state.CachedRulesVersion = rulesVersion;
                }
                else if (state.CachedEffects.Count > 0)
                {
                    ActiveEffects.AddRange(state.CachedEffects);
                }
            }
            if (state.LegacyDeadlines.Count > 0)
            {
                CollectLegacySources(state);
            }

            for (int i = 0; i < ActiveEffects.Count; i++)
            {
                if (ActiveEffects[i].Rule.AfflictionModifiers.Length > 0)
                {
                    state.ModifierCandidates.Add(ActiveEffects[i]);
                }
                if (ActiveEffects[i].Rule.OnHitAfflictions.Length > 0)
                {
                    state.OnHitCandidates.Add(ActiveEffects[i]);
                }
                if (ActiveEffects[i].Rule.EmergencyDefibrillation &&
                    !HasCandidateRule(state.DefibrillatorCandidates, ActiveEffects[i].Rule))
                {
                    state.DefibrillatorCandidates.Add(ActiveEffects[i]);
                }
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

                if (rule.IsPeriodic)
                {
                    state.HasDynamic = true;
                    float cadence = MathF.Max(DynamicCheckInterval, rule.Interval);
                    if (cadence < nextInterval) { nextInterval = cadence; }
                    if (rule.IsDynamic && !Evaluate(rule, character, active.Host, active.Source)) { continue; }
                }

                if (rule.HasUniqueGroup)
                {
                    state.HasUniqueCandidate = true;
                    if (!IsUniqueRuleAllowed(character, rule)) { continue; }
                    if (!AppliedUniqueRules.Add(rule)) { continue; }
                }

                // Deduplicate identical equipped effects by default; deep_allow_stacking="true" opts out.
                if (!rule.AllowStacking)
                {
                    bool first = rule.StatsKey is not null
                        ? StatsKeys.Add(rule.StatsKey)
                        : RuleIds.Add(rule.DedupeId);
                    if (!first) { continue; }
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
                if (rule.IsAllyAura) { continue; }

                if (rule.FabricationRefundChance > state.FabricationRefundChance)
                {
                    state.FabricationRefundChance = rule.FabricationRefundChance;
                    state.FabricationRefundTags = rule.FabricationRefundTags;
                }

                if (rule.StatGroup is null || !BlockedGroups.Contains(rule.StatGroup))
                {
                    float stackMultiplier = 1f;
                    if (rule.HasStackScaling)
                    {
                        stackMultiplier = CountLivingEnemiesWithin(character, rule.StackEnemyRadius, rule.MaxStacks);
                    }
                    for (int s = 0; s < rule.Stats.Length; s++)
                    {
                        StatDelta delta = rule.Stats[s];
                        DesiredStats.TryGetValue(delta.Stat, out float existing);
                        DesiredStats[delta.Stat] = existing + delta.Value * stackMultiplier;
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
            ApplyAllyAuras(character);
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

    /// <summary>
    /// Refreshes the afflictions of active allies-targeted effects on every friendly crew member within range.
    /// The afflictions decay on their own, so no bookkeeping is needed when the wearer moves, dies or unequips.
    /// </summary>
    private static void ApplyAllyAuras(Character wearer)
    {
        Vector2 origin = wearer.WorldPosition;
        for (int i = 0; i < QualifiedEffects.Count; i++)
        {
            EffectRule rule = QualifiedEffects[i].Rule;
            if (!rule.IsAllyAura) { continue; }
            float rangeSqr = rule.Range * rule.Range;
            foreach (Character ally in Character.GetFriendlyCrew(wearer))
            {
                if (ally.Removed || ally.IsDead || ally.CharacterHealth is null) { continue; }
                if (Vector2.DistanceSquared(origin, ally.WorldPosition) > rangeSqr) { continue; }
                for (int a = 0; a < rule.Afflictions.Length; a++)
                {
                    AfflictionDelta affliction = rule.Afflictions[a];
                    ApplyAffliction(ally, ally.CharacterHealth, affliction.Identifier, affliction.Strength);
                }
            }
        }
    }

    /// <summary>Rolls the XML-declared <c>deep_fabricaterefund</c> chance and removes one matching ingredient.</summary>
    private static void OnFabricationIngredientsChecked(Character __instance, AbilityEffectType abilityEffectType, AbilityObject abilityObject)
    {
        if (abilityEffectType != AbilityEffectType.OnItemFabricatedIngredients) { return; }
        if (GameMain.NetworkMember is { IsClient: true }) { return; }
        if (abilityObject is not Fabricator.AbilityFabricationItemIngredients ingredients) { return; }
        if (!States.TryGetValue(__instance, out CharacterState? state) || state.FabricationRefundChance <= 0f) { return; }
        if (ingredients.Items is null || ingredients.Items.Count == 0) { return; }
        if (Rand.Range(0f, 1f, Rand.RandSync.Unsynced) >= state.FabricationRefundChance) { return; }

        List<Item>? candidates = null;
        Identifier[] tags = state.FabricationRefundTags;
        for (int i = 0; i < ingredients.Items.Count; i++)
        {
            Item item = ingredients.Items[i];
            if (item is null || item.Removed) { continue; }
            for (int t = 0; t < tags.Length; t++)
            {
                if (item.HasTag(tags[t]))
                {
                    candidates ??= new List<Item>();
                    candidates.Add(item);
                    break;
                }
            }
        }
        if (candidates is null || candidates.Count == 0) { return; }
        ingredients.Items.Remove(candidates[Rand.Range(0, candidates.Count, Rand.RandSync.Unsynced)]);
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
            if ((slot & InvSlotType.Bag) != 0) { continue; }

            EffectSource context = isHandSlot ? EffectSource.Weapon : EffectSource.Wearable;
            // Index over the container slots instead of Inventory.AllItems: the vanilla property is a
            // yield iterator that allocates a state machine per worn item on every recompute.
            int ownCapacity = own.Capacity;
            for (int s = 0; s < ownCapacity; s++)
            {
                if (own.GetItemsAt(s) is not IReadOnlyList<Item> slotItems) { continue; }
                for (int j = 0; j < slotItems.Count; j++)
                {
                    Item contained = slotItems[j];
                    if (contained is null || contained.Removed) { continue; }
                    AddContainedSource(contained, item, context);
                }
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
        // 辅助升级（deep_chip_headset）与神经调整（deep_head_chip）严格限制仅在穿戴的深潜头盔（deep_helmet）内生效，
        // 避免放入胸挂、面罩、护目镜等其他非背包穿戴容器时误激活。
        if (context == EffectSource.Wearable)
        {
            if ((item.HasTag(DeepHeadChipTag) || item.HasTag(DeepChipHeadsetTag)) &&
                !host.HasTag(DeepHelmetTag))
            {
                return;
            }
            // 护甲升级（deep_chip_armor）严格限制仅在带 <DeepArmor isplatecarrier="true"> 的防弹衣/插板胸挂内生效，
            // 普通胸挂、头盔、面罩、护目镜等非插板穿戴容器内不生效。
            if (item.HasTag(DeepChipArmorTag) &&
                !(DeepArmor.DeepArmorRules.TryGet(host.Prefab.UintIdentifier, out DeepArmor.DeepArmorRule hostArmor) &&
                  hostArmor.IsPlateCarrier))
            {
                return;
            }
        }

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
            {
                bool crouched = character.AnimController is HumanoidAnimController { Crouching: true };
                return term.Negated ? !crouched : crouched;
            }
            case EffectConditionKind.Inside:
            {
                bool inside = character.CurrentHull is not null;
                return term.Negated ? !inside : inside;
            }
            case EffectConditionKind.VitalityAtMost:
                return CompareFloat(character.Vitality, term.FloatValue,
                    term.Op == ComparisonOp.None ? ComparisonOp.Lte : term.Op);
            case EffectConditionKind.VitalityRatioAtMost:
                return character.MaxVitality > 0f &&
                    CompareFloat(character.Vitality / character.MaxVitality, term.FloatValue,
                        term.Op == ComparisonOp.None ? ComparisonOp.Lte : term.Op);
            case EffectConditionKind.SpeedAtLeast:
                return host is not null &&
                    CompareFloat(host.Speed, term.FloatValue,
                        term.Op == ComparisonOp.None ? ComparisonOp.Gte : term.Op);
            case EffectConditionKind.SpeedBelow:
                return host is not null &&
                    CompareFloat(host.Speed, term.FloatValue,
                        term.Op == ComparisonOp.None ? ComparisonOp.Lt : term.Op);
            case EffectConditionKind.HostConditionBelow:
                return host is not null &&
                    CompareFloat(host.Condition, term.FloatValue,
                        term.Op == ComparisonOp.None ? ComparisonOp.Lt : term.Op);
            case EffectConditionKind.DeepEnemyTier:
                return term.Identifier.Value == "elite"
                    ? TalentsEnemy.EnemyTalentsPatch.IsElite(character)
                    : TalentsEnemy.EnemyTalentsPatch.IsCommon(character);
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
                if (host is null) { return false; }
                return term.Op == ComparisonOp.None
                    ? MatchesRangedWeaponIntProperty(host, FireModePropertyId, term.IntValue)
                    : CompareRangedWeaponIntProperty(host, FireModePropertyId, term.Op, term.IntValue);
            case EffectConditionKind.Projectile:
                if (host is null) { return false; }
                return term.Op == ComparisonOp.None
                    ? MatchesRangedWeaponIntProperty(host, ProjectilePropertyId, term.IntValue)
                    : CompareRangedWeaponIntProperty(host, ProjectilePropertyId, term.Op, term.IntValue);
            case EffectConditionKind.HostSlotItem:
                Item? slotItem = host?.OwnInventory?.GetItemAt(term.IntValue);
                return slotItem is not null && !slotItem.Removed && slotItem.Prefab.Identifier == term.Identifier;
            case EffectConditionKind.EnemyWithin:
                return HasLivingEnemyWithin(character, term.FloatValue);
            case EffectConditionKind.NoEnemyWithin:
                return !HasLivingEnemyWithin(character, term.FloatValue);
            case EffectConditionKind.InWater:
            {
                bool inWater = character.InWater;
                return term.Negated ? !inWater : inWater;
            }
            case EffectConditionKind.HasPermanentStat:
                return character.Info is { } info &&
                    info.GetSavedStatValue(StatTypes.None, term.Identifier) >= 1f;
            case EffectConditionKind.EnemyCountAtLeast:
                if (term.Op == ComparisonOp.None)
                {
                    return CountLivingEnemiesWithin(character, term.FloatValue, term.IntValue) >= term.IntValue;
                }
                return CompareInt(CountLivingEnemiesWithin(character, term.FloatValue, int.MaxValue), term.IntValue, term.Op);
            case EffectConditionKind.Team1:
            {
                bool team1 = character.TeamID == CharacterTeamType.Team1;
                return term.Negated ? !team1 : team1;
            }
            default:
                return true;
        }
    }

    private static bool SameDedupeKey(EffectRule a, EffectRule b)
    {
        if (a.StatsKey is not null || b.StatsKey is not null)
        {
            return a.StatsKey is not null && b.StatsKey is not null &&
                string.Equals(a.StatsKey, b.StatsKey, StringComparison.OrdinalIgnoreCase);
        }
        return a.DedupeId == b.DedupeId;
    }

    private static bool CompareFloat(float actual, float expected, ComparisonOp op)
    {
        switch (op)
        {
            case ComparisonOp.Eq: return actual == expected;
            case ComparisonOp.Ne: return actual != expected;
            case ComparisonOp.Lt: return actual < expected;
            case ComparisonOp.Lte: return actual <= expected;
            case ComparisonOp.Gt: return actual > expected;
            case ComparisonOp.Gte: return actual >= expected;
            default: return false;
        }
    }

    private static bool CompareInt(int actual, int expected, ComparisonOp op)
    {
        switch (op)
        {
            case ComparisonOp.Eq: return actual == expected;
            case ComparisonOp.Ne: return actual != expected;
            case ComparisonOp.Lt: return actual < expected;
            case ComparisonOp.Lte: return actual <= expected;
            case ComparisonOp.Gt: return actual > expected;
            case ComparisonOp.Gte: return actual >= expected;
            default: return false;
        }
    }

    private static bool HasLivingEnemyWithin(Character character, float radius) =>
        CountLivingEnemiesWithin(character, radius, required: 1) >= 1;

    /// <summary>
    /// Scales damage afflictions declared by &lt;DeepAfflictionModifier&gt; on the attacker's equipped
    /// effects: strength becomes Strength * (1 + sum AddedMultiplier) * product(DirectMultiplier)
    /// for modifiers whose limb filter includes the struck limb. Direct multipliers are settled
    /// here without applying any temporary affliction to the victim.
    /// </summary>
    private static void ApplyOutgoingAfflictionModifiers(Limb __instance, ref IEnumerable<Affliction> afflictions, Character? attacker)
    {
        if (attacker is null || attacker.IsDead || attacker.Removed) { return; }
        if (afflictions is null) { return; }
        if (!States.TryGetValue(attacker, out CharacterState? state) || state.ModifierCandidates.Count == 0) { return; }

        List<EffectRule>? activeRules = null;
        for (int i = 0; i < state.ModifierCandidates.Count; i++)
        {
            ActiveEffect candidate = state.ModifierCandidates[i];
            EffectRule rule = candidate.Rule;
            if (rule.BlockedByDeepEnemy && IsEnemySpecialJob(attacker)) { continue; }
            if (rule.IsDynamic && !Evaluate(rule, attacker, candidate.Host, candidate.Source)) { continue; }
            if (!rule.AllowStacking && activeRules is not null)
            {
                bool duplicate = false;
                for (int r = 0; r < activeRules.Count; r++)
                {
                    if (SameDedupeKey(activeRules[r], rule)) { duplicate = true; break; }
                }
                if (duplicate) { continue; }
            }
            activeRules ??= new List<EffectRule>(2);
            activeRules.Add(rule);
        }
        if (activeRules is null) { return; }

        var scaled = new List<Affliction>();
        bool changed = false;
        LimbType limbType = __instance.type;
        foreach (Affliction affliction in afflictions)
        {
            float added = 0f;
            float direct = 1f;
            Identifier id = affliction.Identifier;
            for (int r = 0; r < activeRules.Count; r++)
            {
                AfflictionModifierDelta[] modifiers = activeRules[r].AfflictionModifiers;
                for (int m = 0; m < modifiers.Length; m++)
                {
                    AfflictionModifierDelta modifier = modifiers[m];
                    if (modifier.Identifier != id || !modifier.AppliesToLimb(limbType)) { continue; }
                    added += modifier.AddedMultiplier;
                    direct *= modifier.DirectMultiplier;
                }
            }
            if (added == 0f && direct == 1f)
            {
                scaled.Add(affliction);
                continue;
            }
            changed = true;
            var replacement = new Affliction(affliction.Prefab, affliction.Strength * (1f + added) * direct);
            replacement.CopyProperties(affliction);
            replacement.Source = affliction.Source;
            scaled.Add(replacement);
        }
        if (changed) { afflictions = scaled; }
    }

    /// <summary>
    /// Applies &lt;DeepOnHitAffliction&gt; entries declared by the attacker's equipped effects to the victim
    /// right before the hit is resolved, so the afflictions can modify this same hit's resistances.
    /// Mirrors the vanilla "OnAttack" talent blocks that the capped/bodyshot chips used to rely on.
    /// </summary>
    private static void ApplyOnHitAfflictions(Limb __instance, Character? attacker)
    {
        if (!IsAuthoritative) { return; }
        if (attacker is null || attacker.IsDead || attacker.Removed) { return; }
        Character? victim = __instance?.character;
        if (victim is null || victim.Removed || victim.IsDead) { return; }
        if (!States.TryGetValue(attacker, out CharacterState? state) || state.OnHitCandidates.Count == 0) { return; }
        CharacterHealth? health = victim.CharacterHealth;
        if (health is null) { return; }

        _applyingInternalAffliction = true;
        try
        {
            bool checkDedupe = state.OnHitCandidates.Count > 1;
            List<EffectRule>? appliedRules = null;
            for (int i = 0; i < state.OnHitCandidates.Count; i++)
            {
                ActiveEffect candidate = state.OnHitCandidates[i];
                EffectRule rule = candidate.Rule;
                if (rule.BlockedByDeepEnemy && IsEnemySpecialJob(attacker)) { continue; }
                if (rule.IsDynamic && !Evaluate(rule, attacker, candidate.Host, candidate.Source)) { continue; }
                if (checkDedupe && !rule.AllowStacking)
                {
                    bool duplicate = false;
                    if (appliedRules is not null)
                    {
                        for (int r = 0; r < appliedRules.Count; r++)
                        {
                            if (SameDedupeKey(appliedRules[r], rule)) { duplicate = true; break; }
                        }
                    }
                    if (duplicate) { continue; }
                    (appliedRules ??= new List<EffectRule>(2)).Add(rule);
                }
                OnHitAfflictionDelta[] onHit = rule.OnHitAfflictions;
                for (int a = 0; a < onHit.Length; a++)
                {
                    if (!AfflictionPrefab.Prefabs.TryGet(onHit[a].Identifier, out AfflictionPrefab? prefab) || prefab is null) { continue; }
                    health.ApplyAffliction(null, new Affliction(prefab, onHit[a].Strength), allowStacking: false);
                }
            }
        }
        finally
        {
            _applyingInternalAffliction = false;
        }
    }

    /// <summary>
    /// Counts living hostile creatures within radius world units on the same submarine, stopping once
    /// <paramref name="required"/> is reached. Corpses (IsDead), removed characters, friendlies and self are ignored.
    /// </summary>
    private static int CountLivingEnemiesWithin(Character character, float radius, int required)
    {
        // Same recompute frequently evaluates both enemywithin=N and noenemywithin=N (e.g. chip_commando):
        // reuse the exact result of the previous query for the same character and radius.
        if (ReferenceEquals(EnemyScanCharacter, character) && EnemyScanRadius == radius)
        {
            return EnemyScanCount >= required ? required : EnemyScanCount;
        }

        int count = 0;
        float radiusSqr = radius * radius;
        Vector2 origin = character.WorldPosition;
        foreach (Character other in Character.CharacterList)
        {
            if (other == character || other.IsDead || other.Removed) { continue; }
            if (other.Submarine != character.Submarine) { continue; }
            if (Vector2.DistanceSquared(origin, other.WorldPosition) > radiusSqr) { continue; }
            if (HumanAIController.IsFriendly(character, other)) { continue; }
            count++;
        }

        EnemyScanCharacter = character;
        EnemyScanRadius = radius;
        EnemyScanCount = count;
        return count >= required ? required : count;
    }

    private static bool MatchesRangedWeaponIntProperty(Item host, Identifier propertyId, int expected)
    {
        return TryGetRangedWeaponIntProperty(host, propertyId, out int actual) && actual == expected;
    }

    private static bool CompareRangedWeaponIntProperty(Item host, Identifier propertyId, ComparisonOp op, int expected)
    {
        return TryGetRangedWeaponIntProperty(host, propertyId, out int actual) && CompareInt(actual, expected, op);
    }

    private static bool TryGetRangedWeaponIntProperty(Item host, Identifier propertyId, out int value)
    {
        value = 0;
        RangedWeapon? weapon = host.GetComponent<RangedWeapon>();
        if (weapon?.SerializableProperties is null) { return false; }
        if (!weapon.SerializableProperties.TryGetValue(propertyId, out SerializableProperty? property)) { return false; }
        object? raw = property.GetValue(weapon);
        switch (raw)
        {
            case int i: value = i; return true;
            case float f: value = (int)f; return true;
            case byte b: value = b; return true;
            case short s: value = s; return true;
            case long l: value = (int)l; return true;
            case Enum e: value = Convert.ToInt32(e); return true;
            case string str:
                return int.TryParse(str, System.Globalization.NumberStyles.Integer,
                    System.Globalization.CultureInfo.InvariantCulture, out value);
            default:
                return false;
        }
    }

    private static bool IsEnemySpecialJob(Character character)
        => TalentsEnemy.EnemyTalentsPatch.IsAnyDeepEnemy(character);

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

    private static bool HasCandidateRule(List<ActiveEffect> candidates, EffectRule rule)
    {
        for (int i = 0; i < candidates.Count; i++)
        {
            if (ReferenceEquals(candidates[i].Rule, rule)) { return true; }
        }
        return false;
    }

    private static void ClearScratch()
    {
        SeenItems.Clear();
        ActiveEffects.Clear();
        QualifiedEffects.Clear();
        AppliedUniqueRules.Clear();
        BlockedGroups.Clear();
        StatsKeys.Clear();
        RuleIds.Clear();
        DesiredStats.Clear();
        DesiredFlags.Clear();
        DesiredMarkers.Clear();
        DesiredResistances.Clear();
        DesiredAfflictions.Clear();
        EnemyScanCharacter = null;
        EnemyScanRadius = 0f;
        EnemyScanCount = 0;
    }
}
