namespace BattlefieldWreckCleaner;

/// <summary>
/// Battlefield wrecks of the "meet on the battleground" missions spawn no corpses and no wreck AI.
/// Ported from Lua/Scripts/PeachTechnology/BattlefieldWreckCleaner.lua.
///
/// Level.SpawnCorpses only walks the level's wrecks, and the battlefield level's wrecks are exactly the
/// mission wreck, so skipping the method drops corpses and the play-dead husks (which would otherwise
/// come back as enemies). WreckAI.Create returning null makes the vanilla path call DisableWreckAI and
/// remove the thalamus item, which is the intended way to suppress the wreck core. Both suppressions
/// happen before entities are created, so multiplayer needs no extra syncing.
/// </summary>
internal static class BattlefieldWreckCleanerRule
{
    /// <summary>Mission identifiers whose selected wreck is a battlefield wreck.</summary>
    private static readonly HashSet<string> WatchedMissions = new(StringComparer.OrdinalIgnoreCase)
    {
        "deep_meet_on_the_battleground_separatists",
        "deep_meet_on_the_battleground_coalition",
    };

    internal static bool IsWatched(Mission? mission) =>
        mission?.Prefab is { } prefab && WatchedMissions.Contains(prefab.Identifier.Value);

    /// <summary>Watched mission selected at the current location (known before the level is generated).</summary>
    internal static bool IsSelected()
    {
        Location? location = GameMain.GameSession?.Campaign?.Map?.CurrentLocation;
        if (location is null) { return false; }

        foreach (Mission mission in location.SelectedMissions)
        {
            if (IsWatched(mission)) { return true; }
        }
        return false;
    }
}

internal static class BattlefieldWreckCleanerPatch
{
    private const string LogPrefix = "[BattlefieldWreckCleaner] ";

    internal static void Install(Harmony harmony)
    {
        var patched = 0;
        MethodInfo? create = AccessTools.DeclaredMethod(typeof(WreckAI), nameof(WreckAI.Create), [typeof(Submarine)]);
        if (create is null)
        {
            DebugConsole.ThrowError(LogPrefix + "WreckAI.Create not found; battlefield wrecks keep their core.");
        }
        else
        {
            harmony.Patch(create, prefix: new HarmonyMethod(typeof(BattlefieldWreckCleanerPatch), nameof(BlockWreckAI)));
            patched++;
        }

        MethodInfo? spawnCorpses = AccessTools.DeclaredMethod(typeof(Level), nameof(Level.SpawnCorpses), Type.EmptyTypes);
        if (spawnCorpses is null)
        {
            DebugConsole.ThrowError(LogPrefix + "Level.SpawnCorpses not found; battlefield wrecks keep their corpses.");
        }
        else
        {
            harmony.Patch(spawnCorpses, prefix: new HarmonyMethod(typeof(BattlefieldWreckCleanerPatch), nameof(BlockSpawnCorpses)));
            patched++;
        }

        if (patched == 0) { return; }
        DebugConsole.NewMessage(LogPrefix + "battlefield wrecks spawn no corpses, husks or wreck AI.");
    }

    /// <summary>False skips WreckAI.Create and returns null, so vanilla disables the wreck AI itself.</summary>
    private static bool BlockWreckAI(ref WreckAI __result)
    {
        if (!BattlefieldWreckCleanerRule.IsSelected()) { return true; }
        __result = null!;
        return false;
    }

    private static bool BlockSpawnCorpses()
    {
        if (!BattlefieldWreckCleanerRule.IsSelected()) { return true; }
        // Enemy AI still needs to be suppressed in multiplayer? SpawnCorpses is server-only in vanilla
        // (the client version returns early), so skipping it on both sides is consistent.
        return false;
    }
}
