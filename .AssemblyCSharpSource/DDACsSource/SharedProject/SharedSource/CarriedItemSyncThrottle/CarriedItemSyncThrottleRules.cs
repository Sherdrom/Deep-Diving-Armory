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

    private static readonly List<ItemPrefab> WhitelistPrefabs = new();
    private static string _lastWhitelistSignature = string.Empty;

    /// <summary>
    /// Resolves the whitelist to prefab instances so the hot path compares references instead of
    /// identifiers. Runs after content load and at every round start (a content reload swaps prefabs).
    /// </summary>
    internal static void Warm()
    {
        WhitelistPrefabs.Clear();
        for (int i = 0; i < Whitelist.Length; i++)
        {
            if (ItemPrefab.Prefabs.TryGet(Whitelist[i], out ItemPrefab? prefab) && prefab is not null)
            {
                WhitelistPrefabs.Add(prefab);
            }
        }

        var labels = new List<string>(WhitelistPrefabs.Count);
        foreach (ItemPrefab prefab in WhitelistPrefabs) { labels.Add(prefab.Identifier.Value); }
        labels.Sort(StringComparer.OrdinalIgnoreCase);
        string signature = string.Join(", ", labels);
        if (signature == _lastWhitelistSignature) { return; }
        _lastWhitelistSignature = signature;

        if (WhitelistPrefabs.Count == 0)
        {
            DebugConsole.NewMessage(LogPrefix +
                "no whitelisted container loaded; every container keeps the window throttle.");
            return;
        }
        DebugConsole.NewMessage(LogPrefix +
            $"{WhitelistPrefabs.Count} container prefab(s) never sync contained items: {signature}");
    }

    /// <summary>True when the container prefab is whitelisted (its contents stay where they were put).</summary>
    internal static bool IsWhitelisted(Item container)
    {
        if (WhitelistPrefabs.Count == 0) { return false; }
        ItemPrefab prefab = container.Prefab;
        for (int i = 0; i < WhitelistPrefabs.Count; i++)
        {
            if (ReferenceEquals(prefab, WhitelistPrefabs[i])) { return true; }
        }
        return false;
    }
}
