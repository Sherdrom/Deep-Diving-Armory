namespace AvoidMissionConflicts;

/// <summary>
/// Cancels every selected mission of a group as soon as two or more of its missions get selected.
/// Ported from Lua/Scripts/PeachTechnology/AvoidMissionConflicts.lua.
///
/// Map.SelectMission is the single entry point of the campaign map's mission selection (single and
/// multiplayer), so the postfix sees the final selection set and "tick two boxes in one go" is covered.
/// Only Location.DeselectMission is used: the missions remain in AvailableMissions, so the player can
/// pick again, and missions that are already running are untouched. In multiplayer the server cancels
/// and bumps MapAndMissions, which is the vanilla way to broadcast map/mission changes.
/// </summary>
internal static class AvoidMissionConflictsPatch
{
    private const string LogPrefix = "[AvoidMissionConflicts] ";

    internal static void Install(Harmony harmony)
    {
        MethodInfo? target = AccessTools.DeclaredMethod(typeof(Map), nameof(Map.SelectMission), [typeof(IEnumerable<int>)]);
        if (target is null)
        {
            DebugConsole.ThrowError(LogPrefix + "Map.SelectMission not found; mission conflicts are not cancelled.");
            return;
        }

        harmony.Patch(target, postfix: new HarmonyMethod(typeof(AvoidMissionConflictsPatch), nameof(CancelConflictingMissions)));
        DebugConsole.NewMessage(LogPrefix + "keeps mutually exclusive mission groups to one selection.");
    }

    private static bool IsAuthoritative
    {
        get
        {
#if SERVER
            return true;
#else
            return !GameMain.IsMultiplayer;
#endif
        }
    }

    private static void CancelConflictingMissions()
    {
        if (!IsAuthoritative) { return; }

        CampaignMode? campaign = GameMain.GameSession?.Campaign;
        Location? location = campaign?.Map?.CurrentLocation;
        if (location is null) { return; }

        // Copy first: DeselectMission mutates the underlying selection while we iterate.
        List<Mission> selected = [.. location.SelectedMissions];
        Dictionary<string, List<Mission>> selectedPerGroup = new(StringComparer.OrdinalIgnoreCase);
        foreach (Mission mission in selected)
        {
            if (!AvoidMissionConflictsRule.TryGetGroups(mission.Prefab.Identifier.Value, out string[] groups)) { continue; }
            foreach (string groupName in groups)
            {
                if (!selectedPerGroup.TryGetValue(groupName, out List<Mission>? bucket))
                {
                    selectedPerGroup[groupName] = bucket = [];
                }
                bucket.Add(mission);
            }
        }

        List<string> notices = [];
        foreach ((string groupName, List<Mission> bucket) in selectedPerGroup)
        {
            if (bucket.Count < 2) { continue; }

            List<string> cancelledNames = [];
            foreach (Mission mission in bucket)
            {
                location.DeselectMission(mission);
                cancelledNames.Add(mission.Prefab.Name?.Value ?? mission.Prefab.Identifier.Value);
            }

            notices.Add($"组[{groupName}]只能选一个任务, 已取消: {string.Join(", ", cancelledNames)}");
            if (DebugLogging)
            {
                DebugConsole.NewMessage($"{LogPrefix}group '{groupName}': cancelled {bucket.Count} missions.");
            }
        }

        if (notices.Count == 0) { return; }

        // Vanilla mechanism: the clients refresh their map/mission view on this counter.
        if (campaign is MultiPlayerCampaign multiPlayerCampaign)
        {
            multiPlayerCampaign.IncrementLastUpdateIdForFlag(MultiPlayerCampaign.NetFlags.MapAndMissions);
        }

        Notify("任务冲突: " + string.Join("; ", notices));
    }

    private static void Notify(string text)
    {
#if SERVER
        GameMain.Server?.SendChatMessage(text, ChatMessageType.Server);
#else
        // Single player has no server-side chat, so write into the local crew chat box (may not exist
        // while the map screen is open).
        GameMain.Client?.ChatBox?.AddMessage(ChatMessage.Create(string.Empty, text, ChatMessageType.Server, null));
#endif
    }

    private static readonly bool DebugLogging = false;
}
