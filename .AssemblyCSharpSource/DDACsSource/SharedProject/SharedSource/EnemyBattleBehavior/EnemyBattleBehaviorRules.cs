using System.Globalization;
using System.Xml.Linq;

namespace EnemyBattleBehavior;

internal enum AimLimbKind : byte
{
    Torso = 0,
    Head = 1,
    Thigh = 2,
    Legs = 3,
}

internal sealed class EnemyJobRule
{
    internal readonly float AttackDistanceLimitSqr; // <= 0 means no limit
    internal readonly double CounterAttackBypassSeconds; // <= 0 means disabled
    internal readonly Identifier BypassAffliction;
    internal readonly bool CanReport;
    internal readonly bool ForceOffensive;
    internal readonly float TargetUpdateTimeMultiplier; // <= 0 means vanilla
    internal readonly float SpotEnemiesInterval; // <= 0 means vanilla
    internal readonly bool NoCrouch;
    internal readonly float VisionCosHalfSq; // < 0 means disabled (>= 360 deg), NaN means use default
    internal readonly bool VisionDisabled;
    internal readonly bool RandomWeaponSwitch;
    internal readonly float WeaponSwitchInterval;

    internal EnemyJobRule(
        float attackDistanceLimit,
        double counterAttackBypassSeconds,
        Identifier bypassAffliction,
        bool canReport,
        bool forceOffensive,
        float targetUpdateTimeMultiplier,
        float spotEnemiesInterval,
        bool noCrouch,
        float visionFovDegrees,
        bool randomWeaponSwitch,
        float weaponSwitchInterval)
    {
        AttackDistanceLimitSqr = attackDistanceLimit > 0f ? attackDistanceLimit * attackDistanceLimit : 0f;
        CounterAttackBypassSeconds = counterAttackBypassSeconds;
        BypassAffliction = bypassAffliction;
        CanReport = canReport;
        ForceOffensive = forceOffensive;
        TargetUpdateTimeMultiplier = targetUpdateTimeMultiplier;
        SpotEnemiesInterval = spotEnemiesInterval;
        NoCrouch = noCrouch;
        if (visionFovDegrees >= 360f)
        {
            VisionDisabled = true;
            VisionCosHalfSq = 0f;
        }
        else if (visionFovDegrees > 0f)
        {
            VisionDisabled = false;
            float cosHalf = MathF.Cos(visionFovDegrees * 0.5f * (MathF.PI / 180f));
            VisionCosHalfSq = cosHalf * cosHalf;
        }
        else
        {
            VisionDisabled = false;
            VisionCosHalfSq = float.NaN;
        }
        RandomWeaponSwitch = randomWeaponSwitch;
        WeaponSwitchInterval = weaponSwitchInterval;
    }
}

internal readonly struct OrderAfflictionRule
{
    internal readonly Identifier AfflictionId;
    internal readonly bool IsDismiss;
    internal readonly Identifier OrderIdentifier;
    internal readonly bool ForceOrder;

    internal OrderAfflictionRule(Identifier afflictionId, bool isDismiss, Identifier orderIdentifier, bool forceOrder)
    {
        AfflictionId = afflictionId;
        IsDismiss = isDismiss;
        OrderIdentifier = orderIdentifier;
        ForceOrder = forceOrder;
    }
}

internal readonly struct AimLimbRule
{
    internal readonly Identifier AfflictionId;
    internal readonly AimLimbKind Limb;

    internal AimLimbRule(Identifier afflictionId, AimLimbKind limb)
    {
        AfflictionId = afflictionId;
        Limb = limb;
    }
}

internal readonly struct FleeItemRule
{
    internal readonly float Range;
    internal readonly float RangeSqr;
    internal readonly float ActiveThreshold;

    internal FleeItemRule(float range, float activeThreshold)
    {
        Range = range;
        RangeSqr = range * range;
        ActiveThreshold = activeThreshold;
    }
}

/// <summary>
/// Parses XML attributes for <see cref="EnemyBattleBehaviorPatch"/>:
///   - <c>&lt;Job&gt;</c>: <c>deep_attackdistancelimit</c>, <c>deep_attackdistancelimitbypassaffliction</c>,
///     <c>deep_canreport</c>, <c>deep_forceoffensive</c>, <c>deep_targetupdatetimemultiplier</c>,
///     <c>deep_spotenemiesinterval</c>, <c>deep_nocrouch</c>, <c>deep_visionfov</c>,
///     <c>deep_randomweaponswitch</c>, <c>deep_weaponswitchinterval</c>.
///   - <c>&lt;Affliction&gt;</c>: <c>deep_aiorder</c>, <c>deep_aiforceorder</c>, <c>deep_aimlimb</c>,
///     <c>deep_executeplayers</c>.
///   - <c>&lt;Item&gt;</c>: <c>deep_aifleerange</c>, <c>deep_aifleethreshold</c> (plus fallback for the
///     legacy <c>deep_ai_escape</c> tag).
/// </summary>
internal static class EnemyBattleBehaviorRules
{
    private const string LogPrefix = "[EnemyBattleBehavior] ";

    internal const float DefaultVisionFovDegrees = 180f;
    internal const float DefaultCounterAttackBypassSeconds = 1.0f;
    internal const float DefaultWeaponSwitchInterval = 4f;
    internal const float DefaultFleeRange = 1300f;
    internal const float DefaultFleeThreshold = 90f;

    private static readonly Identifier LegacyEscapeTag = new("deep_ai_escape");
    private static readonly Identifier LegacyAimHeadId = new("deep_aim_head_detect");
    private static readonly Identifier LegacyAimThighId = new("deep_aim_thigh_detect");
    private static readonly Identifier LegacyAimLegsId = new("deep_aim_legs_detect");
    private static readonly Identifier LegacyExecuteId = new("deep_execute_detect");

    internal static readonly float DefaultVisionCosHalfSq =
        MathF.Pow(MathF.Cos(DefaultVisionFovDegrees * 0.5f * (MathF.PI / 180f)), 2f);

    private static readonly FieldInfo? AfflictionConfigElementField =
        AccessTools.Field(typeof(AfflictionPrefab), "configElement");

    private static Dictionary<uint, EnemyJobRule> _jobRules = new();
    private static Dictionary<uint, OrderAfflictionRule> _orderRulesByUid = new();
    private static OrderAfflictionRule[] _orderRules = Array.Empty<OrderAfflictionRule>();
    private static AimLimbRule[] _aimLimbRules = Array.Empty<AimLimbRule>();
    private static Identifier[] _executeAfflictions = Array.Empty<Identifier>();
    private static Dictionary<uint, FleeItemRule> _fleeItems = new();

    private static string _lastSignature = string.Empty;
    private static string _lastErrorSignature = string.Empty;

    internal static bool HasOrderRules => _orderRules.Length > 0;
    internal static bool HasAimLimbRules => _aimLimbRules.Length > 0;
    internal static bool HasExecuteRules => _executeAfflictions.Length > 0;
    internal static bool HasFleeItems => _fleeItems.Count > 0;

    internal static OrderAfflictionRule[] OrderRules => _orderRules;
    internal static AimLimbRule[] AimLimbRules => _aimLimbRules;
    internal static Identifier[] ExecuteAfflictions => _executeAfflictions;

    internal static bool TryGetJobRule(uint jobPrefabUid, out EnemyJobRule rule) =>
        _jobRules.TryGetValue(jobPrefabUid, out rule!);

    internal static bool TryGetOrderRule(uint afflictionUid, out OrderAfflictionRule rule) =>
        _orderRulesByUid.TryGetValue(afflictionUid, out rule);

    internal static bool TryGetFleeItem(uint itemPrefabUid, out FleeItemRule rule) =>
        _fleeItems.TryGetValue(itemPrefabUid, out rule);

    internal static void Warm()
    {
        var jobRules = new Dictionary<uint, EnemyJobRule>();
        var orderRulesByUid = new Dictionary<uint, OrderAfflictionRule>();
        var orderRulesList = new List<OrderAfflictionRule>();
        var aimLimbList = new List<AimLimbRule>();
        var aimLimbSeen = new HashSet<Identifier>();
        var executeList = new List<Identifier>();
        var executeSeen = new HashSet<Identifier>();
        var fleeItems = new Dictionary<uint, FleeItemRule>();
        var errors = new List<string>();

        // 1. Parse <Job> attributes.
        foreach (JobPrefab job in JobPrefab.Prefabs)
        {
            XElement? element = job.Element?.Element;
            if (element is null) { continue; }

            bool hasAnyAttr =
                HasAttribute(element, "deep_attackdistancelimit") ||
                HasAttribute(element, "deep_counterattackbypassseconds") ||
                HasAttribute(element, "deep_attackdistancelimitbypassaffliction") ||
                HasAttribute(element, "deep_canreport") ||
                HasAttribute(element, "deep_forceoffensive") ||
                HasAttribute(element, "deep_targetupdatetimemultiplier") ||
                HasAttribute(element, "deep_spotenemiesinterval") ||
                HasAttribute(element, "deep_nocrouch") ||
                HasAttribute(element, "deep_visionfov") ||
                HasAttribute(element, "deep_randomweaponswitch") ||
                HasAttribute(element, "deep_weaponswitchinterval");

            if (!hasAnyAttr) { continue; }

            if (!TryParseOptionalPositiveFloat(element, "deep_attackdistancelimit", 0f, $"job \"{job.Identifier}\"", errors, out float distLimit) ||
                !TryParseOptionalNonNegativeFloat(element, "deep_counterattackbypassseconds", DefaultCounterAttackBypassSeconds, $"job \"{job.Identifier}\"", errors, out float counterBypass) ||
                !TryParseOptionalBool(element, "deep_canreport", true, $"job \"{job.Identifier}\"", errors, out bool canReport) ||
                !TryParseOptionalBool(element, "deep_forceoffensive", false, $"job \"{job.Identifier}\"", errors, out bool forceOffensive) ||
                !TryParseOptionalPositiveFloat(element, "deep_targetupdatetimemultiplier", 0f, $"job \"{job.Identifier}\"", errors, out float targetMult) ||
                !TryParseOptionalPositiveFloat(element, "deep_spotenemiesinterval", 0f, $"job \"{job.Identifier}\"", errors, out float spotInterval) ||
                !TryParseOptionalBool(element, "deep_nocrouch", false, $"job \"{job.Identifier}\"", errors, out bool noCrouch) ||
                !TryParseOptionalPositiveFloat(element, "deep_visionfov", 0f, $"job \"{job.Identifier}\"", errors, out float visionFov) ||
                !TryParseOptionalBool(element, "deep_randomweaponswitch", true, $"job \"{job.Identifier}\"", errors, out bool randomSwitch) ||
                !TryParseOptionalPositiveFloat(element, "deep_weaponswitchinterval", DefaultWeaponSwitchInterval, $"job \"{job.Identifier}\"", errors, out float switchInterval))
            {
                continue;
            }

            string? bypassRaw = GetAttribute(element, "deep_attackdistancelimitbypassaffliction")?.Trim();
            Identifier bypassId = string.IsNullOrEmpty(bypassRaw) ? Identifier.Empty : new Identifier(bypassRaw);

            jobRules[job.UintIdentifier] = new EnemyJobRule(
                distLimit, counterBypass, bypassId, canReport, forceOffensive,
                targetMult, spotInterval, noCrouch, visionFov,
                randomSwitch, switchInterval);
        }

        // 2. Parse <Affliction> attributes (deep_aiorder, deep_aiforceorder, deep_aimlimb, deep_executeplayers).
        foreach (AfflictionPrefab prefab in AfflictionPrefab.Prefabs)
        {
            XElement? element = (AfflictionConfigElementField?.GetValue(prefab) as ContentXElement)?.Element;
            if (element is null) { continue; }

            string? orderRaw = GetAttribute(element, "deep_aiorder")?.Trim();
            if (!string.IsNullOrEmpty(orderRaw))
            {
                if (TryParseOptionalBool(element, "deep_aiforceorder", false, $"affliction \"{prefab.Identifier}\"", errors, out bool forceOrder))
                {
                    bool isDismiss = string.Equals(orderRaw, "dismiss", StringComparison.OrdinalIgnoreCase);
                    var rule = new OrderAfflictionRule(
                        prefab.Identifier,
                        isDismiss,
                        isDismiss ? Identifier.Empty : new Identifier(orderRaw),
                        forceOrder);
                    orderRulesByUid[prefab.UintIdentifier] = rule;
                    orderRulesList.Add(rule);
                }
            }

            string? aimRaw = GetAttribute(element, "deep_aimlimb")?.Trim();
            if (!string.IsNullOrEmpty(aimRaw))
            {
                if (TryParseAimLimb(aimRaw, out AimLimbKind limb))
                {
                    if (aimLimbSeen.Add(prefab.Identifier))
                    {
                        aimLimbList.Add(new AimLimbRule(prefab.Identifier, limb));
                    }
                }
                else
                {
                    errors.Add($"affliction \"{prefab.Identifier}\" has invalid deep_aimlimb \"{aimRaw}\" (expected head/thigh/legs/torso); ignored.");
                }
            }

            if (HasAttribute(element, "deep_executeplayers") &&
                TryParseOptionalBool(element, "deep_executeplayers", false, $"affliction \"{prefab.Identifier}\"", errors, out bool execute) &&
                execute && executeSeen.Add(prefab.Identifier))
            {
                executeList.Add(prefab.Identifier);
            }
        }

        // Legacy affliction ID fallbacks: only activate if those prefabs actually exist in loaded content,
        // keeping the combat hot path zero-cost when unused.
        TryAddLegacyAim(LegacyAimHeadId, AimLimbKind.Head, aimLimbSeen, aimLimbList);
        TryAddLegacyAim(LegacyAimThighId, AimLimbKind.Thigh, aimLimbSeen, aimLimbList);
        TryAddLegacyAim(LegacyAimLegsId, AimLimbKind.Legs, aimLimbSeen, aimLimbList);
        if (AfflictionPrefab.Prefabs.ContainsKey(LegacyExecuteId) && executeSeen.Add(LegacyExecuteId))
        {
            executeList.Add(LegacyExecuteId);
        }

        // 3. Parse <Item> grenade flee attributes (deep_aifleerange, deep_aifleethreshold) + deep_ai_escape tag fallback.
        foreach (ItemPrefab prefab in ItemPrefab.Prefabs)
        {
            XElement? element = prefab.ConfigElement?.Element;
            bool hasRangeAttr = element is not null && HasAttribute(element, "deep_aifleerange");
            bool hasLegacyTag = prefab.Tags.Contains(LegacyEscapeTag);
            if (!hasRangeAttr && !hasLegacyTag) { continue; }

            float range = DefaultFleeRange;
            float threshold = DefaultFleeThreshold;
            if (element is not null)
            {
                if (hasRangeAttr &&
                    !TryParseOptionalPositiveFloat(element, "deep_aifleerange", DefaultFleeRange, $"item \"{prefab.Identifier}\"", errors, out range))
                {
                    continue;
                }
                if (HasAttribute(element, "deep_aifleethreshold") &&
                    !TryParseOptionalFiniteFloat(element, "deep_aifleethreshold", DefaultFleeThreshold, $"item \"{prefab.Identifier}\"", errors, out threshold))
                {
                    continue;
                }
            }
            fleeItems[prefab.UintIdentifier] = new FleeItemRule(range, threshold);
        }

        _jobRules = jobRules;
        _orderRulesByUid = orderRulesByUid;
        _orderRules = orderRulesList.Count > 0 ? orderRulesList.ToArray() : Array.Empty<OrderAfflictionRule>();
        _aimLimbRules = aimLimbList.Count > 0 ? aimLimbList.ToArray() : Array.Empty<AimLimbRule>();
        _executeAfflictions = executeList.Count > 0 ? executeList.ToArray() : Array.Empty<Identifier>();
        _fleeItems = fleeItems;

        if (errors.Count > 0)
        {
            errors.Sort(StringComparer.Ordinal);
            string errSig = string.Join("\n", errors);
            if (errSig != _lastErrorSignature)
            {
                _lastErrorSignature = errSig;
                for (int i = 0; i < errors.Count; i++)
                {
                    DebugConsole.ThrowError(LogPrefix + errors[i]);
                }
            }
        }
        else
        {
            _lastErrorSignature = string.Empty;
        }

        string sig = $"{jobRules.Count}|{orderRulesList.Count}|{aimLimbList.Count}|{executeList.Count}|{fleeItems.Count}";
        if (sig != _lastSignature)
        {
            _lastSignature = sig;
            DebugConsole.NewMessage(
                $"{LogPrefix}loaded {jobRules.Count} job rule(s), {orderRulesList.Count} order affliction(s), " +
                $"{aimLimbList.Count} aim-limb rule(s), {executeList.Count} execute rule(s), {fleeItems.Count} flee-threat item(s).");
        }
    }

    internal static void Clear()
    {
        _jobRules = new Dictionary<uint, EnemyJobRule>();
        _orderRulesByUid = new Dictionary<uint, OrderAfflictionRule>();
        _orderRules = Array.Empty<OrderAfflictionRule>();
        _aimLimbRules = Array.Empty<AimLimbRule>();
        _executeAfflictions = Array.Empty<Identifier>();
        _fleeItems = new Dictionary<uint, FleeItemRule>();
        _lastSignature = string.Empty;
        _lastErrorSignature = string.Empty;
    }

    private static void TryAddLegacyAim(Identifier id, AimLimbKind limb, HashSet<Identifier> seen, List<AimLimbRule> list)
    {
        if (AfflictionPrefab.Prefabs.ContainsKey(id) && seen.Add(id))
        {
            list.Add(new AimLimbRule(id, limb));
        }
    }

    private static bool TryParseAimLimb(string raw, out AimLimbKind limb)
    {
        switch (raw.ToLowerInvariant())
        {
            case "head":
                limb = AimLimbKind.Head;
                return true;
            case "thigh":
                limb = AimLimbKind.Thigh;
                return true;
            case "legs":
            case "leg":
                limb = AimLimbKind.Legs;
                return true;
            case "torso":
                limb = AimLimbKind.Torso;
                return true;
            default:
                limb = AimLimbKind.Torso;
                return false;
        }
    }

    private static bool TryParseOptionalBool(
        XElement element, string attrName, bool defaultValue, string ownerDesc, List<string> errors, out bool value)
    {
        string? raw = GetAttribute(element, attrName);
        if (raw is null)
        {
            value = defaultValue;
            return true;
        }
        string trimmed = raw.Trim();
        if (string.Equals(trimmed, "true", StringComparison.OrdinalIgnoreCase))
        {
            value = true;
            return true;
        }
        if (string.Equals(trimmed, "false", StringComparison.OrdinalIgnoreCase))
        {
            value = false;
            return true;
        }
        errors.Add($"{ownerDesc} has invalid {attrName} \"{raw}\" (expected true/false); ignored.");
        value = defaultValue;
        return false;
    }

    private static bool TryParseOptionalPositiveFloat(
        XElement element, string attrName, float defaultValue, string ownerDesc, List<string> errors, out float value)
    {
        string? raw = GetAttribute(element, attrName);
        if (raw is null)
        {
            value = defaultValue;
            return true;
        }
        if (float.TryParse(raw.Trim(), NumberStyles.Float, CultureInfo.InvariantCulture, out float parsed) &&
            float.IsFinite(parsed) && parsed > 0f)
        {
            value = parsed;
            return true;
        }
        errors.Add($"{ownerDesc} has invalid {attrName} \"{raw}\" (expected positive finite number); ignored.");
        value = defaultValue;
        return false;
    }

    private static bool TryParseOptionalNonNegativeFloat(
        XElement element, string attrName, float defaultValue, string ownerDesc, List<string> errors, out float value)
    {
        string? raw = GetAttribute(element, attrName);
        if (raw is null)
        {
            value = defaultValue;
            return true;
        }
        if (float.TryParse(raw.Trim(), NumberStyles.Float, CultureInfo.InvariantCulture, out float parsed) &&
            float.IsFinite(parsed) && parsed >= 0f)
        {
            value = parsed;
            return true;
        }
        errors.Add($"{ownerDesc} has invalid {attrName} \"{raw}\" (expected non-negative finite number); ignored.");
        value = defaultValue;
        return false;
    }

    private static bool TryParseOptionalFiniteFloat(
        XElement element, string attrName, float defaultValue, string ownerDesc, List<string> errors, out float value)
    {
        string? raw = GetAttribute(element, attrName);
        if (raw is null)
        {
            value = defaultValue;
            return true;
        }
        if (float.TryParse(raw.Trim(), NumberStyles.Float, CultureInfo.InvariantCulture, out float parsed) &&
            float.IsFinite(parsed))
        {
            value = parsed;
            return true;
        }
        errors.Add($"{ownerDesc} has invalid {attrName} \"{raw}\" (expected finite number); ignored.");
        value = defaultValue;
        return false;
    }

    private static bool HasAttribute(XElement element, string name) => GetAttribute(element, name) is not null;

    private static string? GetAttribute(XElement element, string name)
    {
        foreach (XAttribute attr in element.Attributes())
        {
            if (string.Equals(attr.Name.LocalName, name, StringComparison.OrdinalIgnoreCase))
            {
                return attr.Value;
            }
        }
        return null;
    }
}
