namespace CarriedItemSyncThrottle;

/// <summary>
/// Tuning of the carried-item position sync throttle (see <see cref="CarriedItemSyncThrottlePatch"/>).
/// Ported from Lua/Scripts/PeachTechnology/CarriedItemSyncThrottle.lua; the constants map 1:1.
/// </summary>
internal static class CarriedItemSyncThrottleRules
{
    private const string LogPrefix = "[CarriedItemSyncThrottle] ";

    /// <summary>Opening period of a sync window: 0.25 s skips roughly 96% of the per-frame calls.</summary>
    internal const double SyncInterval = 0.25;

    /// <summary>How often stale owner ids are dropped from the window tables.</summary>
    internal const double StatePruneInterval = 60.0;

    /// <summary>Owners not seen for this long are pruned (round restarts can leave ids behind).</summary>
    internal const double StateMaxAge = 120.0;

    /// <summary>
    /// Sealed containers whose contents skip position sync entirely. Only use closed containers whose
    /// contents are invisible: a visible container would freeze its contents on screen.
    /// </summary>
    private static readonly Identifier[] Whitelist = { new("deep_6sh118") };

    // Swap the whole set instead of mutating it, and store UintIdentifier so no ItemPrefab is rooted.
    private static HashSet<uint> _whitelist = new();
    private static string _lastWhitelistSignature = string.Empty;

    /// <summary>
    /// Resolves the whitelist to prefab numeric ids so the hot path avoids identifier comparisons and
    /// holds no ItemPrefab references. Runs after content load and at every round start.
    /// </summary>
    internal static void Warm()
    {
        var whitelist = new HashSet<uint>();
        var labels = new List<string>(Whitelist.Length);
        for (int i = 0; i < Whitelist.Length; i++)
        {
            if (ItemPrefab.Prefabs.TryGet(Whitelist[i], out ItemPrefab? prefab) && prefab is not null && prefab.UintIdentifier != 0)
            {
                if (whitelist.Add(prefab.UintIdentifier))
                {
                    labels.Add(prefab.Identifier.Value);
                }
            }
        }

        _whitelist = whitelist;
        labels.Sort(StringComparer.OrdinalIgnoreCase);
        string signature = string.Join(", ", labels);
        if (signature == _lastWhitelistSignature) { return; }
        _lastWhitelistSignature = signature;

        if (whitelist.Count == 0)
        {
            DebugConsole.NewMessage(LogPrefix +
                "no whitelisted container loaded; every container keeps the window throttle.");
            return;
        }
        DebugConsole.NewMessage(LogPrefix +
            $"{whitelist.Count} container prefab(s) never sync contained items: {signature}");
    }

    /// <summary>True when the container prefab is whitelisted (its contents stay where they were put).</summary>
    internal static bool IsWhitelisted(Item container)
        => _whitelist.Count > 0 && _whitelist.Contains(container.Prefab.UintIdentifier);
}
