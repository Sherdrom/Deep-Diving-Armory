using System.Globalization;
using System.Xml.Linq;

namespace TalentsEnemy;

internal enum EnemyTier : byte
{
    None = 0,
    Common = 1,
    Elite = 2
}

internal readonly struct DownedResistanceRule
{
    internal readonly Identifier[] Afflictions;
    internal readonly float Delta;

    internal DownedResistanceRule(Identifier[] afflictions, float delta)
    {
        Afflictions = afflictions;
        Delta = delta;
    }

    internal bool Matches(Identifier id, Identifier type)
    {
        for (int i = 0; i < Afflictions.Length; i++)
        {
            Identifier target = Afflictions[i];
            if (id == target || type == target) { return true; }
        }
        return false;
    }
}

internal readonly struct NearbyTier
{
    internal readonly int MinCount;
    internal readonly float Delta;

    internal NearbyTier(int minCount, float delta)
    {
        MinCount = minCount;
        Delta = delta;
    }
}

internal readonly struct NearbyAfflictionCurve
{
    internal readonly Identifier AfflictionId;
    internal readonly bool MatchType;
    internal readonly NearbyTier[] Tiers; // Sorted ascending by MinCount.

    internal NearbyAfflictionCurve(Identifier afflictionId, bool matchType, NearbyTier[] tiers)
    {
        AfflictionId = afflictionId;
        MatchType = matchType;
        Tiers = tiers;
    }

    internal bool Matches(Identifier id, Identifier type)
        => id == AfflictionId || (MatchType && type == AfflictionId);

    internal float Evaluate(int nearbyCount)
    {
        float delta = 0f;
        for (int i = Tiers.Length - 1; i >= 0; i--)
        {
            if (nearbyCount >= Tiers[i].MinCount)
            {
                delta = Tiers[i].Delta;
                break;
            }
        }
        return delta;
    }
}

internal readonly struct StatModifier
{
    internal readonly StatTypes StatType;
    internal readonly float Value;

    internal StatModifier(StatTypes statType, float value)
    {
        StatType = statType;
        Value = value;
    }
}

internal readonly struct AbilityResistanceModifier
{
    internal readonly Identifier ResistanceId;
    internal readonly float Multiplier;

    internal AbilityResistanceModifier(Identifier resistanceId, float multiplier)
    {
        ResistanceId = resistanceId;
        Multiplier = multiplier;
    }

    internal bool Matches(Identifier id, Identifier type)
        => id == ResistanceId || type == ResistanceId;
}

internal sealed class EnemyJobProfile
{
    internal readonly EnemyTier Tier;
    internal readonly StatModifier[] StatModifiers;
    internal readonly AbilityResistanceModifier[] AbilityResistances;
    internal readonly float MonsterAttackBonus;
    internal readonly bool SuppressStun;
    internal readonly float UpperLimbGunshotMultiplier;
    internal readonly float LowerLimbGunshotMultiplier;
    internal readonly bool IgnoreNoFriendlyFire;
    internal readonly DownedResistanceRule[] DownedResistances;
    internal readonly float NearbyRangeSq;
    internal readonly double NearbyCacheInterval;
    internal readonly int NearbyMaxCount;
    internal readonly NearbyAfflictionCurve[] NearbyCurves;

    internal readonly bool HasDownedResistances;
    internal readonly bool HasNearbyCurves;
    internal readonly bool HasLimbOrStunRule;

    internal EnemyJobProfile(
        EnemyTier tier,
        StatModifier[] statModifiers,
        AbilityResistanceModifier[] abilityResistances,
        float monsterAttackBonus,
        bool suppressStun,
        float upperLimbGunshotMultiplier,
        float lowerLimbGunshotMultiplier,
        bool ignoreNoFriendlyFire,
        DownedResistanceRule[] downedResistances,
        float nearbyRange,
        double nearbyCacheInterval,
        int nearbyMaxCount,
        NearbyAfflictionCurve[] nearbyCurves)
    {
        Tier = tier;
        StatModifiers = statModifiers;
        AbilityResistances = abilityResistances;
        MonsterAttackBonus = monsterAttackBonus;
        SuppressStun = suppressStun;
        UpperLimbGunshotMultiplier = upperLimbGunshotMultiplier;
        LowerLimbGunshotMultiplier = lowerLimbGunshotMultiplier;
        IgnoreNoFriendlyFire = ignoreNoFriendlyFire;
        DownedResistances = downedResistances;
        NearbyRangeSq = nearbyRange > 0f ? nearbyRange * nearbyRange : 0f;
        NearbyCacheInterval = nearbyCacheInterval;
        NearbyMaxCount = nearbyMaxCount;
        NearbyCurves = nearbyCurves;

        HasDownedResistances = downedResistances.Length > 0;
        HasNearbyCurves = nearbyCurves.Length > 0 && NearbyRangeSq > 0f && nearbyMaxCount > 0;
        HasLimbOrStunRule = suppressStun || upperLimbGunshotMultiplier < 1f || lowerLimbGunshotMultiplier < 1f;
    }

    internal float GetStatDelta(StatTypes statType)
    {
        float delta = 0f;
        for (int i = 0; i < StatModifiers.Length; i++)
        {
            if (StatModifiers[i].StatType == statType)
            {
                delta += StatModifiers[i].Value;
            }
        }
        return delta;
    }

    internal float ApplyAbilityResistances(Identifier id, Identifier type, float current)
    {
        for (int i = 0; i < AbilityResistances.Length; i++)
        {
            if (!AbilityResistances[i].Matches(id, type)) { continue; }
            float mult = AbilityResistances[i].Multiplier;
            if (mult == 0f) { return 0f; }
            current *= mult;
        }
        return current;
    }

    internal float GetDownedResistanceDelta(Identifier id, Identifier type)
    {
        float delta = 0f;
        for (int i = 0; i < DownedResistances.Length; i++)
        {
            if (DownedResistances[i].Matches(id, type))
            {
                delta += DownedResistances[i].Delta;
            }
        }
        return delta;
    }

    internal bool MatchesAnyNearbyCurve(Identifier id, Identifier type)
    {
        for (int i = 0; i < NearbyCurves.Length; i++)
        {
            if (NearbyCurves[i].Matches(id, type)) { return true; }
        }
        return false;
    }

    internal float GetNearbyResistanceDelta(Identifier id, Identifier type, int nearbyCount)
    {
        float delta = 0f;
        for (int i = 0; i < NearbyCurves.Length; i++)
        {
            if (NearbyCurves[i].Matches(id, type))
            {
                delta += NearbyCurves[i].Evaluate(nearbyCount);
            }
        }
        return delta;
    }
}

/// <summary>
/// Parses enemy job stat/resistance/immunity profiles from <c>&lt;Job&gt;</c> elements in XML:
/// <list type="bullet">
///   <item><c>deep_enemytier</c>: <c>common</c> | <c>elite</c> (marks deep enemy jobs for tiers, radar, recycler, contracts, and <c>DeepEquipEffects</c>).</item>
///   <item><c>&lt;DeepAbilityModify&gt;</c>: contains <c>&lt;DeepCharacterAbilityModifyStat stattype="..." value="..." /&gt;</c> (additive on <c>CharacterHealth.GetStatValue</c>) and <c>&lt;DeepCharacterAbilityModifyResistance resistanceid="..." multiplier="..." /&gt;</c> (multiplicative on <c>Character.GetAbilityResistance</c>; <c>0</c> = immune).</item>
///   <item><c>deep_monsterattackbonus</c>: finite float added to <c>StatTypes.TeamAttackMultiplier</c> when attacking same-team non-human non-pet monsters.</item>
///   <item><c>deep_suppressstun</c>: bool; when <c>true</c>, clears stun afflictions on non-friendly victims.</item>
///   <item><c>deep_upperlimb_gunshot_mult</c> / <c>deep_lowerlimb_gunshot_mult</c>: positive finite multipliers applied to <c>gunshotwound</c>.</item>
///   <item><c>deep_ignorenofriendlyfire</c>: bool; when <c>true</c>, ignores <c>deep_friendlydamagemultiplier</c> weapon chips.</item>
///   <item><c>&lt;DeepDownedResistance deep_afflictions="..." deep_delta="..." /&gt;</c>: resistance delta while vitality &lt;= 0.</item>
///   <item><c>&lt;DeepNearbyResistance deep_range="2000" deep_cacheinterval="0.9"&gt;&lt;DeepAffliction deep_id="damage" deep_matchtype="true" deep_tiers="2:0.2, 3:0.4, 4:0.6, 5:0.7" /&gt;&lt;/DeepNearbyResistance&gt;</c>: dynamic nearby-enemy resistance curves.</item>
/// </list>
/// </summary>
internal static class EnemyJobProfileRules
{
    private const string LogPrefix = "[EnemyTalents] ";
    private const float DefaultNearbyRange = 2000f;
    private const double DefaultNearbyCacheInterval = 0.9;

    private static Dictionary<uint, EnemyJobProfile> _profiles = new();
    private static Identifier[] _enemyJobIds = Array.Empty<Identifier>();
    private static bool[] _activeStatTypes = Array.Empty<bool>();

    private static bool _hasAnyStatModifiers;
    private static bool _hasAnyMonsterBonus;
    private static bool _hasAnyAbilityResistances;
    private static bool _hasAnyResistanceRules;
    private static bool _hasAnyLimbOrStunRule;

    private static string _lastSignature = string.Empty;
    private static string _lastErrorSignature = string.Empty;

    internal static Identifier[] EnemyJobIdentifiers => _enemyJobIds;
    internal static bool HasAnyStatModifiers => _hasAnyStatModifiers;
    internal static bool HasAnyMonsterBonus => _hasAnyMonsterBonus;
    internal static bool HasAnyAbilityResistances => _hasAnyAbilityResistances;
    internal static bool HasAnyResistanceRules => _hasAnyResistanceRules;
    internal static bool HasAnyLimbOrStunRule => _hasAnyLimbOrStunRule;

    internal static bool HasStatType(StatTypes statType)
    {
        int index = (int)statType;
        bool[] mask = _activeStatTypes;
        return (uint)index < (uint)mask.Length && mask[index];
    }

    internal static bool TryGetProfile(Character? character, out EnemyJobProfile profile)
    {
        if (character is null || character.Removed || character.Info?.Job?.Prefab is not { } jobPrefab)
        {
            profile = null!;
            return false;
        }
        return _profiles.TryGetValue(jobPrefab.UintIdentifier, out profile!);
    }

    internal static void Warm()
    {
        var profiles = new Dictionary<uint, EnemyJobProfile>();
        var enemyJobIds = new List<Identifier>();
        var activeStatTypeIds = new List<int>();
        int maxStatTypeIndex = -1;
        var errors = new List<(string Message, ContentPackage? Package)>();
        var labels = new List<string>();

        bool hasStatMods = false;
        bool hasMonster = false;
        bool hasAbilityRes = false;
        bool hasResistance = false;
        bool hasLimbOrStun = false;

        foreach (JobPrefab job in JobPrefab.Prefabs)
        {
            XElement? element = job?.Element?.Element;
            if (element is null || job!.UintIdentifier == 0) { continue; }

            bool hasChildRule = false;
            foreach (XElement child in element.Elements())
            {
                string name = child.Name.LocalName;
                if (string.Equals(name, "DeepAbilityModify", StringComparison.OrdinalIgnoreCase) ||
                    string.Equals(name, "DeepDownedResistance", StringComparison.OrdinalIgnoreCase) ||
                    string.Equals(name, "DeepNearbyResistance", StringComparison.OrdinalIgnoreCase))
                {
                    hasChildRule = true;
                    break;
                }
            }

            bool hasAnyAttr =
                HasAttribute(element, "deep_enemytier") ||
                HasAttribute(element, "deep_monsterattackbonus") ||
                HasAttribute(element, "deep_suppressstun") ||
                HasAttribute(element, "deep_upperlimb_gunshot_mult") ||
                HasAttribute(element, "deep_lowerlimb_gunshot_mult") ||
                HasAttribute(element, "deep_ignorenofriendlyfire");

            if (!hasAnyAttr && !hasChildRule) { continue; }

            string owner = $"job \"{job.Identifier}\"";
            ContentPackage? pkg = job.ContentPackage;

            EnemyTier tier = EnemyTier.None;
            string? tierRaw = GetAttribute(element, "deep_enemytier");
            if (tierRaw is not null)
            {
                string trimmed = tierRaw.Trim();
                if (string.Equals(trimmed, "common", StringComparison.OrdinalIgnoreCase))
                {
                    tier = EnemyTier.Common;
                }
                else if (string.Equals(trimmed, "elite", StringComparison.OrdinalIgnoreCase))
                {
                    tier = EnemyTier.Elite;
                }
                else if (trimmed.Length > 0 && !string.Equals(trimmed, "none", StringComparison.OrdinalIgnoreCase))
                {
                    errors.Add(($"{owner} has invalid deep_enemytier \"{tierRaw}\" (expected common/elite/none); ignored.", pkg));
                }
            }

            if (!TryParseOptionalFiniteFloat(element, "deep_monsterattackbonus", 0f, owner, pkg, errors, out float monsterAttackBonus))
            {
                monsterAttackBonus = 0f;
            }
            if (!TryParseOptionalBool(element, "deep_suppressstun", false, owner, pkg, errors, out bool suppressStun))
            {
                suppressStun = false;
            }
            if (!TryParseOptionalPositiveFloat(element, "deep_upperlimb_gunshot_mult", 1f, owner, pkg, errors, out float upperMult))
            {
                upperMult = 1f;
            }
            if (!TryParseOptionalPositiveFloat(element, "deep_lowerlimb_gunshot_mult", 1f, owner, pkg, errors, out float lowerMult))
            {
                lowerMult = 1f;
            }
            if (!TryParseOptionalBool(element, "deep_ignorenofriendlyfire", false, owner, pkg, errors, out bool ignoreNff))
            {
                ignoreNff = false;
            }

            var statModList = new List<StatModifier>();
            var abilityResList = new List<AbilityResistanceModifier>();
            var downedList = new List<DownedResistanceRule>();
            float nearbyRange = DefaultNearbyRange;
            double nearbyCacheInterval = DefaultNearbyCacheInterval;
            int nearbyMaxCount = 0;
            var nearbyGrouped = new Dictionary<(Identifier Id, bool MatchType), List<NearbyTier>>();

            foreach (XElement child in element.Elements())
            {
                string childName = child.Name.LocalName;
                if (string.Equals(childName, "DeepAbilityModify", StringComparison.OrdinalIgnoreCase))
                {
                    foreach (XElement entry in child.Elements())
                    {
                        string entryName = entry.Name.LocalName;
                        if (string.Equals(entryName, "DeepCharacterAbilityModifyStat", StringComparison.OrdinalIgnoreCase))
                        {
                            string entryOwner = $"{owner} <DeepCharacterAbilityModifyStat>";
                            string? statRaw = GetAttribute(entry, "stattype")?.Trim();
                            if (string.IsNullOrEmpty(statRaw) || !Enum.TryParse(statRaw, ignoreCase: true, out StatTypes statType))
                            {
                                errors.Add(($"{entryOwner} has invalid stattype \"{statRaw}\"; ignored.", pkg));
                                continue;
                            }
                            if (!TryParseRequiredFiniteFloat(entry, "value", entryOwner, pkg, errors, out float value))
                            {
                                continue;
                            }
                            if (value == 0f) { continue; }
                            statModList.Add(new StatModifier(statType, value));
                            int statIdx = (int)statType;
                            if (statIdx >= 0)
                            {
                                activeStatTypeIds.Add(statIdx);
                                if (statIdx > maxStatTypeIndex) { maxStatTypeIndex = statIdx; }
                            }
                        }
                        else if (string.Equals(entryName, "DeepCharacterAbilityModifyResistance", StringComparison.OrdinalIgnoreCase))
                        {
                            string entryOwner = $"{owner} <DeepCharacterAbilityModifyResistance>";
                            string? resRaw = GetAttribute(entry, "resistanceid")?.Trim();
                            if (string.IsNullOrEmpty(resRaw))
                            {
                                errors.Add(($"{entryOwner} is missing resistanceid; ignored.", pkg));
                                continue;
                            }
                            if (!TryParseRequiredFiniteFloat(entry, "multiplier", entryOwner, pkg, errors, out float multiplier))
                            {
                                continue;
                            }
                            if (multiplier == 1f) { continue; }
                            abilityResList.Add(new AbilityResistanceModifier(resRaw.ToIdentifier(), multiplier));
                        }
                    }
                }
                else if (string.Equals(childName, "DeepDownedResistance", StringComparison.OrdinalIgnoreCase))
                {
                    Identifier[] affs = ParseIdentifierList(GetAttribute(child, "afflictions"));
                    if (affs.Length == 0)
                    {
                        errors.Add(($"{owner} has <DeepDownedResistance> with empty afflictions; ignored.", pkg));
                        continue;
                    }
                    if (!TryParseRequiredFiniteFloat(child, "delta", $"{owner} <DeepDownedResistance>", pkg, errors, out float delta))
                    {
                        continue;
                    }
                    downedList.Add(new DownedResistanceRule(affs, delta));
                }
                else if (string.Equals(childName, "DeepNearbyResistance", StringComparison.OrdinalIgnoreCase))
                {
                    string nearbyOwner = $"{owner} <DeepNearbyResistance>";
                    if (!TryParseOptionalPositiveFloat(child, "range", DefaultNearbyRange, nearbyOwner, pkg, errors, out float parsedRange))
                    {
                        continue;
                    }
                    if (!TryParseOptionalPositiveFloat(child, "cacheinterval", (float)DefaultNearbyCacheInterval, nearbyOwner, pkg, errors, out float parsedCache))
                    {
                        continue;
                    }
                    nearbyRange = parsedRange;
                    nearbyCacheInterval = parsedCache;

                    foreach (XElement curveEl in child.Elements())
                    {
                        if (!string.Equals(curveEl.Name.LocalName, "DeepAffliction", StringComparison.OrdinalIgnoreCase)) { continue; }
                        string curveOwner = $"{nearbyOwner} <DeepAffliction>";

                        string? affRaw = GetAttribute(curveEl, "id")?.Trim();
                        if (string.IsNullOrEmpty(affRaw))
                        {
                            errors.Add(($"{curveOwner} is missing id; ignored.", pkg));
                            continue;
                        }

                        if (!TryParseOptionalBool(curveEl, "matchtype", false, curveOwner, pkg, errors, out bool matchType))
                        {
                            matchType = false;
                        }

                        string? tiersRaw = GetAttribute(curveEl, "tiers");
                        if (string.IsNullOrWhiteSpace(tiersRaw))
                        {
                            errors.Add(($"{curveOwner} ({affRaw}) is missing tiers (expected e.g. \"2:0.2, 3:0.4\"); ignored.", pkg));
                            continue;
                        }

                        var key = (affRaw.ToIdentifier(), matchType);
                        string[] pairs = tiersRaw.Split(',');
                        for (int i = 0; i < pairs.Length; i++)
                        {
                            string pair = pairs[i].Trim();
                            if (pair.Length == 0) { continue; }
                            int colon = pair.IndexOf(':');
                            if (colon <= 0 || colon >= pair.Length - 1)
                            {
                                errors.Add(($"{curveOwner} ({affRaw}) has invalid tiers entry \"{pair}\" (expected \"count:delta\"); ignored.", pkg));
                                continue;
                            }
                            string countPart = pair.Substring(0, colon).Trim();
                            string deltaPart = pair.Substring(colon + 1).Trim();
                            if (!int.TryParse(countPart, NumberStyles.Integer, CultureInfo.InvariantCulture, out int minCount) || minCount <= 0)
                            {
                                errors.Add(($"{curveOwner} ({affRaw}) has invalid count \"{countPart}\" in tiers \"{pair}\" (expected positive integer); ignored.", pkg));
                                continue;
                            }
                            if (!float.TryParse(deltaPart, NumberStyles.Float, CultureInfo.InvariantCulture, out float delta) || !float.IsFinite(delta))
                            {
                                errors.Add(($"{curveOwner} ({affRaw}) has invalid delta \"{deltaPart}\" in tiers \"{pair}\" (expected finite number); ignored.", pkg));
                                continue;
                            }

                            if (!nearbyGrouped.TryGetValue(key, out List<NearbyTier>? tierList))
                            {
                                tierList = new List<NearbyTier>();
                                nearbyGrouped[key] = tierList;
                            }
                            tierList.Add(new NearbyTier(minCount, delta));
                            if (minCount > nearbyMaxCount) { nearbyMaxCount = minCount; }
                        }
                    }
                }
            }

            var curveList = new List<NearbyAfflictionCurve>(nearbyGrouped.Count);
            foreach (KeyValuePair<(Identifier Id, bool MatchType), List<NearbyTier>> kvp in nearbyGrouped)
            {
                kvp.Value.Sort((a, b) => a.MinCount.CompareTo(b.MinCount));
                curveList.Add(new NearbyAfflictionCurve(kvp.Key.Id, kvp.Key.MatchType, kvp.Value.ToArray()));
            }

            var profile = new EnemyJobProfile(
                tier,
                statModList.Count > 0 ? statModList.ToArray() : Array.Empty<StatModifier>(),
                abilityResList.Count > 0 ? abilityResList.ToArray() : Array.Empty<AbilityResistanceModifier>(),
                monsterAttackBonus,
                suppressStun,
                upperMult,
                lowerMult,
                ignoreNff,
                downedList.Count > 0 ? downedList.ToArray() : Array.Empty<DownedResistanceRule>(),
                nearbyRange,
                nearbyCacheInterval,
                nearbyMaxCount,
                curveList.Count > 0 ? curveList.ToArray() : Array.Empty<NearbyAfflictionCurve>());

            profiles[job.UintIdentifier] = profile;

            if (tier != EnemyTier.None)
            {
                enemyJobIds.Add(job.Identifier);
            }
            if (statModList.Count > 0) { hasStatMods = true; }
            if (monsterAttackBonus != 0f) { hasMonster = true; }
            if (abilityResList.Count > 0) { hasAbilityRes = true; }
            if (profile.HasDownedResistances || profile.HasNearbyCurves) { hasResistance = true; }
            if (profile.HasLimbOrStunRule) { hasLimbOrStun = true; }

            labels.Add($"{job.Identifier}({tier})");
        }

        bool[] activeStatTypes = maxStatTypeIndex >= 0 ? new bool[maxStatTypeIndex + 1] : Array.Empty<bool>();
        for (int i = 0; i < activeStatTypeIds.Count; i++)
        {
            activeStatTypes[activeStatTypeIds[i]] = true;
        }

        _profiles = profiles;
        _enemyJobIds = enemyJobIds.Count > 0 ? enemyJobIds.ToArray() : Array.Empty<Identifier>();
        _activeStatTypes = activeStatTypes;
        _hasAnyStatModifiers = hasStatMods;
        _hasAnyMonsterBonus = hasMonster;
        _hasAnyAbilityResistances = hasAbilityRes;
        _hasAnyResistanceRules = hasResistance;
        _hasAnyLimbOrStunRule = hasLimbOrStun;

        ReportErrors(errors);

        labels.Sort(StringComparer.OrdinalIgnoreCase);
        string sig = string.Join(", ", labels);
        if (sig != _lastSignature)
        {
            _lastSignature = sig;
            DebugConsole.NewMessage(profiles.Count > 0
                ? $"{LogPrefix}loaded {profiles.Count} job profile(s) ({enemyJobIds.Count} tiered enemy job(s)): {sig}."
                : $"{LogPrefix}no <Job> defines deep enemy profile attributes.");
        }
    }

    internal static void Clear()
    {
        _profiles = new Dictionary<uint, EnemyJobProfile>();
        _enemyJobIds = Array.Empty<Identifier>();
        _activeStatTypes = Array.Empty<bool>();
        _hasAnyStatModifiers = false;
        _hasAnyMonsterBonus = false;
        _hasAnyAbilityResistances = false;
        _hasAnyResistanceRules = false;
        _hasAnyLimbOrStunRule = false;
        _lastSignature = string.Empty;
        _lastErrorSignature = string.Empty;
    }

    private static void ReportErrors(List<(string Message, ContentPackage? Package)> errors)
    {
        if (errors.Count == 0)
        {
            _lastErrorSignature = string.Empty;
            return;
        }
        errors.Sort((a, b) => string.CompareOrdinal(a.Message, b.Message));
        var sb = new System.Text.StringBuilder();
        for (int i = 0; i < errors.Count; i++)
        {
            if (i > 0) { sb.Append('\n'); }
            sb.Append(errors[i].Message);
        }
        string sig = sb.ToString();
        if (sig == _lastErrorSignature) { return; }
        _lastErrorSignature = sig;
        for (int i = 0; i < errors.Count; i++)
        {
            DebugConsole.ThrowError(LogPrefix + errors[i].Message, contentPackage: errors[i].Package);
        }
    }

    private static Identifier[] ParseIdentifierList(string? raw)
    {
        if (string.IsNullOrWhiteSpace(raw)) { return Array.Empty<Identifier>(); }
        string[] parts = raw.Split(',');
        var list = new List<Identifier>(parts.Length);
        var seen = new HashSet<Identifier>();
        for (int i = 0; i < parts.Length; i++)
        {
            string trimmed = parts[i].Trim();
            if (trimmed.Length == 0) { continue; }
            Identifier id = trimmed.ToIdentifier();
            if (seen.Add(id))
            {
                list.Add(id);
            }
        }
        return list.Count > 0 ? list.ToArray() : Array.Empty<Identifier>();
    }

    private static bool TryParseOptionalBool(
        XElement element, string attrName, bool defaultValue, string ownerDesc, ContentPackage? pkg,
        List<(string Message, ContentPackage? Package)> errors, out bool value)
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
        errors.Add(($"{ownerDesc} has invalid {attrName} \"{raw}\" (expected true/false); ignored.", pkg));
        value = defaultValue;
        return false;
    }

    private static bool TryParseOptionalPositiveFloat(
        XElement element, string attrName, float defaultValue, string ownerDesc, ContentPackage? pkg,
        List<(string Message, ContentPackage? Package)> errors, out float value)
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
        errors.Add(($"{ownerDesc} has invalid {attrName} \"{raw}\" (expected positive finite number); ignored.", pkg));
        value = defaultValue;
        return false;
    }

    private static bool TryParseOptionalFiniteFloat(
        XElement element, string attrName, float defaultValue, string ownerDesc, ContentPackage? pkg,
        List<(string Message, ContentPackage? Package)> errors, out float value)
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
        errors.Add(($"{ownerDesc} has invalid {attrName} \"{raw}\" (expected finite number); ignored.", pkg));
        value = defaultValue;
        return false;
    }

    private static bool TryParseRequiredFiniteFloat(
        XElement element, string attrName, string ownerDesc, ContentPackage? pkg,
        List<(string Message, ContentPackage? Package)> errors, out float value)
    {
        string? raw = GetAttribute(element, attrName);
        if (raw is not null &&
            float.TryParse(raw.Trim(), NumberStyles.Float, CultureInfo.InvariantCulture, out float parsed) &&
            float.IsFinite(parsed))
        {
            value = parsed;
            return true;
        }
        errors.Add(($"{ownerDesc} has invalid {attrName} \"{raw}\" (expected finite number); ignored.", pkg));
        value = 0f;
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
