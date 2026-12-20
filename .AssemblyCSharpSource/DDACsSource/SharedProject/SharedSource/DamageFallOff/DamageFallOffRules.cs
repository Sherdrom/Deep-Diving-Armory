using System.Globalization;
using System.Xml.Linq;

namespace DamageFallOff;

/// <summary>
/// Falloff of one ammo item. Distances are display units (1 unit = 1 cm), multipliers are applied
/// on top of each other: distance, then water, then leviathan.
/// </summary>
internal readonly struct DamageFallOffRule
{
    internal readonly float StartDistance;
    internal readonly float EndDistance;
    internal readonly float MinMultiplier;
    internal readonly float InWaterMultiplier;
    internal readonly float LeviathanMultiplier;

    internal DamageFallOffRule(float startDistance, float endDistance, float minMultiplier,
        float inWaterMultiplier, float leviathanMultiplier)
    {
        StartDistance = startDistance;
        EndDistance = endDistance;
        MinMultiplier = minMultiplier;
        InWaterMultiplier = inWaterMultiplier;
        LeviathanMultiplier = leviathanMultiplier;
    }

    /// <summary>Linear ramp from 1 at the start distance to <see cref="MinMultiplier"/> at the end distance.</summary>
    internal float DistanceMultiplier(float distance)
    {
        // Without a start/end pair the item only declares the optional water/leviathan multipliers.
        if (EndDistance <= StartDistance) { return 1f; }
        if (distance <= StartDistance) { return 1f; }
        if (distance >= EndDistance) { return MinMultiplier; }
        float ratio = (distance - StartDistance) / (EndDistance - StartDistance);
        return 1f - ratio * (1f - MinMultiplier);
    }
}

/// <summary>
/// Damage falloff declared on the ammo item element:
/// <code>
/// &lt;Item identifier="deep_12shell_lead" ...&gt;
///   &lt;DeepDamageFallOffAll deep_falloffstartdistance="600" deep_falloffenddistance="1200" deep_mindamagemultiplier="0.05"
///                      deep_inwatermultiplier="0.5" deep_leviathanmultiplier="0.1" /&gt;
/// &lt;/Item&gt;
/// </code>
/// Replaces the talent markers of Lua/Scripts/PeachTechnology/DamageFallOffAll.lua: which round
/// falls off is decided by the round itself, not by a marker written onto the shooter's stats, and
/// the water/leviathan multipliers are optional attributes instead of a hardcoded gun list.
///
/// Every attribute except the distance pair is optional. Distances must be declared as a pair;
/// leaving them out means the item only uses the water/leviathan multipliers. An element without a
/// single usable value is reported and ignored, so a typo never changes damage silently.
/// </summary>
internal static class DamageFallOffRules
{
    private const string LogPrefix = "[DamageFallOff] ";
    private const string ElementName = "DeepDamageFallOffAll";
    private const string StartAttribute = "deep_falloffstartdistance";
    private const string EndAttribute = "deep_falloffenddistance";
    private const string MinAttribute = "deep_mindamagemultiplier";
    private const string InWaterAttribute = "deep_inwatermultiplier";
    private const string LeviathanAttribute = "deep_leviathanmultiplier";

    private const float DefaultMinMultiplier = 0.05f;

    // Lua parity: classifyShotgunAmmo also gave the vanilla shotgun shell the 600-1200 profile
    // (DamageFallOffAll.lua). A vanilla prefab cannot carry our element, so the profile is built
    // in with the same numbers as deep_12shell_lead; an XML declaration always wins.
    private static readonly Identifier BuiltInShotgunShellId = new("shotgunshell");
    private static readonly DamageFallOffRule BuiltInShotgunShellRule =
        new(600f, 1200f, DefaultMinMultiplier, 0.5f, 0.1f);

    // Swap the whole dictionary instead of mutating it: readers always see a complete rule set.
    private static Dictionary<uint, DamageFallOffRule> _rules = new();
    private static string _lastSignature = string.Empty;
    private static string _lastInvalidSignature = string.Empty;

    internal static bool TryGet(uint prefabId, out DamageFallOffRule rule) => _rules.TryGetValue(prefabId, out rule);

    /// <summary>Number of usable rules in the cache (diagnostics for the deepfalloff command).</summary>
    internal static int Count => _rules.Count;

    /// <summary>Whether the prefab exists and carries a usable rule (diagnostics for the deepfalloff command).</summary>
    internal static bool Has(Identifier id) =>
        ItemPrefab.Prefabs.TryGet(id, out ItemPrefab? prefab) && prefab is not null && _rules.ContainsKey(prefab.UintIdentifier);

    /// <summary>
    /// Rebuilds the cache. Called after content load and at every round start: OnContentLoaded fires
    /// per content package, so ammo from packages loaded after ours only exists at round start.
    /// </summary>
    internal static void Warm()
    {
        var rules = new Dictionary<uint, DamageFallOffRule>();
        var labels = new Dictionary<uint, string>();
        var invalid = new List<(ItemPrefab Prefab, string Reason)>();

        foreach (ItemPrefab prefab in ItemPrefab.Prefabs)
        {
            if (prefab is null || prefab.UintIdentifier == 0) { continue; }
            ContentXElement? element = prefab.ConfigElement;
            if (element is null) { continue; }

            XElement? falloff = FindChild(element, ElementName);
            if (falloff is null) { continue; }

            if (TryParse(falloff, out DamageFallOffRule rule, out string reason))
            {
                rules[prefab.UintIdentifier] = rule;
                labels[prefab.UintIdentifier] = Format(prefab.Identifier, rule);
            }
            else
            {
                invalid.Add((prefab, reason));
            }
        }

        if (ItemPrefab.Prefabs.TryGet(BuiltInShotgunShellId, out ItemPrefab? shotgunShell) &&
            shotgunShell is not null &&
            rules.TryAdd(shotgunShell.UintIdentifier, BuiltInShotgunShellRule))
        {
            labels[shotgunShell.UintIdentifier] = Format(shotgunShell.Identifier, BuiltInShotgunShellRule);
        }

        _rules = rules;
        ReportInvalidValues(invalid);
        string signature = FormatSignature(labels);
        if (signature == _lastSignature) { return; }
        _lastSignature = signature;
        DebugConsole.NewMessage(rules.Count > 0
            ? $"{LogPrefix}{rules.Count} ammo item(s) declare damage falloff."
            : $"{LogPrefix}no ammo declares {ElementName}; shots keep vanilla damage at any range.");
    }

    private static XElement? FindChild(XElement parent, string name)
    {
        foreach (XElement child in parent.Elements())
        {
            if (child.Name.LocalName.Equals(name, StringComparison.OrdinalIgnoreCase)) { return child; }
        }
        return null;
    }

    private static bool TryParse(XElement element, out DamageFallOffRule rule, out string reason)
    {
        rule = default;
        reason = string.Empty;

        bool hasStart = TryRead(element, StartAttribute, out float start, out reason);
        if (reason.Length > 0) { return false; }
        bool hasEnd = TryRead(element, EndAttribute, out float end, out reason);
        if (reason.Length > 0) { return false; }
        bool hasMin = TryRead(element, MinAttribute, out float min, out reason);
        if (reason.Length > 0) { return false; }
        bool hasWater = TryRead(element, InWaterAttribute, out float inWater, out reason);
        if (reason.Length > 0) { return false; }
        bool hasLeviathan = TryRead(element, LeviathanAttribute, out float leviathan, out reason);
        if (reason.Length > 0) { return false; }

        if (hasStart != hasEnd)
        {
            reason = $"\"{StartAttribute}\" and \"{EndAttribute}\" must be declared as a pair";
            return false;
        }
        if (hasStart)
        {
            if (start < 0f)
            {
                reason = $"\"{StartAttribute}\" must not be negative";
                return false;
            }
            if (end <= start)
            {
                reason = $"\"{EndAttribute}\" ({Format(end)}) must be greater than \"{StartAttribute}\" ({Format(start)})";
                return false;
            }
        }

        if (!hasStart && !hasWater && !hasLeviathan)
        {
            reason = "no usable attribute (expected a deep_falloffstartdistance/deep_falloffenddistance pair, " +
                $"{InWaterAttribute} or {LeviathanAttribute})";
            return false;
        }

        min = hasMin ? min : DefaultMinMultiplier;
        inWater = hasWater ? inWater : 1f;
        leviathan = hasLeviathan ? leviathan : 1f;
        if (!InUnitRange(min, out reason) || !InUnitRange(inWater, out reason) || !InUnitRange(leviathan, out reason))
        {
            return false;
        }

        rule = new DamageFallOffRule(start, end, min, inWater, leviathan);
        return true;
    }

    /// <summary>Reads an optional float attribute; <paramref name="present"/> reports whether it existed.</summary>
    private static bool TryRead(XElement element, string attribute, out float value, out string reason)
    {
        value = 0f;
        reason = string.Empty;
        XAttribute? found = element.GetAttribute(attribute);
        if (found is null) { return false; }

        string raw = found.Value.Trim();
        if (float.TryParse(raw, NumberStyles.Float, CultureInfo.InvariantCulture, out value) && float.IsFinite(value))
        {
            return true;
        }

        value = 0f;
        reason = $"\"{attribute}\" is \"{found.Value}\", expected a finite number";
        return false;
    }

    private static bool InUnitRange(float value, out string reason)
    {
        reason = string.Empty;
        if (value is >= 0f and <= 1f) { return true; }
        reason = $"multipliers must be within [0,1], got {Format(value)}";
        return false;
    }

    /// <summary>
    /// Warm() runs at every round start, so unusable values are reported only when the set of bad
    /// entries changes instead of spamming the console once per round.
    /// </summary>
    private static void ReportInvalidValues(List<(ItemPrefab Prefab, string Reason)> invalid)
    {
        var entries = new List<string>(invalid.Count);
        foreach ((ItemPrefab prefab, string reason) in invalid)
        {
            entries.Add($"{prefab.Identifier.Value}: {reason}");
        }
        entries.Sort(StringComparer.OrdinalIgnoreCase);
        string signature = string.Join("; ", entries);
        if (signature == _lastInvalidSignature) { return; }
        _lastInvalidSignature = signature;

        foreach ((ItemPrefab prefab, string reason) in invalid)
        {
            // Fail safe: an unusable element must not change damage by accident.
            DebugConsole.ThrowError(
                $"{LogPrefix}item \"{prefab.Identifier}\" has an invalid {ElementName} element ({reason}); it is ignored.",
                contentPackage: prefab.ContentPackage);
        }
    }

    private static string Format(Identifier item, DamageFallOffRule rule)
    {
        var builder = new System.Text.StringBuilder(item.Value).Append('(');
        if (rule.EndDistance > rule.StartDistance)
        {
            builder.Append(Format(rule.StartDistance)).Append('-').Append(Format(rule.EndDistance))
                .Append(", min ").Append(Format(rule.MinMultiplier));
        }
        else
        {
            builder.Append("no distance falloff");
        }
        if (rule.InWaterMultiplier < 1f) { builder.Append(", water ").Append(Format(rule.InWaterMultiplier)); }
        if (rule.LeviathanMultiplier < 1f) { builder.Append(", leviathan ").Append(Format(rule.LeviathanMultiplier)); }
        return builder.Append(')').ToString();
    }

    private static string Format(float value) => value.ToString("0.###", CultureInfo.InvariantCulture);

    private static string FormatSignature(Dictionary<uint, string> labels)
    {
        var entries = new List<string>(labels.Count);
        foreach (ItemPrefab prefab in ItemPrefab.Prefabs)
        {
            if (prefab is null || !labels.TryGetValue(prefab.UintIdentifier, out string? label)) { continue; }
            entries.Add(label);
        }
        entries.Sort(StringComparer.OrdinalIgnoreCase);
        return string.Join(", ", entries);
    }
}
