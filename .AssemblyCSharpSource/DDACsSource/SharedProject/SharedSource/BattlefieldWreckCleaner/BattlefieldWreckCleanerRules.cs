using System.Xml.Linq;

namespace BattlefieldWreckCleaner;

/// <summary>
/// Wreck-cleaning missions declared with the <c>deep_cleanwreck</c> attribute on mission elements:
/// <code>
/// &lt;SalvageMission identifier="deep_meet_on_the_battleground_separatists" ... deep_cleanwreck="true"&gt;
/// </code>
/// Wrecks of a mission marked this way spawn no corpses, no play-dead husks and no wreck AI. Missions
/// without the attribute keep vanilla behaviour, so the attribute is the single source of truth.
/// </summary>
internal static class BattlefieldWreckCleanerRules
{
    private const string LogPrefix = "[BattlefieldWreckCleaner] ";
    private const string CleanWreckAttribute = "deep_cleanwreck";

    // Swap the whole set instead of mutating it: readers always see a complete rule set.
    private static HashSet<uint> _markedMissions = [];
    private static string? _lastSignature;

    internal static bool IsMarked(Mission? mission)
        => mission?.Prefab is { UintIdentifier: not 0 } prefab && _markedMissions.Contains(prefab.UintIdentifier);

    /// <summary>
    /// Rebuilds the cache. Called after content load and at every round start: OnContentLoaded fires
    /// per content package, so missions from packages loaded after ours are only visible at round start.
    /// </summary>
    internal static void Warm()
    {
        var marked = new HashSet<uint>();

        foreach (MissionPrefab prefab in MissionPrefab.Prefabs)
        {
            if (prefab is null || prefab.UintIdentifier == 0) { continue; }
            if (!TryParse(prefab)) { continue; }
            marked.Add(prefab.UintIdentifier);
        }

        _markedMissions = marked;

        // Deduplicate on the resolved mission list, not just the count: a hot reload can swap which
        // missions are marked while the count stays the same.
        string signature = Format(marked);
        if (signature == _lastSignature) { return; }
        _lastSignature = signature;
        DebugConsole.NewMessage(marked.Count > 0
            ? $"{LogPrefix}{marked.Count} mission(s) marked {CleanWreckAttribute}: {LogSummary.Shorten(signature)}"
            : $"{LogPrefix}no mission defines {CleanWreckAttribute}; battlefield wrecks keep corpses and wreck AI.");
    }

    /// <summary>Watched mission selected at the current location (known before the level is generated).</summary>
    internal static bool IsSelected()
    {
        if (_markedMissions.Count == 0) { return false; }

        Location? location = GameMain.GameSession?.Campaign?.Map?.CurrentLocation;
        if (location is null) { return false; }

        foreach (Mission mission in location.SelectedMissions)
        {
            if (IsMarked(mission)) { return true; }
        }
        return false;
    }

    private static bool TryParse(MissionPrefab prefab)
    {
        ContentXElement? element = prefab.ConfigElement;
        if (element is null) { return false; }

        XAttribute? attribute = element.GetAttribute(CleanWreckAttribute);
        if (attribute is null) { return false; }

        string value = attribute.Value.Trim();
        if (value.Equals("true", StringComparison.OrdinalIgnoreCase)) { return true; }
        if (value.Equals("false", StringComparison.OrdinalIgnoreCase)) { return false; }

        // Fail safe: an unusable value must not start deleting corpses and wreck AI by accident.
        DebugConsole.ThrowError(
            $"{LogPrefix}mission \"{prefab.Identifier}\" has an invalid {CleanWreckAttribute} value " +
            $"\"{attribute.Value}\" (expected true or false); it is ignored.",
            contentPackage: prefab.ContentPackage);
        return false;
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
}
