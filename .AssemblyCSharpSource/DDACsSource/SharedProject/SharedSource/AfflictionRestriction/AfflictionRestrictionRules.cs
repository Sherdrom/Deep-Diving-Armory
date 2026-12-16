namespace AfflictionRestriction;

/// <summary>
/// Builds the affliction id -> restriction lookup from the affliction XML and keeps it current
/// across content reloads.
///
/// The per-affliction rules live on the affliction elements themselves
/// (<c>deep_onlyaffectcharacter</c> / <c>deep_onlyaffectlimbs</c>), so new afflictions can opt in without
/// touching C#. The raw element is private on <see cref="AfflictionPrefab"/>; it is read here on
/// the cold path only and cached as <see cref="AfflictionPrefab.UintIdentifier"/> keys, which keeps
/// the combat hot path to one dictionary lookup.
/// </summary>
internal static class AfflictionRestrictionRules
{
    private const string LogPrefix = "[AfflictionRestriction] ";

    // Afflictions that were hardcoded before the XML attributes existed. Used only when the game's
    // config element cannot be read, so an API change can never silently remove the headshot guard.
    private static readonly string[] LegacyFatalHeadshots =
    {
        "deep_headshot_deadly",
        "deep_headshot_deadly_irresistible"
    };

    private static readonly FieldInfo? ConfigElementField =
        AccessTools.Field(typeof(AfflictionPrefab), "configElement");

    // Swap the whole dictionary instead of mutating it: readers on the main thread always see a
    // complete rule set, even while a content reload rebuilds it.
    private static Dictionary<uint, AfflictionRestrictionRule> _rules = new();
    private static string? _lastSignature;
    private static bool _legacyFallbackReported;

    internal static bool TryGet(uint prefabId, out AfflictionRestrictionRule rule)
        => _rules.TryGetValue(prefabId, out rule);

    /// <summary>Rebuilds the cache. Called from Install (best effort) and after content load.</summary>
    internal static void Warm()
    {
        var rules = new Dictionary<uint, AfflictionRestrictionRule>();

        if (ConfigElementField is null)
        {
            BuildLegacyFallback(rules);
        }
        else
        {
            foreach (AfflictionPrefab prefab in AfflictionPrefab.Prefabs)
            {
                if (prefab is null || prefab.UintIdentifier == 0) { continue; }
                if (ConfigElementField.GetValue(prefab) is not ContentXElement element) { continue; }
                if (!AfflictionRestrictionRule.TryParse(element, prefab, out AfflictionRestrictionRule rule)) { continue; }
                rules[prefab.UintIdentifier] = rule;
            }
        }

        _rules = rules;

        // Install() runs before content is loaded, so stay quiet on the empty first pass; also
        // deduplicate repeated Warm() calls at RoundStarted when rules have not changed.
        if (rules.Count == 0 && _lastSignature is null) { return; }

        var entries = new List<string>(rules.Count);
        foreach (AfflictionRestrictionRule rule in rules.Values) { entries.Add(rule.ToString()); }
        entries.Sort(StringComparer.OrdinalIgnoreCase);
        string signature = string.Join("; ", entries);
        if (signature == _lastSignature) { return; }
        _lastSignature = signature;

        DebugConsole.NewMessage(rules.Count > 0
            ? $"{LogPrefix}{rules.Count} XML rule(s): {LogSummary.Shorten(signature)}"
            : $"{LogPrefix}no affliction defines deep_onlyaffectcharacter/deep_onlyaffectlimbs; restriction inactive.");
    }

    private static void BuildLegacyFallback(Dictionary<uint, AfflictionRestrictionRule> rules)
    {
        if (!_legacyFallbackReported)
        {
            _legacyFallbackReported = true;
            DebugConsole.ThrowError(LogPrefix +
                "AfflictionPrefab.configElement not found, so deep_onlyaffectcharacter/deep_onlyaffectlimbs cannot be read. " +
                "Falling back to the two hardcoded fatal-headshot rules (human heads only).");
        }

        var rule = new AfflictionRestrictionRule(
            affliction: "deep_headshot_deadly".ToIdentifier(),
            allowedSpecies: new[] { CharacterPrefab.HumanSpeciesName },
            allowedLimbs: new[] { LimbType.Head });

        foreach (string identifier in LegacyFatalHeadshots)
        {
            if (!AfflictionPrefab.Prefabs.TryGet(identifier, out AfflictionPrefab? prefab)) { continue; }
            if (prefab.UintIdentifier == 0) { continue; }
            rules[prefab.UintIdentifier] = rule;
        }
    }
}
