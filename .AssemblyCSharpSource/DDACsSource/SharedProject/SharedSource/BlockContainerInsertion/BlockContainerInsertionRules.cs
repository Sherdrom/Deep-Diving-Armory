using System.Xml.Linq;

namespace BlockContainerInsertion;

/// <summary>
/// Containers an item must never enter, declared on the item itself:
/// <code>
/// &lt;Item identifier="deep_hk416" ... deep_blockedcontainers="iostorageterminalfixed, iostorage_terminal_fixed"&gt;
/// </code>
/// Ported from Lua/Scripts/PeachTechnology/BlockContainerInsertion.lua, which kept the same rule in Lua
/// tables (tag <c>deep_gunsmith_weapon</c> plus two container identifier aliases). The attribute moves the
/// rule onto the item, so other content packages can opt in without editing the plugin.
/// </summary>
internal static class BlockContainerInsertionRules
{
    private const string LogPrefix = "[BlockContainerInsertion] ";
    private const string BlockedContainersAttribute = "deep_blockedcontainers";

    private static Dictionary<uint, Identifier[]> _rules = new();
    private static string _lastSignature = string.Empty;
    private static string _lastInvalidSignature = string.Empty;

    internal static bool TryGet(uint prefabId, out Identifier[] containers)
    {
        if (_rules.TryGetValue(prefabId, out Identifier[]? found))
        {
            containers = found;
            return true;
        }
        containers = Array.Empty<Identifier>();
        return false;
    }

    /// <summary>
    /// Rebuilds the item prefab -> blocked container identifiers table. Called after content load and at
    /// every round start, because packages loaded after ours only exist by then.
    /// </summary>
    internal static void Warm()
    {
        var rules = new Dictionary<uint, Identifier[]>();
        var labels = new List<string>();
        var invalid = new List<(ItemPrefab Prefab, string Raw, string Reason)>();

        foreach (ItemPrefab prefab in ItemPrefab.Prefabs)
        {
            if (prefab is null || prefab.UintIdentifier == 0) { continue; }

            XAttribute? attribute = prefab.ConfigElement?.GetAttribute(BlockedContainersAttribute);
            if (attribute is null) { continue; }

            string raw = attribute.Value;
            string[] entries = raw.Split(',');
            var containers = new List<Identifier>(entries.Length);
            var names = new List<string>(entries.Length);
            foreach (string entry in entries)
            {
                string trimmed = entry.Trim();
                if (trimmed.Length == 0) { continue; }
                var containerId = new Identifier(trimmed);
                if (containers.Contains(containerId)) { continue; }
                containers.Add(containerId);
                names.Add(containerId.Value);
            }

            if (containers.Count == 0)
            {
                invalid.Add((prefab, raw, "expected at least one container identifier"));
                continue;
            }

            rules[prefab.UintIdentifier] = containers.ToArray();
            labels.Add($"{prefab.Identifier.Value} -> {string.Join(", ", names)}");
        }

        _rules = rules;
        ReportInvalidValues(invalid);

        // Deduplicate on the resolved list, so a hot reload that only swaps values still refreshes the log.
        labels.Sort(StringComparer.OrdinalIgnoreCase);
        string signature = string.Join("; ", labels);
        if (signature == _lastSignature) { return; }
        _lastSignature = signature;
        DebugConsole.NewMessage(rules.Count > 0
            ? $"{LogPrefix}{rules.Count} item prefab(s) refuse container insertion: {LogSummary.Shorten(signature)}"
            : $"{LogPrefix}no item defines {BlockedContainersAttribute}; container insertion is unchanged.");
    }

    /// <summary>
    /// Unusable values are reported once per distinct set instead of once per round (Warm runs at every
    /// round start). Unknown container identifiers are not errors: the attribute intentionally carries
    /// aliases for optional content packages, and a missing package simply never matches.
    /// </summary>
    private static void ReportInvalidValues(List<(ItemPrefab Prefab, string Raw, string Reason)> invalid)
    {
        var entries = new List<string>(invalid.Count);
        foreach ((ItemPrefab prefab, string raw, string reason) in invalid)
        {
            entries.Add($"{prefab.Identifier.Value}=\"{raw}\" ({reason})");
        }
        entries.Sort(StringComparer.OrdinalIgnoreCase);
        string signature = string.Join("; ", entries);
        if (signature == _lastInvalidSignature) { return; }
        _lastInvalidSignature = signature;

        foreach ((ItemPrefab prefab, string raw, string reason) in invalid)
        {
            DebugConsole.ThrowError(
                $"{LogPrefix}item \"{prefab.Identifier}\" has an invalid {BlockedContainersAttribute} value " +
                $"\"{raw}\" ({reason}); it is ignored.",
                contentPackage: prefab.ContentPackage);
        }
    }
}
