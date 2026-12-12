using System.Globalization;

namespace HeadShotMultiplier;

/// <summary>
/// Parses the headshot multipliers of an item, encoded in its tags as
/// <c>deep_headshot_&lt;affliction&gt;_&lt;multiplier&gt;</c> (e.g. <c>deep_headshot_gunshotwound_4</c>).
/// Ported from Lua/Scripts/PeachTechnology/HeadShotMultiplier.lua.
///
/// The Lua original cached one parse per tags string and so does this: tags belong to a prefab and
/// never change at runtime. Like Lua's <c>^deep_headshot_(.+)_([%d%.]+)$</c>, the affliction part is
/// greedy, i.e. split at the last underscore that is followed by a plain number.
/// </summary>
internal static class HeadShotMultiplierRule
{
    internal const string TagPrefix = "deep_headshot_";

    /// <summary>Lua CONFIG.bypassResistance: when on, the resistance compensation is skipped.</summary>
    internal const bool BypassResistance = false;

    private static readonly Dictionary<string, AfflictionMultipliers?> Cache = new(StringComparer.Ordinal);

    /// <summary>Immutable parse result of one tags string.</summary>
    internal sealed class AfflictionMultipliers
    {
        private readonly string[] afflictions;
        private readonly float[] multipliers;

        internal AfflictionMultipliers(string[] afflictions, float[] multipliers)
        {
            this.afflictions = afflictions;
            this.multipliers = multipliers;
            AllMask = afflictions.Length >= 64 ? ulong.MaxValue : (1UL << afflictions.Length) - 1UL;
        }

        /// <summary>Every affliction consumed once: the pending record can then be dropped.</summary>
        internal ulong AllMask { get; }

        internal int IndexOf(string identifier)
        {
            for (int i = 0; i < afflictions.Length; i++)
            {
                // Identifier comparisons in Barotrauma are case-insensitive; keep the same here.
                if (string.Equals(afflictions[i], identifier, StringComparison.OrdinalIgnoreCase)) { return i; }
            }

            return -1;
        }

        internal float MultiplierAt(int index) => multipliers[index];
    }

    /// <summary>Null when the tags carry no valid multiplier. Results are cached, including misses.</summary>
    internal static AfflictionMultipliers? Get(string? tags)
    {
        if (string.IsNullOrEmpty(tags)) { return null; }
        if (Cache.TryGetValue(tags, out AfflictionMultipliers? cached)) { return cached; }

        AfflictionMultipliers? parsed = Parse(tags);
        Cache[tags] = parsed;
        return parsed;
    }

    /// <summary>Drops the per-tags cache; called from Plugin.ClearRound.</summary>
    internal static void ClearCache() => Cache.Clear();

    private static AfflictionMultipliers? Parse(string tags)
    {
        List<string>? afflictions = null;
        List<float>? multipliers = null;

        int index = 0;
        while (index < tags.Length)
        {
            int end = tags.IndexOf(',', index);
            if (end < 0) { end = tags.Length; }

            ReadOnlySpan<char> tag = tags.AsSpan(index, end - index).Trim();
            index = end + 1;

            if (!TryParseTag(tag, out string affliction, out float multiplier)) { continue; }
            (afflictions ??= []).Add(affliction);
            (multipliers ??= []).Add(multiplier);
        }

        return afflictions is null || multipliers is null
            ? null
            : new AfflictionMultipliers([.. afflictions], [.. multipliers]);
    }

    private static bool TryParseTag(ReadOnlySpan<char> tag, out string affliction, out float multiplier)
    {
        affliction = string.Empty;
        multiplier = 0f;

        if (!tag.StartsWith(TagPrefix, StringComparison.Ordinal)) { return false; }

        ReadOnlySpan<char> rest = tag[TagPrefix.Length..];
        int split = rest.LastIndexOf('_');
        if (split <= 0 || split == rest.Length - 1) { return false; }

        ReadOnlySpan<char> number = rest[(split + 1)..];
        foreach (char c in number)
        {
            if (c is not ((>= '0' and <= '9') or '.')) { return false; }
        }

        // Lua used tonumber() and rejected anything that did not parse or was not positive.
        if (!float.TryParse(number, NumberStyles.Float, CultureInfo.InvariantCulture, out float parsed) || parsed <= 0f)
        {
            return false;
        }

        affliction = rest[..split].ToString();
        multiplier = parsed;
        return true;
    }
}
