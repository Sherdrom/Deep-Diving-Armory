namespace GateBeaconStation;

/// <summary>
/// DDA beacon and salvage missions that force a beacon station / specific wreck onto their
/// connection. Ported from Lua/Scripts/PeachTechnology/GateBeaconStation.lua.
///
/// Only listed missions are gated; every vanilla or other-package mission keeps its behaviour.
/// Adding a mission with beaconTags (BeaconMission) or wreckTags (SalvageMission) here is enough.
/// The Lua list also left out <c>deep_meet_on_the_battleground_coalition</c>, which uses the same
/// wreckTags; it is kept out here as well so the port matches the script that was in use.
/// </summary>
internal static class GateBeaconStationRule
{
    private static readonly HashSet<string> Watched = new(StringComparer.OrdinalIgnoreCase)
    {
        "deep_beacon_fight_pirate_normal",
        "deep_beacon_fight_pirate_hard",
        "deep_meet_on_the_battleground_separatists",
    };

    internal static int Count => Watched.Count;

    /// <summary>Whether the mission is one of the gated DDA missions.</summary>
    internal static bool IsWatched(Mission? mission) => mission is not null && Watched.Contains(mission.Prefab.Identifier.Value);
}
