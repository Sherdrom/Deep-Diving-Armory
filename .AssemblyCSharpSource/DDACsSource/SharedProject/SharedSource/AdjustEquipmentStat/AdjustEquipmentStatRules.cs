using System.Globalization;
using System.Xml.Linq;

namespace AdjustEquipmentStat;

/// <summary>
/// XML-driven equipment stats. Replaces the category tables of
/// Lua/Scripts/PeachTechnology/AdjustStatvalue so rules travel with each item prefab.
///
/// Item XML schema (one element per item, any number of independent effects):
/// <code>
/// &lt;DeepEquipEffects&gt;
///   &lt;DeepEffect deep_source="weapon" deep_statgroup="deep_plate_debuff" deep_statskey="plate_metal_3"
///           deep_blockstatgroups="deep_Semi" deep_condition="team1, crouched" deep_interval="0.9"
///           deep_blockedbydeepenemy="true" deep_emergencydefibrillation="true"
///           deep_uniquegroup="captain" deep_uniquepriority="2"&gt;
///     &lt;DeepStat deep_stattype="MovementSpeed" deep_value="-0.15" /&gt;
///     &lt;DeepFlag deep_name="MoveNormallyWhileDragging" /&gt;
///     &lt;DeepTalentMarker deep_name="chip_headshot_detect" /&gt;
///     &lt;DeepResistance deep_id="burn" deep_multiplier="0.5" deep_source="chip_x" /&gt;
///     &lt;DeepAffliction deep_id="chip_bodyshot_detect" deep_strength="20" /&gt;
///     &lt;DeepAfflictionModifier deep_id="gunshotwound" deep_addedmultiplier="0.1" /&gt;
///   &lt;/DeepEffect&gt;
/// &lt;/DeepEquipEffects&gt;
/// </code>
/// Without the element the item behaves exactly like vanilla. A malformed effect is reported once
/// and skipped, it never changes stats silently.
/// <para>
/// <c>deep_source</c> scopes where the item must be equipped for the effect to apply:
/// <list type="bullet">
///   <item><description>omitted: the item itself is worn or held in any equipment slot;</description></item>
///   <item><description><c>held</c>: the item itself is held in LeftHand or RightHand;</description></item>
///   <item><description><c>worn</c>: the item itself is worn in a non-hand equipment slot (including Bag and DeepSlotExpanded slots);</description></item>
///   <item><description><c>weapon</c>: the item is inside a held weapon's own inventory;</description></item>
///   <item><description><c>wearable</c>: the item is inside a worn non-bag item's own inventory (including DeepSlotExpanded chest rigs/goggles/masks).</description></item>
/// </list>
/// </para>
/// </summary>
internal enum EffectSource
{
    None,
    Held,
    Worn,
    Weapon,
    Wearable,
}

internal enum EffectConditionKind
{
    Crouched,
    Inside,
    VitalityAtMost,
    VitalityRatioAtMost,
    SpeedAtLeast,
    SpeedBelow,
    HostConditionBelow,
    HasTalent,
    DeepEnemyTier,
    HasAffliction,
    HasItemTag,
    HostTag,
    FireMode,
    Projectile,
    HostSlotItem,
    EnemyWithin,
    NoEnemyWithin,
    InWater,
    HasPermanentStat,
    EnemyCountAtLeast,
    Team1,
}

internal enum EffectTarget
{
    Self,
    Allies,
}

internal enum ComparisonOp
{
    None,
    Eq,
    Ne,
    Lt,
    Lte,
    Gt,
    Gte,
}

internal readonly struct ConditionTerm
{
    internal readonly EffectConditionKind Kind;
    internal readonly float FloatValue;
    internal readonly int IntValue;
    internal readonly Identifier Identifier;
    internal readonly Identifier[]? Identifiers;
    internal readonly ComparisonOp Op;
    internal readonly bool Negated;

    internal ConditionTerm(EffectConditionKind kind, float floatValue = 0f, int intValue = 0,
        Identifier identifier = default, Identifier[]? identifiers = null,
        ComparisonOp op = ComparisonOp.None, bool negated = false)
    {
        Kind = kind;
        FloatValue = floatValue;
        IntValue = intValue;
        Identifier = identifier;
        Identifiers = identifiers;
        Op = op;
        Negated = negated;
    }
}

internal readonly struct StatDelta
{
    internal readonly StatTypes Stat;
    internal readonly float Value;

    internal StatDelta(StatTypes stat, float value)
    {
        Stat = stat;
        Value = value;
    }
}

internal readonly struct ResistanceDelta
{
    internal readonly TalentResistanceIdentifier Identifier;
    internal readonly float Multiplier;

    internal ResistanceDelta(TalentResistanceIdentifier identifier, float multiplier)
    {
        Identifier = identifier;
        Multiplier = multiplier;
    }
}

internal readonly struct AfflictionDelta
{
    internal readonly Identifier Identifier;
    internal readonly float Strength;

    internal AfflictionDelta(Identifier identifier, float strength)
    {
        Identifier = identifier;
        Strength = strength;
    }
}

internal readonly struct AfflictionModifierDelta
{
    internal readonly Identifier Identifier;
    internal readonly float AddedMultiplier;
    internal readonly float DirectMultiplier;
    internal readonly LimbType[]? TargetLimbs;

    internal AfflictionModifierDelta(Identifier identifier, float addedMultiplier, float directMultiplier = 1f, LimbType[]? targetLimbs = null)
    {
        Identifier = identifier;
        AddedMultiplier = addedMultiplier;
        DirectMultiplier = directMultiplier;
        TargetLimbs = targetLimbs;
    }

    internal bool AppliesToLimb(LimbType limbType)
    {
        if (TargetLimbs is null) { return true; }
        for (int i = 0; i < TargetLimbs.Length; i++)
        {
            if (TargetLimbs[i] == limbType) { return true; }
        }
        return false;
    }
}

internal readonly struct OnHitAfflictionDelta
{
    internal readonly Identifier Identifier;
    internal readonly float Strength;

    internal OnHitAfflictionDelta(Identifier identifier, float strength)
    {
        Identifier = identifier;
        Strength = strength;
    }
}

/// <summary>One parsed &lt;DeepEffect&gt;. Immutable once built, so the cache can be swapped atomically.</summary>
internal sealed class EffectRule
{
    internal readonly EffectSource Source;
    internal readonly string? StatGroup;
    internal readonly string? StatsKey;
    internal readonly string[] BlockedGroups;
    internal readonly ConditionTerm[] Conditions;
    internal readonly float Interval;
    internal readonly bool BlockedByDeepEnemy;
    internal readonly EffectTarget Target;
    internal readonly float Range;
    internal readonly float FabricationRefundChance;
    internal readonly Identifier[] FabricationRefundTags;
    internal readonly StatDelta[] Stats;
    internal readonly AbilityFlags[] Flags;
    internal readonly Identifier[] TalentMarkers;
    internal readonly ResistanceDelta[] Resistances;
    internal readonly AfflictionDelta[] Afflictions;
    internal readonly AfflictionModifierDelta[] AfflictionModifiers;
    internal readonly OnHitAfflictionDelta[] OnHitAfflictions;
    internal readonly bool EmergencyDefibrillation;
    internal readonly string UniqueGroup;
    internal readonly float UniquePriority;
    internal readonly bool HasStackScaling;
    internal readonly float StackEnemyRadius;
    internal readonly int MaxStacks;
    internal readonly bool AllowStacking;
    internal readonly int DedupeId;

    private static int _nextDedupeId;

    internal EffectRule(EffectSource source, string? statGroup, string? statsKey, string[] blockedGroups,
        ConditionTerm[] conditions, float interval, bool blockedByDeepEnemy, EffectTarget target, float range,
        float fabricationRefundChance, Identifier[] fabricationRefundTags,
        StatDelta[] stats, AbilityFlags[] flags, Identifier[] talentMarkers,
        ResistanceDelta[] resistances, AfflictionDelta[] afflictions,
        AfflictionModifierDelta[]? afflictionModifiers = null,
        OnHitAfflictionDelta[]? onHitAfflictions = null,
        bool emergencyDefibrillation = false,
        string? uniqueGroup = null,
        float uniquePriority = 0f,
        bool hasStackScaling = false,
        float stackEnemyRadius = 0f,
        int maxStacks = int.MaxValue,
        bool allowStacking = false,
        int? dedupeId = null)
    {
        Source = source;
        StatGroup = statGroup;
        StatsKey = statsKey;
        BlockedGroups = blockedGroups;
        Conditions = conditions;
        Interval = interval;
        BlockedByDeepEnemy = blockedByDeepEnemy;
        Target = target;
        Range = range;
        FabricationRefundChance = fabricationRefundChance;
        FabricationRefundTags = fabricationRefundTags;
        Stats = stats;
        Flags = flags;
        TalentMarkers = talentMarkers;
        Resistances = resistances;
        Afflictions = afflictions;
        AfflictionModifiers = afflictionModifiers ?? Array.Empty<AfflictionModifierDelta>();
        OnHitAfflictions = onHitAfflictions ?? Array.Empty<OnHitAfflictionDelta>();
        EmergencyDefibrillation = emergencyDefibrillation;
        UniqueGroup = uniqueGroup ?? string.Empty;
        UniquePriority = uniquePriority;
        HasStackScaling = hasStackScaling;
        StackEnemyRadius = stackEnemyRadius;
        MaxStacks = maxStacks;
        AllowStacking = allowStacking;
        DedupeId = dedupeId ?? System.Threading.Interlocked.Increment(ref _nextDedupeId);
    }

    internal bool HasUniqueGroup => UniqueGroup.Length > 0;

    internal bool IsDynamic => Conditions.Length > 0 || HasStackScaling;

    /// <summary>Allies-targeted effects periodically refresh their afflictions on friendly crew in range.</summary>
    internal bool IsAllyAura => Target == EffectTarget.Allies;

    internal bool IsPeriodic => IsDynamic || IsAllyAura || HasUniqueGroup;

    /// <summary>Creates a legacy-affliction copy (unscoped by slot, optionally keeping character conditions).</summary>
    internal EffectRule AsLegacy(bool keepConditions) =>
        new(
            source: EffectSource.None,
            statGroup: StatGroup,
            statsKey: StatsKey,
            blockedGroups: BlockedGroups,
            conditions: keepConditions ? Conditions : Array.Empty<ConditionTerm>(),
            interval: Interval,
            blockedByDeepEnemy: BlockedByDeepEnemy,
            target: Target,
            range: Range,
            fabricationRefundChance: FabricationRefundChance,
            fabricationRefundTags: FabricationRefundTags,
            stats: Stats,
            flags: Flags,
            talentMarkers: TalentMarkers,
            resistances: Resistances,
            afflictions: Afflictions,
            afflictionModifiers: AfflictionModifiers,
            onHitAfflictions: OnHitAfflictions,
            uniqueGroup: HasUniqueGroup ? UniqueGroup : null,
            uniquePriority: UniquePriority,
            hasStackScaling: HasStackScaling,
            stackEnemyRadius: StackEnemyRadius,
            maxStacks: MaxStacks,
            allowStacking: AllowStacking,
            dedupeId: DedupeId);
}

/// <summary>
/// Parses the <c>&lt;DeepEquipEffects&gt;</c> element of every item prefab. Replaces the category tables
/// of the Lua loader (mainItems / subItems / weaponAccessories / heldWeapons), so an item can no
/// longer be registered twice by mistake and the rules travel with the item itself.
/// </summary>
internal static class AdjustEquipmentStatRules
{
    private const string LogPrefix = "[AdjustEquipmentStat] ";
    private const string EffectsElement = "DeepEquipEffects";
    private const string EffectElement = "DeepEffect";

    private const string StatGroupAttribute = "deep_statgroup";
    private const string StatsKeyAttribute = "deep_statskey";
    private const string SourceAttribute = "deep_source";
    private const string BlockedGroupsAttribute = "deep_blockstatgroups";
    private const string ConditionAttribute = "deep_condition";
    private const string IntervalAttribute = "deep_interval";
    private const string BlockedByDeepEnemyAttribute = "deep_blockedbydeepenemy";
    private const string TargetAttribute = "deep_target";
    private const string RangeAttribute = "deep_range";
    private const string FabricationRefundAttribute = "deep_fabricaterefund";
    private const string FabricationRefundTagsAttribute = "deep_fabricaterefundtags";
    private const string EmergencyDefibrillationAttribute = "deep_emergencydefibrillation";
    private const string UniqueGroupAttribute = "deep_uniquegroup";
    private const string UniquePriorityAttribute = "deep_uniquepriority";
    private const string StackAttribute = "deep_stacks";
    private const string MaxStacksAttribute = "deep_maxstacks";
    private const string AllowStackingAttribute = "deep_allow_stacking";

    private const float DefaultInterval = 0.5f;

    internal static readonly Identifier EmergencyDefibAfflictionId = new("chip_emergency_defibrillation");

    // Swap the whole dictionaries instead of mutating them: readers always see a complete rule set.
    private static Dictionary<uint, EffectRule[]> _rules = new();
    private static Dictionary<Identifier, EffectRule[]> _legacyRules = new();
    private static string _lastSignature = string.Empty;
    private static string _lastInvalidSignature = string.Empty;
    private static bool _hasUniqueGroupRules;
    private static int _version;

    internal static bool HasAny => _rules.Count > 0;
    internal static bool HasUniqueGroupRules => _hasUniqueGroupRules;
    internal static int Version => _version;
    internal static bool HasLegacyRules => _legacyRules.Count > 0;
    internal static int LegacyCount => _legacyRules.Count;

    internal static EffectRule[]? Get(uint prefabId) =>
        _rules.TryGetValue(prefabId, out EffectRule[]? rules) ? rules : null;

    internal static bool TryGetLegacy(Identifier afflictionId, out EffectRule[] rules) =>
        _legacyRules.TryGetValue(afflictionId, out rules!);

    /// <summary>
    /// Rebuilds the cache. Called from OnContentLoaded and RoundStarted: content packages loaded after
    /// ours only exist at round start.
    /// </summary>
    /// <param name="contentFinal">
    /// True once every content package is loaded (round start). Suppresses missing-affliction errors on
    /// earlier passes where afflictions from later packages do not exist yet.
    /// </param>
    internal static void Warm(bool contentFinal = false)
    {
        var rules = new Dictionary<uint, EffectRule[]>();
        var byItemId = new Dictionary<string, EffectRule[]>(StringComparer.OrdinalIgnoreCase);
        var invalid = new List<(ItemPrefab Prefab, string Reason)>();
        var labels = new List<string>();
        int effectCount = 0;

        foreach (ItemPrefab prefab in ItemPrefab.Prefabs)
        {
            if (prefab is null || prefab.UintIdentifier == 0) { continue; }
            ContentXElement? element = prefab.ConfigElement;
            if (element is null) { continue; }

            XElement? container = FindChild(element, EffectsElement);
            if (container is null) { continue; }

            var parsed = new List<EffectRule>();
            foreach (XElement effectElement in container.Elements())
            {
                if (!effectElement.Name.LocalName.Equals(EffectElement, StringComparison.OrdinalIgnoreCase)) { continue; }
                if (TryParse(effectElement, contentFinal, out EffectRule? rule, out string reason, out bool deferred))
                {
                    parsed.Add(rule!);
                }
                else if (!deferred)
                {
                    invalid.Add((prefab, reason));
                }
            }

            if (parsed.Count == 0) { continue; }
            EffectRule[] ruleArray = parsed.ToArray();
            rules[prefab.UintIdentifier] = ruleArray;
            byItemId[prefab.Identifier.Value] = ruleArray;
            effectCount += ruleArray.Length;
            labels.Add($"{prefab.Identifier}x{ruleArray.Length}");
        }

        // Optional external DLC chip fallback: if installed without <DeepEquipEffects> XML, still honor it.
        if (ItemPrefab.Prefabs.TryGet(AdjustEquipmentStatLegacy.TenStarGeneralId, out ItemPrefab? dlcPrefab) &&
            dlcPrefab is not null && dlcPrefab.UintIdentifier != 0 &&
            !rules.ContainsKey(dlcPrefab.UintIdentifier))
        {
            EffectRule[] fallback = [AdjustEquipmentStatLegacy.TenStarGeneralRule];
            rules[dlcPrefab.UintIdentifier] = fallback;
            byItemId[dlcPrefab.Identifier.Value] = fallback;
            effectCount += 1;
            labels.Add($"{dlcPrefab.Identifier}x1");
        }

        Dictionary<Identifier, EffectRule[]> legacyRules = AdjustEquipmentStatLegacy.Build(byItemId);

        _rules = rules;
        _legacyRules = legacyRules;
        bool hasUniqueGroups = false;
        foreach (EffectRule[] itemRules in rules.Values)
        {
            for (int i = 0; i < itemRules.Length; i++)
            {
                if (!itemRules[i].HasUniqueGroup) { continue; }
                hasUniqueGroups = true;
                break;
            }
            if (hasUniqueGroups) { break; }
        }
        _hasUniqueGroupRules = hasUniqueGroups;
        _version++;
        ReportInvalid(invalid);

        labels.Sort(StringComparer.Ordinal);
        string signature = $"{string.Join(';', labels)}|legacy={legacyRules.Count}";
        if (signature == _lastSignature) { return; }
        _lastSignature = signature;
        DebugConsole.NewMessage(effectCount > 0
            ? $"{LogPrefix}{rules.Count} item prefab(s) declare {effectCount} equip effect(s) ({legacyRules.Count} legacy affliction(s))."
            : $"{LogPrefix}no item declares {EffectsElement}; equipment keeps vanilla stats.");
    }

    private static bool TryParse(XElement element, bool contentFinal, out EffectRule? rule, out string reason, out bool deferred)
    {
        rule = null;
        reason = string.Empty;
        deferred = false;

        if (!TryReadSource(element, out EffectSource source, out reason)) { return false; }

        string? statGroup = ReadString(element, StatGroupAttribute);
        string? statsKey = ReadString(element, StatsKeyAttribute);
        string[] blockedGroups = ReadList(element, BlockedGroupsAttribute);

        if (!TryReadBool(element, BlockedByDeepEnemyAttribute, out bool blockedByDeepEnemy, out reason)) { return false; }
        if (!TryReadBool(element, EmergencyDefibrillationAttribute, out bool emergencyDefibrillation, out reason)) { return false; }

        string uniqueGroup = string.Empty;
        XAttribute? uniqueGroupAttribute = element.GetAttribute(UniqueGroupAttribute);
        if (uniqueGroupAttribute is not null)
        {
            uniqueGroup = uniqueGroupAttribute.Value.Trim();
            if (uniqueGroup.Length == 0)
            {
                reason = $"\"{UniqueGroupAttribute}\" is empty; omit the attribute to disable team exclusivity";
                return false;
            }
        }
        float uniquePriority = 0f;
        XAttribute? uniquePriorityAttribute = element.GetAttribute(UniquePriorityAttribute);
        if (uniquePriorityAttribute is not null)
        {
            if (uniqueGroup.Length == 0)
            {
                reason = $"\"{UniquePriorityAttribute}\" requires a non-empty \"{UniqueGroupAttribute}\" on the same <DeepEffect>";
                return false;
            }
            if (!float.TryParse(uniquePriorityAttribute.Value.Trim(), NumberStyles.Float, CultureInfo.InvariantCulture, out uniquePriority) ||
                !float.IsFinite(uniquePriority))
            {
                reason = $"\"{UniquePriorityAttribute}\" is \"{uniquePriorityAttribute.Value}\", expected a finite number";
                return false;
            }
        }
        if (emergencyDefibrillation && !AfflictionPrefab.Prefabs.ContainsKey(EmergencyDefibAfflictionId))
        {
            if (!contentFinal)
            {
                deferred = true;
                return false;
            }
            reason = $"affliction \"{EmergencyDefibAfflictionId}\" does not exist";
            return false;
        }

        EffectTarget target = EffectTarget.Self;
        float range = 0f;
        string? rawTarget = ReadString(element, TargetAttribute);
        if (rawTarget is not null)
        {
            if (rawTarget.Equals("allies", StringComparison.OrdinalIgnoreCase)) { target = EffectTarget.Allies; }
            else if (!rawTarget.Equals("self", StringComparison.OrdinalIgnoreCase))
            {
                reason = $"\"{TargetAttribute}\" is \"{rawTarget}\", expected self or allies";
                return false;
            }
        }
        if (target == EffectTarget.Allies)
        {
            if (!TryReadFloat(element, RangeAttribute, out range, out reason)) { return false; }
            if (range <= 0f)
            {
                reason = $"\"{RangeAttribute}\" must be positive, got {Format(range)}";
                return false;
            }
        }

        float fabricationRefundChance = 0f;
        Identifier[] fabricationRefundTags = Array.Empty<Identifier>();
        XAttribute? refundAttribute = element.GetAttribute(FabricationRefundAttribute);
        if (refundAttribute is not null)
        {
            if (!float.TryParse(refundAttribute.Value.Trim(), NumberStyles.Float, CultureInfo.InvariantCulture, out fabricationRefundChance) ||
                !float.IsFinite(fabricationRefundChance) || fabricationRefundChance < 0f || fabricationRefundChance > 1f)
            {
                reason = $"\"{FabricationRefundAttribute}\" is \"{refundAttribute.Value}\", expected a probability between 0 and 1";
                return false;
            }
            fabricationRefundTags = ReadIdentifierList(element, FabricationRefundTagsAttribute, "explosive,grenade");
        }

        float interval = DefaultInterval;
        XAttribute? intervalAttribute = element.GetAttribute(IntervalAttribute);
        if (intervalAttribute is not null)
        {
            if (!float.TryParse(intervalAttribute.Value.Trim(), NumberStyles.Float, CultureInfo.InvariantCulture, out interval) ||
                !float.IsFinite(interval))
            {
                reason = $"\"{IntervalAttribute}\" is \"{intervalAttribute.Value}\", expected a finite number";
                return false;
            }
            if (!(interval > 0f))
            {
                reason = $"\"{IntervalAttribute}\" must be positive, got {Format(interval)}";
                return false;
            }
        }

        if (!TryReadBool(element, AllowStackingAttribute, out bool allowStacking, out reason)) { return false; }

        bool hasStackScaling = false;
        float stackEnemyRadius = 0f;
        int maxStacks = int.MaxValue;
        string? stacksRaw = ReadString(element, StackAttribute);
        if (stacksRaw is not null)
        {
            if (!TryParseStacksExpression(stacksRaw, out stackEnemyRadius))
            {
                reason = $"\"{StackAttribute}\" is \"{stacksRaw}\", expected \"enemycount@<positive radius>\"";
                return false;
            }
            hasStackScaling = true;
            string? maxStacksRaw = ReadString(element, MaxStacksAttribute);
            if (maxStacksRaw is not null &&
                (!int.TryParse(maxStacksRaw, NumberStyles.Integer, CultureInfo.InvariantCulture, out maxStacks) || maxStacks <= 0))
            {
                reason = $"\"{MaxStacksAttribute}\" is \"{maxStacksRaw}\", expected a positive integer";
                return false;
            }
        }
        else if (ReadString(element, MaxStacksAttribute) is not null)
        {
            reason = $"\"{MaxStacksAttribute}\" requires \"{StackAttribute}\"";
            return false;
        }

        if (!TryReadConditions(element, out ConditionTerm[] legacyConditions, out reason)) { return false; }
        List<ConditionTerm>? conditionalTerms = null;

        var stats = new List<StatDelta>();
        var flags = new List<AbilityFlags>();
        var markers = new List<Identifier>();
        var resistances = new List<ResistanceDelta>();
        var afflictions = new List<AfflictionDelta>();
        var afflictionModifiers = new List<AfflictionModifierDelta>();
        var onHitAfflictions = new List<OnHitAfflictionDelta>();

        foreach (XElement child in element.Elements())
        {
            string name = child.Name.LocalName;
            if (name.Equals("DeepStat", StringComparison.OrdinalIgnoreCase))
            {
                if (!TryParseStat(child, out StatDelta stat, out reason)) { return false; }
                stats.Add(stat);
            }
            else if (name.Equals("DeepFlag", StringComparison.OrdinalIgnoreCase))
            {
                if (!TryParseFlag(child, out AbilityFlags flag, out reason)) { return false; }
                flags.Add(flag);
            }
            else if (name.Equals("DeepTalentMarker", StringComparison.OrdinalIgnoreCase))
            {
                if (!TryParseIdentifier(child, "deep_name", out Identifier marker, out reason)) { return false; }
                markers.Add(marker);
            }
            else if (name.Equals("DeepResistance", StringComparison.OrdinalIgnoreCase))
            {
                if (!TryParseResistance(child, out ResistanceDelta resistance, out reason)) { return false; }
                resistances.Add(resistance);
            }
            else if (name.Equals("DeepAffliction", StringComparison.OrdinalIgnoreCase))
            {
                if (!TryParseAffliction(child, contentFinal, out AfflictionDelta affliction, out reason, out deferred)) { return false; }
                afflictions.Add(affliction);
            }
            else if (name.Equals("DeepAfflictionModifier", StringComparison.OrdinalIgnoreCase))
            {
                if (!TryParseAfflictionModifier(child, contentFinal, out AfflictionModifierDelta modifier, out reason, out deferred)) { return false; }
                afflictionModifiers.Add(modifier);
            }
            else if (name.Equals("DeepOnHitAffliction", StringComparison.OrdinalIgnoreCase))
            {
                if (!TryParseOnHitAffliction(child, contentFinal, out OnHitAfflictionDelta onHit, out reason, out deferred)) { return false; }
                onHitAfflictions.Add(onHit);
            }
            else if (name.Equals("DeepConditional", StringComparison.OrdinalIgnoreCase))
            {
                conditionalTerms ??= new List<ConditionTerm>(legacyConditions);
                if (!TryReadConditional(child, conditionalTerms, out reason)) { return false; }
            }
            else
            {
                reason = $"unknown element <{name}>";
                return false;
            }
        }

        if (target == EffectTarget.Allies)
        {
            if (stats.Count > 0 || flags.Count > 0 || markers.Count > 0 || resistances.Count > 0 ||
                afflictionModifiers.Count > 0 || onHitAfflictions.Count > 0 || fabricationRefundChance > 0f ||
                emergencyDefibrillation || hasStackScaling)
            {
                reason = "\"deep_target=allies\" only supports <DeepAffliction> children";
                return false;
            }
            if (afflictions.Count == 0)
            {
                reason = "\"deep_target=allies\" declares no <DeepAffliction>";
                return false;
            }
        }
        else if (stats.Count == 0 && flags.Count == 0 && markers.Count == 0 &&
            resistances.Count == 0 && afflictions.Count == 0 && afflictionModifiers.Count == 0 &&
            onHitAfflictions.Count == 0 && fabricationRefundChance <= 0f && !emergencyDefibrillation)
        {
            reason = "declares no stat, flag, talentmarker, resistance, affliction, affliction modifier, on-hit affliction, emergency defibrillation or fabrication refund";
            return false;
        }

        if (hasStackScaling &&
            (flags.Count > 0 || markers.Count > 0 || resistances.Count > 0 || afflictions.Count > 0 ||
             afflictionModifiers.Count > 0 || onHitAfflictions.Count > 0 || fabricationRefundChance > 0f ||
             emergencyDefibrillation))
        {
            reason = $"\"{StackAttribute}\" only supports <DeepStat> children";
            return false;
        }

        ConditionTerm[] conditions = conditionalTerms is null ? legacyConditions : conditionalTerms.ToArray();
        rule = new EffectRule(source, statGroup, statsKey, blockedGroups, conditions, interval,
            blockedByDeepEnemy, target, range, fabricationRefundChance, fabricationRefundTags,
            stats.ToArray(), flags.ToArray(), markers.ToArray(),
            resistances.ToArray(), afflictions.ToArray(), afflictionModifiers.ToArray(), onHitAfflictions.ToArray(),
            emergencyDefibrillation, uniqueGroup, uniquePriority,
            hasStackScaling, stackEnemyRadius, maxStacks, allowStacking);
        return true;
    }

    private static bool TryReadSource(XElement element, out EffectSource source, out string reason)
    {
        source = EffectSource.None;
        reason = string.Empty;

        string? raw = ReadString(element, SourceAttribute);
        if (raw is null) { return true; }
        if (raw.Equals("held", StringComparison.OrdinalIgnoreCase))
        {
            source = EffectSource.Held;
            return true;
        }
        if (raw.Equals("worn", StringComparison.OrdinalIgnoreCase))
        {
            source = EffectSource.Worn;
            return true;
        }
        if (raw.Equals("weapon", StringComparison.OrdinalIgnoreCase))
        {
            source = EffectSource.Weapon;
            return true;
        }
        if (raw.Equals("wearable", StringComparison.OrdinalIgnoreCase))
        {
            source = EffectSource.Wearable;
            return true;
        }

        reason = $"\"{SourceAttribute}\" is \"{raw}\", expected held, worn, weapon or wearable";
        return false;
    }

    private static bool TryParseStat(XElement element, out StatDelta stat, out string reason)
    {
        stat = default;
        reason = string.Empty;

        string? raw = ReadString(element, "deep_stattype");
        if (raw is null)
        {
            reason = "<DeepStat> is missing \"deep_stattype\"";
            return false;
        }
        if (!Enum.TryParse(raw, true, out StatTypes statType) || !Enum.IsDefined(statType))
        {
            reason = $"\"deep_stattype\" is \"{raw}\", not a StatTypes member";
            return false;
        }
        if (!TryReadFloat(element, "deep_value", out float value, out reason)) { return false; }

        stat = new StatDelta(statType, value);
        return true;
    }

    private static bool TryParseFlag(XElement element, out AbilityFlags flag, out string reason)
    {
        flag = default;
        reason = string.Empty;

        string? raw = ReadString(element, "deep_name");
        if (raw is null)
        {
            reason = "<DeepFlag> is missing \"deep_name\"";
            return false;
        }
        if (!Enum.TryParse(raw, true, out flag) || !Enum.IsDefined(flag))
        {
            reason = $"\"deep_name\" is \"{raw}\", not an AbilityFlags member";
            return false;
        }
        return true;
    }

    private static bool TryParseResistance(XElement element, out ResistanceDelta resistance, out string reason)
    {
        resistance = default;
        reason = string.Empty;

        if (!TryParseIdentifier(element, "deep_id", out Identifier id, out reason)) { return false; }
        if (!TryReadFloat(element, "deep_multiplier", out float multiplier, out reason)) { return false; }
        if (multiplier < 0f)
        {
            reason = $"\"deep_multiplier\" must not be negative, got {Format(multiplier)}";
            return false;
        }

        string source = ReadString(element, "deep_source") ?? id.Value;
        resistance = new ResistanceDelta(new TalentResistanceIdentifier(id, new Identifier(source)), multiplier);
        return true;
    }

    private static bool TryParseAffliction(XElement element, bool contentFinal, out AfflictionDelta affliction, out string reason, out bool deferred)
    {
        affliction = default;
        reason = string.Empty;
        deferred = false;

        if (!TryParseIdentifier(element, "deep_id", out Identifier id, out reason)) { return false; }
        if (!AfflictionPrefab.Prefabs.ContainsKey(id))
        {
            if (!contentFinal)
            {
                deferred = true;
                return false;
            }
            reason = $"affliction \"{id}\" does not exist";
            return false;
        }

        float strength = 1f;
        XAttribute? attribute = element.GetAttribute("deep_strength");
        if (attribute is not null)
        {
            if (!float.TryParse(attribute.Value.Trim(), NumberStyles.Float, CultureInfo.InvariantCulture, out strength) ||
                !float.IsFinite(strength) || !(strength > 0f))
            {
                reason = $"\"deep_strength\" is \"{attribute.Value}\", expected a positive finite number";
                return false;
            }
        }

        affliction = new AfflictionDelta(id, strength);
        return true;
    }

    private static bool TryParseAfflictionModifier(XElement element, bool contentFinal, out AfflictionModifierDelta modifier, out string reason, out bool deferred)
    {
        modifier = default;
        reason = string.Empty;
        deferred = false;

        if (!TryParseIdentifier(element, "deep_id", out Identifier id, out reason)) { return false; }
        if (!AfflictionPrefab.Prefabs.ContainsKey(id))
        {
            if (!contentFinal)
            {
                deferred = true;
                return false;
            }
            reason = $"affliction \"{id}\" does not exist";
            return false;
        }

        float addedMultiplier = 0f;
        XAttribute? addedAttribute = element.GetAttribute("deep_addedmultiplier");
        if (addedAttribute is not null)
        {
            if (!float.TryParse(addedAttribute.Value.Trim(), NumberStyles.Float, CultureInfo.InvariantCulture, out addedMultiplier) ||
                !float.IsFinite(addedMultiplier) || !(addedMultiplier > -1f))
            {
                reason = $"\"deep_addedmultiplier\" is \"{addedAttribute.Value}\", expected a finite number greater than -1";
                return false;
            }
        }

        float directMultiplier = 1f;
        XAttribute? directAttribute = element.GetAttribute("deep_multiplier");
        if (directAttribute is not null)
        {
            if (!float.TryParse(directAttribute.Value.Trim(), NumberStyles.Float, CultureInfo.InvariantCulture, out directMultiplier) ||
                !float.IsFinite(directMultiplier) || !(directMultiplier > 0f))
            {
                reason = $"\"deep_multiplier\" is \"{directAttribute.Value}\", expected a positive finite number";
                return false;
            }
        }
        if (addedAttribute is null && directAttribute is null)
        {
            reason = "<DeepAfflictionModifier> is missing \"deep_addedmultiplier\" or \"deep_multiplier\"";
            return false;
        }

        LimbType[]? targetLimbs = null;
        XAttribute? limbsAttribute = element.GetAttribute("deep_targetlimbs");
        if (limbsAttribute is not null)
        {
            if (!TryParseTargetLimbs(limbsAttribute.Value, out targetLimbs, out reason)) { return false; }
        }

        modifier = new AfflictionModifierDelta(id, addedMultiplier, directMultiplier, targetLimbs);
        return true;
    }

    private static bool TryParseTargetLimbs(string raw, out LimbType[]? limbs, out string reason)
    {
        limbs = null;
        reason = string.Empty;
        string[] parts = raw.Split(',');
        var parsed = new List<LimbType>(parts.Length);
        for (int i = 0; i < parts.Length; i++)
        {
            string token = parts[i].Trim();
            if (token.Length == 0) { continue; }
            if (token.Equals("any", StringComparison.OrdinalIgnoreCase) ||
                token.Equals("all", StringComparison.OrdinalIgnoreCase) || token == "*")
            {
                return true;
            }
            if (!Enum.TryParse(token, true, out LimbType limb) || !Enum.IsDefined(limb) ||
                limb == LimbType.None || !string.Equals(limb.ToString(), token, StringComparison.OrdinalIgnoreCase))
            {
                reason = $"\"deep_targetlimbs\" contains unknown limb \"{token}\"";
                return false;
            }
            if (!parsed.Contains(limb)) { parsed.Add(limb); }
        }
        if (parsed.Count == 0)
        {
            reason = "\"deep_targetlimbs\" is empty";
            return false;
        }
        limbs = parsed.ToArray();
        return true;
    }

    private static bool TryParseOnHitAffliction(XElement element, bool contentFinal, out OnHitAfflictionDelta delta, out string reason, out bool deferred)
    {
        delta = default;
        reason = string.Empty;
        deferred = false;

        if (!TryParseIdentifier(element, "deep_id", out Identifier id, out reason)) { return false; }
        if (!AfflictionPrefab.Prefabs.ContainsKey(id))
        {
            if (!contentFinal)
            {
                deferred = true;
                return false;
            }
            reason = $"affliction \"{id}\" does not exist";
            return false;
        }

        float strength = 100f;
        XAttribute? attribute = element.GetAttribute("deep_strength");
        if (attribute is not null)
        {
            if (!float.TryParse(attribute.Value.Trim(), NumberStyles.Float, CultureInfo.InvariantCulture, out strength) ||
                !float.IsFinite(strength) || !(strength > 0f))
            {
                reason = $"\"deep_strength\" is \"{attribute.Value}\", expected a positive finite number";
                return false;
            }
        }

        delta = new OnHitAfflictionDelta(id, strength);
        return true;
    }

    private static bool TryParseIdentifier(XElement element, string attribute, out Identifier identifier, out string reason)
    {
        identifier = Identifier.Empty;
        reason = string.Empty;

        string? raw = ReadString(element, attribute);
        if (raw is null)
        {
            reason = $"<{element.Name.LocalName}> is missing \"{attribute}\"";
            return false;
        }
        identifier = new Identifier(raw);
        return true;
    }

    /// <summary>
    /// Parses a comma-separated AND list of declarative condition terms. Unknown terms are rejected at
    /// load time so a typo can never silently keep an effect active.
    /// </summary>
    private static bool TryReadConditions(XElement element, out ConditionTerm[] conditions, out string reason)
    {
        conditions = Array.Empty<ConditionTerm>();
        reason = string.Empty;

        string? raw = ReadString(element, ConditionAttribute);
        if (raw is null) { return true; }

        string[] parts = raw.Split(',');
        var terms = new List<ConditionTerm>(parts.Length);
        for (int i = 0; i < parts.Length; i++)
        {
            string text = parts[i].Trim();
            if (text.Length == 0) { continue; }
            if (!TryParseConditionTerm(text, out ConditionTerm term, out reason))
            {
                return false;
            }
            terms.Add(term);
        }

        if (terms.Count == 0)
        {
            reason = $"\"{ConditionAttribute}\" is empty";
            return false;
        }

        conditions = terms.ToArray();
        return true;
    }

    private static bool TryParseStacksExpression(string raw, out float enemyRadius)
    {
        enemyRadius = 0f;
        string text = raw.Trim();
        int at = text.IndexOf('@');
        if (at <= 0) { return false; }
        if (!text[..at].Trim().Equals("enemycount", StringComparison.OrdinalIgnoreCase)) { return false; }
        return float.TryParse(text[(at + 1)..].Trim(), NumberStyles.Float, CultureInfo.InvariantCulture, out enemyRadius) &&
            float.IsFinite(enemyRadius) && enemyRadius > 0f;
    }

    private static bool TryReadConditional(XElement element, List<ConditionTerm> terms, out string reason)
    {
        reason = string.Empty;
        bool any = false;
        foreach (XAttribute attribute in element.Attributes())
        {
            if (attribute.IsNamespaceDeclaration) { continue; }
            if (!TryParseConditionalAttribute(attribute.Name.LocalName, attribute.Value, out ConditionTerm term, out reason))
            {
                return false;
            }
            terms.Add(term);
            any = true;
        }
        if (!any)
        {
            reason = "<DeepConditional> declares no condition attribute";
            return false;
        }
        return true;
    }

    private static bool TryParseConditionalAttribute(string name, string raw, out ConditionTerm term, out string reason)
    {
        term = default;
        reason = string.Empty;
        string text = raw.Trim();

        if (name.Equals("crouched", StringComparison.OrdinalIgnoreCase))
        {
            return TryParseBooleanConditional(EffectConditionKind.Crouched, name, text, out term, out reason);
        }
        if (name.Equals("inside", StringComparison.OrdinalIgnoreCase))
        {
            return TryParseBooleanConditional(EffectConditionKind.Inside, name, text, out term, out reason);
        }
        if (name.Equals("inwater", StringComparison.OrdinalIgnoreCase))
        {
            return TryParseBooleanConditional(EffectConditionKind.InWater, name, text, out term, out reason);
        }
        if (name.Equals("team1", StringComparison.OrdinalIgnoreCase))
        {
            return TryParseBooleanConditional(EffectConditionKind.Team1, name, text, out term, out reason);
        }

        if (name.Equals("enemywithin", StringComparison.OrdinalIgnoreCase) ||
            name.Equals("noenemywithin", StringComparison.OrdinalIgnoreCase))
        {
            if (!TryParseRadiusExpression(text, out float radius))
            {
                reason = $"<DeepConditional> \"{name}\" is \"{raw}\", expected \"eq <positive radius>\"";
                return false;
            }
            EffectConditionKind kind = name.Equals("enemywithin", StringComparison.OrdinalIgnoreCase)
                ? EffectConditionKind.EnemyWithin
                : EffectConditionKind.NoEnemyWithin;
            term = new ConditionTerm(kind, floatValue: radius);
            return true;
        }

        if (name.Equals("vitality", StringComparison.OrdinalIgnoreCase) ||
            name.Equals("vitalityratio", StringComparison.OrdinalIgnoreCase) ||
            name.Equals("speed", StringComparison.OrdinalIgnoreCase) ||
            name.Equals("hostcondition", StringComparison.OrdinalIgnoreCase))
        {
            if (!TryParseComparisonFloat(text, out ComparisonOp op, out float value))
            {
                reason = $"<DeepConditional> \"{name}\" is \"{raw}\", expected \"<op> <number>\" (eq, ne, lt, lte, gt, gte)";
                return false;
            }
            EffectConditionKind kind;
            if (name.Equals("vitality", StringComparison.OrdinalIgnoreCase)) { kind = EffectConditionKind.VitalityAtMost; }
            else if (name.Equals("vitalityratio", StringComparison.OrdinalIgnoreCase)) { kind = EffectConditionKind.VitalityRatioAtMost; }
            else if (name.Equals("speed", StringComparison.OrdinalIgnoreCase)) { kind = EffectConditionKind.SpeedAtLeast; }
            else { kind = EffectConditionKind.HostConditionBelow; }
            term = new ConditionTerm(kind, floatValue: value, op: op);
            return true;
        }

        if (name.Equals("enemycount", StringComparison.OrdinalIgnoreCase))
        {
            string[] halves = text.Split('@');
            if (halves.Length != 2 ||
                !TryParseComparisonInt(halves[0].Trim(), out ComparisonOp op, out int count) ||
                count < 0 ||
                !float.TryParse(halves[1].Trim(), NumberStyles.Float, CultureInfo.InvariantCulture, out float radius) ||
                !float.IsFinite(radius) || !(radius > 0f))
            {
                reason = $"<DeepConditional> \"enemycount\" is \"{raw}\", expected \"<op> <count> @ <radius>\"";
                return false;
            }
            term = new ConditionTerm(EffectConditionKind.EnemyCountAtLeast, floatValue: radius, intValue: count, op: op);
            return true;
        }

        if (name.Equals("firemode", StringComparison.OrdinalIgnoreCase) ||
            name.Equals("projectile", StringComparison.OrdinalIgnoreCase))
        {
            if (!TryParseComparisonInt(text, out ComparisonOp op, out int value))
            {
                reason = $"<DeepConditional> \"{name}\" is \"{raw}\", expected \"<op> <integer>\" (eq, ne, lt, lte, gt, gte)";
                return false;
            }
            EffectConditionKind kind = name.Equals("firemode", StringComparison.OrdinalIgnoreCase)
                ? EffectConditionKind.FireMode
                : EffectConditionKind.Projectile;
            term = new ConditionTerm(kind, intValue: value, op: op);
            return true;
        }

        if (name.Equals("deep_enemytier", StringComparison.OrdinalIgnoreCase))
        {
            string trimmed = text.Trim();
            if (!trimmed.Equals("common", StringComparison.OrdinalIgnoreCase) &&
                !trimmed.Equals("elite", StringComparison.OrdinalIgnoreCase))
            {
                reason = $"<DeepConditional> \"deep_enemytier\" is \"{raw}\", expected common or elite";
                return false;
            }
            term = new ConditionTerm(EffectConditionKind.DeepEnemyTier, identifier: new Identifier(trimmed.ToLowerInvariant()));
            return true;
        }

        if (name.Equals("hastalent", StringComparison.OrdinalIgnoreCase))
        {
            string[] parts = text.Split('|');
            var ids = new List<Identifier>(parts.Length);
            for (int i = 0; i < parts.Length; i++)
            {
                string id = parts[i].Trim();
                if (id.Length > 0) { ids.Add(new Identifier(id)); }
            }
            if (ids.Count == 0)
            {
                reason = $"<DeepConditional> \"hastalent\" is \"{raw}\", expected one or more identifiers separated by '|'";
                return false;
            }
            term = new ConditionTerm(EffectConditionKind.HasTalent, identifiers: ids.ToArray());
            return true;
        }

        if (name.Equals("hasaffliction", StringComparison.OrdinalIgnoreCase) ||
            name.Equals("hasitemtag", StringComparison.OrdinalIgnoreCase) ||
            name.Equals("hosttag", StringComparison.OrdinalIgnoreCase) ||
            name.Equals("haspermanentstat", StringComparison.OrdinalIgnoreCase))
        {
            if (text.Length == 0)
            {
                reason = $"<DeepConditional> \"{name}\" is empty";
                return false;
            }
            EffectConditionKind kind;
            if (name.Equals("hasaffliction", StringComparison.OrdinalIgnoreCase)) { kind = EffectConditionKind.HasAffliction; }
            else if (name.Equals("hasitemtag", StringComparison.OrdinalIgnoreCase)) { kind = EffectConditionKind.HasItemTag; }
            else if (name.Equals("hosttag", StringComparison.OrdinalIgnoreCase)) { kind = EffectConditionKind.HostTag; }
            else { kind = EffectConditionKind.HasPermanentStat; }
            term = new ConditionTerm(kind, identifier: new Identifier(text));
            return true;
        }

        if (name.StartsWith("hostslot", StringComparison.OrdinalIgnoreCase))
        {
            string suffix = name["hostslot".Length..].Trim();
            if (suffix.Length > 0 && text.Length > 0 &&
                int.TryParse(suffix, NumberStyles.Integer, CultureInfo.InvariantCulture, out int slotIndex) &&
                slotIndex >= 0)
            {
                term = new ConditionTerm(EffectConditionKind.HostSlotItem, intValue: slotIndex, identifier: new Identifier(text));
                return true;
            }
            reason = $"<DeepConditional> \"{name}\" is \"{raw}\", expected \"hostslot<index>\" with a non-empty item identifier";
            return false;
        }

        reason = $"unsupported <DeepConditional> attribute \"{name}\"";
        return false;
    }

    private static bool TryParseBooleanConditional(EffectConditionKind kind, string name, string text,
        out ConditionTerm term, out string reason)
    {
        term = default;
        reason = string.Empty;
        if (!bool.TryParse(text, out bool expected))
        {
            reason = $"<DeepConditional> \"{name}\" is \"{text}\", expected true or false";
            return false;
        }
        term = new ConditionTerm(kind, negated: !expected);
        return true;
    }

    private static bool TryParseComparisonFloat(string text, out ComparisonOp op, out float value)
    {
        value = 0f;
        if (!TryParseComparisonOpAndValue(text, out op, out string valueText)) { return false; }
        return float.TryParse(valueText, NumberStyles.Float, CultureInfo.InvariantCulture, out value) && float.IsFinite(value);
    }

    private static bool TryParseComparisonInt(string text, out ComparisonOp op, out int value)
    {
        value = 0;
        if (!TryParseComparisonOpAndValue(text, out op, out string valueText)) { return false; }
        return int.TryParse(valueText, NumberStyles.Integer, CultureInfo.InvariantCulture, out value);
    }

    private static bool TryParseRadiusExpression(string text, out float radius)
    {
        radius = 0f;
        string valueText = text;
        int sep = FindWhitespace(text);
        if (sep > 0)
        {
            if (!TryParseComparisonOp(text[..sep], out ComparisonOp op) || op != ComparisonOp.Eq) { return false; }
            valueText = text[(sep + 1)..].Trim();
        }
        return float.TryParse(valueText, NumberStyles.Float, CultureInfo.InvariantCulture, out radius) &&
            float.IsFinite(radius) && radius > 0f;
    }

    private static bool TryParseComparisonOpAndValue(string text, out ComparisonOp op, out string valueText)
    {
        op = ComparisonOp.None;
        valueText = string.Empty;
        int sep = FindWhitespace(text);
        if (sep <= 0) { return false; }
        if (!TryParseComparisonOp(text[..sep], out op)) { return false; }
        valueText = text[(sep + 1)..].Trim();
        return valueText.Length > 0;
    }

    private static int FindWhitespace(string text)
    {
        for (int i = 0; i < text.Length; i++)
        {
            if (char.IsWhiteSpace(text[i])) { return i; }
        }
        return -1;
    }

    private static bool TryParseComparisonOp(string token, out ComparisonOp op)
    {
        string trimmed = token.Trim();
        if (trimmed.Equals("eq", StringComparison.OrdinalIgnoreCase)) { op = ComparisonOp.Eq; return true; }
        if (trimmed.Equals("ne", StringComparison.OrdinalIgnoreCase) || trimmed == "!=") { op = ComparisonOp.Ne; return true; }
        if (trimmed.Equals("lt", StringComparison.OrdinalIgnoreCase) || trimmed == "<") { op = ComparisonOp.Lt; return true; }
        if (trimmed.Equals("lte", StringComparison.OrdinalIgnoreCase) || trimmed.Equals("le", StringComparison.OrdinalIgnoreCase) || trimmed == "<=") { op = ComparisonOp.Lte; return true; }
        if (trimmed.Equals("gt", StringComparison.OrdinalIgnoreCase) || trimmed == ">") { op = ComparisonOp.Gt; return true; }
        if (trimmed.Equals("gte", StringComparison.OrdinalIgnoreCase) || trimmed.Equals("ge", StringComparison.OrdinalIgnoreCase) || trimmed == ">=") { op = ComparisonOp.Gte; return true; }
        op = ComparisonOp.None;
        return false;
    }

    private static bool TryParseConditionTerm(string text, out ConditionTerm term, out string reason)
    {
        term = default;
        reason = string.Empty;

        if (text.Equals("crouched", StringComparison.OrdinalIgnoreCase))
        {
            term = new ConditionTerm(EffectConditionKind.Crouched);
            return true;
        }
        if (text.Equals("inside", StringComparison.OrdinalIgnoreCase))
        {
            term = new ConditionTerm(EffectConditionKind.Inside);
            return true;
        }
        if (text.Equals("inwater", StringComparison.OrdinalIgnoreCase))
        {
            term = new ConditionTerm(EffectConditionKind.InWater);
            return true;
        }
        if (text.Equals("team1", StringComparison.OrdinalIgnoreCase))
        {
            term = new ConditionTerm(EffectConditionKind.Team1);
            return true;
        }
        if (TrySplitString(text, "haspermanentstat=", out string permanentStat))
        {
            term = new ConditionTerm(EffectConditionKind.HasPermanentStat, identifier: new Identifier(permanentStat));
            return true;
        }
        if (text.StartsWith("enemycount>=", StringComparison.OrdinalIgnoreCase))
        {
            string body = text["enemycount>=".Length..];
            int at = body.IndexOf('@');
            if (at > 0 &&
                int.TryParse(body.AsSpan(0, at).Trim(), NumberStyles.Integer, CultureInfo.InvariantCulture, out int needed) &&
                needed > 0 &&
                float.TryParse(body.AsSpan(at + 1).Trim(), NumberStyles.Float, CultureInfo.InvariantCulture, out float countRadius) &&
                float.IsFinite(countRadius) && countRadius > 0f)
            {
                term = new ConditionTerm(EffectConditionKind.EnemyCountAtLeast, floatValue: countRadius, intValue: needed);
                return true;
            }
        }
        if (TrySplitFloat(text, "vitalityratio<=", out float ratio))
        {
            term = new ConditionTerm(EffectConditionKind.VitalityRatioAtMost, floatValue: ratio);
            return true;
        }
        if (TrySplitFloat(text, "vitality<=", out float vitality))
        {
            term = new ConditionTerm(EffectConditionKind.VitalityAtMost, floatValue: vitality);
            return true;
        }
        if (TrySplitFloat(text, "speed>=", out float minSpeed))
        {
            term = new ConditionTerm(EffectConditionKind.SpeedAtLeast, floatValue: minSpeed);
            return true;
        }
        if (TrySplitFloat(text, "speed<", out float maxSpeed))
        {
            term = new ConditionTerm(EffectConditionKind.SpeedBelow, floatValue: maxSpeed);
            return true;
        }
        if (TrySplitFloat(text, "hostcondition<", out float maxCondition))
        {
            term = new ConditionTerm(EffectConditionKind.HostConditionBelow, floatValue: maxCondition);
            return true;
        }
        if (TrySplitFloat(text, "enemywithin=", out float enemyRadius) && enemyRadius > 0f)
        {
            term = new ConditionTerm(EffectConditionKind.EnemyWithin, floatValue: enemyRadius);
            return true;
        }
        if (TrySplitFloat(text, "noenemywithin=", out float enemyFreeRadius) && enemyFreeRadius > 0f)
        {
            term = new ConditionTerm(EffectConditionKind.NoEnemyWithin, floatValue: enemyFreeRadius);
            return true;
        }
        if (TrySplitInt(text, "firemode=", out int fireMode))
        {
            term = new ConditionTerm(EffectConditionKind.FireMode, intValue: fireMode);
            return true;
        }
        if (TrySplitInt(text, "projectile=", out int projectile))
        {
            term = new ConditionTerm(EffectConditionKind.Projectile, intValue: projectile);
            return true;
        }
        if (TrySplitString(text, "deep_enemytier=", out string enemyTier))
        {
            string trimmed = enemyTier.Trim();
            if (trimmed.Equals("common", StringComparison.OrdinalIgnoreCase) ||
                trimmed.Equals("elite", StringComparison.OrdinalIgnoreCase))
            {
                term = new ConditionTerm(EffectConditionKind.DeepEnemyTier, identifier: new Identifier(trimmed.ToLowerInvariant()));
                return true;
            }
        }
        if (TrySplitString(text, "hastalent=", out string talentList))
        {
            string[] talentParts = talentList.Split('|');
            var ids = new List<Identifier>(talentParts.Length);
            for (int i = 0; i < talentParts.Length; i++)
            {
                string id = talentParts[i].Trim();
                if (id.Length > 0) { ids.Add(new Identifier(id)); }
            }
            if (ids.Count > 0)
            {
                term = new ConditionTerm(EffectConditionKind.HasTalent, identifiers: ids.ToArray());
                return true;
            }
        }
        if (TrySplitString(text, "hasaffliction=", out string afflictionId))
        {
            term = new ConditionTerm(EffectConditionKind.HasAffliction, identifier: new Identifier(afflictionId));
            return true;
        }
        if (TrySplitString(text, "hasitemtag=", out string itemTag))
        {
            term = new ConditionTerm(EffectConditionKind.HasItemTag, identifier: new Identifier(itemTag));
            return true;
        }
        if (TrySplitString(text, "hosttag=", out string hostTag))
        {
            term = new ConditionTerm(EffectConditionKind.HostTag, identifier: new Identifier(hostTag));
            return true;
        }
        if (text.StartsWith("hostslot", StringComparison.OrdinalIgnoreCase))
        {
            int eq = text.IndexOf('=');
            if (eq > 8 &&
                int.TryParse(text.AsSpan(8, eq - 8), NumberStyles.Integer, CultureInfo.InvariantCulture, out int slotIndex) &&
                slotIndex >= 0)
            {
                string itemId = text[(eq + 1)..].Trim();
                if (itemId.Length > 0)
                {
                    term = new ConditionTerm(EffectConditionKind.HostSlotItem, intValue: slotIndex, identifier: new Identifier(itemId));
                    return true;
                }
            }
        }

        reason = $"unsupported condition term \"{text}\"";
        return false;
    }

    private static bool TrySplitFloat(string text, string prefix, out float value)
    {
        value = 0f;
        if (!text.StartsWith(prefix, StringComparison.OrdinalIgnoreCase)) { return false; }
        return float.TryParse(text.AsSpan(prefix.Length).Trim(), NumberStyles.Float, CultureInfo.InvariantCulture, out value)
            && float.IsFinite(value);
    }

    private static bool TrySplitInt(string text, string prefix, out int value)
    {
        value = 0;
        if (!text.StartsWith(prefix, StringComparison.OrdinalIgnoreCase)) { return false; }
        return int.TryParse(text.AsSpan(prefix.Length).Trim(), NumberStyles.Integer, CultureInfo.InvariantCulture, out value);
    }

    private static bool TrySplitString(string text, string prefix, out string value)
    {
        value = string.Empty;
        if (!text.StartsWith(prefix, StringComparison.OrdinalIgnoreCase)) { return false; }
        value = text[prefix.Length..].Trim();
        return value.Length > 0;
    }

    private static bool TryReadBool(XElement element, string attribute, out bool value, out string reason)
    {
        value = false;
        reason = string.Empty;

        XAttribute? found = element.GetAttribute(attribute);
        if (found is null) { return true; }
        if (bool.TryParse(found.Value.Trim(), out value)) { return true; }

        reason = $"\"{attribute}\" is \"{found.Value}\", expected true or false";
        return false;
    }

    private static bool TryReadFloat(XElement element, string attribute, out float value, out string reason)
    {
        value = 0f;
        reason = string.Empty;

        XAttribute? found = element.GetAttribute(attribute);
        if (found is null)
        {
            reason = $"<{element.Name.LocalName}> is missing \"{attribute}\"";
            return false;
        }
        if (float.TryParse(found.Value.Trim(), NumberStyles.Float, CultureInfo.InvariantCulture, out value) &&
            float.IsFinite(value))
        {
            return true;
        }

        reason = $"\"{attribute}\" is \"{found.Value}\", expected a finite number";
        return false;
    }

    private static string? ReadString(XElement element, string attribute)
    {
        XAttribute? found = element.GetAttribute(attribute);
        string? value = found?.Value.Trim();
        return string.IsNullOrEmpty(value) ? null : value;
    }

    private static string[] ReadList(XElement element, string attribute)
    {
        string? raw = ReadString(element, attribute);
        if (raw is null) { return Array.Empty<string>(); }

        string[] parts = raw.Split(',');
        var list = new List<string>(parts.Length);
        foreach (string part in parts)
        {
            string item = part.Trim();
            if (item.Length > 0) { list.Add(item); }
        }
        return list.ToArray();
    }

    private static Identifier[] ReadIdentifierList(XElement element, string attribute, string defaultValue)
    {
        string raw = ReadString(element, attribute) ?? defaultValue;
        string[] parts = raw.Split(',');
        var list = new List<Identifier>(parts.Length);
        foreach (string part in parts)
        {
            string item = part.Trim();
            if (item.Length > 0) { list.Add(new Identifier(item)); }
        }
        return list.ToArray();
    }

    private static XElement? FindChild(XElement parent, string name)
    {
        foreach (XElement child in parent.Elements())
        {
            if (child.Name.LocalName.Equals(name, StringComparison.OrdinalIgnoreCase)) { return child; }
        }
        return null;
    }

    private static void ReportInvalid(List<(ItemPrefab Prefab, string Reason)> invalid)
    {
        if (invalid.Count == 0)
        {
            _lastInvalidSignature = string.Empty;
            return;
        }

        var entries = new List<string>(invalid.Count);
        foreach ((ItemPrefab prefab, string reason) in invalid)
        {
            entries.Add($"{prefab.Identifier.Value}: {reason}");
        }
        entries.Sort(StringComparer.Ordinal);
        string signature = string.Join(';', entries);
        if (signature == _lastInvalidSignature) { return; }
        _lastInvalidSignature = signature;

        foreach ((ItemPrefab prefab, string reason) in invalid)
        {
            DebugConsole.ThrowError(
                $"{LogPrefix}item \"{prefab.Identifier}\" has an invalid equip effect ({reason}); it is ignored.",
                contentPackage: prefab.ContentPackage);
        }
    }

    private static string Format(float value) => value.ToString("0.###", CultureInfo.InvariantCulture);
}
