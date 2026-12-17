namespace BattlefieldWreckCleaner;

/// <summary>
/// Wrecks of missions marked with the <c>deep_cleanwreck</c> mission XML attribute spawn no corpses and no
/// wreck AI. Ported from Lua/Scripts/PeachTechnology/BattlefieldWreckCleaner.lua.
///
/// Level.SpawnCorpses only walks the level's wrecks, and the battlefield level's wrecks are exactly the
/// mission wreck, so skipping the method drops corpses and the play-dead husks (which would otherwise
/// come back as enemies). WreckAI.Create returning null makes the vanilla path call DisableWreckAI and
/// remove the thalamus item, which is the intended way to suppress the wreck core. Both suppressions
/// happen before entities are created, so multiplayer needs no extra syncing.
/// </summary>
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
        DebugConsole.NewMessage(LogPrefix + "battlefield wreck cleaning is driven by the deep_cleanwreck mission XML attribute.");
    }

    /// <summary>False skips WreckAI.Create and returns null, so vanilla disables the wreck AI itself.</summary>
    private static bool BlockWreckAI(ref WreckAI __result)
    {
        if (!BattlefieldWreckCleanerRules.IsSelected()) { return true; }
        __result = null!;
        return false;
    }

    private static bool BlockSpawnCorpses()
    {
        if (!BattlefieldWreckCleanerRules.IsSelected()) { return true; }
        // SpawnCorpses is server-only in vanilla (the client version returns early), so skipping it on
        // both sides is consistent.
        return false;
    }
}
