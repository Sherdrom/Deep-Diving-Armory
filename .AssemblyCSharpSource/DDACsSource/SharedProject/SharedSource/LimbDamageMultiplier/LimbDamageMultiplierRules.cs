using System.Globalization;
using System.Xml.Linq;

namespace LimbDamageMultiplier;

/// <summary>
/// Limb damage multipliers declared on item elements:
/// <code>
/// &lt;DeepLimbDamageMultiplier&gt;
///   &lt;DeepLimbDamage deep_targetlimbs="LeftThigh,RightThigh" deep_targetafflictions="gunshotwound" deep_multiplier="1.5" /&gt;
/// &lt;/DeepLimbDamageMultiplier&gt;
/// </code>
/// A weapon or ammo item whose element declares the block scales the listed afflictions on the listed limbs by
/// <c>deep_multiplier</c> (or <c>deep_multiplier_elite</c> when hitting an elite deep enemy; below 1 reduces damage).
/// <c>deep_targetlimbs</c> and <c>deep_multiplier</c> are required; <c>deep_multiplier_elite</c> defaults to
/// <c>deep_multiplier</c>; <c>deep_targetafflictions</c> defaults to <c>gunshotwound</c>, which keeps the
/// pre-conversion behaviour of the hardcoded SMG table. Overlapping rows take the highest multiplier instead of
/// stacking. Items without the block are not touched, so the XML is the single source of truth; the old four-SMG
/// table only survives as an emergency fallback when the prefab data cannot be read at all.
/// </summary>
internal static class LimbDamageMultiplierRules
{
    private const string LogPrefix = "[LimbDamageMultiplier] ";
    private const string BlockElement = "DeepLimbDamageMultiplier";
    private const string RowElement = "DeepLimbDamage";
    private const string LimbsAttribute = "deep_targetlimbs";
    private const string AfflictionsAttribute = "deep_targetafflictions";
    private const string MultiplierAttribute = "deep_multiplier";
    private const string EliteMultiplierAttribute = "deep_multiplier_elite";
    private const string DefaultAffliction = "gunshotwound";

    // Pre-conversion hardcoded profile: four SMGs, the six lower-body limbs, gunshot wounds. Only
    // used if the item prefab collection itself cannot be read (e.g. a future API change).
    private const float LegacyMultiplier = 1.5f;
    private static readonly string[] LegacyWeaponIdentifiers =
        ["deep_mac10", "deep_thompson", "deep_ump45", "deep_vector"];
    private static readonly LimbType[] LegacyLimbs =
    [
        LimbType.LeftThigh, LimbType.RightThigh, LimbType.LeftLeg, LimbType.RightLeg,
        LimbType.LeftFoot, LimbType.RightFoot
    ];

    private static readonly Dictionary<string, LimbType> LimbByName = BuildLimbLookup();

    // Swap the whole table instead of mutating it: readers always see a complete rule set.
    private static Dictionary<uint, Profile> _profiles = [];
    private static string? _lastSignature;
    private static string? _lastInvalidSignature;
    private static bool _legacyFallbackReported;

    internal static bool TryGet(uint weaponId, out Profile profile)
        => _profiles.TryGetValue(weaponId, out profile!);

    /// <summary>
    /// Rebuilds the cache. Called after content load and at every round start: OnContentLoaded fires
    /// per content package, so items from packages loaded after ours are only visible at round start.
    /// </summary>
    internal static void Warm()
    {
        var profiles = new Dictionary<uint, Profile>();
        var invalid = new List<InvalidRow>();
        bool fallback = false;
        try
        {
            BuildFromContent(profiles, invalid);
        }
        catch (Exception e)
        {
            profiles.Clear();
            invalid.Clear();
            fallback = true;
            if (!_legacyFallbackReported)
            {
                _legacyFallbackReported = true;
                DebugConsole.ThrowError(LogPrefix +
                    "item prefabs could not be read, so the DeepLimbDamageMultiplier element is unusable. " +
                    $"Falling back to the four hardcoded SMGs ({e.Message}).");
            }
            BuildLegacyFallback(profiles);
        }

        _profiles = profiles;
        if (fallback) { return; }

        ReportInvalidRows(invalid);
        ReportSummary(profiles);
    }

    private static void BuildFromContent(Dictionary<uint, Profile> profiles, List<InvalidRow> invalid)
    {
        foreach (ItemPrefab prefab in ItemPrefab.Prefabs)
        {
            if (prefab is null || prefab.UintIdentifier == 0) { continue; }

            ContentXElement? element = prefab.ConfigElement;
            if (element is null) { continue; }

            // Any number of blocks merge into one rule set for the item.
            List<Entry>? entries = null;
            foreach (ContentXElement block in element.GetChildElements(BlockElement))
            {
                ParseBlock(prefab, block, entries ??= [], invalid);
            }
            if (entries is null || entries.Count == 0) { continue; }

            profiles[prefab.UintIdentifier] = new Profile(prefab.Identifier.Value, entries.ToArray());
        }
    }

    private static void ParseBlock(ItemPrefab prefab, ContentXElement block, List<Entry> entries, List<InvalidRow> invalid)
    {
        bool hasRow = false;
        foreach (ContentXElement row in block.GetChildElements(RowElement))
        {
            hasRow = true;
            if (TryParseRow(prefab, row, invalid, out Entry? entry)) { entries.Add(entry!); }
        }

        if (!hasRow)
        {
            invalid.Add(new InvalidRow(
                $"{LogPrefix}item \"{prefab.Identifier}\" has an empty <{BlockElement}> element " +
                $"(no <{RowElement}> row); it is ignored.",
                prefab.ContentPackage));
        }
    }

    private static bool TryParseRow(ItemPrefab prefab, ContentXElement row, List<InvalidRow> invalid, out Entry? entry)
    {
        entry = null;

        XAttribute? limbsAttribute = row.GetAttribute(LimbsAttribute);
        if (limbsAttribute is null)
        {
            Report(prefab, invalid, $"is missing the required \"{LimbsAttribute}\" attribute");
            return false;
        }
        if (!TryParseLimbs(limbsAttribute.Value, out LimbType[] limbs, out string limbsError))
        {
            Report(prefab, invalid,
                $"has an unusable \"{LimbsAttribute}\" value \"{limbsAttribute.Value}\" ({limbsError})");
            return false;
        }

        XAttribute? multiplierAttribute = row.GetAttribute(MultiplierAttribute);
        if (multiplierAttribute is null)
        {
            Report(prefab, invalid, $"is missing the required \"{MultiplierAttribute}\" attribute");
            return false;
        }
        if (!float.TryParse(multiplierAttribute.Value.Trim(), NumberStyles.Float, CultureInfo.InvariantCulture,
                out float multiplier) ||
            !float.IsFinite(multiplier) || multiplier <= 0f)
        {
            Report(prefab, invalid,
                $"has an unusable \"{MultiplierAttribute}\" value \"{multiplierAttribute.Value}\" " +
                "(expected a positive finite number)");
            return false;
        }

        float eliteMultiplier = multiplier;
        bool hasEliteMultiplier = false;
        XAttribute? eliteMultiplierAttribute = row.GetAttribute(EliteMultiplierAttribute);
        if (eliteMultiplierAttribute is not null)
        {
            if (!float.TryParse(eliteMultiplierAttribute.Value.Trim(), NumberStyles.Float, CultureInfo.InvariantCulture,
                    out eliteMultiplier) ||
                !float.IsFinite(eliteMultiplier) || eliteMultiplier <= 0f)
            {
                Report(prefab, invalid,
                    $"has an unusable \"{EliteMultiplierAttribute}\" value \"{eliteMultiplierAttribute.Value}\" " +
                    "(expected a positive finite number)");
                return false;
            }
            hasEliteMultiplier = true;
        }

        entry = new Entry(multiplier, eliteMultiplier, hasEliteMultiplier, limbs, ParseAfflictions(row));
        return true;
    }

    /// <summary>Comma-separated <see cref="LimbType"/> names, case-insensitive; <c>*</c>/<c>any</c>/<c>all</c>/<c>None</c> = every limb.</summary>
    private static bool TryParseLimbs(string value, out LimbType[] limbs, out string error)
    {
        limbs = [];
        error = string.Empty;

        string[] tokens = value.Split(',', StringSplitOptions.TrimEntries | StringSplitOptions.RemoveEmptyEntries);
        if (tokens.Length == 0)
        {
            error = "the list is empty";
            return false;
        }

        var parsed = new List<LimbType>(tokens.Length);
        foreach (string token in tokens)
        {
            // In this element "None" reads as "no limb restriction", i.e. the whole body, matching
            // the other XML attributes of the mod; it is never a limb name to filter on.
            if (IsUnrestricted(token))
            {
                limbs = [];
                return true;
            }
            if (!LimbByName.TryGetValue(token, out LimbType limb))
            {
                error = $"unknown LimbType \"{token}\"; valid values are " +
                    $"{string.Join(", ", LimbByName.Keys)}, or *, any, all, None";
                return false;
            }
            if (!parsed.Contains(limb)) { parsed.Add(limb); }
        }

        limbs = parsed.ToArray();
        return true;
    }

    private static bool IsUnrestricted(string token)
        => string.Equals(token, "*", StringComparison.OrdinalIgnoreCase)
        || string.Equals(token, "any", StringComparison.OrdinalIgnoreCase)
        || string.Equals(token, "all", StringComparison.OrdinalIgnoreCase)
        || string.Equals(token, "none", StringComparison.OrdinalIgnoreCase);

    /// <summary>Comma-separated affliction identifiers, case-insensitive; blank/absent = gunshotwound.</summary>
    private static string[] ParseAfflictions(ContentXElement row)
    {
        XAttribute? attribute = row.GetAttribute(AfflictionsAttribute);
        if (attribute is null || string.IsNullOrWhiteSpace(attribute.Value)) { return [DefaultAffliction]; }

        string[] tokens = attribute.Value.Split(',', StringSplitOptions.TrimEntries | StringSplitOptions.RemoveEmptyEntries);
        var afflictions = new List<string>(tokens.Length);
        foreach (string token in tokens)
        {
            if (IndexOfIgnoreCase(afflictions, token) < 0) { afflictions.Add(token); }
        }
        return afflictions.Count > 0 ? afflictions.ToArray() : [DefaultAffliction];
    }

    private static void Report(ItemPrefab prefab, List<InvalidRow> invalid, string detail)
    {
        // Fail closed per row: the rest of the item's rows still apply.
        invalid.Add(new InvalidRow(
            $"{LogPrefix}item \"{prefab.Identifier}\" has an invalid <{RowElement}> row: it {detail}.",
            prefab.ContentPackage));
    }

    /// <summary>
    /// Warm() runs at every round start, so report unusable rows only when the set of bad entries
    /// actually changes instead of spamming the console once per round.
    /// </summary>
    private static void ReportInvalidRows(List<InvalidRow> invalid)
    {
        var entries = new List<string>(invalid.Count);
        foreach (InvalidRow row in invalid) { entries.Add(row.Message); }
        entries.Sort(StringComparer.OrdinalIgnoreCase);
        string signature = string.Join("\n", entries);
        if (signature == _lastInvalidSignature) { return; }
        _lastInvalidSignature = signature;

        foreach (InvalidRow row in invalid)
        {
            DebugConsole.ThrowError(row.Message, contentPackage: row.ContentPackage);
        }
    }

    private static void ReportSummary(Dictionary<uint, Profile> profiles)
    {
        var sorted = new List<Profile>(profiles.Values);
        sorted.Sort(static (a, b) => string.Compare(a.Identifier, b.Identifier, StringComparison.OrdinalIgnoreCase));
        string signature = string.Join("; ", sorted);
        if (signature == _lastSignature) { return; }
        _lastSignature = signature;

        DebugConsole.NewMessage(sorted.Count > 0
            ? $"{LogPrefix}{sorted.Count} XML rule(s): {LogSummary.Shorten(signature)}"
            : $"{LogPrefix}no item defines a DeepLimbDamageMultiplier element; limb damage multipliers are inactive.");
    }

    private static void BuildLegacyFallback(Dictionary<uint, Profile> profiles)
    {
        Entry[] entries = [new Entry(LegacyMultiplier, LegacyMultiplier, false, LegacyLimbs, [DefaultAffliction])];
        foreach (ItemPrefab prefab in ItemPrefab.Prefabs)
        {
            if (prefab is null || prefab.UintIdentifier == 0) { continue; }
            if (Array.IndexOf(LegacyWeaponIdentifiers, prefab.Identifier.Value) < 0) { continue; }
            profiles[prefab.UintIdentifier] = new Profile(prefab.Identifier.Value, entries);
        }
    }

    private static Dictionary<string, LimbType> BuildLimbLookup()
    {
        var lookup = new Dictionary<string, LimbType>(StringComparer.OrdinalIgnoreCase);
        foreach (LimbType limb in Enum.GetValues<LimbType>()) { lookup[limb.ToString()] = limb; }
        return lookup;
    }

    private static int IndexOfIgnoreCase(List<string> values, string value)
    {
        for (int i = 0; i < values.Count; i++)
        {
            if (string.Equals(values[i], value, StringComparison.OrdinalIgnoreCase)) { return i; }
        }
        return -1;
    }

    private static string Format(float multiplier) => multiplier.ToString("0.0###", CultureInfo.InvariantCulture);

    private readonly record struct InvalidRow(string Message, ContentPackage? ContentPackage);

    /// <summary>All rows of one item, merged into one rule set.</summary>
    internal sealed class Profile
    {
        internal Profile(string identifier, Entry[] entries)
        {
            Identifier = identifier;
            Entries = entries;

            bool hasEliteOverride = false;
            var afflictions = new List<string>();
            foreach (Entry entry in entries)
            {
                if (entry.HasEliteOverride) { hasEliteOverride = true; }
                foreach (string affliction in entry.Afflictions)
                {
                    if (IndexOfIgnoreCase(afflictions, affliction) < 0) { afflictions.Add(affliction); }
                }
            }
            HasEliteOverride = hasEliteOverride;
            Afflictions = afflictions.ToArray();
            AllMask = Afflictions.Length >= 64 ? ulong.MaxValue : (1UL << Afflictions.Length) - 1UL;
        }

        internal string Identifier { get; }
        internal Entry[] Entries { get; }
        internal string[] Afflictions { get; }
        internal ulong AllMask { get; }
        internal bool HasEliteOverride { get; }

        /// <summary>Any row of this item targets the limb; cheap pre-check on the attack path.</summary>
        internal bool AffectsLimb(LimbType limb)
        {
            Entry[] entries = Entries;
            for (int i = 0; i < entries.Length; i++)
            {
                if (entries[i].AffectsLimb(limb)) { return true; }
            }
            return false;
        }

        internal int IndexOfAffliction(string identifier)
        {
            string[] afflictions = Afflictions;
            for (int i = 0; i < afflictions.Length; i++)
            {
                if (string.Equals(afflictions[i], identifier, StringComparison.OrdinalIgnoreCase)) { return i; }
            }
            return -1;
        }

        /// <summary>
        /// Highest multiplier among the rows matching both the limb and the affliction; false when the
        /// item does not scale this affliction on this limb.
        /// </summary>
        internal bool TryGetMultiplier(LimbType limb, string affliction, bool isElite, out float multiplier)
        {
            float best = 0f;
            Entry[] entries = Entries;
            for (int i = 0; i < entries.Length; i++)
            {
                Entry entry = entries[i];
                if (!entry.AffectsLimb(limb) || !entry.AffectsAffliction(affliction)) { continue; }
                float candidate = entry.GetMultiplier(isElite);
                if (candidate > best) { best = candidate; }
            }
            multiplier = best;
            return best > 0f;
        }

        public override string ToString()
        {
            var parts = new List<string>(Entries.Length);
            foreach (Entry entry in Entries) { parts.Add(entry.ToString()); }
            return $"{Identifier}: {string.Join(" + ", parts)}";
        }
    }

    /// <summary>One parsed <c>&lt;DeepLimbDamage&gt;</c> row.</summary>
    internal sealed class Entry
    {
        internal Entry(float multiplier, float eliteMultiplier, bool hasEliteMultiplier, LimbType[] limbs, string[] afflictions)
        {
            Multiplier = multiplier;
            EliteMultiplier = hasEliteMultiplier ? eliteMultiplier : multiplier;
            HasEliteOverride = hasEliteMultiplier && EliteMultiplier != multiplier;
            Limbs = limbs;
            Afflictions = afflictions;
            AnyLimb = limbs.Length == 0;
        }

        internal float Multiplier { get; }
        internal float EliteMultiplier { get; }
        internal bool HasEliteOverride { get; }
        internal LimbType[] Limbs { get; }
        internal string[] Afflictions { get; }
        /// <summary>true when the row covers every limb (<c>*</c> / <c>any</c> / <c>all</c> / <c>None</c>).</summary>
        internal bool AnyLimb { get; }

        internal float GetMultiplier(bool isElite) => isElite ? EliteMultiplier : Multiplier;

        internal bool AffectsLimb(LimbType limb) => AnyLimb || Array.IndexOf(Limbs, limb) >= 0;

        internal bool AffectsAffliction(string identifier)
        {
            string[] afflictions = Afflictions;
            for (int i = 0; i < afflictions.Length; i++)
            {
                if (string.Equals(afflictions[i], identifier, StringComparison.OrdinalIgnoreCase)) { return true; }
            }
            return false;
        }

        public override string ToString()
            => $"x{Format(Multiplier)}{(HasEliteOverride ? $"(elite x{Format(EliteMultiplier)})" : string.Empty)} " +
               $"limbs=[{(AnyLimb ? "*" : string.Join(",", Limbs))}] " +
               $"afflictions=[{string.Join(",", Afflictions)}]";
    }
}
