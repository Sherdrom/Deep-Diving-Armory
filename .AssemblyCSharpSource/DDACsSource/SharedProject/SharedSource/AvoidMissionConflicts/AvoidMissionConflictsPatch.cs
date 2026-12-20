namespace AvoidMissionConflicts;

/// <summary>
/// Cancels every selected mission of a conflict group as soon as two or more of its missions get selected.
/// Groups come from the <c>deep_conflictteam</c> attribute on mission XML elements (see
/// <see cref="AvoidMissionConflictsRules"/>); missions without it keep vanilla behaviour.
/// Ported from Lua/Scripts/PeachTechnology/AvoidMissionConflicts.lua (its hardcoded group table is gone).
///
/// Mission selection has two entry points. Map.SelectMission(IEnumerable&lt;int&gt;) is used when a full
/// selection set is applied/broadcast (multiplayer), while the map screen's checkboxes call
/// Location.SelectMission(Mission) directly (single player, and the optimistic client-side update).
/// Both are postfixed, so ticking two boxes in one go and ticking them one by one are covered.
///
/// Only Location.DeselectMission is used: the missions remain in AvailableMissions, so the player can
/// pick again, and missions that are already running are untouched. In multiplayer the server cancels
/// and bumps MapAndMissions, which is the vanilla way to broadcast map/mission changes.
/// </summary>
internal static class AvoidMissionConflictsPatch
{
    private const string LogPrefix = "[AvoidMissionConflicts] ";

    internal static void Install(Harmony harmony)
    {
        MethodInfo? mapSelect = AccessTools.DeclaredMethod(typeof(Map), nameof(Map.SelectMission), [typeof(IEnumerable<int>)]);
        if (mapSelect is null)
        {
            DebugConsole.ThrowError(LogPrefix + "Map.SelectMission(IEnumerable<int>) not found; multiplayer mission conflicts are not cancelled.");
        }
        else
        {
            harmony.Patch(mapSelect, postfix: new HarmonyMethod(typeof(AvoidMissionConflictsPatch), nameof(CancelConflictingMissionsOnMap)));
        }

        MethodInfo? locationSelect = AccessTools.DeclaredMethod(typeof(Location), nameof(Location.SelectMission), [typeof(Mission)]);
        if (locationSelect is null)
        {
            DebugConsole.ThrowError(LogPrefix + "Location.SelectMission(Mission) not found; single-player mission conflicts are not cancelled.");
        }
        else
        {
            harmony.Patch(locationSelect, postfix: new HarmonyMethod(typeof(AvoidMissionConflictsPatch), nameof(CancelConflictingMissionsOnLocation)));
        }

        if (mapSelect is null && locationSelect is null) { return; }
        DebugConsole.NewMessage(LogPrefix + "conflict groups are driven by mission XML deep_conflictteam attributes.");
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

    private static void CancelConflictingMissionsOnMap()
    {
        if (!IsAuthoritative) { return; }
        Location? location = GameMain.GameSession?.Campaign?.Map?.CurrentLocation;
        if (location is null) { return; }
        CancelConflictingMissions(location);
    }

    private static void CancelConflictingMissionsOnLocation(Location __instance)
    {
        if (!IsAuthoritative) { return; }
        // Only the current location is selectable in the campaign map; ignore anything else.
        if (GameMain.GameSession?.Campaign?.Map?.CurrentLocation != __instance) { return; }
        CancelConflictingMissions(__instance);
    }

    private static void CancelConflictingMissions(Location location)
    {
        if (AvoidMissionConflictsRules.IsEmpty) { return; }

        CampaignMode? campaign = GameMain.GameSession?.Campaign;
        Map? map = campaign?.Map;
        if (campaign is null || map is null) { return; }

        // Copy first: DeselectMission mutates the underlying selection while we iterate.
        List<Mission> selected = [.. location.SelectedMissions];
        Dictionary<string, List<Mission>> selectedPerGroup = new(StringComparer.OrdinalIgnoreCase);
        foreach (Mission mission in selected)
        {
            if (!AvoidMissionConflictsRules.TryGetGroups(mission.Prefab.UintIdentifier, out string[] groups)) { continue; }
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

#if CLIENT
        // The checkboxes only re-read SelectedMissions on this event (vanilla raises it from
        // Map.SelectMission); without it a cancelled single-player click would stay ticked.
        map.OnMissionsSelected?.Invoke(map.SelectedConnection, location.SelectedMissions);
#endif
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
