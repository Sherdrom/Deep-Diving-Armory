using System.Globalization;
using System.Xml.Linq;

namespace ResistanceLimit;

/// <summary>
/// Resistance caps attached to one NPC prefab in the NPC set XML:
/// <code>
/// &lt;npc identifier="deep_co_soldier" ...&gt;
///   &lt;DeepResistanceLimit&gt;
///     &lt;DeepTargetAffliction deep_target="gunshotwound,bleeding" deep_limitmax="0.8" /&gt;
///   &lt;/DeepResistanceLimit&gt;
/// &lt;/npc&gt;
/// </code>
///
/// While a character whose <see cref="Character.HumanPrefab"/> carries such a block is attacking, the
/// target's <see cref="CharacterHealth.GetResistance"/> is clamped to <c>deep_limitmax</c> for the listed
/// afflictions (matched by affliction identifier or affliction type). NPCs without the block keep
/// vanilla resistance behaviour, so the block is the single source of truth for this feature.
/// </summary>
internal sealed class ResistanceLimits
{
    /// <summary>Affliction prefab id → cap. Several entries matching the same affliction keep the lowest.</summary>
    internal readonly Dictionary<uint, float> Caps;

    internal ResistanceLimits(Dictionary<uint, float> caps) => Caps = caps;
}

internal static class ResistanceLimitRules
{
    private const string LogPrefix = "[ResistanceLimit] ";
    private const string ElementName = "DeepResistanceLimit";
    private const string EntryElementName = "DeepTargetAffliction";
    private const string TargetAttribute = "deep_target";
    private const string LimitAttribute = "deep_limitmax";

    // Swap the whole dictionary instead of mutating it: readers always see a complete rule set.
    private static Dictionary<string, ResistanceLimits> _limits = new(StringComparer.OrdinalIgnoreCase);
    private static int _lastCount;
    private static bool _configElementMissingReported;

    // HumanPrefabs live inside NPCSet.Humans, not in a PrefabCollection, so their UintIdentifier is
    // never filled in; the identifier string is the only stable key available.
    internal static bool TryGet(string npcIdentifier, out ResistanceLimits limits)
        => _limits.TryGetValue(npcIdentifier, out limits);

    /// <summary>
    /// Rebuilds the cache. Called from Install (best effort), after content load and at every round
    /// start: OnContentLoaded fires per content package, so NPC sets from packages loaded after ours
    /// are only visible at round start.
    /// </summary>
    /// <param name="contentFinal">
    /// True only when every content package is loaded (round start). Suppresses "no affliction
    /// matched" warnings on the earlier passes, where those afflictions may not exist yet.
    /// </param>
    internal static void Warm(bool contentFinal = false)
    {
        var limits = new Dictionary<string, ResistanceLimits>(StringComparer.OrdinalIgnoreCase);
        var summary = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        var resolveCache = new Dictionary<string, uint[]>(StringComparer.OrdinalIgnoreCase);
        var unrelated = new List<string>();

        foreach (NPCSet set in NPCSet.Sets)
        {
            if (set.Humans.IsDefaultOrEmpty) { continue; }

            foreach (HumanPrefab prefab in set.Humans)
            {
                if (prefab is null) { continue; }

                XElement? element = prefab.Element;
                if (element is null)
                {
                    if (!_configElementMissingReported)
                    {
                        _configElementMissingReported = true;
                        DebugConsole.ThrowError(LogPrefix +
                            "HumanPrefab.Element is null, so <DeepResistanceLimit> cannot be read.");
                    }
                    continue;
                }

                XElement? limitElement = null;
                foreach (XElement child in element.Elements())
                {
                    if (child.NameAsIdentifier() != ElementName) { continue; }
                    limitElement = child;
                    break;
                }
                if (limitElement is null) { continue; }

                Dictionary<uint, float>? caps = Parse(limitElement, prefab, contentFinal, resolveCache, summary, unrelated);
                if (caps is null || caps.Count == 0) { continue; }

                limits[prefab.Identifier.Value] = new ResistanceLimits(caps);
            }
        }

        _limits = limits;

        if (limits.Count != _lastCount)
        {
            DebugConsole.NewMessage(limits.Count > 0
                ? $"{LogPrefix}{limits.Count} NPC(s) with resistance limits: {LogSummary.Shorten(string.Join(", ", summary))}"
                : $"{LogPrefix}no NPC defines <{ElementName}>; resistance stays vanilla.");
            _lastCount = limits.Count;
        }

        if (contentFinal && unrelated.Count > 0)
        {
            DebugConsole.AddWarning(LogPrefix +
                $"these NPC definitions have <{ElementName}> but no usable <{EntryElementName}>: {string.Join(", ", unrelated)}");
        }
    }

    private static Dictionary<uint, float>? Parse(
        XElement limitElement,
        HumanPrefab prefab,
        bool contentFinal,
        Dictionary<string, uint[]> resolveCache,
        HashSet<string> summary,
        List<string> unrelated)
    {
        var caps = new Dictionary<uint, float>();
        bool sawEntry = false;

        foreach (XElement entry in limitElement.Elements())
        {
            if (entry.NameAsIdentifier() != EntryElementName) { continue; }
            sawEntry = true;

            string target = entry.GetAttribute(TargetAttribute)?.Value?.Trim() ?? "";
            if (target.Length == 0)
            {
                ReportError(prefab, $"<{EntryElementName}> has no {TargetAttribute} attribute.");
                continue;
            }

            string? limitValue = entry.GetAttribute(LimitAttribute)?.Value;
            if (!float.TryParse(limitValue, NumberStyles.Float, CultureInfo.InvariantCulture, out float cap)
                || float.IsNaN(cap) || float.IsInfinity(cap))
            {
                ReportError(prefab, $"<{EntryElementName} {TargetAttribute}=\"{target}\"> has an invalid " +
                                    $"{LimitAttribute}=\"{limitValue}\" (expected a number).");
                continue;
            }

            if (cap < 0f)
            {
                ReportError(prefab, $"<{EntryElementName} {TargetAttribute}=\"{target}\"> has " +
                                    $"{LimitAttribute}=\"{cap}\"; it must be 0 or greater.");
                continue;
            }

            if (cap > 1f)
            {
                DebugConsole.AddWarning(LogPrefix +
                    $"npc \"{prefab.Identifier}\": {LimitAttribute}=\"{cap}\" is above 1, but resistance is a 0-1 fraction, " +
                    "so it will never clamp anything.");
            }

            bool matched = false;
            foreach (string name in target.Split(',', StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries))
            {
                if (!resolveCache.TryGetValue(name, out uint[]? afflictionIds))
                {
                    afflictionIds = ResolveAfflictions(name);
                    resolveCache[name] = afflictionIds;
                }

                if (afflictionIds.Length == 0)
                {
                    if (contentFinal)
                    {
                        DebugConsole.AddWarning(LogPrefix +
                            $"npc \"{prefab.Identifier}\": {TargetAttribute}=\"{name}\" matches no affliction identifier or type.");
                    }
                    continue;
                }

                matched = true;
                foreach (uint id in afflictionIds)
                {
                    if (!caps.TryGetValue(id, out float existing) || cap < existing) { caps[id] = cap; }
                }
            }

            if (matched) { summary.Add($"{target} <= {cap.ToString(CultureInfo.InvariantCulture)}"); }
        }

        if (!sawEntry)
        {
            unrelated.Add(prefab.Identifier.ToString());
            return null;
        }

        return caps;
    }

    /// <summary>All affliction prefabs whose identifier or type equals <paramref name="name"/>.</summary>
    private static uint[] ResolveAfflictions(string name)
    {
        var ids = new List<uint>();
        foreach (AfflictionPrefab affliction in AfflictionPrefab.Prefabs)
        {
            if (affliction is null || affliction.UintIdentifier == 0) { continue; }
            if (Matches(affliction.Identifier, name) || Matches(affliction.AfflictionType, name))
            {
                ids.Add(affliction.UintIdentifier);
            }
        }
        return ids.ToArray();
    }

    private static bool Matches(Identifier identifier, string name)
        => !string.IsNullOrEmpty(identifier.Value)
           && string.Equals(identifier.Value, name, StringComparison.OrdinalIgnoreCase);

    private static void ReportError(HumanPrefab prefab, string detail)
    {
        DebugConsole.ThrowError($"{LogPrefix}npc \"{prefab.Identifier}\": {detail}",
            contentPackage: prefab.ContentPackage);
    }
}
