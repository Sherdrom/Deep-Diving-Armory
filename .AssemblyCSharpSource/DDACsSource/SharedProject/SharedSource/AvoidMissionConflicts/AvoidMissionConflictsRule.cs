namespace AvoidMissionConflicts;

/// <summary>
/// Mutually exclusive mission groups: at most one mission per group may be selected at a location.
/// Ported from Lua/Scripts/PeachTechnology/AvoidMissionConflicts.lua.
///
/// The Lua config only had the beacon group, so the table stays as close to it as possible: add a group
/// here and the patch picks it up without other changes (mission identifiers are case-insensitive).
/// </summary>
internal static class AvoidMissionConflictsRule
{
    /// <summary>Group name shown in the chat notice to the cancelled missions.</summary>
    private static readonly Dictionary<string, string[]> Groups = new(StringComparer.Ordinal)
    {
        ["信标互斥组"] =
        [
            "deep_clear_husk_beacon",
            "deep_beacon_fight_pirate_normal",
            "deep_beacon_fight_pirate_hard",
        ],
    };

    /// <summary>Mission identifier to the groups it belongs to (a mission may sit in several groups).</summary>
    private static readonly Dictionary<string, string[]> GroupIndex = BuildIndex();

    private static Dictionary<string, string[]> BuildIndex()
    {
        Dictionary<string, List<string>> index = new(StringComparer.OrdinalIgnoreCase);
        foreach ((string groupName, string[] missions) in Groups)
        {
            foreach (string missionIdentifier in missions)
            {
                if (!index.TryGetValue(missionIdentifier, out List<string>? groups))
                {
                    index[missionIdentifier] = groups = [];
                }
                groups.Add(groupName);
            }
        }

        Dictionary<string, string[]> result = new(StringComparer.OrdinalIgnoreCase);
        foreach ((string missionIdentifier, List<string> groups) in index)
        {
            result[missionIdentifier] = [.. groups];
        }
        return result;
    }

    internal static bool TryGetGroups(string missionIdentifier, out string[] groups) =>
        GroupIndex.TryGetValue(missionIdentifier, out groups!);
}
