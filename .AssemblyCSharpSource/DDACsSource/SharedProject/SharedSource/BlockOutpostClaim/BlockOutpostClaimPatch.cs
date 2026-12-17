namespace BlockOutpostClaim;

/// <summary>
/// Blocks the Home &amp; Harbor outpost claim dialogs at location types marked with
/// <c>deep_allowclaim="false"</c> in the location type XML. Ported from
/// Lua/Scripts/PeachTechnology/BlockOutpostClaim.lua.
///
/// Every DLC path that offers "claim this outpost" (mission objective, too many killed NPCs, low
/// population at round start) ends in EventManager.TryTriggerEvent with the outpostclaimable or
/// outpostconquered tag, so the main-assembly entry point is gated instead of the DLC assembly.
/// Skipping the call means the event is never queued, no dialog appears and nothing is broadcast.
/// Location type changes after mission completion (Missions.xml LocationTypeChange) are untouched.
/// </summary>
internal static class BlockOutpostClaimPatch
{
    private const string LogPrefix = "[BlockOutpostClaim] ";

    /// <summary>Event tags used by the DLC claim dialogs.</summary>
    private static readonly HashSet<string> BlockedEventTags = new(StringComparer.OrdinalIgnoreCase)
    {
        "outpostclaimable",
        "outpostconquered",
    };

    private static readonly bool DebugLogging = false;

    internal static void Install(Harmony harmony)
    {
        MethodInfo? target = AccessTools.DeclaredMethod(typeof(EventManager), nameof(EventManager.TryTriggerEvent),
            [typeof(Identifier), typeof(Identifier), typeof(ContentPackage)]);
        if (target is null)
        {
            DebugConsole.ThrowError(LogPrefix + "EventManager.TryTriggerEvent not found; claim dialogs stay enabled.");
            return;
        }

        harmony.Patch(target, prefix: new HarmonyMethod(typeof(BlockOutpostClaimPatch), nameof(BlockClaimEvent)));
        DebugConsole.NewMessage(LogPrefix + "outpost claiming is driven by the deep_allowclaim location type XML attribute.");
    }

    /// <summary>False skips the event: it is not queued, so no dialog and no network broadcast.</summary>
    private static bool BlockClaimEvent(Identifier eventTag)
    {
        if (!IsAuthoritative) { return true; }
        if (!BlockedEventTags.Contains(eventTag.Value)) { return true; }

        // Only the location type the round started at matters (that is where the claim dialog belongs).
        Location? startLocation = Level.Loaded?.StartLocation;
        if (startLocation is null || !BlockOutpostClaimRules.IsClaimBlocked(startLocation.Type)) { return true; }

        if (DebugLogging)
        {
            DebugConsole.NewMessage($"{LogPrefix}blocked '{eventTag.Value}' at {startLocation.Type.Identifier.Value}.");
        }
        return false;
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
}
