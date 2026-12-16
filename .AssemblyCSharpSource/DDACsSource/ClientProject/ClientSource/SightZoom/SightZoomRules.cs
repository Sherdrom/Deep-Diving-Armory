using System.Globalization;
using System.Xml.Linq;

namespace SightZoom;

/// <summary>
/// One sight zoom configuration parsed from an item prefab's XML attributes.
/// Both modes share the same interpolation (camera offset is lerped toward <see cref="Offset"/>
/// with a multiplier): fixed rules reuse <see cref="MaxMultiplier"/> (<see cref="MinMultiplier"/>
/// equals it) every frame, while variable rules accumulate a multiplier with the mouse wheel
/// inside [<see cref="MinMultiplier"/>, <see cref="MaxMultiplier"/>] (starting at the minimum)
/// in <see cref="Step"/> increments.
/// </summary>
internal readonly record struct SightZoomRule(
    float Offset,
    float MinMultiplier,
    float MaxMultiplier,
    float Step,
    bool Variable);

/// <summary>
/// Parses sight zoom attributes declared on <c>&lt;Item&gt;</c> elements across all loaded content
/// packages and indexes them by <see cref="ItemPrefab.UintIdentifier"/> for O(1) zero-allocation
/// lookup. Replaces the hardcoded zoom2x/zoom1-8x tag table of
/// Lua/Scripts/BenzeneTechnology/zoom.lua.
/// </summary>
internal static class SightZoomRules
{
    private const string LogPrefix = "[SightZoom] ";

    private const string AttrOffset = "deep_zoomoffset";
    private const string AttrMultiplier = "deep_zoommultiplier";
    private const string AttrMinMultiplier = "deep_zoomminmultiplier";
    private const string AttrMaxMultiplier = "deep_zoommaxmultiplier";
    private const string AttrStep = "deep_zoomstep";

    internal const float DefaultOffset = 900f;
    internal const float DefaultStep = 0.07f;

    private static readonly Dictionary<uint, SightZoomRule> ByPrefabId = new();
    private static string? _lastLogSignature;
    private static string? _lastProblemSignature;

    /// <summary>Bumped on every Warm/Clear so the hot-path cache drops stale rules.</summary>
    internal static uint Version { get; private set; }

    internal static bool HasRules { get; private set; }

    internal static bool TryGet(uint prefabUintId, out SightZoomRule rule) =>
        ByPrefabId.TryGetValue(prefabUintId, out rule);

    internal static void Warm()
    {
        Version++;
        ByPrefabId.Clear();
        var summary = new List<string>();
        var problems = new List<string>();

        foreach (ItemPrefab prefab in ItemPrefab.Prefabs)
        {
            if (prefab is null || prefab.UintIdentifier == 0) { continue; }
            XElement? el = prefab.ConfigElement?.Element;
            if (el is null) { continue; }

            bool hasMultiplier = false, hasMax = false, hasOffset = false, hasMin = false, hasStep = false;
            string rawMultiplier = string.Empty, rawMax = string.Empty, rawOffset = string.Empty,
                rawMin = string.Empty, rawStep = string.Empty;

            // Single pass over the attribute list: no LINQ, iterators or closure allocations.
            for (XAttribute? attr = el.FirstAttribute; attr is not null; attr = attr.NextAttribute)
            {
                string name = attr.Name.LocalName;
                if (string.Equals(name, AttrMultiplier, StringComparison.OrdinalIgnoreCase))
                {
                    if (!hasMultiplier) { hasMultiplier = true; rawMultiplier = attr.Value; }
                }
                else if (string.Equals(name, AttrMaxMultiplier, StringComparison.OrdinalIgnoreCase))
                {
                    if (!hasMax) { hasMax = true; rawMax = attr.Value; }
                }
                else if (string.Equals(name, AttrOffset, StringComparison.OrdinalIgnoreCase))
                {
                    if (!hasOffset) { hasOffset = true; rawOffset = attr.Value; }
                }
                else if (string.Equals(name, AttrMinMultiplier, StringComparison.OrdinalIgnoreCase))
                {
                    if (!hasMin) { hasMin = true; rawMin = attr.Value; }
                }
                else if (string.Equals(name, AttrStep, StringComparison.OrdinalIgnoreCase))
                {
                    if (!hasStep) { hasStep = true; rawStep = attr.Value; }
                }
            }

            if (!hasMultiplier && !hasMax) { continue; }

            float offset = DefaultOffset;
            if (hasOffset && (!TryParseFinite(rawOffset, out offset) || offset < 0f))
            {
                problems.Add($"item \"{prefab.Identifier}\" has an invalid {AttrOffset}=\"{rawOffset}\" " +
                    $"(expected a non-negative finite number); using {DefaultOffset}.");
                offset = DefaultOffset;
            }

            SightZoomRule rule;
            if (hasMax)
            {
                // Variable mode wins when both styles are declared, matching the Lua multiZoom priority.
                float minMultiplier = 0f;
                if (hasMin && (!TryParseFinite(rawMin, out minMultiplier) || minMultiplier < 0f))
                {
                    problems.Add($"item \"{prefab.Identifier}\" has an invalid {AttrMinMultiplier}=\"{rawMin}\" " +
                        "(expected a non-negative finite number); the item's zoom rule is ignored.");
                    continue;
                }
                if (!TryParseFinite(rawMax, out float maxMultiplier) || maxMultiplier < 0f)
                {
                    problems.Add($"item \"{prefab.Identifier}\" has an invalid {AttrMaxMultiplier}=\"{rawMax}\" " +
                        "(expected a non-negative finite number); the item's zoom rule is ignored.");
                    continue;
                }
                if (maxMultiplier < minMultiplier)
                {
                    problems.Add($"item \"{prefab.Identifier}\" has {AttrMaxMultiplier}={maxMultiplier:0.##} below " +
                        $"{AttrMinMultiplier}={minMultiplier:0.##}; the item's zoom rule is ignored.");
                    continue;
                }

                float step = DefaultStep;
                if (hasStep && (!TryParseFinite(rawStep, out step) || step <= 0f))
                {
                    problems.Add($"item \"{prefab.Identifier}\" has an invalid {AttrStep}=\"{rawStep}\" " +
                        "(expected a positive finite number); the item's zoom rule is ignored.");
                    continue;
                }

                rule = new SightZoomRule(offset, minMultiplier, maxMultiplier, step, Variable: true);
                summary.Add($"{prefab.Identifier}(var {minMultiplier:0.##}..{maxMultiplier:0.##} step {step:0.##} offset {offset:0.##})");
            }
            else
            {
                if (!TryParseFinite(rawMultiplier, out float multiplier) || multiplier <= 0f)
                {
                    problems.Add($"item \"{prefab.Identifier}\" has an invalid {AttrMultiplier}=\"{rawMultiplier}\" " +
                        "(expected a positive finite number); the item's zoom rule is ignored.");
                    continue;
                }

                rule = new SightZoomRule(offset, multiplier, multiplier, 0f, Variable: false);
                summary.Add($"{prefab.Identifier}(fixed {multiplier:0.##} offset {offset:0.##})");
            }

            ByPrefabId[prefab.UintIdentifier] = rule;
        }

        HasRules = ByPrefabId.Count > 0;
        LogProblems(problems);

        summary.Sort(StringComparer.Ordinal);
        string signature = string.Join("; ", summary);
        if (signature != _lastLogSignature)
        {
            _lastLogSignature = signature;
            DebugConsole.NewMessage(HasRules
                ? $"{LogPrefix}{ByPrefabId.Count} item prefab(s) declare sight zoom: {LogSummary.Shorten(signature)}"
                : $"{LogPrefix}no item defines {AttrMultiplier} or {AttrMaxMultiplier}; sight zoom is inactive.");
        }
    }

    internal static void Clear()
    {
        Version++;
        HasRules = false;
        ByPrefabId.Clear();
        _lastLogSignature = null;
        _lastProblemSignature = null;
    }

    private static void LogProblems(List<string> problems)
    {
        string signature = string.Join(";", problems);
        if (signature == _lastProblemSignature) { return; }
        _lastProblemSignature = signature;
        foreach (string problem in problems)
        {
            DebugConsole.AddWarning(LogPrefix + problem);
        }
    }

    private static bool TryParseFinite(string raw, out float value)
    {
        return float.TryParse(raw.Trim(), NumberStyles.Float, CultureInfo.InvariantCulture, out value) && float.IsFinite(value);
    }
}
