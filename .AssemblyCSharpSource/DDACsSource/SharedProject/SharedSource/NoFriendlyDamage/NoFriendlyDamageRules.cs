using System.Globalization;
using System.Xml.Linq;

namespace NoFriendlyDamage;

/// <summary>
/// Friendly-fire multiplier declared by the item that carries it:
/// <code>
/// &lt;Item identifier="chip_friendly_fire" ... deep_friendlydamagemultiplier="0"&gt;
/// </code>
/// Replaces the hardcoded table of Lua/Scripts/PeachTechnology/NoFriendlyDamage.lua (the
/// <c>friendly_fire</c> talent marker plus three <c>deep_noff_reduce*</c> afflictions that no XML
/// defines). Only a weapon that holds such an item is affected, and only gunshots.
/// </summary>
internal static class NoFriendlyDamageRules
{
    private const string LogPrefix = "[NoFriendlyDamage] ";
    private const string MultiplierAttribute = "deep_friendlydamagemultiplier";

    /// <summary>Enemy talent debuff that suppressed accessory effects in the Lua configuration.</summary>
    internal static readonly Identifier EnemyResistanceId = new("deep_enemy_affliction_resistance");

    // Swap the whole table instead of mutating it: readers always see a complete rule set.
    private static Dictionary<uint, float> _multipliers = new();
    private static string _lastSignature = string.Empty;
    private static string _lastInvalidSignature = string.Empty;

    internal static bool TryGet(uint prefabId, out float multiplier)
        => _multipliers.TryGetValue(prefabId, out multiplier);

    /// <summary>
    /// Lowest multiplier among the qualifying items in the gun's own inventory. Nothing is cached per
    /// gun: taking the item out has to count on the very next hit.
    /// </summary>
    internal static bool TryGetMultiplier(Item gun, out float multiplier)
    {
        multiplier = 1f;
        bool found = false;

        IEnumerable<Item> contained = gun.OwnInventory is { } inventory ? inventory.AllItems : gun.ContainedItems;
        foreach (Item item in contained)
        {
            if (item is null || item.Removed) { continue; }
            if (!TryGet(item.Prefab.UintIdentifier, out float value)) { continue; }
            if (!found || value < multiplier)
            {
                multiplier = value;
                found = true;
            }
        }
        return found;
    }

    /// <summary>Enemy talents switch accessory effects off; the Lua gated the marker the same way.</summary>
    internal static bool IsBlocked(Character attacker)
    {
        if (attacker.CharacterHealth is not { } health) { return false; }
        return health.GetAfflictionStrengthByIdentifier(EnemyResistanceId) > 0f;
    }

    /// <summary>
    /// Rebuilds the cache. Called after content load and at every round start: OnContentLoaded fires
    /// per content package, so items from packages loaded after ours only exist at round start.
    /// </summary>
    internal static void Warm()
    {
        var multipliers = new Dictionary<uint, float>();
        var labels = new Dictionary<uint, string>();
        var invalid = new List<(ItemPrefab Prefab, string Raw, string Reason)>();

        foreach (ItemPrefab prefab in ItemPrefab.Prefabs)
        {
            if (prefab is null || prefab.UintIdentifier == 0) { continue; }

            ContentXElement? element = prefab.ConfigElement;
            XAttribute? attribute = element?.GetAttribute(MultiplierAttribute);
            if (attribute is null) { continue; }

            string raw = attribute.Value.Trim();
            if (!float.TryParse(raw, NumberStyles.Float, CultureInfo.InvariantCulture, out float parsed) ||
                !float.IsFinite(parsed))
            {
                invalid.Add((prefab, attribute.Value, "expected a finite number"));
                continue;
            }
            if (parsed is < 0f or > 1f)
            {
                invalid.Add((prefab, attribute.Value, "expected a value within [0,1]"));
                continue;
            }

            multipliers[prefab.UintIdentifier] = parsed;
            labels[prefab.UintIdentifier] = $"{prefab.Identifier.Value}={Format(parsed)}";
        }

        _multipliers = multipliers;
        ReportInvalidValues(invalid);

        // Deduplicate on the resolved item list, not just the count: a hot reload can swap values
        // while the count stays the same.
        string signature = FormatSignature(labels);
        if (signature == _lastSignature) { return; }
        _lastSignature = signature;
        DebugConsole.NewMessage(multipliers.Count > 0
            ? $"{LogPrefix}{multipliers.Count} item(s) declare friendly damage scaling: {LogSummary.Shorten(signature)}"
            : $"{LogPrefix}no item defines {MultiplierAttribute}; friendly fire keeps vanilla damage.");
    }

    /// <summary>
    /// Warm() runs at every round start, so report unusable values only when the set of bad entries
    /// actually changes instead of spamming the console once per round.
    /// </summary>
    private static void ReportInvalidValues(List<(ItemPrefab Prefab, string Raw, string Reason)> invalid)
    {
        var entries = new List<string>(invalid.Count);
        foreach ((ItemPrefab prefab, string raw, string reason) in invalid)
        {
            entries.Add($"{prefab.Identifier.Value}=\"{raw}\" ({reason})");
        }
        entries.Sort(StringComparer.OrdinalIgnoreCase);
        string signature = string.Join("; ", entries);
        if (signature == _lastInvalidSignature) { return; }
        _lastInvalidSignature = signature;

        foreach ((ItemPrefab prefab, string raw, string reason) in invalid)
        {
            // Fail safe: an unusable value must not change friendly damage by accident.
            DebugConsole.ThrowError(
                $"{LogPrefix}item \"{prefab.Identifier}\" has an invalid {MultiplierAttribute} value " +
                $"\"{raw}\" ({reason}); it is ignored.",
                contentPackage: prefab.ContentPackage);
        }
    }

    private static string Format(float multiplier)
        => multiplier.ToString("0.0###", CultureInfo.InvariantCulture);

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
