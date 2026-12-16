using System.Xml.Linq;

namespace AvoidMissionConflicts;

/// <summary>
/// Mission conflict groups declared with the <c>deep_conflictteam</c> attribute on mission elements:
/// <code>
/// &lt;BeaconMission identifier="deep_beacon_fight_pirate_normal" ... deep_conflictteam="deep_beacon_fight"&gt;
/// </code>
/// At most one mission of a group may be selected at a location. Missions without the attribute keep
/// vanilla behaviour, so the attribute is the single source of truth for this feature.
/// </summary>
internal static class AvoidMissionConflictsRules
{
    private const string LogPrefix = "[AvoidMissionConflicts] ";
    private const string ConflictTeamAttribute = "deep_conflictteam";

    // Swap the whole dictionary instead of mutating it: readers always see a complete rule set.
    private static Dictionary<uint, string[]> _groupsByMission = [];
    private static int _lastRuleCount = -1;
    private static bool _singleMemberWarned;

    internal static bool IsEmpty => _groupsByMission.Count == 0;

    internal static bool TryGetGroups(uint missionPrefabId, out string[] groups)
        => _groupsByMission.TryGetValue(missionPrefabId, out groups!);

    /// <summary>
    /// Rebuilds the cache. Called after content load and at every round start: OnContentLoaded fires
    /// per content package, so missions from packages loaded after ours are only visible at round start.
    /// </summary>
    /// <param name="contentFinal">True only when every content package is loaded (round start).</param>
    internal static void Warm(bool contentFinal = false)
    {
        var rules = new Dictionary<uint, string[]>();
        var groups = new Dictionary<string, List<string>>(StringComparer.OrdinalIgnoreCase);

        foreach (MissionPrefab prefab in MissionPrefab.Prefabs)
        {
            if (prefab is null || prefab.UintIdentifier == 0) { continue; }
            if (!TryParse(prefab, out string[] teams)) { continue; }

            rules[prefab.UintIdentifier] = teams;
            foreach (string team in teams)
            {
                if (!groups.TryGetValue(team, out List<string>? members))
                {
                    groups[team] = members = [];
                }
                members.Add(prefab.Identifier.Value);
            }
        }

        _groupsByMission = rules;

        if (rules.Count != _lastRuleCount)
        {
            DebugConsole.NewMessage(rules.Count > 0
                ? $"{LogPrefix}{rules.Count} mission(s) in {groups.Count} conflict group(s): {LogSummary.Shorten(Format(groups))}"
                : $"{LogPrefix}no mission defines {ConflictTeamAttribute}; mission selection stays vanilla.");
            _lastRuleCount = rules.Count;
            _singleMemberWarned = false;
        }

        // Warn once per rule set (this runs every round start, so don't repeat it every round).
        if (!contentFinal || _singleMemberWarned) { return; }
        _singleMemberWarned = true;

        foreach ((string team, List<string> members) in groups)
        {
            if (members.Count > 1) { continue; }
            DebugConsole.AddWarning(LogPrefix +
                $"conflict group \"{team}\" has only one mission ({members[0]}), so it can never conflict.");
        }
    }

    private static bool TryParse(MissionPrefab prefab, out string[] teams)
    {
        teams = [];
        ContentXElement? element = prefab.ConfigElement;
        if (element is null) { return false; }

        XAttribute? attribute = element.GetAttribute(ConflictTeamAttribute);
        if (attribute is null) { return false; }

        var parsed = new List<string>();
        foreach (string team in attribute.Value.Split(',', StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries))
        {
            if (!parsed.Contains(team, StringComparer.OrdinalIgnoreCase)) { parsed.Add(team); }
        }

        if (parsed.Count == 0)
        {
            DebugConsole.ThrowError(
                $"{LogPrefix}mission \"{prefab.Identifier}\" has an empty {ConflictTeamAttribute} attribute; it is ignored.",
                contentPackage: prefab.ContentPackage);
            return false;
        }

        teams = [.. parsed];
        return true;
    }

    private static string Format(Dictionary<string, List<string>> groups)
    {
        var parts = new List<string>();
        foreach ((string team, List<string> members) in groups)
        {
            members.Sort(StringComparer.OrdinalIgnoreCase);
            parts.Add($"{team}=[{string.Join(", ", members)}]");
        }
        parts.Sort(StringComparer.OrdinalIgnoreCase);
        return string.Join("; ", parts);
    }
}
