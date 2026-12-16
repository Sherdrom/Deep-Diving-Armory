using System.Xml.Linq;

namespace WreckEnemyPatrol;

/// <summary>
/// Salvage missions declaring the <c>deep_allowenemypatrol</c> attribute restore patrol and intruder
/// detection for hostile NPCs inside their wreck:
/// <code>
/// &lt;SalvageMission identifier="deep_meet_on_the_battleground_separatists" ... deep_allowenemypatrol="true"&gt;
/// </code>
/// A wreck is matched by its <c>ExtraSubmarineInfo.MissionTags</c> against the marked missions'
/// <c>wreckTags</c>, so when one location offers several salvage missions only the marked wrecks are
/// affected. Missions without the attribute keep vanilla behaviour; a marked mission without
/// <c>wreckTags</c> allows patrol in every wreck.
/// </summary>
internal static class WreckEnemyPatrolRules
{
    private const string LogPrefix = "[WreckEnemyPatrol] ";
    private const string AllowEnemyPatrolAttribute = "deep_allowenemypatrol";
    private const string WreckTagsAttribute = "wreckTags";

    // Swap the whole set instead of mutating it: readers always see a complete rule set.
    private static HashSet<Identifier> _markedWreckTags = [];
    private static bool _allowAnyWreck;
    private static string? _lastSignature;

    /// <summary>Hot path (1 s tick and every FindTargetHulls call): only set lookups, no allocations.</summary>
    internal static bool AllowsPatrol(Submarine? submarine)
    {
        if (_markedWreckTags.Count == 0 && !_allowAnyWreck) { return false; }
        if (submarine?.Info is not { IsWreck: true } info) { return false; }
        if (_allowAnyWreck) { return true; }
        if (info.GetExtraSubmarineInfo is not { } extra) { return false; }

        foreach (Identifier tag in extra.MissionTags)
        {
            if (_markedWreckTags.Contains(tag)) { return true; }
        }
        return false;
    }

    /// <summary>
    /// Rebuilds the cache. Called after content load and at every round start: OnContentLoaded fires
    /// per content package, so missions from packages loaded after ours are only visible at round start.
    /// </summary>
    internal static void Warm()
    {
        var tags = new HashSet<Identifier>();
        bool allowAny = false;

        foreach (MissionPrefab prefab in MissionPrefab.Prefabs)
        {
            if (prefab is null || prefab.UintIdentifier == 0) { continue; }
            if (!TryParse(prefab, out string[] wreckTags)) { continue; }
            if (wreckTags.Length == 0)
            {
                allowAny = true;
                continue;
            }
            foreach (string tag in wreckTags)
            {
                tags.Add(tag.ToIdentifier());
            }
        }

        _markedWreckTags = tags;
        _allowAnyWreck = allowAny;

        string signature = Format();
        if (signature == _lastSignature) { return; }
        _lastSignature = signature;
        DebugConsole.NewMessage(signature.Length > 0
            ? $"{LogPrefix}wreck patrol enabled for {AllowEnemyPatrolAttribute} missions: {LogSummary.Shorten(signature)}"
            : $"{LogPrefix}no mission defines {AllowEnemyPatrolAttribute}; wreck hostiles stay vanilla.");
    }

    private static bool TryParse(MissionPrefab prefab, out string[] wreckTags)
    {
        wreckTags = [];
        ContentXElement? element = prefab.ConfigElement;
        if (element is null) { return false; }

        XAttribute? attribute = element.GetAttribute(AllowEnemyPatrolAttribute);
        if (attribute is null) { return false; }

        string value = attribute.Value.Trim();
        if (value.Equals("false", StringComparison.OrdinalIgnoreCase)) { return false; }
        if (!value.Equals("true", StringComparison.OrdinalIgnoreCase))
        {
            // Fail safe: an unusable value must not restore patrol for the whole wreck silently.
            DebugConsole.ThrowError(
                $"{LogPrefix}mission \"{prefab.Identifier}\" has an invalid {AllowEnemyPatrolAttribute} value " +
                $"\"{attribute.Value}\" (expected true or false); it is ignored.",
                contentPackage: prefab.ContentPackage);
            return false;
        }

        XAttribute? wreckTagsAttribute = element.GetAttribute(WreckTagsAttribute);
        if (wreckTagsAttribute is null) { return true; }

        wreckTags = wreckTagsAttribute.Value
            .Split(',', StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries);
        return true;
    }

    private static string Format()
    {
        var identifiers = new List<string>();
        foreach (MissionPrefab prefab in MissionPrefab.Prefabs)
        {
            if (prefab is null || !TryParse(prefab, out _)) { continue; }
            identifiers.Add(prefab.Identifier.Value);
        }
        identifiers.Sort(StringComparer.OrdinalIgnoreCase);
        return string.Join(", ", identifiers);
    }
}
