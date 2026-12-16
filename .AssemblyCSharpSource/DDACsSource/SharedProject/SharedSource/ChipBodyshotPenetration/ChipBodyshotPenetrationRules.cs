using System.Globalization;
using System.Xml.Linq;

namespace ChipBodyshotPenetration;

/// <summary>
/// Penetration adjustments declared with the <c>deep_adjustpenetration</c> attribute on item elements:
/// <code>
/// &lt;Item identifier="chip_bodyshot" ... deep_adjustpenetration="0.1"&gt;
/// </code>
/// While such an item sits in a gun's own inventory, attacks from that gun get the value added to
/// their penetration. Negative values are allowed (they subtract); several qualifying items do not
/// stack, the highest value wins, which keeps the pre-conversion "multiple chips count as one"
/// behaviour. Items without the attribute keep the original penetration, so the attribute is the
/// single source of truth; the pre-conversion hardcoded bodyshot chip is just one item declaring it.
/// </summary>
internal static class ChipBodyshotPenetrationRules
{
    private const string LogPrefix = "[ChipBodyshotPenetration] ";
    private const string AdjustPenetrationAttribute = "deep_adjustpenetration";

    /// <summary>Only weapons with this tag use installed chips (unchanged module invariant).</summary>
    internal static readonly Identifier GunsmithTag = new("gunsmith");

    // Swap the whole table instead of mutating it: readers always see a complete rule set.
    private static Dictionary<uint, float> _adjustments = [];
    private static string? _lastSignature;
    private static string? _lastInvalidSignature;

    internal static bool TryGet(uint prefabId, out float adjustment)
        => _adjustments.TryGetValue(prefabId, out adjustment);

    /// <summary>
    /// Highest adjustment among the qualifying items in the gun's own inventory (or, without one,
    /// its contained items). Nothing is cached per gun: pulling an item out has to take effect on the
    /// very next hit, like the Lua original.
    /// </summary>
    internal static float GetAdjustment(Item gun)
    {
        IEnumerable<Item> contained = gun.OwnInventory is { } inventory ? inventory.AllItems : gun.ContainedItems;

        float adjustment = 0f;
        bool found = false;
        foreach (Item item in contained)
        {
            if (item is null || item.Removed) { continue; }
            if (!TryGet(item.Prefab.UintIdentifier, out float value)) { continue; }
            if (!found || value > adjustment)
            {
                adjustment = value;
                found = true;
            }
        }
        return found ? adjustment : 0f;
    }

    /// <summary>
    /// Rebuilds the cache. Called after content load and at every round start: OnContentLoaded fires
    /// per content package, so items from packages loaded after ours are only visible at round start.
    /// </summary>
    internal static void Warm()
    {
        var adjustments = new Dictionary<uint, float>();
        var labels = new Dictionary<uint, string>();
        var invalid = new List<(ItemPrefab Prefab, string Raw)>();

        foreach (ItemPrefab prefab in ItemPrefab.Prefabs)
        {
            if (prefab is null || prefab.UintIdentifier == 0) { continue; }

            ContentXElement? element = prefab.ConfigElement;
            XAttribute? attribute = element?.GetAttribute(AdjustPenetrationAttribute);
            if (attribute is null) { continue; }

            string value = attribute.Value.Trim();
            if (float.TryParse(value, NumberStyles.Float, CultureInfo.InvariantCulture, out float parsed) &&
                float.IsFinite(parsed))
            {
                adjustments[prefab.UintIdentifier] = parsed;
                labels[prefab.UintIdentifier] = $"{prefab.Identifier.Value}={Format(parsed)}";
            }
            else
            {
                invalid.Add((prefab, attribute.Value));
            }
        }

        _adjustments = adjustments;
        ReportInvalidValues(invalid);

        // Deduplicate on the resolved item list, not just the count: a hot reload can swap values
        // while the count stays the same.
        string signature = FormatSignature(labels);
        if (signature == _lastSignature) { return; }
        _lastSignature = signature;
        DebugConsole.NewMessage(adjustments.Count > 0
            ? $"{LogPrefix}{adjustments.Count} item(s) adjust penetration: {LogSummary.Shorten(signature)}"
            : $"{LogPrefix}no item defines {AdjustPenetrationAttribute}; installed items do not change penetration.");
    }

    /// <summary>
    /// Warm() runs at every round start, so report unusable values only when the set of bad entries
    /// actually changes instead of spamming the console once per round.
    /// </summary>
    private static void ReportInvalidValues(List<(ItemPrefab Prefab, string Raw)> invalid)
    {
        var entries = new List<string>(invalid.Count);
        foreach ((ItemPrefab prefab, string raw) in invalid)
        {
            entries.Add($"{prefab.Identifier.Value}=\"{raw}\"");
        }
        entries.Sort(StringComparer.OrdinalIgnoreCase);
        string signature = string.Join("; ", entries);
        if (signature == _lastInvalidSignature) { return; }
        _lastInvalidSignature = signature;

        foreach ((ItemPrefab prefab, string raw) in invalid)
        {
            // Fail safe: an unusable value must not change penetration by accident.
            DebugConsole.ThrowError(
                $"{LogPrefix}item \"{prefab.Identifier}\" has an invalid {AdjustPenetrationAttribute} value " +
                $"\"{raw}\" (expected a finite number, negative allowed); it is ignored.",
                contentPackage: prefab.ContentPackage);
        }
    }

    private static string Format(float adjustment)
        => adjustment.ToString("+0.0###;-0.0###;0", CultureInfo.InvariantCulture);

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
