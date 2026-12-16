using System.Xml.Linq;

namespace GateBeaconStation;

/// <summary>
/// Missions whose beacon/wreck force-write is gated declared with the <c>deep_fixroundspawn</c> attribute:
/// <code>
/// &lt;SalvageMission identifier="deep_meet_on_the_battleground_separatists" ... deep_fixroundspawn="true"&gt;
/// </code>
/// A marked mission only forces its beacon station or wreck onto the connection level data while it is
/// selected; unselected missions leave vanilla level data alone. Missions without the attribute keep
/// vanilla behaviour, so the attribute is the single source of truth.
/// </summary>
internal static class GateBeaconStationRules
{
    private const string LogPrefix = "[GateBeaconStation] ";
    private const string FixRoundSpawnAttribute = "deep_fixroundspawn";

    // Swap the whole set instead of mutating it: readers always see a complete rule set.
    private static HashSet<uint> _markedMissions = [];
    private static string? _lastSignature;
    private static string? _lastInvalidSignature;

    internal static bool IsMarked(Mission? mission)
        => mission?.Prefab is { UintIdentifier: not 0 } prefab && _markedMissions.Contains(prefab.UintIdentifier);

    /// <summary>
    /// Rebuilds the cache. Called after content load and at every round start: OnContentLoaded fires
    /// per content package, so missions from packages loaded after ours are only visible at round start.
    /// </summary>
    internal static void Warm()
    {
        var marked = new HashSet<uint>();
        List<(MissionPrefab Prefab, string Value)>? invalid = null;

        foreach (MissionPrefab prefab in MissionPrefab.Prefabs)
        {
            if (prefab is null || prefab.UintIdentifier == 0) { continue; }

            ContentXElement? element = prefab.ConfigElement;
            XAttribute? attribute = element?.GetAttribute(FixRoundSpawnAttribute);
            if (attribute is null) { continue; }

            string value = attribute.Value.Trim();
            if (value.Equals("true", StringComparison.OrdinalIgnoreCase)) { marked.Add(prefab.UintIdentifier); continue; }
            if (value.Equals("false", StringComparison.OrdinalIgnoreCase)) { continue; }

            // Fail safe: an unusable value must not start skipping vanilla level data writes.
            (invalid ??= []).Add((prefab, attribute.Value));
        }

        _markedMissions = marked;

        // Deduplicate on the resolved mission list, not just the count: a hot reload can swap which
        // missions are marked while the count stays the same.
        string signature = Format(marked);
        if (signature != _lastSignature)
        {
            _lastSignature = signature;
            DebugConsole.NewMessage(marked.Count > 0
                ? $"{LogPrefix}{marked.Count} mission(s) marked {FixRoundSpawnAttribute}: {LogSummary.Shorten(signature)}"
                : $"{LogPrefix}no mission defines {FixRoundSpawnAttribute}; unselected missions force their beacon and wreck like vanilla.");
        }

        // Warm runs at every round start, so report unusable values only when their set changes.
        string invalidSignature = Format(invalid);
        if (invalidSignature == _lastInvalidSignature) { return; }
        _lastInvalidSignature = invalidSignature;
        if (invalid is null) { return; }

        foreach ((MissionPrefab prefab, string value) in invalid)
        {
            DebugConsole.ThrowError(
                $"{LogPrefix}mission \"{prefab.Identifier}\" has an invalid {FixRoundSpawnAttribute} value " +
                $"\"{value}\" (expected true or false); it is ignored.",
                contentPackage: prefab.ContentPackage);
        }
    }

    private static string Format(HashSet<uint> marked)
    {
        var identifiers = new List<string>();
        foreach (MissionPrefab prefab in MissionPrefab.Prefabs)
        {
            if (prefab is null || prefab.UintIdentifier == 0) { continue; }
            if (marked.Contains(prefab.UintIdentifier)) { identifiers.Add(prefab.Identifier.Value); }
        }
        identifiers.Sort(StringComparer.OrdinalIgnoreCase);
        return string.Join(", ", identifiers);
    }

    private static string Format(List<(MissionPrefab Prefab, string Value)>? invalid)
    {
        if (invalid is null) { return string.Empty; }

        var parts = new List<string>();
        foreach ((MissionPrefab prefab, string value) in invalid) { parts.Add($"{prefab.Identifier}=\"{value}\""); }
        return string.Join("; ", parts);
    }
}
