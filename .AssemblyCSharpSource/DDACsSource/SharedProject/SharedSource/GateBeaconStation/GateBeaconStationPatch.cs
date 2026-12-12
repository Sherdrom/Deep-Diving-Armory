namespace GateBeaconStation;

/// <summary>
/// Gates the beacon/wreck force-write of DDA missions on being selected.
/// Ported from Lua/Scripts/PeachTechnology/GateBeaconStation.lua.
///
/// Vanilla <c>Mission.AdjustLevelData</c> runs as soon as a mission is unlocked and writes
/// <c>HasBeaconStation</c>/<c>ForceBeaconStation</c>/<c>ForceWreck</c> onto the connection level
/// data, while <c>Location.DeselectMission</c> never rolls that back. This module skips the write
/// for an unselected gated mission (BeaconMission and Mission.AdjustLevelData prefixes) and
/// reconciles the location after SelectMission / DeselectMission / SetSelectedMissionIndices
/// (postfixes): selecting forces the level data, deselecting restores the snapshot taken just
/// before the first force, so vanilla random beacons and wrecks survive untouched.
///
/// State is keyed by "&lt;mission identifier&gt;@&lt;level data seed&gt;" like the Lua tables, so the
/// held keys are plain strings and never root game objects. It is deliberately not cleared per
/// round: campaign missions keep their selection across rounds.
/// </summary>
internal static class GateBeaconStationPatch
{
    private const string LogPrefix = "[GateBeaconStation] ";

    /// <summary>Verbose per-mission trace; off in release, like the Lua DEBUG switch (readonly so the
    /// guarded body stays reachable for the compiler).</summary>
    private static readonly bool DebugLogging = false;

    /// <summary>Level data as it was before the first forced write.</summary>
    private readonly record struct Snapshot(bool HasBeaconStation, SubmarineInfo? Beacon, SubmarineInfo? Wreck);

    private static readonly Dictionary<string, Snapshot> Snapshots = [];
    private static readonly HashSet<string> Forced = [];

    internal static void Install(Harmony harmony)
    {
        PatchAfter(harmony, typeof(Location), "SelectMission", [typeof(Mission)], nameof(ReconcileAfterChange));
        PatchAfter(harmony, typeof(Location), "DeselectMission", [typeof(Mission)], nameof(ReconcileAfterChange));
        PatchAfter(harmony, typeof(Location), "SetSelectedMissionIndices", [typeof(IEnumerable<int>)], nameof(ReconcileAfterChange));

        var patched = 0;
        // BeaconMission overrides AdjustLevelData; SalvageMission does not, so the base method is the
        // single gate for the wreck missions. Patching the declaring type is required - a reflected
        // inherited method cannot be patched by Harmony.
        patched += PatchBefore(harmony, typeof(BeaconMission), "AdjustLevelData", [typeof(LevelData)], nameof(GateAdjustLevelData));
        patched += PatchBefore(harmony, typeof(Mission), "AdjustLevelData", [typeof(LevelData)], nameof(GateAdjustLevelData));

        if (patched == 0) { return; }
        DebugConsole.NewMessage($"{LogPrefix}gates {GateBeaconStationRule.Count} missions; " +
            "unselected missions no longer force their beacon or wreck.");
    }

    private static int PatchAfter(Harmony harmony, Type type, string name, Type[] parameters, string patch)
    {
        MethodInfo? target = AccessTools.DeclaredMethod(type, name, parameters);
        if (target is null)
        {
            DebugConsole.ThrowError($"{LogPrefix}{type.Name}.{name} not found; missions are not reconciled.");
            return 0;
        }

        harmony.Patch(target, postfix: new HarmonyMethod(typeof(GateBeaconStationPatch), patch));
        return 1;
    }

    private static int PatchBefore(Harmony harmony, Type type, string name, Type[] parameters, string patch)
    {
        MethodInfo? target = AccessTools.DeclaredMethod(type, name, parameters);
        if (target is null)
        {
            DebugConsole.ThrowError($"{LogPrefix}{type.Name}.{name} not found; its missions are not gated.");
            return 0;
        }

        harmony.Patch(target, prefix: new HarmonyMethod(typeof(GateBeaconStationPatch), patch));
        return 1;
    }

    /// <summary>False skips the vanilla write (= Lua's PreventExecution) for an unselected mission.</summary>
    private static bool GateAdjustLevelData(Mission __instance, LevelData? levelData)
    {
        if (!GateBeaconStationRule.IsWatched(__instance)) { return true; }

        bool selected = IsSelectedOrActive(__instance);
        Trace($"{__instance.Prefab.Identifier}: selectedOrActive={selected}");
        if (!selected) { return false; }

        // The Lua original could not read the argument table reliably and derived the level data
        // itself; both are tried here, the argument first because it is what vanilla will write.
        Location? origin = __instance.Locations is { Length: > 0 } ? __instance.Locations[0] : null;
        LevelData? target = levelData ?? (origin is null ? null : GetLevelData(origin, __instance));
        if (target is null) { return true; }

        string key = GetStateKey(__instance, target);
        TakeSnapshot(key, target);
        Forced.Add(key);
        return true;
    }

    private static void ReconcileAfterChange(Location __instance) => Reconcile(__instance);

    /// <summary>Brings every gated mission of the location in line with its selected state (idempotent).</summary>
    private static void Reconcile(Location? location)
    {
        if (location is null) { return; }

        // Snapshot the selected identifiers once instead of enumerating SelectedMissions per mission.
        List<Identifier> selected = [];
        foreach (Mission mission in location.SelectedMissions) { selected.Add(mission.Prefab.Identifier); }

        Trace($"reconcile location={location.NameIdentifier} selected={selected.Count}");

        foreach (Mission mission in location.AvailableMissions)
        {
            if (!GateBeaconStationRule.IsWatched(mission)) { continue; }
            ApplyMissionState(location, mission, selected.Contains(mission.Prefab.Identifier));
        }
    }

    /// <summary>Returns whether anything changed; both directions are idempotent.</summary>
    private static bool ApplyMissionState(Location location, Mission mission, bool isSelected)
    {
        LevelData? levelData = GetLevelData(location, mission);
        if (levelData is null) { return false; }

        string key = GetStateKey(mission, levelData);

        if (isSelected)
        {
            // Ensure the forced write is in place; AdjustLevelData itself re-enters the prefix above.
            TakeSnapshot(key, levelData);
            if (Forced.Contains(key)) { return false; }

            mission.AdjustLevelData(levelData);
            Forced.Add(key);
            Trace($"forced {key}");
            return true;
        }

        if (!Forced.Contains(key)) { return false; }
        if (!Snapshots.TryGetValue(key, out Snapshot snapshot)) { return false; }

        // Restore all three fields: BeaconMission only writes the beacon ones, SalvageMission only the
        // wreck, so restoring the untouched fields is a no-op for each type.
        levelData.HasBeaconStation = snapshot.HasBeaconStation;
        levelData.ForceBeaconStation = snapshot.Beacon;
        levelData.ForceWreck = snapshot.Wreck;

        Forced.Remove(key);
        Trace($"restored {key}");
        return true;
    }

    /// <summary>The snapshot is taken once, before anything is forced, so vanilla rolls stay intact.</summary>
    private static void TakeSnapshot(string key, LevelData levelData)
    {
        if (Snapshots.ContainsKey(key)) { return; }

        Snapshots[key] = new Snapshot(levelData.HasBeaconStation, levelData.ForceBeaconStation, levelData.ForceWreck);
        Trace($"snapshot {key}: has={levelData.HasBeaconStation}");
    }

    /// <summary>Selected on the map, or already active in the campaign (loaded save / current round).</summary>
    private static bool IsSelectedOrActive(Mission mission)
    {
        Location? origin = mission.Locations is { Length: > 0 } ? mission.Locations[0] : null;
        if (origin is not null)
        {
            foreach (Mission selected in origin.SelectedMissions)
            {
                if (SamePrefab(selected, mission)) { return true; }
            }
        }

        CampaignMode? campaign = GameMain.GameSession?.Campaign;
        if (campaign is not null)
        {
            foreach (Mission active in campaign.Missions)
            {
                if (SamePrefab(active, mission)) { return true; }
            }
        }

        return false;
    }

    /// <summary>Same mission type; vanilla guarantees one mission per type per location and pair.</summary>
    private static bool SamePrefab(Mission a, Mission b) => a.Prefab.Identifier == b.Prefab.Identifier;

    /// <summary>
    /// Level data of the connection the mission takes place on, derived the same way as vanilla
    /// Location.InstantiateMission: same origin and destination uses the location itself, otherwise
    /// the connection between the two.
    /// </summary>
    private static LevelData? GetLevelData(Location location, Mission mission)
    {
        Location? destination = mission.Locations is { Length: > 1 } ? mission.Locations[1] : null;
        if (destination is null || destination == location) { return location.LevelData; }

        foreach (LocationConnection connection in location.Connections)
        {
            if (connection.OtherLocation(location) == destination) { return connection.LevelData; }
        }

        return null;
    }

    private static string GetStateKey(Mission mission, LevelData levelData) =>
        mission.Prefab.Identifier.Value + "@" + levelData.Seed;

    private static void Trace(string message)
    {
        if (DebugLogging) { DebugConsole.NewMessage(LogPrefix + message); }
    }
}
