namespace BlockOutpostClaim;

/// <summary>
/// Blocks the Home &amp; Harbor outpost claim dialogs at contested / mobile-city locations.
/// Ported from Lua/Scripts/PeachTechnology/BlockOutpostClaim.lua.
///
/// Every DLC path that offers "claim this outpost" (mission objective, too many killed NPCs, low
/// population at round start) ends in EventManager.TryTriggerEvent with the outpostclaimable or
/// outpostconquered tag, so the main-assembly entry point is gated instead of the DLC assembly.
/// Skipping the call means the event is never queued, no dialog appears and nothing is broadcast.
/// Location type changes after mission completion (Missions.xml LocationTypeChange) are untouched.
/// </summary>
internal static class BlockOutpostClaimRule
{
    /// <summary>Location types where claiming must stay impossible.</summary>
    private static readonly HashSet<string> BlockedLocationTypes = new(StringComparer.OrdinalIgnoreCase)
    {
        "deep_outpost_fight",
        "deep_mobile_city_typhoon",
    };

    /// <summary>Event tags used by the DLC claim dialogs.</summary>
    private static readonly HashSet<string> BlockedEventTags = new(StringComparer.OrdinalIgnoreCase)
    {
        "outpostclaimable",
        "outpostconquered",
    };

    internal static bool IsBlockedTag(Identifier eventTag) => BlockedEventTags.Contains(eventTag.Value);

    internal static bool IsBlockedLocationType(Identifier locationType) => BlockedLocationTypes.Contains(locationType.Value);

    internal static int BlockedLocationCount => BlockedLocationTypes.Count;

    /// <summary>Location type the round started at; null outside a round.</summary>
    internal static Identifier? GetStartLocationType()
    {
        Location? start = Level.Loaded?.StartLocation;
        return start is null ? null : start.Type.Identifier;
    }
}

internal static class BlockOutpostClaimPatch
{
    private const string LogPrefix = "[BlockOutpostClaim] ";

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
        DebugConsole.NewMessage($"{LogPrefix}blocks claim events at {BlockOutpostClaimRule.BlockedLocationCount} location types.");
    }

    /// <summary>False skips the event: it is not queued, so no dialog and no network broadcast.</summary>
    private static bool BlockClaimEvent(Identifier eventTag)
    {
        if (!IsAuthoritative) { return true; }
        if (!BlockOutpostClaimRule.IsBlockedTag(eventTag)) { return true; }

        Identifier? locationType = BlockOutpostClaimRule.GetStartLocationType();
        if (locationType is not { } blocked || !BlockOutpostClaimRule.IsBlockedLocationType(blocked)) { return true; }

        if (DebugLogging)
        {
            DebugConsole.NewMessage($"{LogPrefix}blocked '{eventTag.Value}' at {blocked.Value}.");
        }
        return false;
    }

    private static readonly bool DebugLogging = false;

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
