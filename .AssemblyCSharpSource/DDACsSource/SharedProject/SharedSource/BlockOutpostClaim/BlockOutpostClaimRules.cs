using System.Xml.Linq;

namespace BlockOutpostClaim;

/// <summary>
/// Location types where the Home &amp; Harbor outpost claim dialogs must stay impossible, declared
/// with the <c>deep_allowclaim</c> attribute on location type elements:
/// <code>
/// &lt;deep_mobile_city_typhoon identifier="deep_mobile_city_typhoon" ... deep_allowclaim="false"&gt;
/// </code>
/// Location types without the attribute keep vanilla behaviour, so the attribute is the single source
/// of truth for this feature.
/// </summary>
internal static class BlockOutpostClaimRules
{
    private const string LogPrefix = "[BlockOutpostClaim] ";
    private const string AllowClaimAttribute = "deep_allowclaim";

    // Swap the whole set instead of mutating it: readers always see a complete rule set.
    private static HashSet<uint> _claimBlockedTypes = [];
    private static string? _lastSignature;

    internal static bool IsClaimBlocked(LocationType? locationType)
        => locationType is { UintIdentifier: not 0 } type && _claimBlockedTypes.Contains(type.UintIdentifier);

    /// <summary>
    /// Rebuilds the cache. Called after content load and at every round start: OnContentLoaded fires
    /// per content package, so location types from packages loaded after ours are only visible at
    /// round start.
    /// </summary>
    internal static void Warm()
    {
        var blocked = new HashSet<uint>();

        foreach (LocationType locationType in LocationType.Prefabs)
        {
            if (locationType is null || locationType.UintIdentifier == 0) { continue; }
            if (!TryParse(locationType)) { continue; }
            blocked.Add(locationType.UintIdentifier);
        }

        _claimBlockedTypes = blocked;

        // Deduplicate on the resolved location type list, not just the count: a hot reload can swap
        // which types are marked while the count stays the same.
        string signature = Format(blocked);
        if (signature == _lastSignature) { return; }
        _lastSignature = signature;
        DebugConsole.NewMessage(blocked.Count > 0
            ? $"{LogPrefix}{blocked.Count} location type(s) disallow claiming: {LogSummary.Shorten(signature)}"
            : $"{LogPrefix}no location type sets {AllowClaimAttribute}=\"false\"; outpost claiming stays vanilla.");
    }

    private static bool TryParse(LocationType locationType)
    {
        ContentXElement? element = locationType.ConfigElement;
        if (element is null) { return false; }

        XAttribute? attribute = element.GetAttribute(AllowClaimAttribute);
        if (attribute is null) { return false; }

        string value = attribute.Value.Trim();
        if (value.Equals("false", StringComparison.OrdinalIgnoreCase)) { return true; }
        if (value.Equals("true", StringComparison.OrdinalIgnoreCase)) { return false; }

        // Fail safe: an unusable value must not start blocking claim dialogs by accident.
        DebugConsole.ThrowError(
            $"{LogPrefix}location type \"{locationType.Identifier}\" has an invalid {AllowClaimAttribute} value " +
            $"\"{attribute.Value}\" (expected true or false); it is ignored.",
            contentPackage: locationType.ContentPackage);
        return false;
    }

    private static string Format(HashSet<uint> blocked)
    {
        var identifiers = new List<string>();
        foreach (LocationType locationType in LocationType.Prefabs)
        {
            if (locationType is null || locationType.UintIdentifier == 0) { continue; }
            if (blocked.Contains(locationType.UintIdentifier)) { identifiers.Add(locationType.Identifier.Value); }
        }
        identifiers.Sort(StringComparer.OrdinalIgnoreCase);
        return string.Join(", ", identifiers);
    }
}
