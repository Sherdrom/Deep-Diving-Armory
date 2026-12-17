using System.Globalization;
using System.Xml.Linq;

namespace HeadsetFootstepAmplifier;

internal readonly record struct FootstepAmpRule(
    uint PrefabUintId,
    float VolumeMult,
    float RangeMult,
    float SelfVolumeMult,
    float DoorPenetration,
    int Priority);

/// <summary>
/// Parses footstep amplification attributes declared on <c>&lt;Item&gt;</c> elements across all
/// loaded content packages and indexes them by <see cref="ItemPrefab.UintIdentifier"/> for O(1)
/// zero-allocation lookup.
/// Replaces the hardcoded HEADSET_CONFIGS table in Lua/Scripts/PeachTechnology/HeadsetFootstepAmplifier.lua.
/// </summary>
internal static class HeadsetFootstepAmplifierRules
{
    private const string LogPrefix = "[HeadsetFootstepAmplifier] ";

    private const string AttrVolumeMult = "deep_footstepvolumemult";
    private const string AttrRangeMult = "deep_footsteprangemult";
    private const string AttrSelfVolumeMult = "deep_selffootstepvolumemult";
    private const string AttrDoorPenetration = "deep_footstepdoorpenetration";
    private const string AttrPriority = "deep_footsteppriority";

    private static readonly Dictionary<uint, FootstepAmpRule> ByPrefabId = new();
    private static string? _lastLogSignature;

    internal static bool HasRules => ByPrefabId.Count > 0;

    internal static bool TryGet(uint prefabUintId, out FootstepAmpRule rule) =>
        ByPrefabId.TryGetValue(prefabUintId, out rule);

    internal static void Warm()
    {
        ByPrefabId.Clear();
        List<string> summary = new();

        foreach (ItemPrefab prefab in ItemPrefab.Prefabs)
        {
            XElement? el = prefab.ConfigElement?.Element;
            if (el is null) { continue; }

            string? rawVol = GetAttribute(el, AttrVolumeMult);
            string? rawRange = GetAttribute(el, AttrRangeMult);
            string? rawSelf = GetAttribute(el, AttrSelfVolumeMult);
            string? rawDoor = GetAttribute(el, AttrDoorPenetration);
            string? rawPrio = GetAttribute(el, AttrPriority);

            if (rawVol is null && rawRange is null && rawSelf is null && rawDoor is null && rawPrio is null)
            {
                continue;
            }

            float volumeMult = ParseNonNegativeFloat(rawVol, 1f, prefab.Identifier, AttrVolumeMult);
            float rangeMult = ParseNonNegativeFloat(rawRange, 1f, prefab.Identifier, AttrRangeMult);
            float selfVolumeMult = ParseNonNegativeFloat(rawSelf, 1f, prefab.Identifier, AttrSelfVolumeMult);
            float doorPenetration = ParseNonNegativeFloat(rawDoor, 0f, prefab.Identifier, AttrDoorPenetration);
            int priority = ParseInt(rawPrio, 0, prefab.Identifier, AttrPriority);

            if (volumeMult == 1f && rangeMult == 1f && selfVolumeMult == 1f && doorPenetration <= 0f)
            {
                continue;
            }

            var rule = new FootstepAmpRule(
                prefab.UintIdentifier,
                volumeMult,
                rangeMult,
                selfVolumeMult,
                doorPenetration,
                priority);
            ByPrefabId[prefab.UintIdentifier] = rule;
            summary.Add($"{prefab.Identifier}(v={volumeMult:0.##},r={rangeMult:0.##},s={selfVolumeMult:0.##},d={doorPenetration:0.##},p={priority})");
        }

        summary.Sort(StringComparer.Ordinal);
        string sig = string.Join(";", summary);
        if (sig != _lastLogSignature)
        {
            _lastLogSignature = sig;
            if (ByPrefabId.Count > 0)
            {
                DebugConsole.NewMessage(
                    LogPrefix + $"{ByPrefabId.Count} item prefab(s) declare footstep amplification: " +
                    string.Join(", ", summary));
            }
        }

        HeadsetFootstepAmplifierPatch.MarkDirty();
    }

    internal static void Clear()
    {
        ByPrefabId.Clear();
        _lastLogSignature = null;
    }

    private static string? GetAttribute(XElement element, string name)
    {
        foreach (XAttribute attr in element.Attributes())
        {
            if (string.Equals(attr.Name.LocalName, name, StringComparison.OrdinalIgnoreCase))
            {
                return attr.Value;
            }
        }
        return null;
    }

    private static float ParseNonNegativeFloat(string? raw, float fallback, Identifier itemId, string attrName)
    {
        if (string.IsNullOrWhiteSpace(raw)) { return fallback; }
        if (float.TryParse(raw.Trim(), NumberStyles.Float, CultureInfo.InvariantCulture, out float val) &&
            float.IsFinite(val) && val >= 0f)
        {
            return val;
        }
        DebugConsole.AddWarning(LogPrefix + $"item '{itemId}' has invalid {attrName}='{raw}'; using {fallback}.");
        return fallback;
    }

    private static int ParseInt(string? raw, int fallback, Identifier itemId, string attrName)
    {
        if (string.IsNullOrWhiteSpace(raw)) { return fallback; }
        if (int.TryParse(raw.Trim(), NumberStyles.Integer, CultureInfo.InvariantCulture, out int val))
        {
            return val;
        }
        DebugConsole.AddWarning(LogPrefix + $"item '{itemId}' has invalid {attrName}='{raw}'; using {fallback}.");
        return fallback;
    }
}
